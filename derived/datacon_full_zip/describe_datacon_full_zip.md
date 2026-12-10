# DataCon 2019 Stage1: первичное описание

Входные файлы — `datacon_full_zip.json` и `datacon_full_clean_zip.json`. В clean удалены служебные маркеры. Метки: 0 = benign, 1 = malware.

## Сравнение с MalBehavD-V1

| датасет       |   строк | benign / malware   | уникальных трасс   | уникальных benign   | уникальных malware   |   строк с конфликтом меток | длина: медиана (min–max)   |   словарь API |
|:--------------|--------:|:-------------------|:-------------------|:--------------------|:---------------------|---------------------------:|:---------------------------|--------------:|
| MalBehavD-V1  |    2570 | 1285 / 1285        | 1601 (62.3%)       | 87.4%               | 37.3%                |                         12 | 37 (2–175)                 |           291 |
| DataCon raw   |   10000 | 5000 / 5000        | 7802 (78.0%)       | 60.8%               | 95.3%                |                          6 | 504 (5–8345)               |            90 |
| DataCon clean |   10000 | 5000 / 5000        | 7322 (73.2%)       | 57.6%               | 88.9%                |                         13 | 292 (1–7970)               |            78 |

## Длина последовательности

| вариант   | класс   |   строк |   min |   25% |   медиана |     75% |   max |   среднее |
|:----------|:--------|--------:|------:|------:|----------:|--------:|------:|----------:|
| raw       | benign  |    5000 |     5 |    30 |      78   |  315.25 |  7164 |     334.5 |
| raw       | malware |    5000 |     6 |   698 |    2233.5 | 3852    |  8345 |    2349.2 |
| clean     | benign  |    5000 |     1 |    25 |      57   |  284    |  6110 |     258.2 |
| clean     | malware |    5000 |     2 |   399 |    1225   | 2837.25 |  7970 |    1650.8 |

Выпало из clean (не осталось ни одного вызова после удаления служебных записей):
- нет

## Размеры групп одинаковых трасс

Группа — строки одного класса с одинаковой последовательностью.

| вариант   | размер группы   |   групп benign |   строк benign |   групп malware |   строк malware |
|:----------|:----------------|---------------:|---------------:|----------------:|----------------:|
| raw       | 1               |           2802 |           2802 |            4724 |            4724 |
| raw       | 2–5             |            184 |            495 |              32 |              82 |
| raw       | 6–20            |             35 |            328 |               8 |              98 |
| raw       | 21–100          |             13 |            586 |               2 |              96 |
| raw       | больше 100      |              4 |            789 |               0 |               0 |
| clean     | 1               |           2603 |           2603 |            4385 |            4385 |
| clean     | 2–5             |            221 |            603 |              45 |             113 |
| clean     | 6–20            |             36 |            364 |              11 |             151 |
| clean     | 21–100          |             15 |            641 |               5 |             198 |
| clean     | больше 100      |              4 |            789 |               1 |             153 |

## Крупнейшие конфликтующие трассы (одна трасса с метками обоих классов)

| вариант   |   строк |   benign |   malware |   длина | начало трассы                                                                     |
|:----------|--------:|---------:|----------:|--------:|:----------------------------------------------------------------------------------|
| raw       |       3 |        2 |         1 |      17 | AnalyzeStart → Fake_BeCreatedEx → TryToAnalyze → LoadLibraryExW …                 |
| raw       |       3 |        2 |         1 |      55 | AnalyzeStart → Fake_BeCreatedEx → TryToAnalyze → UnpackSelf …                     |
| clean     |       5 |        4 |         1 |       5 | LoadLibraryExW → NtQueryAttributesFile → LoadLibraryExW → NtQueryAttributesFile … |
| clean     |       3 |        2 |         1 |      48 | LoadLibraryExW → NtQueryAttributesFile → LoadLibraryExW → NtQueryAttributesFile … |
| clean     |       3 |        2 |         1 |      13 | LoadLibraryExW → NtQueryAttributesFile → LoadLibraryExW → NtQueryAttributesFile … |
| clean     |       2 |        1 |         1 |      15 | LoadLibraryExW → NtQueryAttributesFile → LoadLibraryExW → NtQueryAttributesFile … |

## Признаки отчёта, не связанные со смыслом поведения

ROC-AUC — насколько один признак сам по себе разделяет классы (0.5 — никак, 1.0 — идеально; больше 0.5 — у malware значения выше).

| признак     |   benign |   malware | что показано   |   ROC-AUC |
|:------------|---------:|----------:|:---------------|----------:|
| длина raw   |       78 |    2233.5 | медиана        |     0.893 |
| длина clean |       57 |    1225   | медиана        |     0.861 |

## Служебные записи песочницы (доля файлов класса)

| api                          |   share_benign |   share_malware |
|:-----------------------------|---------------:|----------------:|
| AnalyzeStart                 |         1      |          1      |
| Fake_BeCreatedEx             |         1      |          1      |
| TryToAnalyze                 |         1      |          1      |
| AnalyzeStop                  |         1      |          0.998  |
| Fake_DetectDebugger          |         0.7674 |          0.9558 |
| Fake_WritePEFile             |         0.186  |          0.8824 |
| TooManyBehavior              |         0.1442 |          0.767  |
| Fake_SetFileHiddenOrReadOnly |         0.0602 |          0.5258 |
| UnpackSelf                   |         0.2072 |          0.38   |
| Fake_TerminateRemoteProcess  |         0.1122 |          0.3318 |
| Fake_SetFileCreationTime     |         0.0986 |          0.2344 |
| Fake_BeInjected              |         0      |          0.1444 |

## 15 самых частых API (clean-словарь, доля файлов класса)

| api                     |   share_benign |   share_malware |   разница долей |   in_malbehavd |
|:------------------------|---------------:|----------------:|----------------:|---------------:|
| LoadLibraryExW          |         0.9996 |          0.9998 |           0     |              0 |
| NtQueryAttributesFile   |         0.9846 |          0.999  |           0.014 |              1 |
| NtReadFile              |         0.9562 |          0.9946 |           0.038 |              1 |
| NtCreateMutant          |         0.9006 |          0.9636 |           0.063 |              1 |
| NtTerminateProcess      |         0.891  |          0.9066 |           0.016 |              1 |
| NtSetValueKey           |         0.6064 |          0.9228 |           0.316 |              1 |
| NtWriteFile             |         0.5794 |          0.9252 |           0.346 |              1 |
| GetForegroundWindow     |         0.688  |          0.6776 |          -0.01  |              1 |
| NtCreateFile            |         0.5242 |          0.825  |           0.301 |              1 |
| GetComputerNameW        |         0.5272 |          0.8042 |           0.277 |              1 |
| DeleteFileW             |         0.4698 |          0.7502 |           0.28  |              1 |
| GetComputerNameExW      |         0.4896 |          0.6994 |           0.21  |              0 |
| CreateProcessInternalW  |         0.4142 |          0.7368 |           0.323 |              1 |
| NtAdjustPrivilegesToken |         0.4196 |          0.7016 |           0.282 |              0 |
| NtQueryDirectoryFile    |         0.4206 |          0.7002 |           0.28  |              1 |

## 10 API, которые чаще встречаются у malware

| api                    |   share_benign |   share_malware |   разница долей |   in_malbehavd |
|:-----------------------|---------------:|----------------:|----------------:|---------------:|
| CopyFileExW            |         0.102  |          0.648  |           0.546 |              1 |
| connect                |         0.1232 |          0.569  |           0.446 |              1 |
| Process32FirstW        |         0.06   |          0.5012 |           0.441 |              1 |
| WSASocketW             |         0.1954 |          0.6304 |           0.435 |              1 |
| AutoLogin              |         0.011  |          0.3896 |           0.379 |              0 |
| gethostbyname          |         0.0424 |          0.4164 |           0.374 |              1 |
| FindFirstFileExW       |         0.1822 |          0.544  |           0.362 |              1 |
| NtWriteFile            |         0.5794 |          0.9252 |           0.346 |              1 |
| CreateProcessInternalW |         0.4142 |          0.7368 |           0.323 |              1 |
| NtSetValueKey          |         0.6064 |          0.9228 |           0.316 |              1 |

## 10 API, которые чаще встречаются у benign

| api                       |   share_benign |   share_malware |   разница долей |   in_malbehavd |
|:--------------------------|---------------:|----------------:|----------------:|---------------:|
| NtSuspendThread           |         0.1152 |          0.024  |          -0.091 |              1 |
| NtQueryFullAttributesFile |         0.1068 |          0.0454 |          -0.061 |              1 |
| EnumServicesStatusExW     |         0.0376 |          0.0026 |          -0.035 |              0 |
| NtSetContextThread        |         0.0776 |          0.043  |          -0.035 |              1 |
| CryptExportKey            |         0.0188 |          0.0028 |          -0.016 |              1 |
| WSASend                   |         0.0192 |          0.0038 |          -0.015 |              1 |
| recv                      |         0.059  |          0.0466 |          -0.012 |              1 |
| Thread32First             |         0.111  |          0.099  |          -0.012 |              1 |
| GetForegroundWindow       |         0.688  |          0.6776 |          -0.01  |              1 |
| GetProcessAffinityMask    |         0.0092 |          0.0012 |          -0.008 |              0 |

## Словарь: где встречаются API (без служебных)

| где встречается     |   API |
|:--------------------|------:|
| только в malware    |     7 |
| только в benign     |     1 |
| в обоих классах     |    70 |
| есть в MalBehavD-V1 |    53 |
| нет в MalBehavD-V1  |    25 |

API DataCon, которых нет в MalBehavD-V1: AutoLogin, DeleteService, EnumServicesStatusExW, GetComputerNameExW, GetProcessAffinityMask, KeBugCheck2, KiGeneralProtectionFault, KiTrap0D, LoadLibraryExW, Login, NtAdjustPrivilegesToken, NtCreateThread, NtDeleteFile, NtSetSystemInformation, NtSetSystemTime, NtWriteVirtualMemory, PowerOn, SendARP, StrangeBehavior, VMDetect, WMIConnectServer, WMICreateInstanceEnum, WMIExecQuery, WSARecvFrom, WSASendTo
