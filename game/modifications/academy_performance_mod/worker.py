"""Child process with no Ren'Py store or save access."""
import hashlib
import importlib.util
import marshal
import os
import sys


def main():
    source, digest = sys.argv[1:]
    with open(source, "rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != digest:
            return
    spec = importlib.util.spec_from_file_location("academy_npc_routines", source)
    ar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ar)
    sys.path.insert(0, os.path.dirname(__file__))
    from ap_npc.hooks.schedule import install
    from ap_npc.batch import compute
    from contextlib import ExitStack
    cleanup = ExitStack()
    install(ar, cleanup)

    while True:
        header = sys.stdin.buffer.read(4)
        if not header:
            return
        header, keys = marshal.loads(sys.stdin.buffer.read(int.from_bytes(header, "little")))
        output = []
        for _, payload in keys:
            try:
                output.append(compute(ar, header, payload))
            except Exception:
                output.append(None)
        data = marshal.dumps(output)
        sys.stdout.buffer.write(len(data).to_bytes(4, "little") + data)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
