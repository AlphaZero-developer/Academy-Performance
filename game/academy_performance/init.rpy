init 999 python hide:
    import os
    import sys
    import importlib.util

    try:
        folder = os.path.join(config.gamedir, "academy_performance")
        spec = importlib.util.spec_from_file_location("ap_npc", os.path.join(folder, "ap_npc.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules["ap_npc"] = module
        spec.loader.exec_module(module)
        if module.install(renpy.store, folder, log=renpy.log):
            from ap_npc.hooks import events, window
            events.install(renpy.store, renpy)
            window.install(renpy)
    except Exception as exc:
        renpy.log("Academy Performance: Python fallback " + repr(exc))
