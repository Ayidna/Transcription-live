"""The .exe you double-click to start cours-live.

    python launcher.py --build

builds `cours-live.exe` next to this file, with the path of the Python that
built it baked in.

The .exe is a starter, not a copy of the program: a few hundred kilobytes that
open app.py with that Python, with no console window behind them. A genuinely
standalone build would have to carry torch, CTranslate2 and the CUDA DLLs —
five to seven gigabytes — and would have to be rebuilt after every change, so
this stays a launcher and the program stays the source files beside it.

If Python is ever reinstalled elsewhere, rebuild the .exe, drop a `python.txt`
next to it holding the new pythonw.exe path, or set COURS_LIVE_PYTHON.
"""
from __future__ import annotations

import os
import subprocess
import sys

# Rewritten by --build with the absolute path of the building interpreter.
BAKED_PYTHON = ""


def app_name(root: str) -> str:
    """The programme is named after its folder.

    A stable copy and a beta copy sit side by side on this desktop, so two
    files both called cours-live.exe would be indistinguishable in the one
    place it matters: the moment of launching one. Deriving the name means
    the two copies never disagree and a merge never conflicts over it.
    """
    return os.path.basename(os.path.abspath(root)) or "cours-live"


def here() -> str:
    """The folder the launcher lives in, frozen or not."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def find_python(root: str) -> str:
    """pythonw.exe, so no console window flashes up behind the app."""
    from shutil import which

    candidates = [
        os.environ.get("COURS_LIVE_PYTHON", ""),
        _read(os.path.join(root, "python.txt")),
        BAKED_PYTHON,
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return which("pythonw") or which("python") or "python"


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def fail(message: str) -> int:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("cours-live", message)
        root.destroy()
    except Exception:
        print(message)
    return 1


# PyInstaller points these at the unpacked bundle for its own interpreter.
# The real Python inherits them and then cannot find its own files: with
# TCL_LIBRARY still aimed at _MEI.../_tcl_data, Tk dies on startup with
# "Can't find a usable init.tcl", and the app vanished without a word.
BUNDLE_VARS = (
    "TCL_LIBRARY", "TK_LIBRARY", "TKPATH", "PYTHONHOME", "PYTHONPATH",
    "_MEIPASS2", "MATPLOTLIBDATA", "SSL_CERT_FILE",
)


def child_env() -> dict:
    """The environment to start the app in: ours, minus the bundle's marks."""
    env = dict(os.environ)
    for name in BUNDLE_VARS:
        env.pop(name, None)
        # PyInstaller saves what it overwrote under <NAME>_ORIG.
        kept = env.pop(name + "_ORIG", None)
        if kept:
            env[name] = kept
    for name in ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        kept = env.pop(name + "_ORIG", None)
        if kept:
            env[name] = kept
    return env


def main() -> int:
    root = here()
    app = os.path.join(root, "app.py")
    if not os.path.exists(app):
        return fail(
            "app.py est introuvable.\n\n"
            f"Le lanceur le cherche dans :\n{root}\n\n"
            "Garde cours-live.exe dans le dossier du projet."
        )
    python = find_python(root)
    # The child's output goes nowhere by default. When it dies on startup —
    # a broken install, a module it cannot import — that silence is the whole
    # problem, so COURS_LIVE_DEBUG=1 keeps it in a file next to the launcher.
    log = None
    if os.environ.get("COURS_LIVE_DEBUG"):
        try:
            log = open(os.path.join(root, "launcher.log"), "w", encoding="utf-8")
        except OSError:
            log = None
    try:
        env = child_env()
        # A windowed PyInstaller build has no valid standard handles, and
        # Popen inherits them unless they are named: left out, the call dies
        # with "the handle is invalid" and the app never starts.
        subprocess.Popen(
            [python, app],
            cwd=root,
            close_fds=True,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log or subprocess.DEVNULL,
            stderr=subprocess.STDOUT if log else subprocess.DEVNULL,
        )
    except Exception as exc:
        return fail(f"Lancement impossible avec :\n{python}\n\n{exc}")
    return 0


# ------------------------------------------------------------------- build


def build() -> int:
    """Bake this interpreter's path in, then freeze the launcher."""
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller manquant :  python -m pip install pyinstaller")
        return 2

    root = os.path.dirname(os.path.abspath(__file__))
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable

    work = os.path.join(root, "_build")
    os.makedirs(work, exist_ok=True)
    source = os.path.join(work, "cours_live_launcher.py")
    with open(os.path.abspath(__file__), encoding="utf-8") as fh:
        text = fh.read()
    text = text.replace('BAKED_PYTHON = ""', f"BAKED_PYTHON = r\"{pythonw}\"", 1)
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(text)

    icon = os.path.join(root, "assets", "logo.ico")
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--noconsole", "--clean",
        "--name", app_name(root),
        "--distpath", root,
        "--workpath", os.path.join(work, "work"),
        "--specpath", work,
        source,
    ]
    if os.path.exists(icon):
        cmd[3:3] = ["--icon", icon]
    print("build :", " ".join(cmd))
    code = subprocess.call(cmd)
    exe = os.path.join(root, app_name(root) + ".exe")
    if code == 0 and os.path.exists(exe):
        size = os.path.getsize(exe) / 1e6
        print(f"\n{os.path.basename(exe)} prêt ({size:.1f} Mo) -> {exe}")
        print(f"Python utilisé : {pythonw}")
        return 0
    print("\nLa construction a échoué.")
    return code or 1


if __name__ == "__main__":
    sys.exit(build() if "--build" in sys.argv else main())
