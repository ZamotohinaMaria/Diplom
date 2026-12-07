"""DataCon Stage1: полные трассы в JSON, по одной записи на размеченный XML."""

import argparse
import csv
import json
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from convert_datacon import CLASS_DIRS, DATACON_DIR, is_service, list_files
from log_run import ROOT

MAX_FILES_PER_CLASS = 5000


def parse_sequence(path):
    sequence = []
    stack = []
    for event, element in ET.iterparse(path, events=("start", "end")):
        if event == "start":
            stack.append(element)
            if element.tag == "action":
                api = element.get("api_name")
                if api and api.strip():
                    sequence.append(api)
        else:
            stack.pop()
            if stack:
                stack[-1].remove(element)
    return sequence


@contextmanager
def json_array(path):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write("[")
        separator = "\n"

        def append(record):
            nonlocal separator
            stream.write(separator)
            json.dump(record, stream, ensure_ascii=False, separators=(",", ":"))
            separator = ",\n"

        yield append
        stream.write("\n]\n")


def read_labels(path):
    labels = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            sha = row["id"].lower()
            try:
                label = Decimal(row["safe_type"])
            except InvalidOperation as exc:
                raise ValueError(f"Некорректная метка в {path}: {sha}") from exc
            if sha in labels or label not in CLASS_DIRS.values():
                raise ValueError(f"Повтор SHA-256 или некорректная метка в {path}: {sha}")
            labels[sha] = int(label)
    return labels


def convert(datacon_dir, out_dir, limit=MAX_FILES_PER_CLASS, *, collapse_repeats=False):
    if not 1 <= limit <= MAX_FILES_PER_CLASS:
        raise ValueError(f"Допустимый предел на класс: от 1 до {MAX_FILES_PER_CLASS}")
    if out_dir.exists() or out_dir.is_symlink():
        raise FileExistsError(f"Каталог для результата уже занят: {out_dir}")

    labels = read_labels(datacon_dir / "safe_type_train.csv")
    items = list_files(datacon_dir, limit)
    ids = {sha for sha, _, _ in items}
    if not items or len(ids) != len(items):
        raise ValueError("Список выбранных XML пуст или содержит повторяющиеся SHA-256")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    suffix = "_zip" if collapse_repeats else ""
    clean_count = 0
    with TemporaryDirectory(prefix=".datacon_full-", dir=out_dir.parent) as temp:
        staging = Path(temp) / "corpus"
        staging.mkdir()
        with (
            json_array(staging / f"datacon_full{suffix}.json") as write_full,
            json_array(staging / f"datacon_full_clean{suffix}.json") as write_clean,
            json_array(staging / f"datacon_full_meta{suffix}.json") as write_meta,
        ):
            for index, (sha, folder, path) in enumerate(items, start=1):
                label = labels.get(sha)
                if label != CLASS_DIRS[folder]:
                    raise ValueError(f"Нет подходящей метки для XML: {path}")
                try:
                    full = parse_sequence(path)
                except ET.ParseError as exc:
                    raise ValueError(f"Ошибка разбора XML {path}: {exc}") from exc

                clean = [api for api in full if not is_service(api)]
                if collapse_repeats:
                    full = [api for api, _ in groupby(full)]
                    clean = [api for api, _ in groupby(clean)]
                record = {"sha256": sha, "labels": label}
                write_full({**record, "sequence": full})
                if clean:
                    write_clean({**record, "sequence": clean})
                    clean_count += 1
                reason = None
                if not clean:
                    reason = "only_service_events" if full else "no_named_actions"
                write_meta({
                    **record,
                    "len_full": len(full),
                    "len_clean": len(clean),
                    "kept_clean": bool(clean),
                    "excluded_from_clean_reason": reason,
                })

                if index % 1000 == 0:
                    print(f"Обработано XML: {index}/{len(items)}", flush=True)

        staging.rename(out_dir)

    print(f"DataCon full: {len(items)} строк, full_clean: {clean_count}")
    print(f"Результаты: {out_dir}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--datacon-dir", type=Path, default=Path(DATACON_DIR))
    parser.add_argument(
        "--out-dir", type=Path, help="Каталог результата (по умолчанию derived/datacon_full или derived/datacon_full_zip)",
    )
    parser.add_argument(
        "--zip", action="store_true", help="Схлопывать соседние повторы API и добавлять _zip к именам JSON",
    )
    parser.add_argument(
        "--limit", type=int, default=MAX_FILES_PER_CLASS,
        help=f"Число первых XML на класс в порядке имён (от 1 до {MAX_FILES_PER_CLASS})",
    )
    args = parser.parse_args()
    if not 1 <= args.limit <= MAX_FILES_PER_CLASS:
        parser.error(f"--limit должен быть от 1 до {MAX_FILES_PER_CLASS}")
    default_dir = "datacon_full_zip" if args.zip else "datacon_full"
    out_dir = args.out_dir or Path(ROOT) / "derived" / default_dir
    try:
        convert(args.datacon_dir, out_dir, args.limit, collapse_repeats=args.zip)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Ошибка конвертации: {exc}\n")


if __name__ == "__main__":
    main()
