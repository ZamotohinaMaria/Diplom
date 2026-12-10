"""Сводка трёх моделей на фиксированном разбиении DataCon clean.

Использует сохранённые предсказания и результаты запусков с --full-metrics.
Пересчитывает тестовые метрики по всем строкам и по одной строке на точную трассу.

Запуск из корня репозитория:
  python experiments/datacon_table.py

Результаты:
  derived/datacon/datacon_C_seed42_table.md   таблица MCC и источники
  derived/datacon/datacon_C_seed42_table.csv  полный набор метрик по трём моделям
"""

import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from eval_utils import FULL_METRIC_FIELDS, check_new_outputs, evaluate_test, load_model_split
from log_run import EXPERIMENTS_CSV, ROOT, file_sha256, tracked_run
from make_datacon_splits import DATACON_CSV, datacon_output_dir, load_datacon_hashes


MODELS = {
    "length": "Классификатор по длине трассы",
    "tfidf": "TF-IDF + логистическая регрессия",
    "gine": "GINE",
}


def parse_args():
    parser = argparse.ArgumentParser(description="Сводная таблица трёх моделей на DataCon")
    parser.add_argument("--data", "--csv", dest="csv", type=Path, default=DATACON_CSV)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--run-name", default="datacon_full_metrics", help="Имя серии TF-IDF и GINE")
    parser.add_argument("--split", type=Path, help="Путь к JSON разбиения C")
    parser.add_argument("--length-predictions", type=Path, help="Путь к CSV классификатора по длине")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    args.results_dir = datacon_output_dir(args.csv)
    args.out_dir = args.out_dir or args.results_dir
    args.split = args.split or args.results_dir / "splits" / f"C_seed{args.seed}.json"
    args.length_predictions = (
        args.length_predictions or args.results_dir / "predictions" / f"length_C_seed{args.seed}_full.csv"
    )
    return args


def length_metrics(args, dataset_sha, split_sha):
    """Точные пороги и метрики модели по длине сохранены в журнале запусков."""
    journal = Path(EXPERIMENTS_CSV)
    with journal.open(encoding="utf-8-sig", newline="") as stream:
        for row in reversed(list(csv.DictReader(stream))):
            if row["script"] != "baseline_length.py" or row["status"] != "ok" or row["seed"] != str(args.seed):
                continue
            params = json.loads(row["params"])
            if not params.get("full_metrics") or Path(params["out"]).resolve() != args.length_predictions.resolve():
                continue
            if row["data_version"].split("|")[0] != f"sha256:{dataset_sha}":
                raise ValueError("Классификатор по длине: в журнале другая версия входного датасета")
            report = Path(row["log_path"]).read_text(encoding="utf-8")
            if f"SHA-256 JSON: {split_sha}" not in report.splitlines():
                raise ValueError("Классификатор по длине: контрольная сумма разбиения не совпадает с отчётом")
            return json.loads(row["metrics"]), Path(row["log_path"])
    raise ValueError(f"Нет успешного запуска с --full-metrics для {args.length_predictions} в {journal}")


def series_metrics(args, model, split_sha):
    config_path = args.results_dir / "configs" / args.run_name / f"{model}_C_seed{args.seed}.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("split_sha256") != split_sha or config.get("protocol") != "C" or config.get("seed") != args.seed:
        raise ValueError(f"{config_path}: сохранённая конфигурация относится к другому разбиению")
    path = args.results_dir / f"results_{args.run_name}_{model}.csv"
    results = pd.read_csv(path, float_precision="round_trip")
    rows = results.loc[(results["seed"] == args.seed) & (results["protocol"] == "C")]
    if len(rows) != 1 or rows.iloc[0]["model"] != config.get("model"):
        raise ValueError(f"{path}: ожидалась одна строка для модели {model}, протокола C и seed={args.seed}")
    return rows.iloc[0].to_dict(), path


def test_metrics(path, reference_test, saved):
    predictions = pd.read_csv(path, float_precision="round_trip")
    test = predictions.loc[predictions["part"] == "test"].set_index("row_idx")
    if not test.index.is_unique or set(test.index) != set(reference_test.index):
        raise ValueError(f"{path}: индексы предсказаний не совпадают с тестом")
    test = test.loc[reference_test.index]
    for field in ("label", "seq_hash"):
        if not np.array_equal(test[field].to_numpy(), reference_test[field].to_numpy()):
            raise ValueError(f"{path}: значения {field} не совпадают с исходными данными")
    if not test["prob"].between(0, 1).all():
        raise ValueError(f"{path}: вероятности должны быть в диапазоне от 0 до 1")

    missing = set(FULL_METRIC_FIELDS) - saved.keys()
    if missing:
        raise ValueError(f"{path}: нет метрик {', '.join(sorted(missing))}. Нужен запуск с --full-metrics.")
    prob = test["prob"].to_numpy()
    if "pred" in test and not np.array_equal(test["pred"].to_numpy(), prob >= saved["thr_mcc"]):
        raise ValueError(f"{path}: классы не совпадают с вероятностями и порогом MCC")
    computed = evaluate_test(test, prob, saved["thr_mcc"], saved["thr_tpr95"], full_metrics=True)
    for key, value in computed.items():
        if not np.isclose(value, saved[key], rtol=0, atol=1e-10):
            raise ValueError(f"{path}: {key} по предсказаниям = {value}, сохранено {saved[key]}")
    return {key: computed[key] if key in computed else saved[key] for key in FULL_METRIC_FIELDS}


def main():
    args = parse_args()
    dataset_name = args.csv.stem if args.csv.suffix.lower() == ".json" else "DataCon clean"
    stem = f"datacon_C_seed{args.seed}_table"
    out_csv, out_md = args.out_dir / f"{stem}.csv", args.out_dir / f"{stem}.md"
    check_new_outputs([out_csv, out_md])
    args.out_dir.mkdir(parents=True, exist_ok=True)

    with tracked_run("datacon_table.py", params=vars(args), seed=args.seed, split_file=str(args.split),
                     dataset_path=args.csv, log_path=str(out_md)) as run:
        dataset_sha, split_sha = file_sha256(args.csv), file_sha256(args.split)
        data = load_datacon_hashes(args.csv).set_index("row_idx")
        data.attrs["dataset_sha256"] = dataset_sha
        _, _, reference_test = load_model_split(data, args.split, args.seed)
        rows = []
        for key, model in MODELS.items():
            if key == "length":
                path = args.length_predictions
                saved, source = length_metrics(args, dataset_sha, split_sha)
            else:
                path = args.results_dir / "predictions" / args.run_name / f"{key}_C_seed{args.seed}.csv"
                saved, source = series_metrics(args, key, split_sha)
            rows.append({
                "dataset": dataset_name, "protocol": "C", "seed": args.seed, "model": model,
                **test_metrics(path, reference_test, saved),
                "predictions": str(path.resolve().relative_to(ROOT)) if path.resolve().is_relative_to(ROOT) else str(path),
                "metrics_source": str(source.resolve().relative_to(ROOT)) if source.resolve().is_relative_to(ROOT) else str(source),
            })

        report = "\n".join([
            f"# Сравнение моделей на {dataset_name}",
            "",
            f"Фиксированное разбиение с условиями изоляции протокола C, seed {args.seed}.",
            f"Тест содержит {rows[0]['n_test']:,} строк и {rows[0]['n_test_dedup']:,} уникальных API-трасс."
            .replace(",", " "),
            "",
            "| Модель | MCC по всем строкам | MCC по уникальным трассам |",
            "|---|---:|---:|",
            *(f"| {row['model']} | {row['mcc']:.4f} | {row['dedup_mcc']:.4f} |" for row in rows),
            "",
            "Пороги выбраны на validation. При дедупликации каждая точная API-трасса учитывается один раз.",
            "MCC, матрицы ошибок и остальные тестовые метрики пересчитаны из сохранённых предсказаний "
            "и сверены с результатами запусков.",
            "",
            f"SHA-256 файла данных — `{dataset_sha}`.",
            f"SHA-256 разбиения — `{split_sha}`.",
            f"Полный набор метрик и пути к источникам приведены в `{out_csv.name}`.",
        ]) + "\n"

        created = []
        try:
            with out_csv.open("x", encoding="utf-8", newline="") as stream:
                created.append(out_csv)
                pd.DataFrame(rows).to_csv(stream, index=False)
            with out_md.open("x", encoding="utf-8") as stream:
                created.append(out_md)
                stream.write(report)
        except BaseException:
            for path in created:
                path.unlink()
            raise

        run.set(metrics={row["model"]: {key: row[key] for key in ("mcc", "dedup_mcc")} for row in rows},
                notes=f"output: {out_csv}")
        print(report, end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
