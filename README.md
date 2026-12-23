# Academy Performance 0.1.10

**Academy Life 0.983 · Windows x64** · [English](#english) · [Релизы / Releases](https://github.com/AlphaZero-developer/Academy-Performance/releases)

Мод сокращает паузу при автосохранении перед разговором и ускоряет подготовку спрайтов NPC. Сохраняет скорость появления текста и переходы. При наведении на знакомого обновляется только фон строки. Мод также ускоряет расчёт расписаний и выбор NPC для событий, улучшает отклик окна после Alt+Tab. Подходит для текущих сохранений. Rust уже собран в DLL.

**[Скачать мод для Windows x64](https://github.com/AlphaZero-developer/Academy-Performance/releases/latest/download/Academy-Performance-win64.zip)**

## Что нового в 0.1.10

Ускорены сон, подготовка истории NPC при автосохранении и загрузка графики при первом разговоре. Исправлен сбой программной отрисовки при переходах.

В тестах на 400 NPC по сравнению с 0.1.9 сон на 600 игровых минут сократился с 23,7–24,1 до 18,4–18,8 с. Медиана ожидания ввода при автосохранении снизилась с 818 до 619 мс. Пауза при вводе сохраняется. [Методика замеров](AcademyPerformance/DEVELOPMENT.md).

Для ручной установки скачайте обычную сборку win64. Архив workshop содержит тот же мод с путём от корня игры. Используйте один способ установки.

## Что нового в 0.1.9

Мод повторно использует подготовленные данные истории NPC и обновляет кадр во время подготовки автосохранения. В тесте на 400 NPC за семь сохранений максимальный интервал между показами кадров внутри сохранения составил 70,5 мс. Само сохранение занимало до 642 мс. Обработка ввода на это время приостанавливается.

Шкала сна и часы теперь показывают уже рассчитанные минуты. Длительность сна по-прежнему зависит от скорости симуляции.

## Производительность 0.1.8

В версии 0.1.8 мод запоминает порядок полей анкет NPC на время подготовки автосохранения. Встроенный менеджер модификаций позволяет включать и выключать мод прямо во время игры.

### Первый разговор в парке

| Сценарий | Запись автосохранения | Самый длинный интервал между кадрами | До первой реплики |
|---|---:|---:|---:|
| Новый мир, запуск 1 | 663,8 мс | 755,9 мс | 3,39 с |
| Новый мир, запуск 2 | 204,7 мс | 349,9 мс | 1,72 с |
| Тестовый мир с длинной историей, 400 NPC | 763,4 мс | 785,6 мс | 2,37 с |

Каждая строка — отдельный запуск School.exe 0.983 без прогрева, с 12 потоками и отключённым звуком. Время до первой реплики уже включает автосохранение. Результаты двух запусков в новом мире заметно различаются, поэтому по ним нельзя оценить выигрыш от кэша.

### Что ускорил кэш

На одних и тех же игровых данных сравнили обход объектов со штатным чтением полей и с кэшем. Медиана шести проходов снизилась с **16,87 до 12,50 мс** для корневых объектов и с **26,62 до 23,06 мс** для журнала отката.

[Методика, разбивка по этапам и проверка отката](AcademyPerformance/DEVELOPMENT.md#повторяющийся-порядок-полей-страниц)

<details>
<summary>Архив замеров 0.1.1 — расписания NPC и условия событий</summary>

В сохранении со 145 NPC мод сократил время пересчёта расписания при пропуске часа со 126 до 47 мс.

| Сценарий | Без мода | С модом | Ускорение |
|---|---:|---:|---:|
| Пересчёт расписания за 1 час, 145 NPC | 126 мс | 47 мс | **2,68×** |
| Проверка 57 условий событий, 483 NPC | 32,19 с | 2,10 с | **15,33×** |
| Пересчёт расписания за 1 час, 5 000 NPC (стресс-тест) | 6 390 мс | 615 мс | **10,39×** |

Замеры выполнены в `School.exe` версии 0.983 под Windows x64 на Intel Core i5-10400F. Для стресс-теста использовали искусственную популяцию.

В таблице указано время отдельных операций. Проверка 57 условий измерялась за всю серию. Полное время перехода между локациями также зависит от загрузки графики и игровых событий.

[Как проверяли условия событий и возврат в игру после Alt+Tab](AcademyPerformance/DEVELOPMENT.md#проверка-в-schoolexe)

</details>

## Установка

1. Закройте игру. Если раньше ставили мод в `game/academy_performance`, перенесите **всю старую папку** за пределы игры. Оставшийся `init.rpyc` тоже запускается.
2. Распакуйте `Academy-Performance-win64.zip` в **`game/modifications/`**. Проверьте путь относительно `School.exe` по схеме ниже.
3. Запустите игру, откройте «Модификации» и выберите **Academy Performance**. Если мод выключен, нажмите «Включить мод». Можно сразу играть.
4. В `log.txt` рядом с `School.exe` найдите `Academy Performance: active, Rayon threads=`. Если в журнале есть `legacy`, проверьте старую папку из шага 1.

```text
School.exe
game/
└── modifications/
    └── academy_performance_mod/
        ├── info.json
        ├── init.rpy
        ├── live.py
        ├── ap_npc.py
        ├── academy_performance.dll
        ├── bridge/
        ├── hooks/
        └── pipeline/
```

Это локальная сборка. В версии 0.983 онлайн-библиотека отклоняет DLL и файлы `.rpy`. Загружайте архив только из доверенного источника.

## Отключение и удаление

**Включение и отключение действуют сразу.** Нажмите «Выключить мод», чтобы вернуть штатную подготовку интерфейса, расчёт NPC и поведение окна. Можно продолжать игру с текущего места. Выбор сохраняется при загрузке сохранения и откате.

**Перед удалением через менеджер** выключите мод и перезапустите игру. После первого включения Windows удерживает DLL до выхода из игры. Затем выберите «Дополнительно» → «Удалить модификацию». Для ручного удаления закройте игру и удалите только `game/modifications/academy_performance_mod`. Сохранения и общие файлы менеджера оставьте на месте.

## English

**Academy Performance** reduces the autosave delay before dialogue and speeds up NPC sprite preparation. Text speed and transitions stay unchanged. Only the row background redraws when you hover over a contact. The mod also speeds up NPC scheduling and event selection and helps the game stay responsive after Alt+Tab. Existing saves work with the mod. The Rust DLL is included.

**[Download for Windows x64](https://github.com/AlphaZero-developer/Academy-Performance/releases/latest/download/Academy-Performance-win64.zip)**

### What's new in 0.1.10

Faster sleep, NPC history preparation during autosaves and graphics loading at the start of conversations. Fixed a software rendering crash during transitions.

With 400 test NPCs, sleeping for 600 in-game minutes took 18.4–18.8 s compared with 23.7–24.1 s in 0.1.9. Median input queue delay during autosave fell from 818 to 619 ms. Input still pauses during saves.

Use the win64 download for manual installation. The workshop archive contains the same files with paths relative to the game root. Use only one installation method.

### What's new in 0.1.9

The mod reuses prepared NPC history data and draws frames during autosave preparation. Across seven test saves with 400 NPCs, the longest gap between frames within the save operation was 70.5 ms. The full save took up to 642 ms. Input processing pauses until the save returns.

The sleep bar and clock now reflect minutes already simulated. Sleep duration still depends on simulation speed.

### Performance in 0.1.8

Version 0.1.8 caches the field order of NPC records during autosave preparation. You can also toggle the mod in the in-game mod manager while playing.

#### First conversation in the park

| Scenario | Autosave write | Longest frame interval | Time to first line |
|---|---:|---:|---:|
| New world, run 1 | 663.8 ms | 755.9 ms | 3.39 s |
| New world, run 2 | 204.7 ms | 349.9 ms | 1.72 s |
| Test world with a long history, 400 NPCs | 763.4 ms | 785.6 ms | 2.37 s |

Each row represents a separate cold start of School.exe 0.983 with 12 threads and audio disabled. Time to first line includes the autosave. The two new-world runs varied too much to estimate the cache’s effect on total dialogue latency.

#### Where the cache helped

On the same game data, switching from standard field reads to cached field order reduced median traversal time over six passes from **16.87 to 12.50 ms** for root objects and from **26.62 to 23.06 ms** for the rollback log.

[Methodology, timings by stage and rollback checks (Russian)](AcademyPerformance/DEVELOPMENT.md#повторяющийся-порядок-полей-страниц)

### Install

1. Close the game. If you previously installed the mod in `game/academy_performance`, move that entire folder outside the game directory. A leftover `init.rpyc` can still run.
2. Extract `Academy-Performance-win64.zip` into **`game/modifications/`**. Check that `game/modifications/academy_performance_mod/init.rpy` exists relative to `School.exe`.
3. Start the game, open the in-game mod manager and select **Academy Performance**. Enable it if necessary. You can play right away.
4. Look for `Academy Performance: active, Rayon threads=` in `log.txt` next to `School.exe`. If the log mentions `legacy`, check the old folder from step 1.

This is a local package. The 0.983 online library rejects DLLs and `.rpy` files. Only install archives from trusted sources.

### Disable or remove

**Enabling and disabling take effect immediately.** Disable the mod to restore the game's UI image preparation, NPC calculations and window behavior. You can continue playing. Loading a save or rolling back keeps your current setting.

**Before uninstalling through the manager**, disable the mod and restart the game. Once the mod has been enabled, Windows keeps the DLL locked until you exit. You can then delete the mod from its additional options. To uninstall manually, close the game and remove only `game/modifications/academy_performance_mod`. Keep your saves and the manager’s shared files.

[Исходники / Source](https://github.com/AlphaZero-developer/Academy-Performance) · [Сообщить о проблеме / Report an issue](https://github.com/AlphaZero-developer/Academy-Performance/issues)
