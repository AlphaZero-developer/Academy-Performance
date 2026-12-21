# Academy Performance 0.1.8

**Academy Life 0.983 · Windows x64** · [English](#english) · [Релизы / Releases](https://github.com/AlphaZero-developer/Academy-Performance/releases)

Мод сокращает паузу при автосохранении перед разговором и ускоряет подготовку спрайтов NPC. Сохраняет скорость появления текста и переходы. При наведении на знакомого обновляется только фон строки. Мод также ускоряет расчёт расписаний и выбор NPC для событий, улучшает отклик окна после Alt+Tab. Подходит для текущих сохранений. Rust уже собран в DLL.

**[Скачать мод для Windows x64](https://github.com/AlphaZero-developer/Academy-Performance/releases/latest/download/Academy-Performance-win64.zip)**

## Производительность в версии 0.1.1

В сохранении со 145 NPC мод сократил время пересчёта расписания при пропуске часа со 126 до 47 мс.

| Сценарий | Без мода | С модом | Ускорение |
|---|---:|---:|---:|
| Пересчёт расписания за 1 час, 145 NPC | 126 мс | 47 мс | **2,68×** |
| Проверка 57 условий событий, 483 NPC | 32,19 с | 2,10 с | **15,33×** |
| Пересчёт расписания за 1 час, 5 000 NPC (стресс-тест) | 6 390 мс | 615 мс | **10,39×** |

Замеры выполнены в `School.exe` версии 0.983 под Windows x64 на Intel Core i5-10400F. Для стресс-теста использовали искусственную популяцию.

В таблице указано время отдельных операций. Проверка 57 условий измерялась за всю серию. Полное время перехода между локациями также зависит от загрузки графики и игровых событий.

[Как проверяли условия событий и возврат в игру после Alt+Tab](AcademyPerformance/DEVELOPMENT.md#проверка-в-schoolexe)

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
