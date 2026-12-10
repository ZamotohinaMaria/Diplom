"""Фиксированное разбиение DataCon с условиями изоляции протокола C.

Вход — CSV или JSON после filter_trace_conflicts.py (--data).
Группы формируются по точным трассам. SHA-256 файлов проверяются на уникальность.
Индексы в JSON отсчитываются от нуля в отфильтрованном файле данных.

Запуск из корня репозитория:
  python experiments/make_datacon_splits.py
  python experiments/make_datacon_splits.py --base-seed 42 --num-runs 5 --out-dir derived/datacon/splits_42_46 --log experiments/logs/make_datacon_splits_42_46.txt

Результаты по умолчанию:
  derived/datacon/splits/C_seed42.json       индексы train, val и test
  experiments/logs/make_datacon_splits.txt  размеры частей по классам и проверки изоляции
"""

import argparse
import json
from pathlib import Path
import sys

import pandas as pd

from audit_duplicates import LABEL_NAMES, build_hashes, read_trace_data
from log_run import ROOT, file_sha256, tracked_run
from make_split_c import normalize_file_ids
from make_splits import N_FOLDS, PARTS, TEST_FOLD, VAL_FOLD, assign_groups_balanced, fold_to_part


DATACON_DIR = Path(ROOT) / "derived" / "datacon"
DATACON_CSV = DATACON_DIR / "datacon_clean_no_conflicts.csv"


def datacon_output_dir(data_path):
    path = Path(data_path)
    return path.parent / f"{path.stem}_experiments" if path.suffix.lower() == ".json" else DATACON_DIR


def datacon_log_dir(data_path):
    if Path(data_path).suffix.lower() == ".json":
        return datacon_output_dir(data_path) / "logs"
    return Path(ROOT) / "experiments" / "logs"


def matches_datacon_split(split, dataset_sha256):
    return (
        split.get("dataset") in ("DataCon", "DataCon clean")
        and split.get("dataset_sha256", split.get("dataset_csv_sha256")) == dataset_sha256
    )


def parse_args():
    parser = argparse.ArgumentParser(description="Групповое разбиение DataCon (CSV или JSON)")
    parser.add_argument("--data", "--csv", dest="csv", type=Path, default=DATACON_CSV)
    parser.add_argument("--base-seed", type=int, default=42, help="Первый seed серии")
    parser.add_argument("--num-runs", type=int, default=1, help="Число последовательных seed")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    args.out_dir = args.out_dir or datacon_output_dir(args.csv) / "splits"
    args.log = args.log or datacon_log_dir(args.csv) / "make_datacon_splits.txt"
    if args.num_runs < 1:
        parser.error("--num-runs должен быть не меньше 1")
    if args.base_seed < 0 or args.base_seed + args.num_runs - 1 >= 2**32:
        parser.error("Каждый seed должен быть от 0 до 2**32 - 1")
    return args


def load_datacon_hashes(data_path, *, include_sequences=False):
    df = read_trace_data(data_path, dtype=str, keep_default_na=False)
    if "sha256" not in df or "labels" not in df:
        raise ValueError("В датасете нужны поля sha256 и labels")
    if set(df["labels"].astype(str)) != {"0", "1"}:
        raise ValueError("В датасете должны присутствовать оба класса с метками 0 и 1")

    hashes = build_hashes(df, include_sequences=include_sequences)
    if (hashes["seq_len"] == 0).any():
        raise ValueError("Во входном датасете есть пустые API-трассы")
    if hashes.groupby("seq_hash")["label"].nunique().gt(1).any():
        raise ValueError("Остались трассы с конфликтующими метками. Сначала запусти filter_trace_conflicts.py.")

    file_ids = normalize_file_ids(hashes)
    if file_ids.isna().any() or not file_ids.is_unique:
        raise ValueError("Разбиение DataCon по точным трассам требует корректных и уникальных SHA-256 файлов")
    return hashes.assign(sha256_file=file_ids)


def build_split(hashes, seed, dataset_sha256, *, json_input=False):
    parts = fold_to_part(assign_groups_balanced(hashes, seed))
    assigned = hashes.assign(part=parts)
    for column in ("seq_hash", "sha256_file"):
        if assigned.groupby(column)["part"].nunique().gt(1).any():
            raise ValueError(f"seed={seed}: общие {column} между частями")

    split = {
        "protocol": "C",
        "dataset": "DataCon" if json_input else "DataCon clean",
        ("dataset_sha256" if json_input else "dataset_csv_sha256"): dataset_sha256,
        "seed": seed,
        "scheme": f"{N_FOLDS} folds: fold {TEST_FOLD} -> test, fold {VAL_FOLD} -> val, rest -> train",
        "group": "seq_hash",
        "group_method": "balanced",
        "excluded_conflict_rows": [],
    }
    summary = []
    for part in PARTS:
        rows = assigned.loc[assigned["part"] == part]
        counts = rows["label"].value_counts()
        if set(counts.index) != set(LABEL_NAMES):
            raise ValueError(f"seed={seed}: в части {part} должны быть оба класса")
        split[part] = rows["row_idx"].tolist()
        summary.append({
            "seed": seed,
            "part": part,
            "rows": len(rows),
            "benign": int(counts[0]),
            "malware": int(counts[1]),
            "unique_traces": int(rows["seq_hash"].nunique()),
        })

    indices = [idx for part in PARTS for idx in split[part]]
    if sorted(indices) != list(range(len(hashes))):
        raise ValueError(f"seed={seed}: индексы не покрывают входной датасет ровно по одному разу")
    return split, summary


def main():
    args = parse_args()
    seeds = range(args.base_seed, args.base_seed + args.num_runs)
    split_paths = [args.out_dir / f"C_seed{seed}.json" for seed in seeds]
    paths = [*split_paths, args.log]
    if len({path.resolve() for path in paths}) != len(paths):
        raise SystemExit("Пути к разбиениям и отчёту должны быть разными")
    for path in paths:
        if path.exists() or path.is_symlink():
            raise SystemExit(f"Выходной путь уже занят: {path}. Укажи новые --out-dir и --log.")
        path.parent.mkdir(parents=True, exist_ok=True)

    with tracked_run("make_datacon_splits.py", params=vars(args), seed=",".join(map(str, seeds)),
                     log_path=str(args.log), dataset_path=args.csv) as run:
        hashes = load_datacon_hashes(args.csv)
        dataset_sha256 = file_sha256(args.csv)
        splits, summary = [], []
        json_input = args.csv.suffix.lower() == ".json"
        for seed in seeds:
            split, rows = build_split(hashes, seed, dataset_sha256, json_input=json_input)
            splits.append(split)
            summary.extend(rows)

        report = "\n".join([
            f"Датасет: {args.csv}",
            f"SHA-256 файла данных: {dataset_sha256}",
            "DataCon: группировка по точным API-трассам, SHA-256 файлов уникальны.",
            "Целевые доли train/val/test: 60/20/20. Все индексы относятся к входному файлу.",
            "Для каждого seed проверено полное покрытие строк. Общих трасс и SHA-256 между частями: 0.",
            "",
            pd.DataFrame(summary).to_string(index=False),
            "",
            "Файлы разбиений:",
            *(str(path) for path in split_paths),
            f"Отчёт: {args.log}",
        ]) + "\n"

        payloads = [json.dumps(split, ensure_ascii=False) + "\n" for split in splits] + [report]
        created = []
        try:
            for path, content in zip(paths, payloads):
                with path.open("x", encoding="utf-8") as stream:
                    created.append(path)
                    stream.write(content)
        except BaseException:
            for path in created:
                path.unlink()
            raise

        run.set(metrics={"parts": summary, "shared_traces": 0, "shared_file_ids": 0},
                notes=f"output directory: {args.out_dir}")
        print(report, end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
