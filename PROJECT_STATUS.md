# Состояние на 14 декабря 2026

## Этап 1

В каталоге уже были Git 2.51.0.windows.1 с пустой веткой main и рабочая
.venv с Python 3.11.9. Окружение сохранено. Созданы пакет app, тест окружения,
pyproject.toml, исключения Git и документация. Рабочих модулей ещё нет.

Проверки из README прошли. unittest выполнил один тест версии, изоляции,
импорта и чтения TOML. pip check не обнаружил конфликтов. git check-ignore
подтвердил исключения для .venv, .env, workspace, models, logs, MP4, WAV,
SQLite WAL и PT. На момент подготовки первого коммита origin отсутствовал.
Проверка публикации — сравнить git rev-parse HEAD и git ls-remote origin refs/heads/main.

## Исходные сведения пользователя

ASUS TUF Gaming A15 FA507NV, Ryzen 5 7535HS, RTX 4060 Laptop 8 ГБ, RAM 16 ГБ,
Windows, драйвер 610.88, FFmpeg 9.1 Full Build, FFprobe, Resolve Studio 21.2.1.7.
На этом этапе оборудование, CUDA, cuDNN, CTranslate2 и PyTorch не проверялись.

В проекте AI Highlights Test ранее проверены подключение к Resolve, чтение
Media Pool, создание AI_Highlights_Cut_Test, трёх отрезков по 10 секунд и
цветных маркеров. Сохранность и синхронизация четырёх дорожек требуют проверки.

Локальная документация API — README.md, CHANGELOG.md, DaVinciResolveScript.pyi,
Examples и Modules в каталоге RESOLVE_SCRIPT_API. Настройка сеанса CMD для будущих тестов

```cmd
set "RESOLVE_SCRIPT_API=C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"
set "RESOLVE_SCRIPT_LIB=C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll"
set "PYTHONPATH=%RESOLVE_SCRIPT_API%\Modules;%PYTHONPATH%"
```

По решению владельца PrussovDanil/AI-Highlights остаётся публичным.
Первый коммит c45bc04 подтверждён на origin/main.

## Этап 2. Базовая диагностика Windows

Команды диагностики и тестов приведены в README. Модуль app.diagnostics
выполнил все шесть проверок на ноутбуке. CPU и число логических процессоров,
объём видимой памяти и свободное место сверены с CIM и Get-PSDrive.
Драйвер и объём VRAM совпали с прямым вызовом nvidia-smi.
FFmpeg и FFprobe сообщили версию 9.1-full_build-www.gyan.dev.
При указании несуществующего каталога получен JSON с ошибкой Disk и кодом 1,
остальные проверки выполнены. Прошли 6 тестов unittest, pip check без конфликтов.

## Этап 2. Проверка GPU на RTX 4060 Laptop, Windows x64, Python 3.11.9

Проверенные команды из корня проекта в CMD

```cmd
.venv\Scripts\python.exe -m app.gpu_check
.venv\Scripts\python.exe -m app.gpu_check --model models\tiny
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m pip check
```

Разовые численные проверки через ctypes на устройстве 0

- CUDA Driver API 13.3, драйвер 610.88. Ядро PTX вычислило 37² = 1369.
- cuDNN 9.29.0.40 масштабировала [2, -3] в [8, -12].
- cuBLAS 12.9.2.10 вычислила скалярное произведение результата на себя, 208.

В комплекте CTranslate2 не хватало cudnn_graph64_9.dll. Установлены пакеты NVIDIA
для CUDA 12 в .venv, версии сохранены в requirements-gpu.txt.
Повторяемый тест с моделью проверил CTranslate2 4.9.3 на синтетических признаках.
Результат энкодера tiny имеет размер (1, 1500, 384), конечные значения и ненулевой
разброс. Статистику считаем в FP32 во избежание переполнения при суммировании FP16.
Faster Whisper 1.2.1 завершил обработку тона 440 Гц на CUDA FP16.
Прошли 9 тестов unittest и pip check. Модель хранится только локально.

PyTorch не устанавливался. Не проверены качество речи, длинные записи и декодирование
исходных видео.

## Этап 3. Конфигурация и логирование

Команды проверки из корня в CMD

```cmd
.venv\Scripts\python.exe -X utf8 -m app.check_config
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m pip check
```

Локальный config.yaml создан из config.example.yaml. Проверка показала A1 для
микрофона, A2 для Discord, A3 для игры, A4 без анализа, tiny на cuda:0 с FP16
и двумя потоками CPU. Настройки предназначены для будущего конвейера.
Проверены все 24 перестановки дорожек, ошибки YAML, приоритет окружения,
отсутствие тестовых секретов в выводе и JSONL, ошибка создания журнала.
PyYAML 6.0.4 уже установлен с GPU-зависимостями. Ключи провайдеров не проверялись
через сеть.

## Этап 4. Чтение Media Pool

Вызовы сверены с установленными README.md и DaVinciResolveScript.pyi.
Проверка в обычном сеансе Windows через CMD

```cmd
.venv\Scripts\python.exe -X utf8 -m app.resolve --json
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m pip check
```

Resolve Studio 21.2.1.7 вернул 12 объектов в корневой папке тестового проекта.
Все пять видео доступны, два отдельных MP3 отсутствуют по сохранённым путям,
три титра и два таймлайна не имеют файлового пути. Вложенные папки, отсутствие
проекта и тайм-аут проверены на имитациях. Всего 21 тест, pip check без конфликтов.
В изолированном сеансе подключение к работающему Resolve не установилось.

Разовая проверка FFprobe для пяти видео показала H.264 с avg_frame_rate 60/1
и четыре стереопотока AAC 48 кГц с индексами 1–4. Начальный PTS всех потоков
равен нулю. Это не подтверждает отсутствие дрейфа и фактическое назначение ролей.
Проект и файлы не изменялись.

## Этап 5. Выбор ящика и метаданные FFprobe

Команды из корня проекта в CMD

```cmd
.venv\Scripts\python.exe -X utf8 -m app.check_config
.venv\Scripts\python.exe -X utf8 -m app.media --save
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe -m pip check
```

После переноса записей в footage программа выбрала пять видео только из этого
ящика. Локальный отчёт сохранён в workspace. У всех записей H.264 1920×1080,
avg_frame_rate и r_frame_rate 60/1, time_base 1/15360. Глобальные индексы
аудио 1–4, четыре стереопотока AAC 48 кГц, time_base 1/48000.
Начальные PTS равны нулю. В каждой записи все четыре аудиопотока заканчиваются
одновременно, по метаданным на 672–1376 отсчётов раньше видео (14–28,667 мс).
Коррекция не применялась. Назначение ролей взято из конфигурации.

Проверены 35 тестов и pip check. На имитациях проверены вложенные ящики,
неоднозначные имена, отсутствие нужного ящика, смещения и пропущенные потоки.

## Этап 6. Извлечение аудио

В CMD из корня проекта использованы команды (REPORT указывает на локальный
отчёт этапа 5, номер 3 относится только к этому отчёту)

```cmd
.venv\Scripts\python.exe -X utf8 -m app.audio "%REPORT%" --source 3
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe -m pip check
```

На одной записи длительностью около 2 ч 7 мин извлечены A1–A3. На каждую
приходится 12 частей по 600 с и последняя 415,338 с, всего 121 845 408 отсчётов
при 16 кГц. Отдельный вызов verify_pcm подтвердил SHA-256 всех трёх дорожек
относительно непрерывного декодирования. Локальная карта с хешами сохранена
как verified.json рядом с manifest.json. Для новых запусков флаг --verify
добавляет хеши сразу в manifest.json. На синтетическом MP4 проверены
переназначение ролей, неполная часть, обнаружение изменения WAV.

Для этой записи отдельно проверено по 356 970 пакетов AAC на A1, A2 и A3.
При 48 кГц первый PTS −1024, начало потока по метаданным 0, конец пакетов
на 32 отсчёта позже объявленной границы. Пропусков и перекрытий нет.
Проверка всех пакетных PTS не входит в --verify. Карта рассчитана для
непрерывных потоков. Синхронность событий с изображением, реальные роли по
содержимому, A4 и остальные записи на этом этапе не проверялись.

## Этап 7. Распознавание на коротких фрагментах

В CMD из корня проекта, MANIFEST указывает на verified.json из этапа 6

```cmd
.venv\Scripts\python.exe -X utf8 -m app.speech "%MANIFEST%" --start 1170 --seconds 60 --model tiny
.venv\Scripts\python.exe -X utf8 -m app.speech "%MANIFEST%" --start 1170 --seconds 60 --model small
.venv\Scripts\python.exe -X utf8 -m app.speech "%MANIFEST%" --start 1770 --seconds 60 --model small
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe -m pip check
```

Faster Whisper 1.2.1, Silero VAD v6, CUDA FP16. На первой минуте найдено 9
интервалов VAD на A1 и 5 на A2. Есть одновременная речь и реплики через
стыки WAV на 1200 с (A1) и 1800 с (A2, второе окно). Названия ролей заданы
в настройках, личность говорящих не проверялась. На тишине 3 с VAD не нашёл речи.

После ограничения повторов один замер декодирования двух дорожек первой минуты
дал 1,31 с для Tiny и 3,08 с для Small без загрузки и VAD. Максимумы общей
занятой VRAM по выборкам nvidia-smi — 3134 и 3601 МиБ соответственно.
Контрольная синтетическая речь Windows Irina, 36 слов, совпала для обеих моделей
после нормализации регистра, пунктуации и е/ё. На игровой записи встречаются
ошибки и повторы, эталонной разметки нет. Модели запускались последовательно.
Настройки по умолчанию не менялись. Для многочасовой обработки ещё нужна
сборка соседних окон без дублей. Далее по плану — смех и игровые звуковые события.
