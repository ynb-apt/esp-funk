"""Languages. The source code speaks English; every other language is a file in esp_funk/languages."""
import json
from pathlib import Path

from PySide6.QtCore import QDateTime, QLocale

FOLDER = Path(__file__).resolve().parent / "languages"
CATALOGS = {f.stem: json.loads(f.read_text("utf-8")) for f in sorted(FOLDER.glob("*.json"))}
NAMES = {"en": "English", **{code: c["name"] for code, c in CATALOGS.items()}}

language, decimal, texts = "en", ".", {}


def use(code):
    """Switches the language. Texts that are already on screen stay as they are."""
    global language, decimal, texts
    catalog = CATALOGS.get(code, {})
    language = code if code in NAMES else "en"
    decimal, texts = catalog.get("decimal", "."), catalog.get("texts", {})


def system():
    """The first language set in the operating system that ESP-Funk speaks."""
    wanted = (name.replace("_", "-").split("-")[0] for name in QLocale.system().uiLanguages())
    return next((code for code in wanted if code in NAMES), "en")


def tr(text, **values):
    text = texts.get(text, text)
    return text.format(**values) if values else text


def N_(text):
    """Marks a text that is translated later, when it is shown."""
    return text


def moment(seconds):
    """Date and time the way the language writes them."""
    return QLocale(language).toString(QDateTime.fromSecsSinceEpoch(int(seconds)), tr("d MMM yyyy, HH:mm"))
