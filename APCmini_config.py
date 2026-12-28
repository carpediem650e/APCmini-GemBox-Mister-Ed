# APCmini_onfig.py

import json
import sys
from pathlib import Path

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
ICON_FILE = next(
    (p for p in (
        RESOURCE_DIR / "Gembox_icon.ico",
        BASE_DIR / "Gembox_icon.ico",
        RESOURCE_DIR / "logo.ico",
        BASE_DIR / "logo.ico",
    ) if p.exists()),
    RESOURCE_DIR / "Gembox_icon.ico",
)

CLIPS_DIR = Path.home() / "Desktop" / "Clips"
CONFIG_FILE = BASE_DIR / "config.json"

TRACKS = 8
SCENES = 8
APC_HINT = "APC mini mk2"

MODE_BUTTON_NOTES = {
    "VOLUME": 100, "PAN": 101, "SEND": 102, "DEVICE": 103,
    "UP": 104, "DOWN": 105, "LEFT": 106, "RIGHT": 107,
}

SCENE_BUTTON_NOTE_START = 112
SHIFT_NOTE = 122
TRACK_FADER_CC_START = 48
MASTER_FADER_CC = 56
DEFAULT_FADER_VALUE = 100

TRACK_COLORS = [
    "#38bdf8", "#a78bfa", "#fb7185", "#fb923c",
    "#facc15", "#2dd4bf", "#a3e635", "#f472b6",
]

PLAYING_COLOR = "#05811a"
EMPTY_COLOR = "#26303d"
BACKGROUND = "#111827"
PANEL = "#100C0C"
TEXT = "#5d8be6"
MUTED = "#9ca3af"
WHITE = "#ffffff"
BLACK = "#000000"
BLUE = "#15246e"
RED = "#de1212"
GREY = "#423d3d"

MODES = ("VOLUME", "PAN", "SEND", "DEVICE", "UP", "DOWN", "LEFT", "RIGHT")
MODE_LABELS = {
    "VOLUME": "VOL",
    "PAN": "PAN",
    "SEND": "DEL(Send)",
    "DEVICE": "REV(Device)",
    "UP": "PSET ▲",
    "DOWN": "PSET ▼",
    "LEFT": "SCENE ◄",
    "RIGHT": "SCENE ►",
}

AUDIO_SUFFIXES = {".wav", ".ogg", ".mp3", ".flac"}


def read_config() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}
