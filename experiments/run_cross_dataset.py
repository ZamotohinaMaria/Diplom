"""Обучение на MalBehavD-V1 и классификация фиксированного test DataCon."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import joblib
import pandas as pd
from sklearn.metrics import matthews_corrcoef

from baseline_tfidf import C_GRID, fit_one
from eval_utils import (HASHES_CSV, choose_threshold_mcc, evaluate_test, load_data,
                        load_model_data, load_model_split, oov_stats, threshold_at_tpr)
from log_run import DATASET_CSV, ROOT, file_sha256, tracked_run
from make_datacon_splits import DATACON_CSV, datacon_output_dir
from make_split_c import normalize_file_ids
from run_gine_splits import add_gine_model_args, fit_gine, predict_gine, to_graphs, train_gine


DERIVED = Path(ROOT) / "derived"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-seed", type=int, default=42, help="Seed протокола C для MalBehavD-V1")
    parser.add_argument("--target-seed", type=int, default=42, help="Seed протокола C для DataCon clean")
    parser.add_argument("--target-data", "--data", type=Path, default=DATACON_CSV,
                        help="Файл трасс DataCon в CSV или JSON")
    parser.add_argument("--target-split", type=Path, help="Сохранённое разбиение C для DataCon")
    parser.add_argument("--out-dir", type=Path, help="Новый каталог результатов")
    parser.add_argument("--adapt-heads", action="store_true",
                        help="Заморозить TF-IDF и энкодер GINE, дообучить классификаторы на DataCon")
    parser.add_argument("--adapt-epochs", type=int, default=40, help="Число эпох дообучения головы GINE")
    add_gine_model_args(parser)
    parser.set_defaults(device="cpu")
    args = parser.parse_args()
    if args.epochs < 1 or args.adapt_epochs < 1:
        parser.error("--epochs и --adapt-epochs должны быть положительными")
    work_dir = datacon_output_dir(args.target_data)
    args.target_split = args.target_split or work_dir / "splits" / f"C_seed{args.target_seed}.json"
    cross_dir = work_dir if args.target_data.suffix.lower() == ".json" else DERIVED
    suffix = "_adapt_heads" if args.adapt_heads else ""
    args.out_dir = (args.out_dir or cross_dir / "cross_dataset" /
                    f"malbehavd_C_seed{args.source_seed}_to_datacon_C_seed{args.target_seed}{suffix}").resolve()
    return args


def prepare_data(source_split, target_split, args):
    source = load_data()
    metadata = json.loads(source_split.read_text(encoding="utf-8"))
    if (metadata.get("protocol") != "C" or metadata.get("seed") != args.source_seed
            or metadata.get("hashes_csv_sha256") != file_sha256(HASHES_CSV)):
        raise ValueError(f"{source_split}: разбиение не соответствует аудиту MalBehavD-V1")
    train, val, _ = load_model_split(source, source_split, args.source_seed)
    seen = pd.concat([train, val])
    source_ids = normalize_file_ids(pd.read_csv(HASHES_CSV).set_index("row_idx")).loc[seen.index]

    target = load_model_data(SimpleNamespace(dataset="datacon", csv=args.target_data))
    target_train, target_val, test = load_model_split(target, target_split, args.target_seed)
    overlap_file = test["sha256_file"].isin(source_ids.dropna())
    overlap_trace = test["seq_hash"].isin(seen["seq_hash"])
    overlap = overlap_file | overlap_trace
    excluded = test.assign(overlap_file=overlap_file, overlap_trace=overlap_trace).loc[
        overlap, ["sha256_file", "seq_hash", "label", "overlap_file", "overlap_trace"]
    ]
    kept = test.loc[~overlap]
    if set(kept["label"]) != {0, 1}:
        raise ValueError("После исключения пересечений в тесте DataCon должны остаться оба класса")
    counts = {
        "malbehavd_train": len(train), "malbehavd_val": len(val),
        "malbehavd_train_val_without_valid_sha256": int(source_ids.isna().sum()),
        "datacon_test_before": len(test), "excluded_file_matches": int(overlap_file.sum()),
        "excluded_trace_matches": int(overlap_trace.sum()), "excluded_rows": len(excluded),
        "datacon_test_after": len(kept), "datacon_test_unique_traces": kept["seq_hash"].nunique(),
        "datacon_test_benign": int(kept["label"].eq(0).sum()),
        "datacon_test_malware": int(kept["label"].eq(1).sum()),
    }
    return train, val, target_train, target_val, kept, excluded, counts


def validation_thresholds(val, probabilities):
    labels = val["label"].to_numpy()
    threshold = choose_threshold_mcc(labels, probabilities)
    return {"thr_mcc": threshold, "thr_tpr95": threshold_at_tpr(labels, probabilities),
            "val_mcc": float(matthews_corrcoef(labels, probabilities >= threshold))}


def result_row(name, target_name, test, probabilities, thresholds, oov, started, fitted, ready, finished):
    return {
        "model": name, "source_dataset": "MalBehavD-V1", "target_dataset": target_name,
        "source_fit_seconds": fitted - started, "target_adapt_seconds": ready - fitted,
        "target_classify_seconds": finished - ready,
        "fit_to_predict_seconds": finished - started, **thresholds, **oov,
        **evaluate_test(test, probabilities, thresholds["thr_mcc"], thresholds["thr_tpr95"], full_metrics=True),
    }


def main():
    args = parse_args()
    source_split = DERIVED / "splits" / f"C_seed{args.source_seed}.json"
    target_split = args.target_split
    json_input = args.target_data.suffix.lower() == ".json"
    target_name = args.target_data.stem if json_input else "DataCon clean"
    if args.out_dir.exists() or args.out_dir.is_symlink():
        raise FileExistsError(f"Каталог уже занят: {args.out_dir}. Укажи новый --out-dir.")
    args.out_dir.parent.mkdir(parents=True, exist_ok=True)
    gine_settings = {key: value for key, value in vars(args).items()
                     if key not in ("out_dir", "source_seed", "target_seed", "target_data", "target_split",
                                    "adapt_heads", "adapt_epochs")}
    params = {
        "source": {"protocol": "C", "seed": args.source_seed, "split": str(source_split),
                   "split_sha256": file_sha256(source_split), "csv_sha256": file_sha256(DATASET_CSV)},
        "target": {"protocol": "C", "seed": args.target_seed, "split": str(target_split),
                   "split_sha256": file_sha256(target_split), "data": str(args.target_data),
                   ("data_sha256" if json_input else "csv_sha256"): file_sha256(args.target_data)},
        "tfidf": {"ngram_range": [1, 3], "C_grid": C_GRID, "device": "cpu"},
        "gine": gine_settings,
        "adaptation": {"enabled": args.adapt_heads,
                       "gine_head_epochs": args.adapt_epochs if args.adapt_heads else 0},
    }
    experiment = tracked_run("run_cross_dataset.py", params=params, seed=args.source_seed, split_file=source_split,
                             log_path=args.out_dir / "run.json")
    with experiment as run, TemporaryDirectory(dir=args.out_dir.parent) as temp:
        train, val, target_train, target_val, test, excluded, counts = prepare_data(source_split, target_split, args)
        if args.adapt_heads:
            counts.update(datacon_train=len(target_train), datacon_val=len(target_val))
        work = Path(temp) / "result"
        work.mkdir()
        args.protect_outputs = False  # checkpoint находится в новом временном каталоге
        tfidf_started = perf_counter()
        vectorizer, linear = fit_one(train, val, 3, args.source_seed)
        tfidf_thresholds = validation_thresholds(val, linear["p_va"])
        tfidf_source_selection = {"C": linear["C"], **tfidf_thresholds}
        tfidf_fitted = perf_counter()
        tfidf_ready = tfidf_fitted
        if args.adapt_heads:
            classifier = linear["clf"].set_params(warm_start=True)
            classifier.fit(vectorizer.transform(" ".join(seq) for seq in target_train["seq"]), target_train["label"])
            target_val_features = vectorizer.transform(" ".join(seq) for seq in target_val["seq"])
            tfidf_thresholds = validation_thresholds(target_val, classifier.predict_proba(target_val_features)[:, 1])
            tfidf_ready = perf_counter()
        features = vectorizer.transform(" ".join(seq) for seq in test["seq"])
        tfidf_prob = linear["clf"].predict_proba(features)[:, 1]
        tfidf_pred = (tfidf_prob >= tfidf_thresholds["thr_mcc"]).astype(int)
        tfidf_finished = perf_counter()

        gine_started = perf_counter()
        model, vocab, gine_val_prob, gine_details = fit_gine(train, val, args.source_seed, args, work / "gine.pt")
        gine_thresholds = validation_thresholds(val, gine_val_prob)
        gine_source_selection = {**gine_details, **gine_thresholds}
        gine_fitted = perf_counter()
        gine_ready = gine_fitted
        if args.adapt_heads:
            model.freeze_encoder()
            gine_val_prob, gine_details = train_gine(model, to_graphs(target_train, vocab, args),
                                                   to_graphs(target_val, vocab, args), args,
                                                   work / "gine.pt", args.adapt_epochs)
            gine_thresholds = validation_thresholds(target_val, gine_val_prob)
            gine_ready = perf_counter()
        gine_prob = predict_gine(model, vocab, test, gine_details["temperature"], args)
        gine_pred = (gine_prob >= gine_thresholds["thr_mcc"]).astype(int)
        gine_finished = perf_counter()
        total = gine_finished - tfidf_started

        rows = [
            result_row("tfidf_logreg", target_name, test, tfidf_prob, tfidf_thresholds, oov_stats(train["seq"], test["seq"]),
                       tfidf_started, tfidf_fitted, tfidf_ready, tfidf_finished),
            result_row("gine", target_name, test, gine_prob, gine_thresholds, oov_stats([vocab], test["seq"]),
                       gine_started, gine_fitted, gine_ready, gine_finished),
        ]
        for row in rows:
            row.update(source_seed=args.source_seed, target_seed=args.target_seed,
                       adapted_on_datacon=args.adapt_heads,
                       both_models_fit_to_predict_seconds=total)
        results = pd.DataFrame(rows)
        results.to_csv(work / "summary.csv", index=False)
        test[["sha256_file", "seq_hash", "label"]].assign(tfidf_prob=tfidf_prob, tfidf_pred=tfidf_pred,
                                                       gine_prob=gine_prob, gine_pred=gine_pred).to_csv(
            work / "datacon_predictions.csv")
        excluded.to_csv(work / "datacon_excluded.csv")
        joblib.dump({"vectorizer": vectorizer, "classifier": linear["clf"]}, work / "tfidf.joblib")
        report = {
            **params, "counts": counts, "both_models_fit_to_predict_seconds": total,
            "timing_scope": "source feature preparation through DataCon class decisions; "
                            "excludes dataset loading, overlap filtering, final metrics and result export",
            "tfidf_selected_on_malbehavd_val": tfidf_source_selection,
            "gine_selected_on_malbehavd_val": gine_source_selection,
            "gine_vocab": vocab,
        }
        if args.adapt_heads:
            report["tfidf_selected_on_datacon_val"] = tfidf_thresholds
            report["gine_selected_on_datacon_val"] = {**gine_details, **gine_thresholds}
        (work / "run.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        work.rename(args.out_dir)
        run.set(metrics={"both_models_fit_to_predict_seconds": total, "counts": counts, "models": rows})
        print(results[["model", "dedup_mcc", "mcc", "source_fit_seconds", "target_adapt_seconds", "target_classify_seconds",
                       "fit_to_predict_seconds"]].to_string(index=False, float_format=lambda x: f"{x:.4f}"))
        print(f"Общее время от начала обучения до последнего предсказания: {total:.3f} с")
        print(f"Результаты: {args.out_dir}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
