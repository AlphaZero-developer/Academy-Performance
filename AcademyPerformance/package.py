"""Сборка локального мода и архива для формы публикации мастерской."""

import json
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
MOD = PROJECT.parent / "game/modifications/academy_performance_mod"
ARCHIVE = PROJECT / "Academy-Performance-win64.zip"


def _write_archive(target, prefix, files):
	tmp = target.with_suffix(".zip.tmp")
	with zipfile.ZipFile(tmp, "w") as archive:
		for name, path in sorted(files.items()):
			if path.is_symlink() or not path.is_file():
				raise ValueError(f"Invalid source: {path}")
			entry = zipfile.ZipInfo(f"{prefix}/{name}")
			archive.writestr(entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)

	with zipfile.ZipFile(tmp) as archive:
		names = {name.casefold() for name in archive.namelist()}
		if archive.testzip() is not None or len(names) != len(files):
			raise ValueError("Invalid archive")
		if tmp.stat().st_size > 32 << 20 or sum(i.file_size for i in archive.infolist()) > 128 << 20:
			raise ValueError("Workshop size limit exceeded")
	tmp.replace(target)
	print(len(files), "files", target)


def build():
	"""Собирает оба ZIP из одних исходников. При нарушении формата прерывает сборку."""
	files = {"info.json": MOD / "info.json", "init.rpy": MOD / "init.rpy"}
	for folder in (MOD, MOD / "bridge", MOD / "hooks", MOD / "pipeline"):
		for path in folder.glob("*.py"):
			files[path.relative_to(MOD).as_posix()] = path
	files["academy_performance.dll"] = PROJECT / "target/release/academy_performance.dll"
	files["ThirdPartyNotices.txt"] = PROJECT / "ThirdPartyNotices.txt"
	files["README.md"] = PROJECT.parent / "README.md"
	info = json.loads(files["info.json"].read_text(encoding="utf-8"))
	if not all((MOD / part).is_file() for part in (
		"live.py", "ap_npc.py", "bridge/library.py", "hooks/events.py", "hooks/event_roster.py",
		"hooks/window.py", "hooks/interface.py", "hooks/attributes.py", "hooks/sprites.py",
		"hooks/dialogue.py", "hooks/software.py", "hooks/serialization.py", "hooks/history_columns.py",
		"hooks/choice.py", "hooks/motion.py", "hooks/sleep.py", "hooks/assets.py", "hooks/history.py",
		"hooks/history_candidates.py", "hooks/history_updates.py", "hooks/history_fields.py",
		"hooks/purge.py", "hooks/frozen.py", "hooks/save_frames.py",
		"hooks/snapshot.py", "hooks/reachability.py", "pipeline/ordered.py"
	)):
		raise FileNotFoundError("Incomplete mod sources")
	if any(name.endswith("_ren.py") for name in files) or len(files) + 6 > 1024:
		raise ValueError("Unsupported workshop layout")
	if not files["init.rpy"].read_bytes().strip():
		raise ValueError("Empty init.rpy")
	workshop = PROJECT / f"Academy-Performance-{info['version']}-workshop.zip"
	_write_archive(ARCHIVE, MOD.name, files)
	_write_archive(workshop, f"game/modifications/{MOD.name}", files)


if __name__ == "__main__":
	build()
