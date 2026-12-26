"""Build an installable archive with only portable source files."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "game/modifications/academy_performance_mod"


def package():
    info = json.loads((MOD / "info.json").read_text(encoding="utf-8"))
    target = ROOT / "dist" / ("Academy_Performance_" + info["version"] + "_Python.zip")
    target.parent.mkdir(exist_ok=True)
    files = sorted(MOD.rglob("*.py")) + [MOD / "init.rpy", MOD / "info.json"]
    with ZipFile(target, "w") as archive:
        for path in files:
            data = path.read_bytes()
            if path.suffix == ".py":
                compile(data, str(path), "exec")
            entry = ZipInfo(path.relative_to(ROOT).as_posix())
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    with ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise ValueError("archive integrity check failed")
    return target


def workshop(zip_path, rar):
    """Package the exact same file set for manual installation and the mod manager."""
    import shutil
    import subprocess
    from tempfile import TemporaryDirectory

    version = json.loads((MOD / "info.json").read_text(encoding="utf-8"))["version"]
    folder = ROOT / "releases" / version
    folder.mkdir(parents=True, exist_ok=True)
    name = f"Academy-Performance-{version}-workshop"
    with TemporaryDirectory(dir=ROOT / "dist") as temp, ZipFile(zip_path) as source:
        work = Path(temp)
        source.extractall(work)
        archive = work / (name + ".rar")

        def run(*args):
            subprocess.run([rar, *args], cwd=work, check=True)

        run("a", "-idq", "-r", "-m5", str(archive), "game")
        run("t", "-idq", str(archive))
        check = work / "check"
        check.mkdir()
        run("x", "-idq", str(archive), "check/")
        actual = {f.relative_to(check).as_posix(): f.read_bytes()
                  for f in check.rglob("*") if f.is_file()}
        if actual != {f: source.read(f) for f in source.namelist()}:
            raise ValueError("RAR contents differ from the workshop ZIP")
        shutil.copyfile(zip_path, folder / (name + ".zip"))
        shutil.copyfile(archive, folder / archive.name)
    return folder


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rar", help="Path to the RAR command-line archiver")
    args = parser.parse_args()
    output = package()
    print(output)
    if args.rar:
        print(workshop(output, args.rar))
