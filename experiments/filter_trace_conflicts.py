"""Исключение групп точных API-трасс с конфликтующими метками.

Запуск из корня репозитория:
  python experiments/filter_trace_conflicts.py

Читает derived/datacon/datacon_clean.csv и создаёт новые файлы:
  derived/datacon/datacon_clean_no_conflicts.csv — оставшиеся строки в исходном порядке
  experiments/logs/filter_trace_conflicts.txt — сводка по классам, как в консоли
"""

import argparse
from pathlib import Path
import sys

import pandas as pd

from audit_duplicates import LABEL_NAMES, api_columns, row_sequence
from log_run import ROOT, tracked_run


def main():
    parser = argparse.ArgumentParser(description="Исключить группы трасс с разными метками")
    datacon_dir = Path(ROOT) / "derived" / "datacon"
    parser.add_argument("--csv", type=Path, default=datacon_dir / "datacon_clean.csv",
                        help="Исходный CSV в широком формате")
    parser.add_argument("--out", type=Path, default=datacon_dir / "datacon_clean_no_conflicts.csv",
                        help="Путь к новому CSV")
    parser.add_argument("--log", type=Path, default=Path(ROOT) / "experiments/logs/filter_trace_conflicts.txt",
                        help="Путь к новому текстовому отчёту")
    args = parser.parse_args()
    if args.out.resolve() == args.log.resolve():
        parser.error("--out и --log должны указывать на разные файлы")
    for option, path in (("--out", args.out), ("--log", args.log)):
        if path.exists() or path.is_symlink():
            parser.error(f"Выходной путь уже занят: {path}. Укажи новый путь в {option}.")
        path.parent.mkdir(parents=True, exist_ok=True)

    with tracked_run("filter_trace_conflicts.py", params=vars(args),
                     dataset_path=args.csv, log_path=str(args.log)) as run:
        df = pd.read_csv(args.csv, dtype=str, keep_default_na=False)
        columns = api_columns(df)
        if not columns:
            raise ValueError("Во входном CSV нет столбцов с позициями вызовов API")
        if "labels" not in df or not df["labels"].isin(["0", "1"]).all():
            raise ValueError("Ожидается столбец labels с метками 0 (benign) и 1 (malware)")

        sequences = [tuple(row_sequence(row)) for row in df[columns].itertuples(index=False, name=None)]
        if () in sequences:
            raise ValueError("Во входном CSV есть пустые API-трассы")

        labels = df["labels"].astype(int)
        first_label = {}
        conflicts = set()
        for sequence, label in zip(sequences, labels):
            if first_label.setdefault(sequence, label) != label:
                conflicts.add(sequence)

        excluded = pd.Series([sequence in conflicts for sequence in sequences], index=df.index, dtype=bool)
        metrics = {"conflict_sequences": len(conflicts)}
        for name, part in (
            ("input", labels),
            ("excluded", labels[excluded]),
            ("remaining", labels[~excluded]),
        ):
            metrics[name] = {"all": len(part)}
            for label, label_name in LABEL_NAMES.items():
                metrics[name][label_name] = int((part == label).sum())

        report = [f"Датасет: {args.csv}", f"Групп с конфликтующими метками: {len(conflicts)}"]
        for name, caption in (("input", "Было"), ("excluded", "Исключено"), ("remaining", "Осталось")):
            counts = metrics[name]
            report.append(f"{caption}: {counts['all']} (benign: {counts['benign']}, malware: {counts['malware']})")
        report.extend([f"Сохранено: {args.out}", f"Отчёт: {args.log}"])
        report_text = "\n".join(report) + "\n"

        # Удаляем только файлы, которые этот запуск успел создать.
        created = []
        try:
            with args.out.open("x", encoding="utf-8", newline="") as stream:
                created.append(args.out)
                df.loc[~excluded].to_csv(stream, index=False)
            with args.log.open("x", encoding="utf-8") as stream:
                created.append(args.log)
                stream.write(report_text)
        except BaseException:
            for path in created:
                path.unlink()
            raise

        run.set(metrics=metrics, notes=f"output: {args.out}")
        print(report_text, end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
