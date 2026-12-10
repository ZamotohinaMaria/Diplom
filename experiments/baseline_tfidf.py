"""Задача 4, модель 1: TF-IDF по n-граммам API (n = 1–3) + логистическая регрессия.

Для каждого разбиения из задачи 3 (протоколы A и B, seed 42–46):
  1. TF-IDF обучается только на train (словарь n-грамм — тоже только по train).
  2. Параметр регуляризации C выбирается по MCC на val (порог для MCC тоже подбирается на val).
  3. На val с выбранным C фиксируются два порога: по максимуму MCC и порог для TPR = 0.95.
  4. Только после этого считаются вероятности на test и метрики (все строки и дедуплицированный test).

Каждое разбиение — отдельная строка в EXPERIMENTS.csv.

Скрипт состоит из двух блоков (--blocks):
  main    основная модель: n-граммы 1–3 (--ngram-max)
  ngram1  проверка: только 1-граммы, то есть «какие API встречались» без порядка вызовов.
          Если MCC почти не падает, сигнал в наборе вызовов, а порядок мало что добавляет.

Результаты блока main:
  derived/results_tfidf.csv                             строка на (protocol, seed)
  derived/predictions/tfidf_{A,B}_seed{N}.csv           вероятности на val и test
  experiments/logs/baseline_tfidf.txt                   текстовый отчёт
Результаты блока ngram1:
  derived/results_tfidf_ngram1.csv
  derived/predictions/tfidf_ngram1_{A,B}_seed{N}.csv
  experiments/logs/baseline_tfidf_ngram1.txt

Имя серии (--run-name, для любого протокола) отделяет файлы результатов и логов новой серии от прежних:
  derived/results_{имя}_tfidf.csv, experiments/logs/{имя}_tfidf.txt (блок ngram1 — {имя}_tfidf_ngram1).
  Без --run-name всё как раньше:
    A/B — файлы выше (таблицы H1);
    C   — пилот (неделя 2–8.11, правила — в pilot_c_table.py): только блок main,
          derived/results_pilot_C_tfidf.csv, experiments/logs/pilot_C_tfidf.txt.
  Серия C (неделя 9–15.11, правила — в series_c_table.py): --run-name series_C, seed 43–46
  (seed 42 — пилот, уже посчитан).
  Предсказания и конфигурации от имени серии не зависят: derived/predictions/tfidf_{protocol}_seed{N}.csv.

Для каждого запуска конфигурация (настройки, выбранный C, пороги, время) сохраняется в
derived/configs/{tfidf,tfidf_ngram1}_{protocol}_seed{N}.json.

Запуск из корня репозитория:
  python experiments/baseline_tfidf.py --dataset malbehavd                                 # оба блока
  python experiments/baseline_tfidf.py --dataset malbehavd --blocks ngram1                 # только проверка на 1-граммах
  python experiments/baseline_tfidf.py --dataset malbehavd --protocols B --seeds 42 43     # часть разбиений
  python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 --blocks main            # пилот C
  python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --blocks main --run-name series_C
  python experiments/baseline_tfidf.py --dataset datacon --full-metrics
"""
import argparse
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import random
import sys
import time

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import matthews_corrcoef

from audit_duplicates import build_hashes, read_trace_data
from convert_datacon import SERVICE_APIS, is_service
from eval_utils import (FULL_METRIC_FIELDS, add_dataset_args, check_new_outputs, choose_threshold_mcc,
                        configure_dataset, evaluate_test, full_metrics_report, load_model_data, load_model_split,
                        results_file, run_name, merge_results,
                        oov_stats, rounded, save_config, save_predictions, split_path, threshold_at_tpr)
from log_run import ROOT, file_sha256, tracked_run

# C = 1 / сила регуляризации. Сетка широкая: на пробе лучший C оказался 100, то есть на краю прежней сетки
C_GRID = [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0]


def parse_args():
    p = argparse.ArgumentParser(description="TF-IDF (1–3-граммы API) + LogReg на разбиениях A/B (и C)")
    add_dataset_args(p)
    p.add_argument("--blocks", nargs="+", choices=["main", "ngram1"])
    p.add_argument("--ngram-max", type=int, default=3, help="верхняя граница n-грамм для блока main")
    p.add_argument("--pred-dir")
    p.add_argument("--config-dir")
    p.add_argument("--full-metrics", action="store_true", help="Полный набор метрик test и матрицы ошибок")
    ablation = p.add_mutually_exclusive_group()
    ablation.add_argument("--shuffle-api", action="store_true",
                          help="MalBehavD-V1, C: воспроизводимо перемешать позиции API")
    ablation.add_argument("--keep-datacon-markers", action="store_true",
                          help="DataCon, C: использовать raw-трассы на строках и разбиении clean")
    p.add_argument("--raw-data", type=Path, help="Соответствующий raw CSV или JSON для --keep-datacon-markers")
    p.add_argument("--run-name", default=None,
                   help="имя серии: results_{имя}_tfidf.csv и logs/{имя}_tfidf.txt; без него — как раньше "
                        "(A/B — results_tfidf.csv, C — пилот results_pilot_C_tfidf.csv)")
    args = p.parse_args()
    if args.raw_data is not None and not args.keep_datacon_markers:
        p.error("--raw-data требует --keep-datacon-markers")
    if args.shuffle_api or args.keep_datacon_markers:
        dataset = "malbehavd" if args.shuffle_api else "datacon"
        if args.dataset != dataset or args.protocols not in (None, ["C"]):
            p.error(f"Этот вариант требует --dataset {dataset} --protocols C")
        args.protocols = ["C"]
        args.full_metrics = True
        args.run_name = args.run_name or ("malbehavd_shuffle_C" if args.shuffle_api else "datacon_markers_C")
    suffix = configure_dataset(p, args)
    if args.keep_datacon_markers and args.csv.suffix.lower() == ".json" and args.raw_data is None:
        p.error("Для JSON с --keep-datacon-markers укажи соответствующий raw-файл через --raw-data")
    args.blocks = args.blocks or (["main"] if args.dataset == "datacon" or args.shuffle_api else ["main", "ngram1"])
    if args.shuffle_api or args.keep_datacon_markers:
        if args.blocks != ["main"] or args.ngram_max != 3:
            p.error("Для дополнительной проверки укажи --blocks main --ngram-max 3")
    args.pred_dir = args.pred_dir or os.path.join(args.output_dir, "predictions", *suffix)
    args.config_dir = args.config_dir or os.path.join(args.output_dir, "configs", *suffix)
    return args


# блок -> (модель, верхняя граница n-грамм, файл результатов, префикс предсказаний, отчёт)
def block_config(block: str, args) -> dict:
    name = run_name(args.protocols, args.run_name)
    kind = "tfidf" if block == "main" else "tfidf_ngram1"
    # логи A/B без имени серии называются по-старому
    log = f"{name}_{kind}.txt" if name else {"tfidf": "baseline_tfidf.txt",
                                             "tfidf_ngram1": "baseline_tfidf_ngram1.txt"}[kind]
    return {"model": "tfidf_logreg" if block == "main" else "tfidf_logreg_ngram1",
            "ngram_max": args.ngram_max if block == "main" else 1,
            "out": results_file(kind, name, args.output_dir), "pred_prefix": kind,
            "log": os.path.join(args.log_dir, log)}


def make_vectorizer(ngram_max: int) -> TfidfVectorizer:
    # токен = имя API целиком (в именах нет пробелов), регистр сохраняется
    return TfidfVectorizer(token_pattern=r"\S+", lowercase=False, ngram_range=(1, ngram_max), sublinear_tf=True)


def fit_one(train, val, ngram_max: int, seed: int):
    """Обучение на train и выбор C по val. Test сюда не передаётся."""
    vec = make_vectorizer(ngram_max)
    x_tr = vec.fit_transform(" ".join(s) for s in train["seq"])
    x_va = vec.transform(" ".join(s) for s in val["seq"])
    y_tr, y_va = train["label"].to_numpy(), val["label"].to_numpy()

    best = None
    for c in C_GRID:
        clf = LogisticRegression(C=c, max_iter=5000, random_state=seed)
        clf.fit(x_tr, y_tr)
        p_va = clf.predict_proba(x_va)[:, 1]
        val_mcc = matthews_corrcoef(y_va, (p_va >= choose_threshold_mcc(y_va, p_va)).astype(int))
        if best is None or val_mcc > best["val_mcc"]:
            best = {"C": c, "clf": clf, "p_va": p_va, "val_mcc": val_mcc}
    return vec, best


def shuffle_sequences(frame, seed: int):
    permutations = {}

    def shuffle(seq):
        # Одна перестановка на мультимножество токенов. Она обратима,
        # поэтому разные трассы с одинаковым составом не склеиваются.
        composition = tuple(sorted(seq))
        if composition not in permutations:
            key = json.dumps([seed, composition], ensure_ascii=False).encode("utf-8")
            positions = list(range(len(seq)))
            random.Random(int.from_bytes(hashlib.sha256(key).digest(), "big")).shuffle(positions)
            permutations[composition] = positions
        return [seq[index] for index in permutations[composition]]

    return frame.assign(seq=frame["seq"].map(shuffle))


def align_datacon_raw(clean, raw_path: Path):
    raw = read_trace_data(raw_path, dtype=str, keep_default_na=False)
    if raw["sha256"].duplicated().any():
        raise ValueError(f"{raw_path}: повторяющиеся SHA-256 файлов")
    # Порядок индексов и набор записей берутся из clean, после исключения конфликтов.
    raw = raw.set_index("sha256").loc[clean["sha256_file"].tolist()].reset_index()
    hashes = build_hashes(raw, include_sequences=True).set_index("row_idx")
    if not np.array_equal(hashes["label"], clean["label"]):
        raise ValueError("Метки файлов raw и clean расходятся")
    projected = hashes["seq"].map(lambda seq: [api for api in seq if not is_service(api)])
    if raw_path.suffix.lower() == ".json" and not projected.equals(clean["seq"]):
        # В ZIP маркер может разделять одинаковые имена, которые в clean становятся соседями.
        if all(all(a != b for a, b in zip(seq, seq[1:])) for seq in hashes["seq"]):
            projected = projected.map(lambda seq: [api for api, _ in groupby(seq)])
    if not projected.equals(clean["seq"]):
        raise ValueError("Удаление зафиксированных маркеров raw не воспроизводит последовательности clean")
    return clean.assign(raw_seq=hashes["seq"], raw_seq_hash=hashes["seq_hash"])


def run_one(data, protocol: str, seed: int, cfg: dict, args) -> dict:
    path = split_path(protocol, seed, args.splits_dir)
    train, val, test = load_model_split(data, path, seed)
    raw_trace_counts = {}
    if args.shuffle_api:
        shuffled = shuffle_sequences(data, seed)
        train, val, test = (shuffled.loc[frame.index] for frame in (train, val, test))
    if args.keep_datacon_markers:
        # load_model_split уже проверил группы clean. Проверяем также группы raw.
        seen = set()
        for name, frame in zip(("train", "val", "test"), (train, val, test)):
            hashes = set(frame["raw_seq_hash"])
            if seen.intersection(hashes):
                raise ValueError(f"seed={seed}: пересечение raw-трасс в части {name}")
            seen.update(hashes)
            raw_trace_counts[name] = len(hashes)
        # Сохраняем seq_hash clean, чтобы обе оценки брали одних и тех же
        # представителей групп, даже когда raw-версии этих строк различаются.
        train, val, test = (frame.assign(seq=frame["raw_seq"]) for frame in (train, val, test))
    # время обучения — вместе с подбором C по val (все значения сетки)
    t0 = time.time()
    vec, best = fit_one(train, val, cfg["ngram_max"], seed)
    train_sec = time.time() - t0

    # пороги фиксируются по val
    y_va = val["label"].to_numpy()
    thr = choose_threshold_mcc(y_va, best["p_va"])
    thr_tpr = threshold_at_tpr(y_va, best["p_va"])

    # test — один раз, когда всё выбрано
    p_te = best["clf"].predict_proba(vec.transform(" ".join(s) for s in test["seq"]))[:, 1]
    row = {"model": cfg["model"], "protocol": protocol, "seed": seed, "C": best["C"],
           "n_features": len(vec.vocabulary_), "thr_mcc": thr, "thr_tpr95": thr_tpr,
           "val_mcc": best["val_mcc"], "train_sec": round(train_sec, 1)}
    row.update(evaluate_test(test, p_te, thr, thr_tpr, full_metrics=args.full_metrics))
    row.update(oov_stats(train["seq"], test["seq"]))

    save_predictions(os.path.join(args.pred_dir, f"{cfg['pred_prefix']}_{protocol}_seed{seed}.csv"),
                     {"val": (val, best["p_va"]), "test": (test, p_te)}, exclusive=args.protect_outputs)
    save_config(os.path.join(args.config_dir, f"{cfg['pred_prefix']}_{protocol}_seed{seed}.json"), {
        "model": cfg["model"], "protocol": protocol, "seed": seed,
        "split_file": os.path.relpath(path, ROOT), "split_sha256": file_sha256(path),
        "settings": {"ngram_range": [1, cfg["ngram_max"]], "token_pattern": r"\S+", "lowercase": False,
                     "sublinear_tf": True, "C_grid": C_GRID, "max_iter": 5000,
                     "select_C": "max MCC on val", "threshold": "max MCC on val; TPR=0.95 on val",
                     **args.ablation},
        **({"raw_unique_traces_by_part": raw_trace_counts} if raw_trace_counts else {}),
        "selected_on_val": {"C": best["C"], "val_mcc": float(best["val_mcc"]),
                            "thr_mcc": thr, "thr_tpr95": thr_tpr},
        "n_features": len(vec.vocabulary_), "train_sec": round(train_sec, 1),
    }, exclusive=args.protect_outputs)
    return row


def run_block(data, block: str, args) -> None:
    cfg = block_config(block, args)
    os.makedirs(os.path.dirname(cfg["log"]), exist_ok=True)
    print(f"\n##### блок {block}: n-граммы 1–{cfg['ngram_max']} #####")
    rows = []
    for protocol in args.protocols:
        for seed in args.seeds:
            params = {"block": block, "ngram_range": [1, cfg["ngram_max"]], "C_grid": C_GRID,
                      "select": "val MCC", "threshold": "val MCC", "sublinear_tf": True,
                      **args.ablation}
            if args.full_metrics:
                params["full_metrics"] = True
            if args.dataset == "datacon":
                params["dataset"] = "datacon"
            with tracked_run("baseline_tfidf.py", params=params, seed=seed, log_path=cfg["log"],
                             split_file=split_path(protocol, seed, args.splits_dir), dataset_path=args.csv,
                             notes=f"protocol={protocol}; block={block}") as run:
                row = run_one(data, protocol, seed, cfg, args)
                rows.append(row)
                keys = ("C", "val_mcc", "mcc", "f1", "pr_auc", "roc_auc", "fpr_at_tpr95", "dedup_mcc", "dedup_pr_auc")
                metrics = rounded({k: row[k] for k in keys})
                if args.full_metrics:
                    metrics.update({k: row[k] for k in FULL_METRIC_FIELDS})
                run.set(metrics=metrics)
            print(f"{protocol} seed={seed}: C={row['C']} test MCC={row['mcc']:.4f} PR-AUC={row['pr_auc']:.4f} "
                  f"FPR@TPR95={row['fpr_at_tpr95']:.4f} | dedup MCC={row['dedup_mcc']:.4f}")

    res = merge_results(cfg["out"], rows, exclusive=args.protect_outputs)
    cols = ["protocol", "seed", "C", "mcc", "f1", "pr_auc", "roc_auc", "fpr_at_tpr95", "tpr_at_tpr95",
            "dedup_mcc", "dedup_pr_auc", "n_test", "n_test_dedup", "oov_seq_share", "train_sec"]
    cols = [c for c in cols if c in res.columns]   # в старых строках A/B времени обучения нет
    report = "\n".join([
        "TF-IDF (n-граммы API 1–%d) + LogReg. C и пороги выбраны на val; метрики — на test." % cfg["ngram_max"],
        "",
        "Пояснение к столбцам:",
        "  C              — сила регуляризации LogReg, выбранная по MCC на val",
        "  mcc, f1        — при пороге, выбранном по MCC на val",
        "  pr_auc, roc_auc — от порога не зависят",
        "  fpr_at_tpr95   — доля benign в test, ложно отмеченных как malware, при пороге, который на val",
        "                   ловит 95% malware; tpr_at_tpr95 — сколько malware этот порог реально поймал на test",
        "  dedup_*        — те же метрики на test, где каждая последовательность учтена один раз",
        "  n_test / n_test_dedup — строк в test всего / уникальных последовательностей",
        "  oov_seq_share  — доля трасс test, где есть API, не встречавшийся в train",
        "  train_sec      — время обучения вместе с подбором C по val, секунд",
        "",
        res[cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"),
        "",
        f"Сохранено: {cfg['out']}",
    ])
    if args.full_metrics:
        report += "\n\n" + full_metrics_report(rows)
    if args.dataset == "datacon":
        report = f"Датасет: {args.csv}\nРазбиения: {args.splits_dir}\n\n" + report
    if args.ablation:
        report = "Параметры проверки: " + json.dumps(args.ablation, ensure_ascii=False) + "\n\n" + report
    print("\n" + report)
    with open(cfg["log"], "x" if args.protect_outputs else "w", encoding="utf-8") as f:
        f.write(report + "\n")


def main():
    args = parse_args()
    if args.run_name is None and run_name(args.protocols) == "pilot_C" and args.blocks != ["main"]:
        raise ValueError("в пилоте C только основная модель: --blocks main")
    blocks = [block for block in ("main", "ngram1") if block in args.blocks]
    if args.protect_outputs:
        paths = []
        for block in blocks:
            cfg = block_config(block, args)
            paths.extend([cfg["out"], cfg["log"]])
            for protocol in args.protocols:
                for seed in args.seeds:
                    stem = f"{cfg['pred_prefix']}_{protocol}_seed{seed}"
                    paths.extend([os.path.join(args.pred_dir, stem + ".csv"),
                                  os.path.join(args.config_dir, stem + ".json")])
        check_new_outputs(paths)
    data = load_model_data(args)
    args.ablation = {}
    if args.shuffle_api:
        args.ablation = {"shuffle_api": "sha256_seed_and_sorted_tokens_position_permutation"}
    if args.keep_datacon_markers:
        raw_path = args.raw_data or args.csv.with_name("datacon_raw.csv")
        data = align_datacon_raw(data, raw_path)
        raw_key = "raw_json" if raw_path.suffix.lower() == ".json" else "raw_csv"
        args.ablation = {
            raw_key: os.path.relpath(raw_path, ROOT),
            f"{raw_key}_sha256": file_sha256(raw_path),
            "service_prefix": "Fake_",
            "service_exact_names": sorted(SERVICE_APIS),
            "deduplication": "first_test_row_per_clean_trace",
        }
    for block in blocks:
        run_block(data, block, args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore  (метод есть у консоли, Pylance его не знает)
    main()
