"""Профили Firefox- и Chromium-семейств, включая Flatpak-пути."""
from __future__ import annotations

import configparser
import json
from pathlib import Path

FF_DIRS = {
    "librewolf": ".librewolf", "floorp": ".floorp", "waterfox": ".waterfox",
    "mullvad": ".mullvad-browser", "zen": ".zen", "icecat": ".mozilla/icecat",
    "firefox": ".mozilla/firefox",
}
CHR_DIRS = {
    "google-chrome": "google-chrome", "brave": "BraveSoftware/Brave-Browser",
    "microsoft-edge": "microsoft-edge", "ungoogled": "ungoogled-chromium",
    "thorium": "thorium", "chromium": "chromium", "vivaldi": "vivaldi",
    "opera": "opera", "chrome": "google-chrome", "edge": "microsoft-edge",
}


def _hay(b) -> str:
    return f"{b.id} {b.name} {b.exec_display}".lower()


def family_of(b) -> str:
    h = _hay(b)
    if any(k in h for k in FF_DIRS):
        return "firefox"
    if any(k in h for k in CHR_DIRS):
        return "chromium"
    return "other"


def _dir_key(b, mapping):
    h = _hay(b)
    for k, v in mapping.items():
        if k in h:
            return v
    return None


def _base(b, rel: str, flatpak_rel: str | None = None) -> Path:
    if b.source == "flatpak" and b.app_id:
        return Path.home() / ".var/app" / b.app_id / (flatpak_rel or rel)
    return Path.home() / rel


def get_profiles(b) -> list[dict]:
    """[{'name': отображаемое имя, 'value': значение для запуска, 'default': bool}]"""
    if b is None or b.family == "other":
        return []
    if b.family == "firefox":
        rel = _dir_key(b, FF_DIRS)
        if not rel:
            return []
        ini = _base(b, rel) / "profiles.ini"
        if not ini.is_file():
            return []
        cp = configparser.ConfigParser(strict=False)
        try:
            cp.read(ini, encoding="utf-8")
        except configparser.Error:
            return []
        default_path = ""
        for s in cp.sections():
            if s.startswith("Install") and cp.has_option(s, "Default"):
                default_path = cp.get(s, "Default")
        out = []
        for s in cp.sections():
            if not s.startswith("Profile"):
                continue
            name = cp.get(s, "Name", fallback="")
            path = cp.get(s, "Path", fallback="")
            if not name:
                continue
            is_def = cp.get(s, "Default", fallback="0") == "1" or (default_path and path == default_path)
            out.append({"name": name, "value": name, "default": bool(is_def)})
        out.sort(key=lambda p: (not p["default"], p["name"].lower()))
        return out

    sub = _dir_key(b, CHR_DIRS)
    if not sub:
        return []
    ls = _base(b, f".config/{sub}", f"config/{sub}") / "Local State"
    if not ls.is_file():
        return []
    try:
        data = json.loads(ls.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    cache = data.get("profile", {}).get("info_cache", {})
    out = [{"name": info.get("name") or d, "value": d, "default": d == "Default"}
           for d, info in cache.items()]
    out.sort(key=lambda p: (not p["default"], p["name"].lower()))
    return out


def profile_args(b, value: str) -> list[str]:
    if not value:
        return []
    if b.family == "firefox":
        return ["-P", value]
    if b.family == "chromium":
        return [f"--profile-directory={value}"]
    return []
