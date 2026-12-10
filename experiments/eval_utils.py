"""Общие функции задачи 4: загрузка данных и разбиений, подбор порогов на val, метрики на test.

Правило: всё, что выбирается (порог, гиперпараметры, эпоха), выбирается только по val.
Test используется один раз — в evaluate_test, когда всё уже зафиксировано.
"""
import json
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, matthews_corrcoef, roc_auc_score

from audit_duplicates import api_columns, row_sequence
from log_run import DATASET_CSV, ROOT, file_sha256
from make_datacon_splits import DATACON_CSV, datacon_log_dir, datacon_output_dir, load_datacon_hashes, matches_datacon_split

SPLITS_DIR = os.path.join(ROOT, "derived", "splits")
HASHES_CSV = os.path.join(ROOT, "derived", "hashes.csv")
TARGET_TPR = 0.95


# ---------- данные ----------

def load_data(csv_path: str = DATASET_CSV, hashes_path: str = HASHES_CSV) -> pd.DataFrame:
    """Таблица по row_idx: seq (список вызовов), label, seq_hash."""
    df = pd.read_csv(csv_path)
    h = pd.read_csv(hashes_path)
    if not np.array_equal(h["sha256_file"].to_numpy(), df["sha256"].to_numpy()):
        raise ValueError(f"{hashes_path} не соответствует {csv_path}: перезапусти audit_duplicates.py")
    cols = api_columns(df)
    h["seq"] = [row_sequence(row) for row in df[cols].values]
    return h.set_index("row_idx")[["seq", "label", "seq_hash"]]


def add_dataset_args(parser):
    parser.add_argument("--dataset", choices=("malbehavd", "datacon"), required=True)
    parser.add_argument("--data", "--csv", dest="csv", type=Path,
                        help="Файл трасс DataCon в CSV или JSON после удаления конфликтов")
    parser.add_argument("--splits-dir", help="Каталог с сохранёнными JSON разбиений")
    parser.add_argument("--protocols", nargs="+", choices=["A", "B", "C"])
    parser.add_argument("--seeds", nargs="+", type=int)


def configure_dataset(parser, args):
    datacon = args.dataset == "datacon"
    args.protocols = args.protocols or (["C"] if datacon else ["A", "B"])
    args.seeds = args.seeds or ([42] if datacon else [42, 43, 44, 45, 46])
    if datacon and args.protocols != ["C"]:
        parser.error("DataCon использует сохранённые разбиения C")
    derived = Path(ROOT) / "derived"
    if not datacon and args.csv is not None:
        parser.error("--data используется только с --dataset datacon")
    args.csv = (args.csv or DATACON_CSV) if datacon else Path(DATASET_CSV)
    args.output_dir = datacon_output_dir(args.csv) if datacon else derived
    args.log_dir = datacon_log_dir(args.csv)
    args.splits_dir = args.splits_dir or args.output_dir / "splits"
    args.protect_outputs = datacon or args.full_metrics
    if args.protect_outputs:
        default_name = "datacon" if datacon else "full_metrics"
        if datacon and args.full_metrics:
            default_name = "datacon_full_metrics"
        args.run_name = args.run_name or default_name
        if Path(args.run_name).name != args.run_name or args.run_name in (".", ".."):
            parser.error("--run-name должен быть именем серии без пути")
    return (args.run_name,) if args.protect_outputs else ()


def load_model_data(args) -> pd.DataFrame:
    if args.dataset == "malbehavd":
        return load_data()
    data = load_datacon_hashes(args.csv, include_sequences=True).set_index("row_idx")
    data.attrs["dataset_sha256"] = file_sha256(args.csv)
    return data


def split_path(protocol: str, seed: int, splits_dir: str = SPLITS_DIR) -> str:
    return os.path.join(splits_dir, f"{protocol}_seed{seed}.json")


def run_name(protocols, name=None) -> str:
    """Имя серии запусков (--run-name): от него зависят файлы результатов и логов,
    чтобы новая серия не смешивалась с прежними таблицами. Работает для любого протокола.

    name задан  -> results_{name}_{модель}.csv, logs/{name}_{модель}.txt (например, series_C).
    name не задан -> как было до появления параметра, чтобы прежние команды давали прежние файлы:
      A/B — без имени (results_tfidf.csv, results_gine.csv — таблицы H1);
      C   — 'pilot_C' (пилот недели 2–8.11). C без имени запускается отдельно от A/B,
            чтобы одна строка C не попала в таблицы H1."""
    if name is not None:
        return name
    if "C" in protocols and list(protocols) != ["C"]:
        raise ValueError("протокол C без --run-name запускается отдельно: --protocols C")
    return "pilot_C" if "C" in protocols else ""


def results_file(kind: str, name: str, out_dir=None) -> str:
    """derived/results_{name}_{kind}.csv; без имени серии — derived/results_{kind}.csv (как раньше)."""
    return os.path.join(out_dir or Path(ROOT) / "derived",
                        f"results_{name}_{kind}.csv" if name else f"results_{kind}.csv")


def load_split(data: pd.DataFrame, path: str):
    """(train, val, test) — подтаблицы data по индексам из файла разбиения задачи 3."""
    with open(path, encoding="utf-8") as f:
        split = json.load(f)
    parts = [data.loc[split[p]] for p in ("train", "val", "test")]
    ids = [set(p.index) for p in parts]
    assert not (ids[0] & ids[1] or ids[0] & ids[2] or ids[1] & ids[2]), f"{path}: части пересекаются"
    return parts


def load_model_split(data, path, seed):
    if "dataset_sha256" not in data.attrs:
        return load_split(data, path)
    with open(path, encoding="utf-8") as stream:
        split = json.load(stream)
    if (split.get("protocol") != "C" or split.get("seed") != seed
            or not matches_datacon_split(split, data.attrs["dataset_sha256"])):
        raise ValueError(f"{path}: разбиение не соответствует файлу DataCon и seed={seed}")
    names = ("train", "val", "test")
    indices = [idx for part in names for idx in split[part]]
    if any(type(idx) is not int for idx in indices) or sorted(indices) != list(range(len(data))):
        raise ValueError(f"{path}: индексы должны покрывать входной датасет ровно по одному разу")
    parts = [data.loc[split[part]] for part in names]
    seen = set()
    for name, frame in zip(names, parts):
        traces = set(frame["seq_hash"])
        if frame["label"].nunique() != 2 or seen.intersection(traces):
            raise ValueError(f"{path}: в {name} отсутствует класс или обнаружены общие трассы")
        seen.update(traces)
    return parts


def oov_stats(train_seqs, test_seqs) -> dict:
    """Насколько test «незнаком» словарю train: доля вызовов и доля трасс с неизвестными API."""
    vocab = {t for s in train_seqs for t in s}
    total = sum(len(s) for s in test_seqs)
    oov_calls = sum(t not in vocab for s in test_seqs for t in s)
    oov_seqs = sum(any(t not in vocab for t in s) for s in test_seqs)
    return {"oov_call_share": oov_calls / max(total, 1), "oov_seq_share": oov_seqs / max(len(test_seqs), 1)}


# ---------- пороги (только по val) ----------

def choose_threshold_mcc(y_val: np.ndarray, p_val: np.ndarray) -> float:
    """Порог с максимальным MCC на val. Кандидаты — все различные вероятности val.
    При равенстве берётся середина диапазона лучших порогов (устойчивее, чем крайний)."""
    cands = np.unique(p_val)
    scores = np.array([matthews_corrcoef(y_val, (p_val >= t).astype(int)) for t in cands])
    best = cands[np.isclose(scores, scores.max())]
    return float((best.min() + best.max()) / 2)


def threshold_at_tpr(y_val: np.ndarray, p_val: np.ndarray, target: float = TARGET_TPR) -> float:
    """Наибольший порог, при котором на val ловится не меньше target доли malware."""
    pos = np.sort(p_val[y_val == 1])[::-1]
    k = math.ceil(target * len(pos))
    return float(pos[k - 1])


# ---------- метрики ----------

TEST_METRICS = ("mcc", "f1", "pr_auc", "roc_auc", "fpr_at_tpr95", "tpr_at_tpr95")
EXTRA_TEST_METRICS = ("accuracy", "balanced_accuracy", "precision", "recall", "specificity", "tn", "fp", "fn", "tp")
FULL_METRIC_FIELDS = ["val_mcc", "thr_mcc", "thr_tpr95", "n_test", "n_test_dedup"] + [
    prefix + name for prefix in ("", "dedup_") for name in (*TEST_METRICS, *EXTRA_TEST_METRICS)
]


def metrics_at(y: np.ndarray, p: np.ndarray, thr: float, thr_tpr: float, *, full_metrics=False) -> dict:
    pred = (p >= thr).astype(int)
    pred_tpr = (p >= thr_tpr).astype(int)
    neg, pos = (y == 0), (y == 1)
    metrics = {
        "mcc": matthews_corrcoef(y, pred),
        "f1": f1_score(y, pred, zero_division=0),
        "pr_auc": average_precision_score(y, p),
        "roc_auc": roc_auc_score(y, p),
        "fpr_at_tpr95": float(pred_tpr[neg].mean()),   # доля benign, ложно отмеченных как malware
        "tpr_at_tpr95": float(pred_tpr[pos].mean()),   # реально достигнутый TPR на этих данных
    }
    if full_metrics:
        tn, fp, fn, tp = map(int, confusion_matrix(y, pred, labels=[0, 1]).ravel())
        recall = tp / (tp + fn) if tp + fn else 0.0
        specificity = tn / (tn + fp) if tn + fp else 0.0
        metrics.update(
            accuracy=(tn + tp) / len(y),
            balanced_accuracy=(recall + specificity) / 2,
            precision=tp / (tp + fp) if tp + fp else 0.0,
            recall=recall, specificity=specificity, tn=tn, fp=fp, fn=fn, tp=tp,
        )
    return metrics


def evaluate_test(test: pd.DataFrame, p_test: np.ndarray, thr: float, thr_tpr: float, *, full_metrics=False) -> dict:
    """Метрики на test: по всем строкам и по дедуплицированному test (каждая последовательность один раз).

    Дедупликация: одинаковые трассы дают одинаковый вход и одинаковую вероятность,
    поэтому берём первую строку каждой группы seq_hash."""
    y = test["label"].to_numpy()
    out = metrics_at(y, p_test, thr, thr_tpr, full_metrics=full_metrics)
    keep = ~test["seq_hash"].duplicated().to_numpy()
    dedup = metrics_at(y[keep], p_test[keep], thr, thr_tpr, full_metrics=full_metrics)
    out.update({f"dedup_{k}": v for k, v in dedup.items()})
    out["n_test"], out["n_test_dedup"] = int(len(y)), int(keep.sum())
    return out


def full_metrics_report(rows: list[dict]) -> str:
    """Полный блок отчёта с одинаковыми строками метрик для всех моделей."""
    columns = {
        f"{row['protocol']} seed={row['seed']}": {key: row[key] for key in FULL_METRIC_FIELDS}
        for row in rows
    }
    return "\n".join([
        "Полные метрики (val_mcc — MCC на val, dedup_* — одна строка на точную трассу в test).",
        "Матрица TN/FP/FN/TP и пороговые метрики используют thr_mcc.",
        "FPR/TPR@TPR95 используют thr_tpr95, выбранный на val.",
        pd.DataFrame(columns).to_string(float_format=lambda x: f"{x:.8g}"),
    ])


# ---------- сохранение ----------

def check_new_outputs(paths: list[str]) -> None:
    outputs = [Path(path) for path in paths]
    if len({path.resolve() for path in outputs}) != len(outputs):
        raise ValueError("Пути выходных файлов должны быть разными")
    for path in outputs:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Выходной путь уже занят: {path}. Укажи новые пути или имя серии.")


def save_predictions(path: str, parts: dict, *, exclusive=False) -> None:
    """Вероятности по строкам val и test — для анализа ошибок и бутстрепа позже."""
    rows = []
    for name, (frame, prob) in parts.items():
        rows.append(pd.DataFrame({"row_idx": frame.index, "part": name, "label": frame["label"].to_numpy(),
                                  "seq_hash": frame["seq_hash"].to_numpy(), "prob": prob}))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pd.concat(rows).to_csv(path, index=False, mode="x" if exclusive else "w")


def save_config(path: str, config: dict, *, exclusive=False) -> None:
    """Конфигурация одного запуска: все настройки и то, что выбрано на val (C, эпоха, температура, пороги)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x" if exclusive else "w", encoding="utf-8") as f:
        json.dump(rounded(config, 6), f, ensure_ascii=False, indent=2, default=str)


def merge_results(path: str, new_rows: list, *, exclusive=False) -> pd.DataFrame:
    """Дописывает строки в файл результатов, заменяя прежние строки с теми же (protocol, seed)."""
    new = pd.DataFrame(new_rows)
    if not exclusive and os.path.exists(path):
        old = pd.read_csv(path)
        key = set(zip(new["protocol"], new["seed"]))
        old = old[[(p, s) not in key for p, s in zip(old["protocol"], old["seed"])]]
        new = pd.concat([old, new], ignore_index=True)
    new = new.sort_values(["protocol", "seed"]).reset_index(drop=True)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new.to_csv(path, index=False, mode="x" if exclusive else "w")
    return new


def rounded(d: dict, nd: int = 4) -> dict:
    return {k: (round(float(v), nd) if isinstance(v, (float, np.floating)) else v) for k, v in d.items()}
