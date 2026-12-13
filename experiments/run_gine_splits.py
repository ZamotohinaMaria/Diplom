"""Задача 4, модель 2: GINE (лучшая конфигурация из НИРС, архитектура без изменений) на разбиениях A/B.

Конфигурация по умолчанию — модель «e40» из my-GINE-model upgrade 1/COMMANDS.md
(по 0 - docs/experiments-log.md она лучше варианта e60): hidden 128, 3 слоя, dropout 0.3, batch 64,
40 эпох, lr 1e-3, weight decay 1e-4, ориентированный граф без skip-рёбер, max_seq_len 400,
temperature scaling.

Для каждого разбиения из задачи 3 (протоколы A и B, seed 42–46):
  1. Словарь API строится только по train (build_vocab), val/test кодируются им же: незнакомые API -> <UNK>.
  2. Обучение на train; лучшая эпоха выбирается по метрике на val (train_model из upgrade 1).
  3. На val: температура калибровки, порог по максимуму MCC и порог для TPR = 0.95.
  4. Только после этого — вероятности на test и метрики (все строки и дедуплицированный test).

Код модели и обучения не копируется, а импортируется из my-GINE-model upgrade 1.
На GPU результаты при одном seed могут слегка отличаться между запусками (недетерминированные
операции агрегации в torch_geometric); на CPU они повторяются точно.

Результаты:
  derived/results_gine.csv                      строка на (protocol, seed)
  derived/predictions/gine_{A,B}_seed{N}.csv    вероятности на val и test
  derived/gine_models/gine_{A,B}_seed{N}.pt     веса лучшей эпохи (в git не попадают)
  experiments/logs/run_gine_splits.txt          текстовый отчёт
  derived/configs/gine_{protocol}_seed{N}.json  конфигурация запуска (настройки, эпоха, температура, пороги)

Имя серии (--run-name, для любого протокола) отделяет файлы результатов и логов новой серии от прежних:
  derived/results_{имя}_gine.csv, experiments/logs/{имя}_gine.txt (--out / --log задают пути явно).
  Без --run-name всё как раньше:
    A/B — файлы выше (таблицы H1);
    C   — пилот (неделя 2–8.11, правила — в pilot_c_table.py), C_seed42 на CPU:
          derived/results_pilot_C_gine.csv, experiments/logs/pilot_C_gine.txt.
  Серия C (неделя 9–15.11, правила — в series_c_table.py): --run-name series_C, seed 43–46, --device cpu
  (seed 42 — пилот, уже посчитан).
  Предсказания, веса и конфигурации от имени серии не зависят: derived/predictions/gine_{protocol}_seed{N}.csv.

Запуск из корня репозитория:
  python experiments/run_gine_splits.py --dataset malbehavd
  python experiments/run_gine_splits.py --dataset malbehavd --protocols A --seeds 42      # один прогон, чтобы оценить время
  python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 --device cpu   # пилот C
  python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --device cpu --run-name series_C
  python experiments/run_gine_splits.py --dataset datacon --device cpu --full-metrics
"""
import argparse
import os
import sys
import time

import numpy as np
import torch
from sklearn.metrics import matthews_corrcoef
from torch_geometric.loader import DataLoader

from eval_utils import (FULL_METRIC_FIELDS, add_dataset_args, check_new_outputs, choose_threshold_mcc,
                        configure_dataset, evaluate_test, full_metrics_report, load_model_data, load_model_split,
                        results_file, run_name, merge_results,
                        oov_stats, rounded, save_config, save_predictions, split_path, threshold_at_tpr)
from log_run import ROOT, file_sha256, tracked_run

GINE_DIR = os.path.join(ROOT, "my-GINE-model upgrade 1")
sys.path.insert(0, GINE_DIR)
# путь добавлен через sys.path строкой выше, поэтому Pylance эти модули не видит
from graph_data import build_vocab, sequences_to_graphs  # type: ignore  # noqa: E402
from model import GINEMalwareClassifier  # type: ignore  # noqa: E402
from trainer import (collect_logits_labels, fit_temperature_scaler,  # type: ignore  # noqa: E402
                     probs_from_logits, train_model)
from utils import set_seed  # type: ignore  # noqa: E402


def add_gine_model_args(p):
    # конфигурация e40 — не менять без причины, иначе это уже не «лучшая конфигурация из НИРС»
    p.add_argument("--hidden-dim", type=int, default=128)
    p.add_argument("--num-layers", type=int, default=3)
    p.add_argument("--dropout", type=float, default=0.3)
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--epochs", type=int, default=40)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--weight-decay", type=float, default=1e-4)
    p.add_argument("--max-seq-len", type=int, default=400)
    p.add_argument("--min-token-freq", type=int, default=1)
    p.add_argument("--undirected", action="store_true")
    p.add_argument("--add-skip-edges", action="store_true")
    p.add_argument("--calibration", choices=["none", "temperature"], default="temperature")
    p.add_argument("--select-metric", choices=["mcc", "f1"], default="mcc",
                   help="метрика на val для выбора эпохи (порог для отчёта всегда по MCC на val)")
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")


def parse_args():
    p = argparse.ArgumentParser(description="GINE (конфигурация e40) на разбиениях A/B (и C)")
    add_dataset_args(p)
    add_gine_model_args(p)
    p.add_argument("--run-name", default=None,
                   help="имя серии: results_{имя}_gine.csv и logs/{имя}_gine.txt; без него — как раньше "
                        "(A/B — results_gine.csv, C — пилот results_pilot_C_gine.csv)")
    p.add_argument("--out", default=None, help="явный путь к файлу результатов (иначе — по имени серии)")
    p.add_argument("--pred-dir")
    p.add_argument("--model-dir")
    p.add_argument("--config-dir")
    p.add_argument("--log", default=None, help="явный путь к отчёту (иначе — по имени серии)")
    p.add_argument("--full-metrics", action="store_true", help="Полный набор метрик test и матрицы ошибок")
    args = p.parse_args()
    suffix = configure_dataset(p, args)
    args.pred_dir = args.pred_dir or os.path.join(args.output_dir, "predictions", *suffix)
    args.model_dir = args.model_dir or os.path.join(args.output_dir, "gine_models", *suffix)
    args.config_dir = args.config_dir or os.path.join(args.output_dir, "configs", *suffix)
    name = run_name(args.protocols, args.run_name)
    if args.out is None:
        args.out = results_file("gine", name, args.output_dir)
    if args.log is None:   # лог A/B без имени серии называется по-старому
        args.log = os.path.join(args.log_dir, f"{name}_gine.txt" if name else "run_gine_splits.txt")
    return args


# аргументы, которые задают только пути и состав запуска, а не модель: в settings конфигурации не попадают,
# чтобы конфигурации разных серий с одной моделью совпадали
NOT_SETTINGS = ("protocols", "seeds", "run_name", "out", "pred_dir", "model_dir", "config_dir", "log", "full_metrics",
                "dataset", "csv", "splits_dir", "output_dir", "log_dir", "protect_outputs")


def to_graphs(frame, vocab, args):
    return sequences_to_graphs(list(frame["seq"]), frame["label"].astype(int).tolist(), vocab,
                               max_seq_len=args.max_seq_len, undirected=args.undirected,
                               add_skip_edges=args.add_skip_edges)


def loader(graphs, args, shuffle=False):
    return DataLoader(graphs, batch_size=args.batch_size, shuffle=shuffle)


def fit_gine(train, val, seed: int, args, model_path):
    """Обучить и откалибровать GINE по исходным train и val."""
    set_seed(seed)
    device = torch.device(args.device)

    # словарь — только по train
    vocab = build_vocab(list(train["seq"]), min_token_freq=args.min_token_freq)
    g_tr, g_va = to_graphs(train, vocab, args), to_graphs(val, vocab, args)

    model = GINEMalwareClassifier(num_node_features=g_tr[0].num_node_features, edge_dim=g_tr[0].edge_attr.size(1),
                                  hidden_dim=args.hidden_dim, num_layers=args.num_layers, num_classes=2,
                                  dropout=args.dropout).to(device)
    p_va, details = train_gine(model, g_tr, g_va, args, model_path, args.epochs)
    return model, vocab, p_va, details


def train_gine(model, g_tr, g_va, args, model_path, epochs):
    device = torch.device(args.device)
    optimizer = torch.optim.Adam((p for p in model.parameters() if p.requires_grad),
                                 lr=args.lr, weight_decay=args.weight_decay)
    os.makedirs(os.path.dirname(model_path), exist_ok=True)

    # обучение: лучшая эпоха — по val (test в train_model не передаётся)
    t0 = time.time()
    if args.protect_outputs:
        with open(model_path, "xb"):
            pass
    try:
        best_epoch, best_val = train_model(model=model, train_loader=loader(g_tr, args, shuffle=True),
                                           val_loader=loader(g_va, args), optimizer=optimizer, device=device,
                                           epochs=epochs, save_path=model_path, monitor_metric=args.select_metric)
        train_sec = time.time() - t0
        model.load_state_dict(torch.load(model_path, map_location=device))
    except BaseException:
        if args.protect_outputs:
            os.remove(model_path)
        raise

    # калибровка и пороги — по val
    y_va, logits_va = collect_logits_labels(model, loader(g_va, args), device)
    temperature = fit_temperature_scaler(logits_va, y_va, device) if args.calibration == "temperature" else 1.0
    p_va = probs_from_logits(logits_va, temperature)
    fit_details = {"best_epoch": int(best_epoch), f"val_{args.select_metric}_at_0.5": float(best_val),
                   "temperature": float(temperature), "train_sec": train_sec}
    return p_va, fit_details


def predict_gine(model, vocab, test, temperature, args):
    graphs = to_graphs(test, vocab, args)
    y_test, logits = collect_logits_labels(model, loader(graphs, args), torch.device(args.device))
    if not np.array_equal(y_test, test["label"].to_numpy()):
        raise ValueError("Порядок строк при классификации GINE нарушен")
    return probs_from_logits(logits, temperature)


def run_one(data, protocol: str, seed: int, args) -> dict:
    path = split_path(protocol, seed, args.splits_dir)
    train, val, test = load_model_split(data, path, seed)
    model_path = os.path.join(args.model_dir, f"gine_{protocol}_seed{seed}.pt")
    model, vocab, p_va, details = fit_gine(train, val, seed, args, model_path)
    y_va = val["label"].to_numpy()
    thr = choose_threshold_mcc(y_va, p_va)
    thr_tpr = threshold_at_tpr(y_va, p_va)

    # test — один раз, когда всё выбрано
    p_te = predict_gine(model, vocab, test, details["temperature"], args)

    details["train_sec"] = round(details["train_sec"], 1)
    row = {"model": "gine_e40", "protocol": protocol, "seed": seed, **details, "vocab_size": len(vocab),
           "thr_mcc": thr, "thr_tpr95": thr_tpr}
    if args.full_metrics:
        row["val_mcc"] = float(matthews_corrcoef(y_va, p_va >= thr))
    row.update(evaluate_test(test, p_te, thr, thr_tpr, full_metrics=args.full_metrics))
    row.update(oov_stats(train["seq"], test["seq"]))

    save_predictions(os.path.join(args.pred_dir, f"gine_{protocol}_seed{seed}.csv"),
                     {"val": (val, p_va), "test": (test, p_te)}, exclusive=args.protect_outputs)
    save_config(os.path.join(args.config_dir, f"gine_{protocol}_seed{seed}.json"), {
        "model": "gine_e40", "protocol": protocol, "seed": seed,
        "split_file": os.path.relpath(path, ROOT), "split_sha256": file_sha256(path),
        "settings": {k: v for k, v in vars(args).items() if k not in NOT_SETTINGS},
        "selected_on_val": {k: v for k, v in details.items() if k != "train_sec"} | {
            "thr_mcc": thr, "thr_tpr95": thr_tpr},
        "vocab_size": len(vocab), "train_sec": details["train_sec"],
        "model_file": os.path.relpath(model_path, ROOT),
    }, exclusive=args.protect_outputs)
    return row


def main():
    args = parse_args()
    if args.protect_outputs:
        paths = [args.out, args.log]
        for protocol in args.protocols:
            for seed in args.seeds:
                stem = f"gine_{protocol}_seed{seed}"
                paths.extend([os.path.join(args.pred_dir, stem + ".csv"),
                              os.path.join(args.config_dir, stem + ".json"),
                              os.path.join(args.model_dir, stem + ".pt")])
        check_new_outputs(paths)
    os.makedirs(os.path.dirname(args.log), exist_ok=True)
    data = load_model_data(args)
    params = {k: v for k, v in vars(args).items() if k not in NOT_SETTINGS}
    if args.full_metrics:
        params["full_metrics"] = True
    if args.dataset == "datacon":
        params["dataset"] = "datacon"
    rows = []
    for protocol in args.protocols:
        for seed in args.seeds:
            print(f"\n=== GINE | protocol {protocol} | seed {seed} ===")
            with tracked_run("run_gine_splits.py", params=params, seed=seed, log_path=args.log,
                             split_file=split_path(protocol, seed, args.splits_dir), dataset_path=args.csv,
                             notes=f"protocol={protocol}") as run:
                row = run_one(data, protocol, seed, args)
                rows.append(row)
                keys = ("best_epoch", "mcc", "f1", "pr_auc", "roc_auc", "fpr_at_tpr95", "dedup_mcc",
                        "dedup_pr_auc", "train_sec")
                metrics = rounded({k: row[k] for k in keys})
                if args.full_metrics:
                    metrics.update({k: row[k] for k in FULL_METRIC_FIELDS})
                run.set(metrics=metrics,
                        notes=f"protocol={protocol}; model={os.path.relpath(args.model_dir, ROOT)}"
                              f"/gine_{protocol}_seed{seed}.pt")
            print(f"{protocol} seed={seed}: best_epoch={row['best_epoch']} test MCC={row['mcc']:.4f} "
                  f"PR-AUC={row['pr_auc']:.4f} FPR@TPR95={row['fpr_at_tpr95']:.4f} | "
                  f"dedup MCC={row['dedup_mcc']:.4f} | {row['train_sec']:.0f} c")

    res = merge_results(args.out, rows, exclusive=args.protect_outputs)
    cols = ["protocol", "seed", "best_epoch", "mcc", "f1", "pr_auc", "roc_auc", "fpr_at_tpr95", "tpr_at_tpr95",
            "dedup_mcc", "dedup_pr_auc", "n_test", "n_test_dedup", "vocab_size", "oov_seq_share", "train_sec"]
    report = "\n".join([
        f"GINE (конфигурация e40), device={args.device}. Эпоха, температура и пороги выбраны на val; "
        "метрики — на test.",
        "",
        "Пояснение к столбцам:",
        f"  best_epoch     — эпоха с лучшим {args.select_metric.upper()} на val (при пороге 0.5)",
        "  mcc, f1        — при пороге, выбранном по MCC на val",
        "  pr_auc, roc_auc — от порога не зависят",
        "  fpr_at_tpr95   — доля benign в test, ложно отмеченных как malware, при пороге, который на val",
        "                   ловит 95% malware; tpr_at_tpr95 — сколько malware этот порог реально поймал на test",
        "  dedup_*        — те же метрики на test, где каждая последовательность учтена один раз",
        "  n_test / n_test_dedup — строк в test всего / уникальных последовательностей",
        "  vocab_size     — размер словаря API (только по train, включая <UNK>)",
        "  oov_seq_share  — доля трасс test, где есть API, не встречавшийся в train",
        "  train_sec      — время обучения, секунд",
        "",
        res[cols].to_string(index=False, float_format=lambda v: f"{v:.4f}"),
        "",
        f"Сохранено: {args.out}",
    ])
    if args.full_metrics:
        report += "\n\n" + full_metrics_report(rows)
    if args.dataset == "datacon":
        report = f"Датасет: {args.csv}\nРазбиения: {args.splits_dir}\n\n" + report
    print("\n" + report)
    with open(args.log, "x" if args.protect_outputs else "w", encoding="utf-8") as f:
        f.write(report + "\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore  (метод есть у консоли, Pylance его не знает)
    main()
