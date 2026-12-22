"""Где лежат tesseract, llama-server, шрифты и модели."""
import os
import shutil
import sys
from pathlib import Path

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0


def base():
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def fonts():
    return base() / "dlvkonspekt" / "fonts"


def data_dir():
    root = os.environ.get("LOCALAPPDATA") if WIN else os.path.expanduser("~/.local/share")
    d = Path(root or Path.home()) / "DlvKonspekt"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_dir():
    d = Path(os.environ.get("DLV_MODELS") or data_dir() / "models")
    d.mkdir(parents=True, exist_ok=True)
    return d


def tesseract():
    p = base() / "vendor" / "tesseract" / ("tesseract.exe" if WIN else "tesseract")
    exe = str(p) if p.exists() else shutil.which("tesseract")
    if not exe:
        raise RuntimeError("Не найден Tesseract")
    return exe


def tessdata():
    env = os.environ.get("DLV_TESSDATA")
    return Path(env) if env else base() / "vendor" / "tessdata"


def llama_server():
    p = base() / "vendor" / "llama" / ("llama-server.exe" if WIN else "llama-server")
    return str(p) if p.exists() else shutil.which("llama-server")
