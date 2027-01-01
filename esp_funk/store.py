"""Keeps settings and bookmarks in a JSON file."""
import json
import os
from pathlib import Path

from PySide6.QtCore import QStandardPaths


def default_path():
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)) / "settings.json"


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {}
        try:
            data = json.loads(self.path.read_text("utf-8"))
            self.data = data if isinstance(data, dict) else {}
        except FileNotFoundError:
            pass
        except (OSError, ValueError):                       # damaged: put it aside instead of overwriting it
            try:
                self.path.replace(self.path.with_suffix(".broken"))
            except OSError:
                pass

    def get(self, key, default=None):
        """Stored value, but only if its type matches that of the default."""
        value = self.data.get(key, default)
        if default is None or value is None:
            return value if value is not None else default
        if isinstance(default, bool) or isinstance(value, bool):
            return value if isinstance(value, bool) and isinstance(default, bool) else default
        if isinstance(default, (int, float)):
            return type(default)(value) if isinstance(value, (int, float)) else default
        return value if isinstance(value, type(default)) else default

    def set(self, **values):
        if any(self.data.get(k, self) != v for k, v in values.items()):
            self.data.update(values)
            self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".new")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), "utf-8")
        os.replace(temp, self.path)
