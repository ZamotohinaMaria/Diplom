# Команды для JSON-корпусов DataCon

Все команды выполняются в PowerShell из корня проекта `Diplom`. Для анализа и обучения выбери один из четырёх JSON-файлов. Основной сценарий использует протокол C и seed 42–46.

## Конвертация XML

Каждая команда читает до 5 000 размеченных XML на класс и создаёт пару файлов с трассами и JSON с метаданными. Если комплект уже создан, переходи к аудиту.

```powershell
python experiments/convert_datacon_full.py --limit 5000
python experiments/convert_datacon_full.py --limit 5000 --zip
```

| Набор | Файл | Представление |
|---|---|---|
| `datacon_full` | `derived/datacon_full/datacon_full.json` | Все вызовы с повторами и маркерами |
| `datacon_full_clean` | `derived/datacon_full/datacon_full_clean.json` | С повторами, после удаления маркеров |
| `datacon_full_zip` | `derived/datacon_full_zip/datacon_full_zip.json` | С маркерами и схлопнутыми соседними повторами |
| `datacon_full_clean_zip` | `derived/datacon_full_zip/datacon_full_clean_zip.json` | После удаления маркеров и схлопывания соседних повторов |

## Аудит и описание

Аудит сохраняет хеши, статистику дублей и конфликтов в папку `audit_<имя набора>` рядом с каждым JSON. Описательный отчёт по длинам, группам трасс и словарю строится сразу для пары raw и clean в каждом каталоге.

```powershell
python experiments/audit_duplicates.py --data derived/datacon_full/datacon_full.json
python experiments/audit_duplicates.py --data derived/datacon_full/datacon_full_clean.json
python experiments/audit_duplicates.py --data derived/datacon_full_zip/datacon_full_zip.json
python experiments/audit_duplicates.py --data derived/datacon_full_zip/datacon_full_clean_zip.json

python experiments/describe_datacon.py --datacon-dir derived/datacon_full
python experiments/describe_datacon.py --datacon-dir derived/datacon_full_zip
```

## Подготовка выбранного набора

Оставь активной **одну** из четырёх строк выбора. Для другого корпуса поменяй `$sourceData` и повтори следующие блоки.

```powershell
$sourceData = "derived/datacon_full/datacon_full.json"
# $sourceData = "derived/datacon_full/datacon_full_clean.json"
# $sourceData = "derived/datacon_full_zip/datacon_full_zip.json"
# $sourceData = "derived/datacon_full_zip/datacon_full_clean_zip.json"
```

Фильтр исключает группы одинаковых трасс с разными метками. Разбиения C сохраняются отдельно для отфильтрованного файла, в каталоге `<имя>_no_conflicts_experiments/splits`. Скрипт проверяет отсутствие общих SHA-256 и точных трасс между train, val и test.

```powershell
$data = $sourceData -replace '\.json$', '_no_conflicts.json'
$resultsDir = Join-Path (Split-Path -Parent $data) ([System.IO.Path]::GetFileNameWithoutExtension($data) + "_experiments")
$seeds = 42..46
$runName = "datacon_full_metrics"

python experiments/filter_trace_conflicts.py --data $sourceData --out $data
python experiments/make_datacon_splits.py --data $data --base-seed 42 --num-runs 5
```

Если подготовка уже выполнена, достаточно выбрать `$sourceData` и задать переменные из блока выше. При парном сравнении представлений независимые разбиения из этого сценария могут давать разный состав теста. Для такого сравнения нужно общее разбиение с изоляцией точных трасс во всех сравниваемых представлениях.

## Три модели и таблицы результатов

Классификатор по длине запускается отдельно для каждого seed. TF-IDF и GINE принимают список seed за один вызов. Сводка пересчитывает метрики по сохранённым предсказаниям. Результаты всех трёх моделей записываются в `$resultsDir`.

```powershell
foreach ($seed in $seeds) {
    $splitFile = Join-Path $resultsDir "splits/C_seed$seed.json"
    python experiments/baseline_length.py --dataset datacon --data $data --split $splitFile --full-metrics
}

python experiments/baseline_tfidf.py --dataset datacon --data $data --protocols C --seeds $seeds --blocks main --full-metrics --run-name $runName
python experiments/run_gine_splits.py --dataset datacon --data $data --protocols C --seeds $seeds --device cpu --full-metrics --run-name $runName

foreach ($seed in $seeds) {
    python experiments/datacon_table.py --data $data --seed $seed --run-name $runName
}
```

TF-IDF и классификатор по длине используют всю трассу. GINE с настройками по умолчанию использует первые 400 вызовов. Другой предел задаётся флагом `--max-seq-len`.

## Дополнительные серии

**Контроль униграмм.** С теми же разбиениями TF-IDF использует только отдельные имена API.

```powershell
python experiments/baseline_tfidf.py --dataset datacon --data $data --protocols C --seeds $seeds --blocks ngram1 --full-metrics --run-name datacon_unigrams_C
```

**Служебные маркеры.** Для seed 42 используются те же SHA-256 и разбиение, что в очищенном наборе. Нужен отфильтрованный clean JSON из раздела подготовки, а `--raw-data` указывает на выгрузку той же конвертации с маркерами.

```powershell
python experiments/baseline_tfidf.py --dataset datacon --data derived/datacon_full/datacon_full_clean_no_conflicts.json --raw-data derived/datacon_full/datacon_full.json --protocols C --seeds 42 --blocks main --keep-datacon-markers --full-metrics --run-name datacon_markers_C
python experiments/baseline_tfidf.py --dataset datacon --data derived/datacon_full_zip/datacon_full_clean_zip_no_conflicts.json --raw-data derived/datacon_full_zip/datacon_full_zip.json --protocols C --seeds 42 --blocks main --keep-datacon-markers --full-metrics --run-name datacon_markers_C
```

**Межкорпусная оценка.** TF-IDF и GINE обучаются на train MalBehavD-V1 и проверяются на test выбранного DataCon после исключения пересечений. Оба разбиения C используют seed 42.

```powershell
python experiments/run_cross_dataset.py --target-data $data --source-seed 42 --target-seed 42 --device cpu
```
