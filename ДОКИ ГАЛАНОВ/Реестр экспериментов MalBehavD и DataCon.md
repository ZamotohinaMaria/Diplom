# Реестр экспериментов на MalBehavD-V1 и DataCon

Основной источник — [EXPERIMENTS.csv](../EXPERIMENTS.csv), 114 успешных записей и одна завершившаяся ошибкой. Повторные запуски с одинаковыми настройками и разные seed одной серии сведены в общие записи. В реестр также включены подтверждённые работы вне CSV. Команды для дипломной серии приведены из корня `Diplom` и восстановлены по параметрам журнала, логам и [карте скриптов](../experiments/COMMANDS.md).

Команды воспроизводят исходные имена серий и выходных файлов. Для нового прогона используй отдельную рабочую копию или новые выходные пути там, где скрипт их поддерживает. Некоторые старые скрипты перезаписывают результаты, а новые проверяют, свободны ли пути.

## MalBehavD-V1

### Аудит дублей и конфликтов

Проверка точных совпадений API-трасс, повторяющихся SHA-256 и одинаковых трасс с разными метками. Аудит повторили трижды, seed не используется. [Отчёт](../experiments/logs/audit_duplicates.txt)

```powershell
python experiments/audit_duplicates.py
```

### Утечка в схеме НИРС

Измерение доли строк eval, для которых в train есть точная копия трассы. Схема НИРС использует 900 обучающих файлов на класс. Два запуска по seed 42–46. [Отчёт](../experiments/logs/leak_check.txt)

```powershell
python experiments/leak_check.py --train-per-class 900 --base-seed 42 --num-runs 5
```

### Разбиения A и B

В A распределяются отдельные строки, в B все копии одной трассы попадают в одну часть. Подготовлены train, val и test для seed 42–46. [Отчёт](../experiments/logs/make_splits.txt)

```powershell
python experiments/make_splits.py --base-seed 42 --num-runs 5 --group-method balanced
```

### TF-IDF и GINE на A и B

Сравнение TF-IDF по 1–3-граммам с логистической регрессией и GINE на обоих протоколах. Для каждой модели выполнено по десять прогонов, по одному для каждой пары протокола и seed 42–46. GINE обучалась на CUDA. [TF-IDF](../experiments/logs/baseline_tfidf.txt) · [GINE](../experiments/logs/run_gine_splits.txt)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols A B --seeds 42 43 44 45 46 --blocks main
python experiments/run_gine_splits.py --dataset malbehavd --protocols A B --seeds 42 43 44 45 46 --device cuda
```

### Контроль униграмм на A и B

TF-IDF использует только отдельные имена API. С теми же seed 42–46 на A и B проверено, как добавление биграмм и триграмм меняет оценку. [Отчёт](../experiments/logs/baseline_tfidf_ngram1.txt)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols A B --seeds 42 43 44 45 46 --blocks ngram1
```

### Итоговая таблица H1

Сводка A и B по seed 42–46, разницы A − B, результатов на всех и уникальных тестовых трассах и контроля униграмм. Таблицу собирали повторно по сохранённым результатам. [Таблица](../derived/h1_table.md)

```powershell
python experiments/h1_table.py
```

### Разбиения C

Формирование групп связанных строк по точной трассе или SHA-256 файла. Каждая группа целиком принадлежит train, val либо test. Подготовлены пять разбиений, seed 42–46. [Отчёт](../experiments/logs/make_split_c.txt)

```powershell
python experiments/make_split_c.py --base-seed 42 --num-runs 5
```

### TF-IDF и GINE на C

Обе модели обучены на пяти разбиениях с seed 42–46. Seed 42 выполнен как пилот `pilot_C`, seed 43–46 — как продолжение `series_C`. GINE на CPU. Отдельно собраны таблица пилота, парная сводка пяти разбиений и анализ ошибок по сохранённым предсказаниям. [Пилот](../derived/pilot_C_table.md) · [Полная серия](../derived/series_C_table.md) · [Разбор ошибок](../derived/series_C_errors.md)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 --blocks main --run-name pilot_C
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 --device cpu --run-name pilot_C
python experiments/pilot_c_table.py
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --blocks main --run-name series_C
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 43 44 45 46 --device cpu --run-name series_C
python experiments/series_c_table.py
python experiments/series_c_errors.py
```

### Классификатор по длине на C

Логистическая регрессия по одному признаку — числу токенов в трассе. Первичный запуск на seed 42, затем расширенная оценка с матрицами ошибок на seed 42–46. [Первичный лог](../experiments/logs/malbehavd_length_C_seed42.txt) · [Расширенный лог seed 42](../experiments/logs/malbehavd_length_C_seed42_full.txt)

```powershell
python experiments/baseline_length.py --dataset malbehavd --split derived/splits/C_seed42.json
42..46 | ForEach-Object { python experiments/baseline_length.py --dataset malbehavd --split "derived/splits/C_seed$_.json" --full-metrics }
```

### Повтор TF-IDF и GINE с расширенными метриками на C

Повторное обучение обеих моделей на seed 42 с сохранением расширенного набора метрик и матриц ошибок. Выходная серия `full_metrics`. [TF-IDF](../experiments/logs/full_metrics_tfidf.txt) · [GINE](../experiments/logs/full_metrics_gine.txt)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 --blocks main --full-metrics --run-name full_metrics
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 --device cpu --full-metrics --run-name full_metrics
```

### Контроль униграмм на C

TF-IDF по отдельным именам API с расширенными метриками на seed 42–46. Результаты сопоставлены с TF-IDF по 1–3-граммам и классификатором по длине. [Лог](../experiments/logs/unigrams_C_tfidf_ngram1.txt) · [Парная сводка](../derived/C_seed42_46_feature_comparison.csv)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 43 44 45 46 --blocks ngram1 --full-metrics --run-name unigrams_C
```

### Обратные рёбра GINE на C

К рёбрам между соседними вызовами добавлены обратные. Сравнение с GINE на направленных графах на тех же seed 42–46. [Лог](../experiments/logs/malbehavd_reverse_C_gine.txt) · [Парная сводка](../derived/C_additional_checks_summary.csv)

```powershell
python experiments/run_gine_splits.py --dataset malbehavd --protocols C --seeds 42 43 44 45 46 --device cpu --undirected --full-metrics --run-name malbehavd_reverse_C
```

### Перемешивание порядка API на C

TF-IDF по 1–3-граммам обучается и оценивается на трассах с детерминированно перемешанными позициями API. Контроль — те же разбиения с исходным порядком. Выполнены seed 42, 43 и 44. [Лог](../experiments/logs/malbehavd_shuffle_C_tfidf.txt) · [Парная сводка](../derived/C_additional_checks_summary.csv)

```powershell
python experiments/baseline_tfidf.py --dataset malbehavd --protocols C --seeds 42 43 44 --blocks main --shuffle-api --full-metrics --run-name malbehavd_shuffle_C
```

## DataCon 2019 Stage1

В сериях этого раздела использовались CSV с первыми вхождениями API. Обучение проводили на `datacon_clean_no_conflicts.csv`, кроме проверки маркеров, где для тех же файлов взяли raw-трассы. Имя серии `datacon_full_metrics` обозначает расширенный набор метрик на DataCon clean. JSON-корпус с повторениями описан ниже.

### Конвертация XML в raw и clean

Пробный запуск на 50 файлах каждого класса, затем полный запуск на 30 000 размеченных XML. Сохранены первые вхождения API, в clean удалены служебные маркеры. Оба запуска использовали 19 процессов. [Лог полного прогона](../experiments/logs/convert_datacon.txt)

```powershell
python experiments/convert_datacon.py --limit 50 --workers 19 --out-dir derived/datacon_test
python experiments/convert_datacon.py --workers 19
```

### Аудит raw и clean и описание корпуса

Для обеих версий посчитаны дубли, конфликты меток и характеристики трасс. Сравнены длины, состав словаря и пересечение с MalBehavD-V1. Seed не используется. [Аудит raw](../experiments/logs/audit_datacon_raw.txt) · [Аудит clean](../experiments/logs/audit_datacon_clean.txt) · [Описание](../derived/datacon/datacon_describe.md)

```powershell
python experiments/audit_duplicates.py --csv derived/datacon/datacon_raw.csv --out-dir derived/datacon/audit_raw --log experiments/logs/audit_datacon_raw.txt
python experiments/audit_duplicates.py --csv derived/datacon/datacon_clean.csv --out-dir derived/datacon/audit_clean --log experiments/logs/audit_datacon_clean.txt
python experiments/describe_datacon.py
```

### Исключение конфликтов и разбиения C

Из clean удалены 2 010 строк из групп с конфликтующими метками, осталось 27 989 строк. После проверки уникальности SHA-256 разбиения изолируют точные трассы. Сначала подготовлен seed 42, затем отдельным запуском seed 43–46. [Фильтрация](../experiments/logs/filter_trace_conflicts.txt) · [Seed 42](../experiments/logs/make_datacon_splits.txt) · [Seed 43–46](../experiments/logs/make_datacon_splits_43_46.txt)

```powershell
python experiments/filter_trace_conflicts.py
python experiments/make_datacon_splits.py --base-seed 42 --num-runs 1
python experiments/make_datacon_splits.py --base-seed 43 --num-runs 4 --log experiments/logs/make_datacon_splits_43_46.txt
```

### Классификатор по длине на C

Логистическая регрессия по числу токенов в трассе. Первичный запуск на seed 42, затем расширенная оценка на seed 42–46. В этом CSV длина считает первые вхождения имён API. [Первичный лог](../experiments/logs/datacon_length_C_seed42.txt) · [Расширенный лог seed 42](../experiments/logs/datacon_length_C_seed42_full.txt)

```powershell
python experiments/baseline_length.py --dataset datacon --split derived/datacon/splits/C_seed42.json
42..46 | ForEach-Object { python experiments/baseline_length.py --dataset datacon --split "derived/datacon/splits/C_seed$_.json" --full-metrics }
```

### TF-IDF и GINE на C

TF-IDF по 1–3-граммам с логистической регрессией и GINE на CPU с расширенными метриками. Seed 42 выполнен в серии `datacon_full_metrics`, seed 43–46 — в `datacon_C_43_46`. [TF-IDF seed 42](../experiments/logs/datacon_full_metrics_tfidf.txt) · [GINE seed 42](../experiments/logs/datacon_full_metrics_gine.txt) · [TF-IDF seed 43–46](../experiments/logs/datacon_C_43_46_tfidf.txt) · [GINE seed 43–46](../experiments/logs/datacon_C_43_46_gine.txt)

```powershell
python experiments/baseline_tfidf.py --dataset datacon --protocols C --seeds 42 --blocks main --full-metrics --run-name datacon_full_metrics
python experiments/run_gine_splits.py --dataset datacon --protocols C --seeds 42 --device cpu --full-metrics --run-name datacon_full_metrics
python experiments/baseline_tfidf.py --dataset datacon --protocols C --seeds 43 44 45 46 --blocks main --full-metrics --run-name datacon_C_43_46
python experiments/run_gine_splits.py --dataset datacon --protocols C --seeds 43 44 45 46 --device cpu --full-metrics --run-name datacon_C_43_46
```

### Сводка трёх моделей на C

Пересчёт тестового MCC по всем строкам и по уникальным трассам для модели по длине, TF-IDF и GINE. Таблицы собраны для seed 42–46. Первая попытка для seed 44 завершилась ошибкой из-за опечатки в имени серии (`datacon_C_43_4`). Ниже приведён успешный вариант. [Сводка по пяти seed](../derived/datacon/datacon_C_seed42_46_summary.csv)

```powershell
python experiments/datacon_table.py --seed 42 --run-name datacon_full_metrics
43..46 | ForEach-Object { python experiments/datacon_table.py --seed $_ --run-name datacon_C_43_46 }
```

### Контроль униграмм на C

TF-IDF по отдельным именам API с расширенными метриками на seed 42–46. Использован тот же набор файлов и те же разбиения, что у сравнения трёх моделей. [Лог](../experiments/logs/datacon_unigrams_C_tfidf_ngram1.txt) · [Парная сводка](../derived/C_seed42_46_feature_comparison.csv)

```powershell
python experiments/baseline_tfidf.py --dataset datacon --protocols C --seeds 42 43 44 45 46 --blocks ngram1 --full-metrics --run-name datacon_unigrams_C
```

### Влияние служебных маркеров на C

TF-IDF по 1–3-граммам обучен с маркерами на raw-трассах тех же SHA-256, что и у контроля на clean. Разбиение C и состав строк для оценки по уникальным clean-трассам зафиксированы. Выполнен seed 42. [Лог](../experiments/logs/datacon_markers_C_tfidf.txt) · [Парная сводка](../derived/C_additional_checks_summary.csv)

```powershell
python experiments/baseline_tfidf.py --dataset datacon --protocols C --seeds 42 --blocks main --keep-datacon-markers --full-metrics --run-name datacon_markers_C
```

### Корпус с повторами API

Отдельная конвертация вне `EXPERIMENTS.csv`. В каждом классе взяты первые 5 000 размеченных XML по имени. Созданы `datacon_full.json`, `datacon_full_clean.json` и метаданные. Обе версии содержат по 10 000 трасс с сохранёнными повторными вызовами. Для всех записей сверены метки, длины и фильтрация, для 28 записей также проверен порядок вызовов по исходным XML. Подтверждена подготовка корпуса. [Конвертер](../experiments/convert_datacon_full.py)

```powershell
python experiments/convert_datacon_full.py --limit 5000
```

## Архив НИРС на MalBehavD-V1

Эти прогоны подтверждены архивными заметками и сводками. Команды используют прежние входы и выходы, часть весов и промежуточных файлов осталась в архиве запусков. [Журнал НИРС](<../0 - docs/experiments-log.md>) · [Сводки сравнений](<../0 - docs/model-comparison/>)

### Обучение базовой и улучшенной GINE

На исходном MalBehavD-V1 обучены базовая GINE e40 и улучшенные варианты e40 и e60. Для e40 использован seed 42, для e60 — seed 23. Сравнение base и upgrade e40 в архивной сводке проведено на тесте из 26 объектов. [Команды base](../my-GINE-model/COMMANDS.md) · [Команды upgrade](<../my-GINE-model upgrade 1/COMMANDS.md>)

```powershell
python my-GINE-model/train_gine.py --csv MalbehavD-V1-main/MalBehavD-V1-dataset.csv --dataset-format auto --include-unnamed-api-cols --epochs 40 --batch-size 64 --test-size 0.01 --val-size 0.1
python "my-GINE-model upgrade 1/train_gine.py" --csv MalBehavD-V1-main/MalBehavD-V1-dataset.csv --dataset-format auto --include-unnamed-api-cols --epochs 40 --batch-size 64 --device cpu --test-size 0.01 --val-size 0.1
python "my-GINE-model upgrade 1/train_gine.py" --csv MalBehavD-V1-main/MalBehavD-V1-dataset.csv --dataset-format auto --include-unnamed-api-cols --epochs 60 --batch-size 64 --lr 0.0005 --weight-decay 0.0003 --dropout 0.25 --undirected --add-skip-edges --select-metric mcc --threshold-grid 0.10:0.90:161 --test-size 0.1 --val-size 0.1 --seed 23 --device cpu
```

### Многократное разбиение в старой схеме

Архивный запуск базовой GINE с 900 обучающими строками на класс и оценкой на оставшихся строках, seed 42–46. Именно такую схему распределения строк позднее проверяли на утечку. [Запись НИРС](<../0 - docs/experiments-log.md#6-сплиты-по-модели>)

```powershell
python my-GINE-model/run_splits.py --csv MalBehavD-V1-main/MalBehavD-V1-dataset.csv --label-col labels --dataset-format auto --include-unnamed-api-cols --train-per-class 900 --num-runs 5 --base-seed 42 --device cpu --epochs 50 --batch-size 32 --lr 0.0005 --dropout 0.2
```

### TextGAN и Diffusion-LM

На MalBehavD-V1 обучены два генератора RelGAN для разных классов и условный Diffusion-LM с seed 101. Основные серии генерации дали по 5 000 синтетических трасс на класс для TextGAN и по 1 500 для Diffusion-LM. В карте TextGAN также указан ранний прогон по 200 трасс на класс. Полные строки подготовки, обучения, генерации и экспорта с параметрами и путями чекпоинтов сохранены в картах запусков. [TextGAN](../TextGAN-PyTorch-master/COMMANDS.md) · [Diffusion-LM](../Diffusion-LM-main/COMMANDS.md)

Команды обучения RelGAN из `TextGAN-PyTorch-master/run`:

```powershell
python run_relgan.py 0 0
python run_relgan.py 1 0
```

Команды основной генерации из `TextGAN-PyTorch-master`:

```powershell
python tools/generate_relgan_samples.py --dataset MalbehavD-V1_goodware --checkpoint save/20260412/MalbehavD-V1_goodware/relgan_vanilla_dt-Ra_lt-rsgan_mt-ra_et-Ra_sl153_temp40_lfd0.0_T0412_1811_20/models/gen_ADV_best.pt --output_txt generated/goodware_5000.txt --num_samples 5000 --batch_size 32
python tools/generate_relgan_samples.py --dataset MalbehavD-V1_malware --checkpoint save/20260412/MalbehavD-V1_malware/relgan_vanilla_dt-Ra_lt-rsgan_mt-ra_et-Ra_sl175_temp40_lfd0.0_T0412_2011_17/models/gen_ADV_best.pt --output_txt generated/malware_5000.txt --num_samples 5000 --batch_size 32
```

Команда обучения Diffusion-LM из `Diffusion-LM-main/improved-diffusion` в CMD. Значение `APP` включает пути train, val и test и приведено в [карте Diffusion-LM](../Diffusion-LM-main/COMMANDS.md#обучение).

```bat
python scripts/run_train.py --experiment random --model_arch transformer --modality malbehav --noise_schedule sqrt --weight_decay 0.01 --image_size 13 --bsz 16 --hidden_size 64 --in_channel 16 --m 3 --k 32 --lr_anneal_steps 20000 --lr 5e-5 --diff_steps 1500 --save_interval 500 --eval_interval 100 --eval_num_batches 8 --padding_mode pad --seed 101 --dropout 0.2 --notes malbehav_full_balanced_v1 --app "%APP%"
```

Генерация обоих классов и экспорт объединённой выборки из того же каталога:

```powershell
python scripts/generate_malbehav_by_label.py --model_path runs/models/malbehav_full_balanced_v1_trf_ic16_bs16_s101_20260502-202533/best_model.pt --target_label both --num_samples 1500 --samples_per_round 64 --batch_size 32 --top_p 0.85 --max_rounds 80 --out_dir runs/generation_outputs/malbehav_best_20260505
python scripts/malbehav_samples_to_csv.py --input_txt runs/generation_outputs/malbehav_best_20260505/merge_malbehav_1500_20260506_223237.txt --output_csv runs/generation_outputs/malbehav_best_20260505/malbehav_generated_1500.csv --drop_special_tokens yes --with_sha256_column yes
```

### Оценка синтетических трасс

Проверки качества генерации сравнивают синтетические и исходные трассы MalBehavD-V1, seed 42–46. В отдельных запусках обученные base, upgrade e40 и upgrade e60 классифицировали синтетику TextGAN и Diffusion-LM. Результаты относятся к синтетическим входам. [Архивные сравнения](<../0 - docs/model-comparison/>) · [Команды base](../my-GINE-model/COMMANDS.md) · [Команды upgrade](<../my-GINE-model upgrade 1/COMMANDS.md>)

```powershell
python my-GINE-model/generation_quality_checks.py --real-csv MalbehavD-V1-main/MalBehavD-V1-dataset.csv --synthetic-csv MalbehavD-V1-main/MalBehavD-V1-generated-5000x2.csv --include-unnamed-api-cols --seeds 42,43,44,45,46
python my-GINE-model/generation_quality_checks.py --real-csv MalbehavD-V1-main/MalBehavD-V1-dataset.csv --synthetic-csv Diffusion-LM-main/improved-diffusion/runs/generation_outputs/malbehav_best_20260505/malbehav_generated_1500.csv --include-unnamed-api-cols --seeds 42,43,44,45,46
```

Для каждой пары «модель × синтетический корпус» запускался `predict_gine.py`. Приведённые команды повторяются для двух значений `$syntheticCsv`. У upgrade e60 дополнительно включались `--undirected --add-skip-edges`.

```powershell
$baseWeights = "my-GINE-model/runs/models/g_h128l3_b64e40_lr0p001_s42_270b5a10_be22_vf964.pt"
$upgrade40 = "my-GINE-model upgrade 1/runs/models/g_h128l3_b64e40_lr0p001_s42_270b5a10_be14_vf968.pt"
$upgrade60 = "my-GINE-model upgrade 1/runs/models/g_h128l3_b64e60_lr0p0005_s23_40b0098e_be32_vf931.pt"
$textgan = "MalbehavD-V1-main/MalBehavD-V1-generated-5000x2.csv"
$diffusion = "Diffusion-LM-main/improved-diffusion/runs/generation_outputs/malbehav_best_20260505/malbehav_generated_1500.csv"
foreach ($syntheticCsv in $textgan, $diffusion) {
python my-GINE-model/predict_gine.py --model-path $baseWeights --vocab-path my-GINE-model/runs/vocab/api_vocab.json --input-csv $syntheticCsv --dataset-format auto --include-unnamed-api-cols --label-col labels
python "my-GINE-model upgrade 1/predict_gine.py" --model-path $upgrade40 --vocab-path "my-GINE-model upgrade 1/runs/vocab/api_vocab.json" --input-csv $syntheticCsv --dataset-format auto --include-unnamed-api-cols --label-col labels --device cpu
python "my-GINE-model upgrade 1/predict_gine.py" --model-path $upgrade60 --vocab-path "my-GINE-model upgrade 1/runs/vocab/api_vocab.json" --input-csv $syntheticCsv --dataset-format auto --include-unnamed-api-cols --label-col labels --device cpu --undirected --add-skip-edges
}
```

## Служебный запуск

Четыре записи `collect_env.py` фиксируют версии Python и зависимостей и обновляют карту скриптов. Seed не используется. [Окружение](../ENVIRONMENT.md)

```powershell
python experiments/collect_env.py
```
