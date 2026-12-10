"""Исключение групп точных API-трасс с конфликтующими метками.

Запуск из корня репозитория:
  python experiments/filter_trace_conflicts.py

Принимает --data с широким CSV или JSON-массивом трасс. Без аргументов создаёт:
  derived/datacon/datacon_clean_no_conflicts.csv — оставшиеся строки в исходном порядке
  experiments/logs/filter_trace_conflicts.txt — сводка по классам, как в консоли
"""

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

from audit_duplicates import LABEL_NAMES, read_trace_data, trace_sequences
from log_run import tracked_run
from make_datacon_splits import DATACON_DIR, datacon_log_dir


def main():
    parser = argparse.ArgumentParser(description="Исключить группы трасс с разными метками")
    parser.add_argument("--data", "--csv", dest="csv", type=Path, default=DATACON_DIR / "datacon_clean.csv",
                        help="Исходный CSV или JSON")
    parser.add_argument("--out", type=Path, help="Путь к новому файлу в формате исходных данных")
    parser.add_argument("--log", type=Path,
                        help="Путь к новому текстовому отчёту")
    args = parser.parse_args()
    json_input = args.csv.suffix.lower() == ".json"
    default_out = (args.csv.with_name(f"{args.csv.stem}_no_conflicts.json")
                   if json_input else DATACON_DIR / "datacon_clean_no_conflicts.csv")
    args.out = args.out or default_out
    args.log = args.log or datacon_log_dir(args.csv) / "filter_trace_conflicts.txt"
    if (args.out.suffix.lower() == ".json") != json_input:
        parser.error("--out должен иметь тот же формат (CSV или JSON), что и --data")
    if args.out.resolve() == args.log.resolve():
        parser.error("--out и --log должны указывать на разные файлы")
    for option, path in (("--out", args.out), ("--log", args.log)):
        if path.exists() or path.is_symlink():
            parser.error(f"Выходной путь уже занят: {path}. Укажи новый путь в {option}.")
        path.parent.mkdir(parents=True, exist_ok=True)

    with tracked_run("filter_trace_conflicts.py", params=vars(args),
                     dataset_path=args.csv, log_path=str(args.log)) as run:
        df = read_trace_data(args.csv, dtype=str, keep_default_na=False)
        if "labels" not in df or not df["labels"].astype(str).isin(["0", "1"]).all():
            raise ValueError("Ожидается столбец labels с метками 0 (benign) и 1 (malware)")

        sequences = [tuple(sequence) for sequence in trace_sequences(df)]
        if () in sequences:
            raise ValueError("Во входном датасете есть пустые API-трассы")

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
                remaining = df.loc[~excluded]
                if json_input:
                    stream.write("[")
                    separator = "\n"
                    for record in remaining.to_dict("records"):
                        stream.write(separator + json.dumps(record, ensure_ascii=False, separators=(",", ":")))
                        separator = ",\n"
                    stream.write("\n]\n")
                else:
                    remaining.to_csv(stream, index=False)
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
