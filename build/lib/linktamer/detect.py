"""Автообнаружение браузеров: .desktop (system/flatpak/snap), PATH, AppImage, свои."""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from shutil import which

from .config import APP_ID
from .desktop import exec_to_argv, looks_like_browser, parse_desktop, split_exec, URL_TOKEN
from .profiles import family_of

FALLBACK_ICON = "web-browser-symbolic"
SOURCE_RU = {
    "system": "системный", "user": "пользовательский", "flatpak": "Flatpak",
    "snap": "Snap", "appimage": "AppImage", "custom": "добавлен вручную",
}

KNOWN_BINARIES = [
    "firefox", "firefox-esr", "firefox-developer-edition", "firefox-nightly",
    "google-chrome", "google-chrome-stable", "google-chrome-beta", "google-chrome-unstable",
    "chromium", "brave", "brave-browser", "brave-browser-beta", "brave-browser-nightly",
    "microsoft-edge", "microsoft-edge-stable", "microsoft-edge-beta", "microsoft-edge-dev",
    "vivaldi", "vivaldi-stable", "vivaldi-snapshot", "opera", "opera-beta", "opera-developer",
    "zen", "zen-browser", "librewolf", "waterfox", "floorp", "palemoon", "basilisk",
    "seamonkey", "icecat", "mullvad-browser", "torbrowser-launcher", "epiphany",
    "falkon", "konqueror", "qutebrowser", "midori", "luakit", "nyxt", "min",
    "otter-browser", "ungoogled-chromium", "thorium-browser", "surf",
]

PRETTY = {
    "google-chrome-stable": "Google Chrome", "google-chrome": "Google Chrome",
    "google-chrome-beta": "Google Chrome Beta", "google-chrome-unstable": "Google Chrome Dev",
    "microsoft-edge": "Microsoft Edge", "microsoft-edge-stable": "Microsoft Edge",
    "microsoft-edge-beta": "Microsoft Edge Beta", "microsoft-edge-dev": "Microsoft Edge Dev",
    "brave-browser": "Brave", "brave": "Brave", "zen-browser": "Zen", "zen": "Zen",
    "chromium": "Chromium", "firefox": "Firefox", "firefox-esr": "Firefox ESR",
    "firefox-developer-edition": "Firefox Developer Edition", "firefox-nightly": "Firefox Nightly",
    "librewolf": "LibreWolf", "waterfox": "Waterfox", "floorp": "Floorp",
    "vivaldi": "Vivaldi", "vivaldi-stable": "Vivaldi", "opera": "Opera",
    "epiphany": "GNOME Web", "falkon": "Falkon", "qutebrowser": "qutebrowser",
    "torbrowser-launcher": "Tor Browser", "mullvad-browser": "Mullvad Browser",
    "ungoogled-chromium": "Ungoogled Chromium", "thorium-browser": "Thorium",
    "nyxt": "Nyxt", "min": "Min", "otter-browser": "Otter", "konqueror": "Konqueror",
    "midori": "Midori", "palemoon": "Pale Moon", "basilisk": "Basilisk",
    "seamonkey": "SeaMonkey", "icecat": "GNU IceCat",
}

APPIMAGE_KEYWORDS = [
    "firefox", "chrome", "chromium", "brave", "edge", "vivaldi", "opera", "zen",
    "librewolf", "waterfox", "floorp", "tor", "mullvad", "palemoon", "ungoogled",
    "thorium", "min", "nyxt",
]


@dataclass
class Browser:
    id: str
    name: str
    icon: str
    source: str
    argv: list[str]                 # шаблон запуска (может содержать URL_TOKEN)
    exec_display: str
    desktop_id: str = ""
    app_id: str = ""                # flatpak app id
    family: str = "other"           # firefox | chromium | other
    args: list[str] = field(default_factory=list)  # постоянные доп. аргументы (custom)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "browser"


def _desktop_dirs() -> list[Path]:
    dirs = [Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "applications"]
    for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "applications")
    dirs += [
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/snapd/desktop/applications"),
    ]
    seen, out = set(), []
    for d in dirs:
        if d not in seen:
            seen.add(d); out.append(d)
    return out


def _flatpak_app_id(argv: list[str]) -> str:
    if argv and argv[0] == "flatpak" and "run" in argv:
        for t in argv[argv.index("run") + 1:]:
            if not t.startswith("-") and "=" not in t and t != URL_TOKEN:
                return t
    return ""


def _source_of(argv: list[str]) -> str:
    if argv and argv[0] == "flatpak":
        return "flatpak"
    if any(t.startswith("/snap/") for t in argv):
        return "snap"
    if any(t.lower().endswith(".appimage") for t in argv):
        return "appimage"
    p = which(argv[0]) or argv[0] if argv else ""
    return "user" if str(p).startswith(str(Path.home())) else "system"


def _dedup_key(argv: list[str]) -> str:
    app = _flatpak_app_id(argv)
    if app:
        return "flatpak:" + app
    for t in argv:
        if t.startswith("/snap/bin/"):
            return "snap:" + t
    if not argv:
        return ""
    p = which(argv[0]) or argv[0]
    try:
        return "bin:" + str(Path(p).resolve())
    except OSError:
        return "bin:" + p


def _mk(bid, name, icon, source, argv, desktop_id="", app_id="") -> Browser:
    disp = " ".join(t.replace(URL_TOKEN, "%u") for t in argv)
    b = Browser(bid, name, icon or FALLBACK_ICON, source, argv, disp, desktop_id, app_id)
    b.family = family_of(b)
    return b


def detect_browsers(cfg: dict) -> list[Browser]:
    out: list[Browser] = []
    keys: set[str] = set()
    used_ids: set[str] = set()

    def add(b: Browser, key: str | None = None):
        k = key or _dedup_key(b.argv)
        if k and k in keys:
            return
        if k:
            keys.add(k)
        base, i, nid = b.id or _slug(b.name), 2, b.id or _slug(b.name)
        while nid in used_ids:
            nid = f"{base}-{i}"; i += 1
        b.id = nid
        used_ids.add(nid)
        out.append(b)

    # 1) .desktop-файлы (pacman/AUR, Flatpak, Snap, пользовательские)
    for d in _desktop_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            if f.stem == APP_ID:
                continue
            e = parse_desktop(f)
            if not e or not looks_like_browser(e):
                continue
            argv = exec_to_argv(e["Exec"])
            if not argv:
                continue
            name = e.get("Name[ru]") or e.get("Name") or f.stem
            add(_mk(_slug(f.stem), name, e.get("Icon", ""), _source_of(argv),
                    argv, desktop_id=f.name, app_id=_flatpak_app_id(argv)))

    # 2) бинарники в PATH
    for name in KNOWN_BINARIES:
        p = which(name)
        if p:
            add(_mk(_slug(name), PRETTY.get(name, name), FALLBACK_ICON, _source_of([p]), [p]))

    # 3) AppImage
    for d in (Path.home() / "Applications", Path.home() / "AppImages",
              Path.home() / "bin", Path.home() / ".local/bin"):
        if not d.is_dir():
            continue
        for f in sorted(d.iterdir()):
            if not f.is_file() or f.suffix.lower() != ".appimage":
                continue
            if not any(k in f.name.lower() for k in APPIMAGE_KEYWORDS):
                continue
            if not os.access(f, os.X_OK):
                continue
            add(_mk(_slug(f.stem), f.stem, FALLBACK_ICON, "appimage", [str(f)]))

    # 4) добавленные вручную
    for c in cfg["browsers"].get("custom", []):
        if not c.get("exec"):
            continue
        argv = split_exec(c["exec"])
        if not argv:
            continue
        b = _mk(c.get("id") or _slug(c.get("name", "browser")),
                c.get("name") or "Браузер", c.get("icon", ""), "custom", argv)
        try:
            b.args = shlex.split(c.get("args", ""))
        except ValueError:
            b.args = []
        add(b, key="custom:" + b.id)

    out.sort(key=lambda b: b.name.lower())
    return out


def visible_browsers(cfg: dict, browsers: list[Browser]) -> list[Browser]:
    hidden = set(cfg["browsers"].get("hidden", []))
    return [b for b in browsers if b.id not in hidden]
