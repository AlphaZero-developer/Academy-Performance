"""Сборка локального мода для распаковки в game/modifications."""

import json
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
MOD = PROJECT.parent / "game/modifications/academy_performance_mod"
ARCHIVE = PROJECT / "Academy-Performance-win64.zip"


def build():
	files = {"info.json": MOD / "info.json", "init.rpy": MOD / "init.rpy"}
	for folder in (MOD, MOD / "bridge", MOD / "hooks", MOD / "pipeline"):
		for path in folder.glob("*.py"):
			files[path.relative_to(MOD).as_posix()] = path
	files["academy_performance.dll"] = PROJECT / "target/release/academy_performance.dll"
	files["ThirdPartyNotices.txt"] = PROJECT / "ThirdPartyNotices.txt"
	files["README.md"] = PROJECT.parent / "README.md"
	info = json.loads(files["info.json"].read_text(encoding="utf-8"))
	if not all((MOD / part).is_file() for part in (
		"live.py", "ap_npc.py", "bridge/library.py", "hooks/events.py",
		"hooks/window.py", "hooks/interface.py", "hooks/attributes.py", "hooks/sprites.py",
		"hooks/dialogue.py", "hooks/serialization.py", "hooks/history_columns.py",
		"hooks/choice.py", "hooks/motion.py", "hooks/sleep.py", "hooks/assets.py", "hooks/history.py",
		"hooks/history_candidates.py", "hooks/history_updates.py", "hooks/history_fields.py",
		"hooks/purge.py", "hooks/frozen.py", "hooks/save_frames.py",
		"hooks/snapshot.py", "hooks/reachability.py", "pipeline/ordered.py"
	)):
		raise FileNotFoundError("Incomplete mod sources")
	tmp = ARCHIVE.with_suffix(".zip.tmp")
	with zipfile.ZipFile(tmp, "w") as archive:
		for name, path in sorted(files.items()):
			entry = zipfile.ZipInfo(f"{MOD.name}/{name}")
			archive.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
	with zipfile.ZipFile(tmp) as archive:
		if archive.testzip() is not None or len(set(archive.namelist())) != len(files):
			raise ValueError("Invalid archive")
	tmp.replace(ARCHIVE)
	print(info["name"], info["version"], len(files), "files", ARCHIVE)


if __name__ == "__main__":
	build()
