"""Validate an archive and its installation without a native architecture."""
import ast
import json
from pathlib import Path
import sys
import tempfile
from contextlib import contextmanager
from zipfile import ZipFile

sys.path.insert(0, str(Path("game/python-packages").resolve()))
from academy_online.mods import package, workshop_install

root = Path(__file__).resolve().parents[2]
folder = "academy_performance_mod"
base = Path("game/modifications") / folder
version = json.loads((root / base / "info.json").read_text(encoding="utf-8"))["version"]
path = root / "dist" / ("Academy_Performance_" + version + "_Python.zip")


@contextmanager
def no_native_arch():
    original = package.windows_arch
    package.windows_arch = lambda: None
    try:
        yield
    finally:
        package.windows_arch = original


def check():
    with tempfile.TemporaryDirectory() as temp, no_native_arch():
        game = Path(temp, "game")
        game.mkdir()
        info = workshop_install.inspect_zip(str(game), str(path))
        assert not info["has_dll"] and not info["dlls"] and info["folder"] == folder
        assert workshop_install.install_zip(str(game), str(path), info) == (True, folder)
        assert workshop_install.inspect_zip(str(game), str(path))["updating"]
        with ZipFile(path) as archive:
            assert archive.testzip() is None
            expected = {p.relative_to(root).as_posix() for p in (root / base).rglob("*.py")}
            expected.update((base / name).as_posix() for name in ("info.json", "init.rpy"))
            assert set(archive.namelist()) == expected
            for name in expected:
                data = archive.read(name)
                assert data == (root / name).read_bytes() == (Path(temp) / name).read_bytes()
                if name.endswith(".py"):
                    tree = ast.parse(data)
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            assert all(alias.name not in ("ctypes", "cffi", "win32api") for alias in node.names)
                        elif isinstance(node, ast.ImportFrom):
                            assert node.module not in ("ctypes", "cffi", "win32api")
        print(version, len(expected), "files verified, manager accepted without native architecture")


if __name__ == "__main__":
    check()
