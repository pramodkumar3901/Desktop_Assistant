"""Give Blip its own Python, in Blip\\runtime, so it runs as Blip.exe and needs no Python
installed: `python tools\\make_runtime.py` (restart Blip afterwards to use the new one).
`--zip` makes installer\\Blip-windows.zip, Blip with its runtime (building the runtime
only if it's missing), for the single "Installer" release on GitHub (not in git). Remake
it only when Python changes: a copy from it updates itself to the latest release on its
first run. To publish it: gh release upload installer installer\\Blip-windows.zip --clobber

Blip.exe is an unchanged copy of Python's signed pythonw.exe (so Smart App Control still
trusts it), with only the parts of the standard library Blip can use (no site-packages,
tests or IDLE). Task Manager's Details tab shows it as Blip.exe; its Processes tab still
says "Python", since that name is inside the signed file. Run it with the Python you
want Blip to use (3.10 or later, with tkinter). runtime\\ is never in git or updates.
"""

import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RUNTIME = HERE / "runtime"
HOME = Path(sys.base_prefix)
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "__pycache__",
            "lib2to3", "pydoc_data"}
SKIP_DLLS = {"_test", "_ctypes_test", "_testcapi", "_testbuffer", "_testimportmultiple",
             "_testinternalcapi", "_testmultiphase", "_testsinglephase", "_testclinic",
             "_testlimitedcapi", "_testconsole", "xxlimited", "xxlimited_35"}


def ignore_lib(folder, names):
    return [n for n in names if n in SKIP_LIB or n.endswith((".pyc", ".pyo"))
            or (Path(folder).name == "tkinter" and n == "test")]


def ignore_dlls(_folder, names):
    return [n for n in names if Path(n).stem.split(".")[0] in SKIP_DLLS
            or n.endswith((".pdb", ".lib"))]


def build():
    if not (HOME / "pythonw.exe").exists() or not (HOME / "DLLs" / "_tkinter.pyd").exists():
        sys.exit(f"{HOME} isn't a full Windows Python with tkinter")
    # Built beside it, then swapped in, so a running Blip is never left half-deleted:
    # it keeps using the old copy (Windows lets the folder be renamed), which goes once
    # nothing has it open.
    new = RUNTIME.with_name("runtime.new")
    old = RUNTIME.with_name(f"runtime.old-{int(time.time())}")
    for leftover in [new, *HERE.glob("runtime.old*")]:
        shutil.rmtree(leftover, ignore_errors=True)
    new.mkdir()
    shutil.copy2(HOME / "pythonw.exe", new / "Blip.exe")
    for dll in HOME.glob("*.dll"):
        shutil.copy2(dll, new / dll.name)
    shutil.copytree(HOME / "DLLs", new / "DLLs", ignore=ignore_dlls)
    shutil.copytree(HOME / "Lib", new / "Lib", ignore=ignore_lib)
    shutil.copytree(HOME / "tcl", new / "tcl")
    # A ._pth file pins the search path: this runtime only, plus Blip's folder.
    dll = next(HOME.glob("python3?*.dll")).stem
    (new / f"{dll}._pth").write_text("Lib\nDLLs\n..\n", encoding="ascii")
    if RUNTIME.exists():
        try:
            RUNTIME.rename(old)
        except OSError:
            shutil.rmtree(new, ignore_errors=True)
            sys.exit("Something has runtime\\ open: stop Blip, then run this again.")
    new.rename(RUNTIME)
    shutil.rmtree(old, ignore_errors=True)
    size = sum(f.stat().st_size for f in RUNTIME.rglob("*") if f.is_file())
    print(f"Made {RUNTIME} ({size / 2**20:.0f} MB) from Python {sys.version.split()[0]}")


def zip_blip():
    """Blip's tracked files plus the runtime, ready to unzip and run anywhere."""
    files = subprocess.run(["git", "ls-files"], cwd=HERE, capture_output=True, text=True,
                           check=True).stdout.split("\n")
    files = [f for f in files if f and not f.startswith("installer/")]
    target = HERE / "installer" / "Blip-windows.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(HERE / name, f"Blip/{name}")
        for path in RUNTIME.rglob("*"):
            if path.is_file():
                z.write(path, f"Blip/{path.relative_to(HERE).as_posix()}")
    print(f"Made {target} ({target.stat().st_size / 2**20:.0f} MB)")


if __name__ == "__main__":
    if "--zip" not in sys.argv or not RUNTIME.exists():
        build()
    if "--zip" in sys.argv:
        zip_blip()
