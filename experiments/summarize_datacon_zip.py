"""Сводка MCC по протоколу C и seed 42–46 для двух JSON-корпусов DataCon ZIP.

Запуск из корня проекта:
  python experiments/summarize_datacon_zip.py

Читает таблицы datacon_table.py и сохраняет среднее и выборочное стандартное
отклонение в derived/datacon_zip_C_seed42_46_summary.csv.
"""

import argparse
import csv
from pathlib import Path
from statistics import mean, stdev

from log_run import ROOT

DERIVED = Path(ROOT) / "derived"
CORPORA = ("datacon_full_zip", "datacon_full_clean_zip")
SEEDS = range(42, 47)
METRICS = ("mcc", "dedup_mcc")


def read_metrics(path, dataset, seed):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))

    scores = {}
    for row in rows:
        model = row["model"]
        if (row["dataset"] != dataset or row["protocol"] != "C" or row["seed"] != str(seed)
                or not model.strip() or model in scores):
            raise ValueError(f"{path}: не совпал корпус, протокол или seed либо повторилась модель")
        values = {metric: float(row[metric]) for metric in METRICS}
        if any(not -1 <= value <= 1 for value in values.values()):
            raise ValueError(f"{path}: значения MCC должны быть в диапазоне от −1 до 1")
        scores[model] = values

    if len(scores) != 3:
        raise ValueError(f"{path}: ожидались результаты трёх моделей")
    return scores


def summarize(input_dir):
    result = []
    model_names = None
    for corpus in CORPORA:
        dataset = f"{corpus}_no_conflicts"
        folder = input_dir / f"{dataset}_experiments"
        per_seed = []
        for seed in SEEDS:
            path = folder / f"datacon_C_seed{seed}_table.csv"
            scores = read_metrics(path, dataset, seed)
            if model_names is None:
                model_names = tuple(scores)
            if scores.keys() != set(model_names):
                raise ValueError(f"{path}: набор моделей отличается от других таблиц")
            per_seed.append(scores)

        for model in model_names:
            row = {"dataset": corpus, "protocol": "C", "seeds": "42-46", "model": model}
            for metric in METRICS:
                values = [scores[model][metric] for scores in per_seed]
                row[f"{metric}_mean"] = f"{mean(values):.6f}"
                row[f"{metric}_std"] = f"{stdev(values):.6f}"
            result.append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description="Собрать сводку MCC по двум корпусам DataCon ZIP")
    parser.add_argument("--out", type=Path, default=DERIVED / "datacon_zip_C_seed42_46_summary.csv",
                        help="Путь к новому CSV со сводкой")
    args = parser.parse_args()
    try:
        rows = summarize(DERIVED / "datacon_full_zip")
        with args.out.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Ошибка сборки сводки: {exc}\n")
    print(f"Сохранено {len(rows)} строк в {args.out}")


if __name__ == "__main__":
    main()
