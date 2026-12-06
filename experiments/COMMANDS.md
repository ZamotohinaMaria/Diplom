# Карта скриптов experiments/

Собрано `experiments/collect_env.py` 15.11.2026 из docstring скриптов — при изменении скриптов перезапустить. Все команды — из корня репозитория. Каждый запуск записывается в `EXPERIMENTS.csv`.

## Порядок запуска

| № | Скрипт | Этап | Что делает |
|---|---|---|---|
| 1 | [audit_duplicates.py](audit_duplicates.py) | Неделя 1, задача 1 — аудит дублей | Задача 1. Аудит дублей последовательностей API в MalBehavD-V1. |
| 2 | [leak_check.py](leak_check.py) | Неделя 1, задача 2 — утечка в схеме НИРС | Задача 2. Утечка в текущей схеме run_splits.py. |
| 3 | [make_splits.py](make_splits.py) | Неделя 1, задача 3 — разбиения A и B | Задача 3. Разбиения train / val / test для двух протоколов. |
| 4 | [baseline_tfidf.py](baseline_tfidf.py) | Неделя 1, задача 4 — TF-IDF + LogReg на A/B; неделя 2 — пилот C; неделя 3 — серия C | Задача 4, модель 1: TF-IDF по n-граммам API (n = 1–3) + логистическая регрессия. |
| 5 | [run_gine_splits.py](run_gine_splits.py) | Неделя 1, задача 4 — GINE на A/B; неделя 2 — пилот C; неделя 3 — серия C | Задача 4, модель 2: GINE (лучшая конфигурация из НИРС, архитектура без изменений) на разбиениях A/B. |
| 6 | [h1_table.py](h1_table.py) | Неделя 1, задача 4 — итог H1 | Задача 4, итог: таблица «модель × протокол» (среднее ± std по seed) и разница A − B для проверки H1. |
| 7 | [make_split_c.py](make_split_c.py) | Неделя 2, пункт 2 — разбиение C | Пункт 2 (неделя 2–8.11.2026). Протокол C — разбиение по исполняемым файлам. |
| 8 | [pilot_c_table.py](pilot_c_table.py) | Неделя 2, пункт 3 — итог пилота C | Пункт 3 (неделя 2–8.11.2026), итог: таблица пилота на разбиении C. |
| 9 | [series_c_table.py](series_c_table.py) | Неделя 3, 12–13.11 — итог полной серии C | Задача 12–13.11 (неделя 9–15.11.2026), итог: полная серия C — TF-IDF и GINE на пяти разбиениях C. |
| 10 | [series_c_errors.py](series_c_errors.py) | Неделя 3, 12–13.11 — разбор ошибок серии C | Задача 12–13.11 (неделя 9–15.11.2026), разбор ошибок полной серии C (TF-IDF и GINE, seed 42–46). |
| 11 | [convert_datacon.py](convert_datacon.py) | Второй датасет — конвертация DataCon 2019 Stage1 | Неделя 5 (второй датасет). Перевод DataCon 2019 Stage1 в формат MalBehavD-V1. |
| 12 | [describe_datacon.py](describe_datacon.py) | Второй датасет — первичное описание DataCon 2019 Stage1 | Неделя 5 (второй датасет). Первичное описание DataCon 2019 Stage1 после convert_datacon.py. |
| 13 | [collect_env.py](collect_env.py) | Неделя 2, пункт 4 — окружение и карта скриптов | Пункт 4 (неделя 2–8.11.2026). Окружение и карта скриптов — для воспроизводимости. |
| 14 | [log_run.py](log_run.py) | Модуль журнала EXPERIMENTS.csv | Журнал запусков: строка в EXPERIMENTS.csv появляется в начале запуска (status=running) |
| 15 | [eval_utils.py](eval_utils.py) | Общие функции оценки | Общие функции задачи 4: загрузка данных и разбиений, подбор порогов на val, метрики на test. |

## audit_duplicates.py

Задача 1. Аудит дублей последовательностей API в MalBehavD-V1.

```
python experiments/audit_duplicates.py
```

Результаты:

- `derived/hashes.csv` — row_idx, sha256_file, label, seq_hash, seq_len
- `derived/audit_duplicates_table.csv` — сводная таблица (всего / benign / malware)
- `derived/audit_top5_groups.csv` — 5 крупнейших групп одинаковых последовательностей
- `experiments/logs/audit_duplicates.txt` — текстовый отчёт (то же, что на экране)

## leak_check.py

Задача 2. Утечка в текущей схеме run_splits.py.

```
python experiments/leak_check.py
```

Результаты:

- `derived/leak_check_run_splits.csv` — по строке на seed + mean/std
- `experiments/logs/leak_check.txt` — текстовый отчёт (то же, что на экране)

## make_splits.py

Задача 3. Разбиения train / val / test для двух протоколов.

```
python experiments/make_splits.py
```

Результаты:

- `derived/splits/{A,B}_seed{N}.json` — индексы строк (row_idx исходного CSV) для train / val / test
- `derived/splits/summary.csv` — размеры частей, доли malware, утечка, разнесённые повторы файлов
- `experiments/logs/make_splits.txt` — текстовый отчёт (то же, что на экране)

## baseline_tfidf.py

Задача 4, модель 1: TF-IDF по n-граммам API (n = 1–3) + логистическая регрессия.

```
python experiments/baseline_tfidf.py --dataset malbehavd                                 # оба блока
python experiments/baseline_tfidf.py --dataset malbehavd --blocks ngram1                 # только проверка на 1-граммах
python experiments/baseline_tfidf.py --dataset malbehavd --protocols B --seeds 42 43     # часть разбиений
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 --blocks main            # пилот C
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --blocks main --run-name series_C
```

Результаты:

- `derived/results_tfidf.csv` — строка на (protocol, seed)
- `derived/predictions/tfidf_{A,B}_seed{N}.csv` — вероятности на val и test
- `experiments/logs/baseline_tfidf.txt` — текстовый отчёт
- `derived/results_tfidf_ngram1.csv`
- `derived/predictions/tfidf_ngram1_{A,B}_seed{N}.csv`
- `experiments/logs/baseline_tfidf_ngram1.txt`
- `derived/results_{имя}_tfidf.csv`
- `experiments/logs/{имя}_tfidf.txt (блок ngram1 — {имя}_tfidf_ngram1).`
- `derived/results_pilot_C_tfidf.csv`
- `experiments/logs/pilot_C_tfidf.txt.`

## run_gine_splits.py

Задача 4, модель 2: GINE (лучшая конфигурация из НИРС, архитектура без изменений) на разбиениях A/B.

```
python experiments/run_gine_splits.py --dataset malbehavd
python experiments/run_gine_splits.py --dataset malbehavd --protocols A --seeds 42      # один прогон, чтобы оценить время
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 --device cpu   # пилот C
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --device cpu --run-name series_C
```

Результаты:

- `derived/results_gine.csv` — строка на (protocol, seed)
- `derived/predictions/gine_{A,B}_seed{N}.csv` — вероятности на val и test
- `derived/gine_models/gine_{A,B}_seed{N}.pt` — веса лучшей эпохи (в git не попадают)
- `experiments/logs/run_gine_splits.txt` — текстовый отчёт
- `derived/configs/gine_{protocol}_seed{N}.json` — конфигурация запуска (настройки, эпоха, температура, пороги)
- `derived/results_{имя}_gine.csv`
- `experiments/logs/{имя}_gine.txt (--out / --log задают пути явно).`
- `derived/results_pilot_C_gine.csv`
- `experiments/logs/pilot_C_gine.txt.`

## h1_table.py

Задача 4, итог: таблица «модель × протокол» (среднее ± std по seed) и разница A − B для проверки H1.

```
python experiments/h1_table.py
```

Результаты:

- `derived/h1_table.md` — отчёт: таблицы среднее ± std, разница A − B и пояснения к столбцам
- `derived/h1_table.csv` — среднее ± std (для дальнейшей обработки)
- `derived/h1_diff.csv` — разница A − B по каждой модели и метрике (числа без округления)

## make_split_c.py

Пункт 2 (неделя 2–8.11.2026). Протокол C — разбиение по исполняемым файлам.

```
python experiments/make_split_c.py
```

Результаты:

- `derived/splits/C_seed{N}.json` — индексы строк (row_idx исходного CSV) для train / val / test
- `derived/splits/groups_C.csv` — группа C для каждой строки (row_idx, label, seq_hash, sha256_file, group_c, ...)
- `derived/splits/summary_C.csv` — размеры частей, доли malware, крупнейшая группа в test, критерии
- `experiments/logs/make_split_c.txt текстовый отчёт (то же`
- `что на экране)`

## pilot_c_table.py

Пункт 3 (неделя 2–8.11.2026), итог: таблица пилота на разбиении C.

```
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 --blocks main
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 --device cpu
python experiments/pilot_c_table.py
```

Результаты:

- `derived/pilot_C_table.md` — отчёт: таблица пилота, выбранные на val настройки, контекст A/B
- `derived/pilot_C_table.csv` — числа пилота без округления (строка на модель)

## series_c_table.py

Задача 12–13.11 (неделя 9–15.11.2026), итог: полная серия C — TF-IDF и GINE на пяти разбиениях C.

```
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --device cpu --run-name series_C
python experiments/series_c_table.py
```

Результаты:

- `derived/series_C_table.md` — отчёт: таблица по seed, среднее ± std, разница моделей, ошибки, проверки
- `derived/series_C_per_seed.csv` — строка на (модель, seed), числа без округления, вместе с FP/FN
- `derived/series_C_summary.csv` — среднее и std по seed для каждой модели и метрики
- `derived/series_C_paired.csv` — разница GINE − TF-IDF по каждому seed

## series_c_errors.py

Задача 12–13.11 (неделя 9–15.11.2026), разбор ошибок полной серии C (TF-IDF и GINE, seed 42–46).

```
python experiments/series_c_errors.py
```

Результаты:

- `derived/series_C_errors.md` — отчёт с тремя таблицами
- `derived/series_C_errors_overlap.csv` — совпадение ошибок по seed
- `derived/series_C_errors_by_size.csv` — ошибки по размеру группы и seed
- `derived/series_C_largest_group.csv` — крупнейшая группа test по seed

## convert_datacon.py

Неделя 5 (второй датасет). Перевод DataCon 2019 Stage1 в формат MalBehavD-V1.

```
python experiments/convert_datacon.py
python experiments/convert_datacon.py --limit 50 --out-dir derived/datacon_test
```

Результаты:

- `experiments/logs/convert_datacon.txt` — текстовый отчёт (то же, что на экране)

## describe_datacon.py

Неделя 5 (второй датасет). Первичное описание DataCon 2019 Stage1 после convert_datacon.py.

```
python experiments/audit_duplicates.py --csv derived/datacon/datacon_raw.csv --out-dir derived/datacon/audit_raw --log experiments/logs/audit_datacon_raw.txt
python experiments/audit_duplicates.py --csv derived/datacon/datacon_clean.csv --out-dir derived/datacon/audit_clean --log experiments/logs/audit_datacon_clean.txt
python experiments/describe_datacon.py
```

Результаты:

- `derived/datacon/datacon_describe.md` — отчёт со всеми таблицами
- `experiments/logs/describe_datacon.txt то же`
- `текстом`

## Дополнительные проверки по протоколу C

Запускать из корня проекта. Пороги выбираются на val. Сравнение парное по seed.

```
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 43 44 45 46 --device cpu --undirected --full-metrics --run-name malbehavd_reverse_C
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 43 44 --blocks main --shuffle-api --full-metrics --run-name malbehavd_shuffle_C
python experiments/baseline_tfidf.py --dataset datacon --protocols C --seeds 42 --blocks main --keep-datacon-markers --full-metrics --run-name datacon_markers_C
```

- **Обратные рёбра.** К прямым рёбрам между соседними вызовами добавляются обратные. Сравнение с готовой GINE на прямых рёбрах для seed 42–46.
- **Порядок вызовов.** Новая модель TF-IDF 1–3 обучается на перемешанных train, val и test. На каждом seed используется одна детерминированная перестановка позиций для всех трасс с одинаковым мультимножеством имён API. Это сохраняет длину, частоты имён и группы точных повторов. Сравнение с готовым TF-IDF 1–3 на исходных трассах для seed 42–44.
- **Маркеры DataCon.** Правило зафиксировано по конвертеру до оценки. Удаляются имена с префиксом `Fake_` и точные имена `AnalyzeStart`, `AnalyzeStop`, `TryToAnalyze`, `TooManyBehavior`, `UnpackSelf`. Используются 27 989 файлов из `datacon_clean_no_conflicts.csv` и существующий C seed 42. Raw берётся из `datacon_raw.csv` по тем же SHA-256. В коде проверяются метки, соответствие raw и clean после удаления маркеров и изоляция точных трасс обеих версий. При подсчёте MCC по уникальным трассам обе модели оцениваются на первой строке каждой группы clean в порядке test. Контроль — готовый TF-IDF 1–3 на clean для seed 42.

Файлы результатов и логов именуются по `--run-name`. Конфигурации и предсказания пишутся в подкаталоги одноимённых серий.

## collect_env.py

Пункт 4 (неделя 2–8.11.2026). Окружение и карта скриптов — для воспроизводимости.

```
python experiments/collect_env.py
```

Результаты:

- `ENVIRONMENT.md` — окружение: таблица версий и как воспроизвести
- `requirements.txt` — точные версии библиотек, которые импортируют скрипты
- `requirements-freeze.txt` — все установленные пакеты (name==version)
- `experiments/COMMANDS.md` — карта скриптов experiments/: порядок, назначение, команды, результаты

## log_run.py

Журнал запусков: строка в EXPERIMENTS.csv появляется в начале запуска (status=running)

Модуль, сам не запускается: его импортируют другие скрипты.

## eval_utils.py

Общие функции задачи 4: загрузка данных и разбиений, подбор порогов на val, метрики на test.

Модуль, сам не запускается: его импортируют другие скрипты.
