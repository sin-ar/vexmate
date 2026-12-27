"""Double-click to start. Sets itself up the first time, with no black window."""
import glob, importlib, importlib.util, os, subprocess, sys, threading, traceback
import tkinter as tk
import urllib.request, zipfile
from tkinter import messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ENGINE = os.path.join(ROOT, "engine")
URL = ("https://github.com/official-stockfish/Stockfish/releases/download/"
       "sf_19/stockfish-windows-arm64-universal.zip")


def have_engine():
    return bool(glob.glob(os.path.join(ROOT, "**", "stockfish*.exe"), recursive=True))


def missing_libraries():
    names = {"mss": "mss", "cv2": "opencv-python", "numpy": "numpy",
             "chess": "chess==1.11.2", "PIL": "pillow"}
    return [pip for module, pip in names.items() if not importlib.util.find_spec(module)]


def setup():
    root = tk.Tk()
    root.title("Vexmate")
    text = tk.Label(root, text="Setting up (first time only)...", padx=40, pady=30)
    text.pack()
    result = {}

    def work():
        try:
            libraries = missing_libraries()
            if libraries:
                done = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "--quiet", *libraries],
                    capture_output=True, text=True, creationflags=0x08000000)
                if done.returncode:
                    raise RuntimeError(done.stderr[-600:])
            if not have_engine():
                os.makedirs(ENGINE, exist_ok=True)
                package = os.path.join(ENGINE, "sf.zip")
                urllib.request.urlretrieve(URL, package)
                with zipfile.ZipFile(package) as z:
                    z.extractall(ENGINE)
                os.remove(package)
            result["ok"] = True
        except Exception as e:
            result["error"] = str(e)

    def check():
        if not result:
            root.after(200, check)
            return
        root.destroy()

    threading.Thread(target=work, daemon=True).start()
    check()
    root.mainloop()
    if "error" in result:
        raise RuntimeError(result["error"])
    return "ok" in result


try:
    if (missing_libraries() or not have_engine()) and not setup():
        sys.exit()
    importlib.invalidate_caches()
    sys.path.insert(0, HERE)
    import vexmate
    vexmate.main()
except SystemExit as e:
    if e.code:
        messagebox.showerror("Vexmate", str(e.code))
except Exception:
    messagebox.showerror("Vexmate", traceback.format_exc()[-800:])
