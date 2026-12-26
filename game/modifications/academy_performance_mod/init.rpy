init 999 python hide:
    import importlib.util
    import json
    import os

    def start_performance():
        # initial_mod использует имя папки как переменную store.
        # Имя academy_performance уже занято модулем настроек игры.
        name = "academy_performance_mod"
        filename, _line = renpy.get_filename_line()
        if os.path.basename(os.path.dirname(filename)) != name or name in mods_active:
            return
        folder = os.path.join(config.gamedir, "modifications", name)
        # В мобильной сборке файлы мода могут находиться в архиве Ren'Py.
        path = os.path.join(folder, "live.py")
        local = os.path.isfile(path) and os.path.isfile(os.path.join(folder, "info.json"))
        if local:
            with open(os.path.join(folder, "info.json"), encoding="utf-8") as source:
                info = json.load(source)
        else:
            with renpy.loader.load("modifications/" + name + "/info.json", tl=False) as source:
                info = json.loads(source.read().decode("utf-8"))
        lang = "eng" if _preferences.language else "ru"
        initial_mod(info["name"], info["version"], info["description"][lang], info["url"])

        if config.version not in ("0.983", "0.984"):
            renpy.write_log("Academy Performance: this build requires 0.983 or 0.984")
            return

        if local and config.version == "0.983":
            # В 0.983 initial_mod записывает пару (файл, строка), а штатная
            # команда удаления ожидает строку относительно своей базовой папки.
            base = config.searchpath[0].replace("/game", "")
            entry = os.path.relpath(os.path.join(folder, "init.rpy"), base)
            renpy.store.academy_performance_mod["path_to_mode"] = "/" + entry.replace("\\", "/")

        legacy = os.path.join(config.gamedir, "academy_performance")
        if any(os.path.isfile(os.path.join(legacy, f)) for f in ("init.rpy", "init.rpyc")):
            renpy.write_log("Academy Performance: legacy game/academy_performance detected")
            return
        enabled = get_mod_state(name) == "enabled"
        if os.environ.get("ACADEMY_NPC_DISABLE") == "1":
            renpy.write_log("Academy Performance: disabled by environment")
            return
        if getattr(renpy.store._rnpc_routine_tick_changed_steps, "_ap_installed", False):
            return

        # При выключенном моде доступен только переключатель. Пакет
        # импортируется при первом включении через штатный менеджер.
        if local:
            spec = importlib.util.spec_from_file_location("academy_performance_live", path)
            live = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(live)
        else:
            live = importlib.import_module("modifications." + name + ".live")
        live.connect(renpy, folder, enabled)

    try:
        start_performance()
    except Exception as exc:
        renpy.write_log("Academy Performance: initialization failed " + repr(exc))
