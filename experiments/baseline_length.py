"""Логистическая регрессия только по числу API-вызовов с повторами.

Масштабирование длины и обучение модели выполняются на train.
Порог выбирается по MCC на val. Предсказания сохраняются для test.

Запуск из корня репозитория:
  python experiments/baseline_length.py --dataset datacon
  python experiments/baseline_length.py --dataset malbehavd
  python experiments/baseline_length.py --dataset malbehavd --split derived/splits/C_seed43.json

Результаты по умолчанию:
  derived/datacon/predictions/length_C_seed42.csv  оценки и классы по строкам test
  experiments/logs/datacon_length_C_seed42.txt     настройки, порог и MCC на val
  derived/predictions/length_C_seed42.csv          предсказания в режиме malbehavd
  experiments/logs/malbehavd_length_C_seed42.txt    отчёт в режиме malbehavd
"""

import argparse
import json
from pathlib import Path
import sys

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import matthews_corrcoef
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from audit_duplicates import build_hashes
from eval_utils import choose_threshold_mcc, evaluate_test, full_metrics_report, threshold_at_tpr
from log_run import DATASET_CSV, ROOT, file_sha256, tracked_run
from make_datacon_splits import DATACON_CSV, datacon_log_dir, datacon_output_dir, load_datacon_hashes, matches_datacon_split
from make_split_c import normalize_file_ids
from make_splits import PARTS, drop_conflicts


def parse_args():
    derived = Path(ROOT) / "derived"
    parser = argparse.ArgumentParser(description="Классификатор по длине трассы на DataCon clean или MalBehavD-V1")
    parser.add_argument("--dataset", choices=("malbehavd", "datacon"), required=True)
    parser.add_argument("--data", "--csv", dest="csv", type=Path, help="Входной датасет CSV или JSON для DataCon")
    parser.add_argument("--split", type=Path, help="Сохранённое разбиение C")
    parser.add_argument("--hashes", type=Path, help="CSV аудита для MalBehavD-V1")
    parser.add_argument("--out", type=Path, help="Путь к новому CSV предсказаний")
    parser.add_argument("--log", type=Path, help="Путь к новому текстовому отчёту")
    parser.add_argument("--full-metrics", action="store_true", help="Полный набор метрик test и матрицы ошибок")
    args = parser.parse_args()
    if args.dataset == "datacon":
        if args.hashes is not None:
            parser.error("--hashes используется только с --dataset malbehavd")
        args.csv = args.csv or DATACON_CSV
        args.split = args.split or datacon_output_dir(args.csv) / "splits/C_seed42.json"
    else:
        args.csv = args.csv or Path(DATASET_CSV)
        if args.csv.suffix.lower() == ".json":
            parser.error("JSON поддерживается с --dataset datacon")
        args.split = args.split or derived / "splits/C_seed42.json"
        args.hashes = args.hashes or derived / "hashes.csv"
    return args


def load_split_data(args, split):
    """Возвращает строки, допущенные к разбиению, с исходными row_idx."""
    if args.dataset == "datacon":
        return load_datacon_hashes(args.csv).set_index("row_idx")

    if split.get("hashes_csv_sha256") != file_sha256(args.hashes):
        raise ValueError("SHA-256 CSV аудита отличается от сохранённого в разбиении")
    audited = pd.read_csv(args.hashes, dtype={"sha256_file": str})
    hashes = build_hashes(pd.read_csv(args.csv, dtype={"sha256": str}))
    if not hashes.equals(audited):
        raise ValueError("Строки, метки или хеши трасс входного CSV не совпадают с аудитом")

    hashes, excluded, _ = drop_conflicts(hashes)
    if sorted(excluded["row_idx"].tolist()) != split.get("excluded_conflict_rows"):
        raise ValueError("Список строк с конфликтующими метками не совпадает с разбиением")
    file_ids = normalize_file_ids(hashes)
    if sorted(hashes.loc[file_ids.isna(), "row_idx"].tolist()) != split.get("invalid_file_id_rows"):
        raise ValueError("Список строк с некорректными SHA-256 не совпадает с разбиением")
    return hashes.assign(sha256_file=file_ids).set_index("row_idx")


def main():
    args = parse_args()
    split = json.loads(args.split.read_text(encoding="utf-8"))
    seed = split.get("seed")
    if split.get("protocol") != "C" or type(seed) is not int:
        raise ValueError("Ожидается JSON разбиения протокола C с целым seed")
    dataset_sha256 = file_sha256(args.csv)
    if args.dataset == "datacon" and not matches_datacon_split(split, dataset_sha256):
        raise ValueError("Разбиение не соответствует входному файлу DataCon")

    output_dir = datacon_output_dir(args.csv) if args.dataset == "datacon" else Path(ROOT) / "derived"
    suffix = "_full" if args.full_metrics else ""
    args.out = args.out or output_dir / "predictions" / f"length_C_seed{seed}{suffix}.csv"
    args.log = args.log or datacon_log_dir(args.csv) / f"{args.dataset}_length_C_seed{seed}{suffix}.txt"
    if args.out.resolve() == args.log.resolve():
        raise SystemExit("--out и --log должны указывать на разные файлы")
    for path in (args.out, args.log):
        if path.exists() or path.is_symlink():
            raise SystemExit(f"Выходной путь уже занят: {path}. Укажи новый --out или --log.")
        path.parent.mkdir(parents=True, exist_ok=True)

    with tracked_run("baseline_length.py", params=vars(args), seed=seed, split_file=str(args.split),
                     dataset_path=args.csv, log_path=str(args.log)) as run:
        data = load_split_data(args, split)
        indices = [idx for part in PARTS for idx in split[part]]
        if any(type(idx) is not int for idx in indices) or sorted(indices) != sorted(data.index):
            raise ValueError("Индексы разбиения должны покрывать все допущенные строки ровно по одному разу")
        train, val, test = (data.loc[split[part]] for part in PARTS)
        for name, frame in zip(PARTS, (train, val, test)):
            if frame["label"].nunique() != 2:
                raise ValueError(f"В части {name} должны быть оба класса")
        for column in ("seq_hash", "sha256_file"):
            seen = set()
            for name, frame in zip(PARTS, (train, val, test)):
                keys = set(frame[column].dropna())
                if seen.intersection(keys):
                    raise ValueError(f"Общие {column}: {name} пересекается с другой частью")
                seen.update(keys)

        clf = LogisticRegression(C=1.0, max_iter=5000, random_state=seed)
        model = make_pipeline(StandardScaler(), clf)
        features = ["seq_len"]
        model.fit(train[features], train["label"])
        prob_val = model.predict_proba(val[features])[:, 1]
        y_val = val["label"].to_numpy()
        threshold = choose_threshold_mcc(y_val, prob_val)
        val_mcc = float(matthews_corrcoef(y_val, prob_val >= threshold))

        prob_test = model.predict_proba(test[features])[:, 1]
        predictions = test[["label", "seq_hash", "seq_len"]].assign(
            part="test", prob=prob_test, pred=(prob_test >= threshold).astype(int),
        )
        predictions = predictions[["part", "label", "seq_hash", "seq_len", "prob", "pred"]]
        report = "\n".join([
            f"Датасет: {args.csv}",
            f"SHA-256 файла данных: {dataset_sha256}",
            f"Разбиение: {args.split}",
            f"SHA-256 JSON: {file_sha256(args.split)}",
            f"Условия изоляции протокола C, seed={seed}",
            f"Строки train/val/test: {len(train)}/{len(val)}/{len(test)}",
            "Модель: StandardScaler + LogisticRegression (C=1.0, max_iter=5000), признак: seq_len",
            f"Порог по MCC на val: {threshold:.17g}",
            f"MCC на val: {val_mcc:.6f}",
            f"Уникальных трасс в test: {test['seq_hash'].nunique()}",
            f"Предсказания: {args.out}",
            f"Отчёт: {args.log}",
        ]) + "\n"
        metrics = {"val_mcc": val_mcc, "thr_mcc": threshold,
                   "n_test": len(test), "n_test_dedup": int(test["seq_hash"].nunique())}
        if args.full_metrics:
            threshold_tpr = threshold_at_tpr(y_val, prob_val)
            metrics["thr_tpr95"] = threshold_tpr
            metrics.update(evaluate_test(test, prob_test, threshold, threshold_tpr, full_metrics=True))
            report += "\n" + full_metrics_report([{"protocol": "C", "seed": seed, **metrics}]) + "\n"

        created = []
        try:
            with args.out.open("x", encoding="utf-8", newline="") as stream:
                created.append(args.out)
                predictions.to_csv(stream)
            with args.log.open("x", encoding="utf-8") as stream:
                created.append(args.log)
                stream.write(report)
        except BaseException:
            for path in created:
                path.unlink()
            raise

        run.set(metrics=metrics, notes=f"output: {args.out}")
        print(report, end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
