// Run from the game directory with pyodide installed in NODE_PATH.
const { loadPyodide } = require("pyodide")
const fs = require("node:fs")
const path = require("node:path")

async function test() {
  const py = await loadPyodide()
  const root = path.resolve(__dirname, "../..")
  function transfer(source, dest) {
    py.FS.mkdirTree(path.posix.dirname(dest))
    py.FS.writeFile(dest, fs.readFileSync(source))
  }
  const base = "game/modifications/academy_performance_mod"
  for (const file of fs.readdirSync(path.join(root, base), {recursive: true})) {
    if (file.endsWith(".py") || file === "info.json" || file === "init.rpy") {
      transfer(path.join(root, base, file), "/" + base + "/" + file.split(path.sep).join("/"))
    }
  }
  transfer(path.join(__dirname, "portable.py"), "/AcademyPerformance/tests/portable.py")
  const ar = "game/python-packages/academy_npc_routines.py"
  transfer(ar, "/" + ar)
  py.FS.chdir("/")
  py.runPython(`
import sys, struct
print(sys.platform, struct.calcsize("P") * 8, sys.version)
__file__ = "/AcademyPerformance/tests/portable.py"
exec(compile(open(__file__).read().split('if __name__ == "__main__":')[0], __file__, 'exec'))
with contextlib.ExitStack() as stack:
    ap.schedule.install(ar, stack, RD)
    saves()
    check()
    assert ap.stats["advanced"] >= 9905
`)
}
test().catch(error => { console.error(error.message); process.exitCode = 1 })
