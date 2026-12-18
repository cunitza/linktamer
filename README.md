# linktamer

Отличная задача. Ниже — полноценный репозиторий **LinkTamer** — аналог Browser Tamer для Linux (Arch в приоритете).

**Стек:** Python 3 + GTK4 + libadwaita — это нативный для Linux выбор: скруглённые карточки, адаптивный интерфейс, системная/тёмная/светлая тема «из коробки», без Electron и лишних зависимостей.

**Что реализовано (по функционалу Browser Tamer):**
- автообнаружение браузеров: pacman/AUR, Flatpak, Snap, AppImage, бинарники в `PATH`/`~/.local/bin`, + добавление своих вручную;
- правила: подстрока / домен / маска (`*?`) / regex, порядок «первое совпадение», вкл/выкл, перестановка;
- профили Firefox- и Chromium-семейств (читаются `profiles.ini` / `Local State`, включая Flatpak);
- доп. аргументы запуска и app-режим (`--app=URL`, как у вас в скрипте для Edge);
- окно выбора (picker): поиск, клавиши 1–9, Enter/Esc, таймаут автовыбора, «запомнить для домена», редактирование/копирование ссылки;
- правило по приложению-источнику (best-effort через `/proc`, как Browser Tamer на Windows);
- скрытие браузеров из picker, тестер ссылок с трассировкой решения, экспорт/импорт конфига, журнал, установка себя браузером по умолчанию и откат.

---

## Структура репозитория

```
linktamer/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── pyproject.toml
├── Makefile
├── .gitignore
├── assets/
│   └── dev.linktamer.desktop
├── packaging/
│   ├── PKGBUILD
│   ├── linktamer.install
│   └── linktamer.in
├── linktamer/
│   ├── __init__.py
│   ├── __main__.py
│   ├── config.py
│   ├── desktop.py
│   ├── detect.py
│   ├── profiles.py
│   ├── rules.py
│   ├── source.py
│   ├── log.py
│   ├── router.py
│   ├── cli.py
│   ├── data/
│   │   ├── style.css
│   │   └── icons/hicolor/scalable/apps/dev.linktamer.svg
│   └── ui/
│       ├── __init__.py
│       ├── common.py
│       ├── app.py
│       ├── rules_page.py
│       ├── rule_dialog.py
│       ├── browsers_page.py
│       ├── settings_page.py
│       └── picker.py
└── tests/
    ├── test_rules.py
    ├── test_desktop.py
    └── test_urls.py
```

---

## Ядро

### `linktamer/__init__.py`
```python
__version__ = "1.0.0"
```

### `linktamer/__main__.py`
```python
from .cli import main

raise SystemExit(main())
```

### `linktamer/config.py`
```python
"""Конфигурация: ~/.config/linktamer/config.json (атомарная запись)."""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from . import __version__ as VERSION

APP_ID = "dev.linktamer"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "linktamer"
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "linktamer"
LOG_PATH = STATE_DIR / "linktamer.log"


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def defaults() -> dict:
    return {
        "version": 1,
        "settings": {
            "theme": "system",              # system | dark | light
            "fallback_browser": "",         # id браузера
            "ask_when_no_match": True,      # показывать окно выбора
            "picker_timeout": 0,            # сек; 0 = ждать вечно
            "picker_remember": True,        # флажок «запомнить для домена»
            "source_detection": True,       # определять приложение-источник
            "log_enabled": True,
            "extra_schemes": [],            # доп. разрешённые схемы, напр. ["mailto"]
        },
        "rules": [],
        "browsers": {"custom": [], "hidden": []},
        "previous_default": "",
    }


def normalize(data: dict) -> dict:
    base = defaults()
    if not isinstance(data, dict):
        return base
    base["settings"].update(data.get("settings") or {})
    base["rules"] = [r for r in (data.get("rules") or []) if isinstance(r, dict)]
    br = data.get("browsers") or {}
    base["browsers"]["custom"] = br.get("custom") or []
    base["browsers"]["hidden"] = br.get("hidden") or []
    base["previous_default"] = data.get("previous_default", "")
    return base


def load_config() -> dict:
    if CONFIG_PATH.is_file():
        try:
            return normalize(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            # битый конфиг не должен ломать открытие ссылок
            try:
                CONFIG_PATH.rename(CONFIG_PATH.with_suffix(".json.bad"))
            except OSError:
                pass
    return defaults()


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)
```

### `linktamer/desktop.py`
```python
"""Разбор .desktop/Exec по спецификации freedesktop и установка обработчиком по умолчанию."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from shutil import which

from .config import APP_ID, save_config

URL_TOKEN = "\x00url\x00"          # маркер позиции ссылки в шаблоне Exec
DESKTOP_ID = f"{APP_ID}.desktop"


def split_exec(s: str) -> list[str]:
    """Разбор строки Exec: кавычки и backslash-экранирование по спецификации."""
    tokens, cur, in_q, has = [], "", False, False
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            cur += s[i + 1]; has = True; i += 2; continue
        if c == '"':
            in_q = not in_q; has = True; i += 1; continue
        if c.isspace() and not in_q:
            if has or cur:
                tokens.append(cur); cur = ""; has = False
            i += 1; continue
        cur += c; has = True; i += 1
    if has or cur:
        tokens.append(cur)
    return tokens


def exec_to_argv(exec_str: str) -> list[str]:
    """Exec -> шаблон argv. %u/%U -> URL_TOKEN, остальные field-коды и @@ убираются."""
    out = []
    drop = {"%f", "%F", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}
    for t in split_exec(exec_str):
        if t in ("@@", "@@u", "@@f") or t in drop:
            continue
        t = (t.replace("%%", "\x01")
              .replace("%u", URL_TOKEN).replace("%U", URL_TOKEN)
              .replace("\x01", "%"))
        out.append(t)
    return out


def build_launch_argv(template: list[str], url: str,
                      extra=(), app_mode: bool = False) -> list[str]:
    argv, inserted = [], False
    url_arg = f"--app={url}" if app_mode else url
    extras = list(extra)
    for t in template:
        if URL_TOKEN in t:
            if not inserted:
                argv += extras; inserted = True
            argv.append(t.replace(URL_TOKEN, url_arg))
        else:
            argv.append(t)
    if not inserted:
        argv += extras
        argv.append(url_arg)
    return argv


def parse_desktop(path: Path) -> dict | None:
    data, in_entry = {}, False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry or not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data.setdefault(k.strip(), v.strip())
    return data or None


def looks_like_browser(e: dict) -> bool:
    exe = e.get("Exec", "")
    if not exe:
        return False
    low = exe.lower()
    if "profilemanager" in low or "about:profiles" in low:
        return False
    te = e.get("TryExec")
    if te and not (which(te) or Path(te).exists()):
        return False
    return ("x-scheme-handler/http" in e.get("MimeType", "")
            or "WebBrowser" in e.get("Categories", ""))


def desktop_quote(s: str) -> str:
    if any(c in s for c in " \t\"'$`\\"):
        esc = s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
        return f'"{esc}"'
    return s


def applications_dir() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    d = base / "applications"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return p.returncode, (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def ensure_desktop_file() -> Path:
    """Пишет .desktop с абсолютным Exec (надёжно при запуске из меню/портала)."""
    launcher = which("linktamer")
    if launcher:
        exec_cmd = f"{desktop_quote(launcher)} open %u"
    else:  # запуск из чекаута без установки
        pkg_parent = str(Path(__file__).resolve().parent.parent)
        exec_cmd = (f"env PYTHONPATH={desktop_quote(pkg_parent)} "
                    f"{desktop_quote(sys.executable)} -m linktamer open %u")
    path = applications_dir() / DESKTOP_ID
    path.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=LinkTamer\n"
        "GenericName=Маршрутизатор ссылок\n"
        "Comment=Открывает каждую ссылку в нужном браузере\n"
        f"Exec={exec_cmd}\n"
        "Icon=dev.linktamer\n"
        "Terminal=false\n"
        "Categories=Network;Settings;\n"
        "MimeType=x-scheme-handler/http;x-scheme-handler/https;\n"
        "StartupNotify=true\n",
        encoding="utf-8",
    )
    if which("update-desktop-database"):
        _run(["update-desktop-database", str(path.parent)])
    return path


def current_default() -> str:
    if not which("xdg-mime"):
        return ""
    rc, out = _run(["xdg-mime", "query", "default", "x-scheme-handler/https"])
    return out if rc == 0 else ""


def is_default() -> bool:
    return current_default() == DESKTOP_ID


def set_as_default(cfg: dict) -> tuple[bool, str]:
    if not which("xdg-mime"):
        return False, "Не найден xdg-mime: sudo pacman -S xdg-utils"
    ensure_desktop_file()
    prev = current_default()
    if prev and prev != DESKTOP_ID:
        cfg["previous_default"] = prev
        save_config(cfg)
    for scheme in ("http", "https"):
        _run(["xdg-mime", "default", DESKTOP_ID, f"x-scheme-handler/{scheme}"])
    if which("xdg-settings"):
        _run(["xdg-settings", "set", "default-web-browser", DESKTOP_ID])
    if is_default():
        return True, "LinkTamer теперь обрабатывает ссылки http/https ✓"
    return False, "Не удалось подтвердить статус. Проверьте настройки среды рабочего стола."


def restore_default(cfg: dict) -> tuple[bool, str]:
    prev = cfg.get("previous_default", "")
    if not prev:
        return False, "Прежний браузер не сохранён"
    for scheme in ("http", "https"):
        _run(["xdg-mime", "default", prev, f"x-scheme-handler/{scheme}"])
    if which("xdg-settings"):
        _run(["xdg-settings", "set", "default-web-browser", prev])
    ok = current_default() == prev
    return ok, (f"Возвращён {prev}" if ok else "Не удалось вернуть прежний обработчик")
```

### `linktamer/detect.py`
```python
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
```

### `linktamer/profiles.py`
```python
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
```

### `linktamer/rules.py`
```python
"""Модель правил и сопоставление ссылок."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

MATCH_TYPES = ["contains", "domain", "wildcard", "regex"]
MATCH_LABELS = {"contains": "подстрока", "domain": "домен", "wildcard": "маска", "regex": "regex"}


def wildcard_to_regex(pattern: str) -> str:
    return re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")


def get_host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def pattern_error(rule: dict) -> str | None:
    t, p = rule.get("match", "contains"), rule.get("pattern", "")
    if t in ("regex", "wildcard") and p:
        try:
            re.compile(p if t == "regex" else wildcard_to_regex(p))
        except re.error as e:
            return str(e)
    return None


def pattern_matches(rule: dict, url: str) -> bool:
    p = rule.get("pattern", "")
    if not p:
        return False
    t = rule.get("match", "contains")
    try:
        if t == "contains":
            return p.lower() in url.lower()
        if t == "domain":
            h, d = get_host(url), p.lower().strip().lstrip(".")
            return bool(h) and (h == d or h.endswith("." + d))
        if t == "wildcard":
            return re.fullmatch(wildcard_to_regex(p), url, re.IGNORECASE) is not None
        if t == "regex":
            return re.search(p, url, re.IGNORECASE) is not None
    except re.error:
        return False
    return False


def source_matches(rule: dict, source: str) -> bool:
    sp = (rule.get("source") or "").strip()
    if not sp:
        return True
    if not source:
        return False
    try:
        return re.search(sp, source, re.IGNORECASE) is not None
    except re.error:
        return False


def rule_matches(rule: dict, url: str, source: str = "") -> bool:
    return (rule.get("enabled", True)
            and source_matches(rule, source)
            and pattern_matches(rule, url))


def find_rule(cfg: dict, url: str, source: str = "") -> dict | None:
    for r in cfg["rules"]:
        if rule_matches(r, url, source):
            return r
    return None
```

### `linktamer/source.py`
```python
"""Best-effort определение приложения, открывшего ссылку (цепочка /proc)."""
from __future__ import annotations

import os
from pathlib import Path

SKIP = {
    "linktamer", "xdg-open", "gio", "gdbus", "kde-open", "kde-open5", "exo-open",
    "sh", "bash", "zsh", "fish", "dash", "env", "systemd", "dbus-daemon",
    "dbus-broker", "flatpak", "bwrap", "open", "sensible-browser",
    "x-www-browser", "www-browser", "gio-launch-desktop",
}


def _proc_info(pid: int) -> tuple[str, int, str]:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        lp, rp = stat.index("("), stat.rindex(")")
        comm = stat[lp + 1:rp]
        ppid = int(stat[rp + 2:].split()[1])
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace").strip()
        return comm, ppid, cmd
    except (OSError, ValueError, IndexError):
        return "", 0, ""


def get_source(max_depth: int = 10) -> str:
    pid = os.getppid()
    for _ in range(max_depth):
        if pid <= 1:
            break
        comm, ppid, cmd = _proc_info(pid)
        if not comm:
            break
        low = comm.lower()
        if (low not in SKIP and not low.startswith("python")
                and not low.startswith("xdg-desktop-portal")):
            return f"{comm} {cmd}".strip()
        pid = ppid
    return ""
```

### `linktamer/log.py`
```python
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import LOG_PATH, STATE_DIR

_configured = False


def get_logger(cfg: dict) -> logging.Logger:
    global _configured
    log = logging.getLogger("linktamer")
    if _configured:
        return log
    log.setLevel(logging.INFO)
    if cfg["settings"].get("log_enabled", True):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(LOG_PATH, maxBytes=256_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    else:
        log.addHandler(logging.NullHandler())
    _configured = True
    return log
```

### `linktamer/router.py`
```python
"""Конвейер решения: нормализация -> источник -> правила -> запуск / окно выбора."""
from __future__ import annotations

import re
import shlex
import subprocess
from dataclasses import dataclass
from shutil import which
from urllib.parse import urlsplit

from .config import new_id, save_config
from .detect import detect_browsers, visible_browsers
from .desktop import build_launch_argv
from .log import get_logger
from .profiles import profile_args
from .rules import find_rule, pattern_matches, source_matches
from .source import get_source

SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def normalize_url(raw: str, cfg: dict) -> tuple[str | None, str | None]:
    u = (raw or "").strip()
    if not u:
        return None, "пустая ссылка"
    if any(ord(c) < 32 for c in u):
        return None, "недопустимые управляющие символы"
    if not SCHEME_RE.match(u):
        if " " in u:
            return None, "не похоже на ссылку"
        u = "https://" + u
    scheme = u.split(":", 1)[0].lower()
    allowed = {"http", "https"} | set(cfg["settings"].get("extra_schemes", []))
    if scheme not in allowed:
        return None, f"схема «{scheme}» не разрешена"
    return u, None


@dataclass
class Decision:
    browser: object | None
    rule: dict | None
    ask: bool
    reason: str


def decide(cfg: dict, url: str, browsers: list, source: str = "") -> Decision:
    by = {b.id: b for b in browsers}
    r = find_rule(cfg, url, source)
    if r:
        title = r.get("name") or r.get("pattern")
        bid = r.get("browser", "")
        if bid == "ask":
            return Decision(None, r, True, f"правило «{title}» → спросить")
        if bid in by:
            return Decision(by[bid], r, False, f"правило «{title}»")
    s = cfg["settings"]
    if s.get("ask_when_no_match", True):
        return Decision(None, None, True, "нет совпадений → спросить")
    fb = by.get(s.get("fallback_browser", ""))
    if fb:
        return Decision(fb, None, False, "браузер по умолчанию")
    if browsers:
        return Decision(None, None, True, "браузер по умолчанию не задан → спросить")
    return Decision(None, None, False, "браузеры не найдены")


def launch_browser(b, url: str, rule: dict | None = None) -> tuple[list[str], str | None]:
    extras = list(b.args)
    app_mode = False
    if rule:
        extras += profile_args(b, rule.get("profile", ""))
        a = (rule.get("args") or "").strip()
        if a:
            try:
                extras += shlex.split(a)
            except ValueError:
                extras += a.split()
        app_mode = bool(rule.get("app_mode")) and b.family == "chromium"
    argv = build_launch_argv(b.argv, url, extras, app_mode)
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return argv, str(e)
    return argv, None


def _notify(msg: str) -> None:
    if which("notify-send"):
        try:
            subprocess.Popen(["notify-send", "-a", "LinkTamer", "LinkTamer", msg],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass


def explain(cfg: dict, raw: str) -> list[str]:
    """Трассировка решения для тестера (GUI и CLI `test`)."""
    url, err = normalize_url(raw, cfg)
    if err:
        return [f"✗ {err}"]
    browsers = detect_browsers(cfg)
    src = get_source() if cfg["settings"].get("source_detection", True) else ""
    lines = [f"Ссылка: {url}", f"Источник: {src or 'не определён'}", ""]
    for i, r in enumerate(cfg["rules"], 1):
        title = r.get("name") or r.get("pattern") or f"правило {i}"
        if not r.get("enabled", True):
            lines.append(f"{i}. ✗ «{title}» — выключено"); continue
        if not source_matches(r, src):
            lines.append(f"{i}. ✗ «{title}» — источник не совпал"); continue
        if not pattern_matches(r, url):
            lines.append(f"{i}. ✗ «{title}» — шаблон не совпал"); continue
        lines.append(f"{i}. ✓ «{title}» — совпало")
        break
    if not cfg["rules"]:
        lines.append("Правил нет")
    d = decide(cfg, url, browsers, src)
    target = "окно выбора" if (d.ask or not d.browser) else d.browser.name
    lines += ["", f"Итог: {target} ({d.reason})"]
    return lines


def handle_url(cfg: dict, raw: str) -> int:
    log = get_logger(cfg)
    url, err = normalize_url(raw, cfg)
    if err:
        log.error("rejected %r: %s", raw, err)
        _notify(f"Ссылка отклонена: {err}")
        return 1
    browsers = detect_browsers(cfg)
    if not browsers:
        _notify("Не найден ни один браузер")
        return 1
    source = get_source() if cfg["settings"].get("source_detection", True) else ""
    d = decide(cfg, url, browsers, source)
    log.info("url=%s source=%r decision=%s", url, source, d.reason)
    rule, b = d.rule, d.browser

    if d.ask or b is None:
        try:
            from .ui.picker import run_picker
            res = run_picker(url, visible_browsers(cfg, browsers), cfg)
        except Exception as e:  # нет GTK и т.п. — деградируем к fallback
            log.error("picker unavailable: %s", e)
            _notify("Окно выбора недоступно: нужны python-gobject, gtk4, libadwaita")
            res = None
            b = ({x.id: x for x in browsers}.get(cfg["settings"].get("fallback_browser", ""))
                 or browsers[0])
            rule = None
        else:
            if not res:
                log.info("cancelled by user")
                return 0
            url2, err2 = normalize_url(res["url"], cfg)
            if err2:
                _notify(f"Ссылка отклонена: {err2}")
                return 1
            url = url2
            b = {x.id: x for x in browsers}.get(res["browser"])
            if b is None:
                return 1
            if res.get("remember"):
                host = urlsplit(url).hostname or ""
                if host:
                    cfg["rules"].insert(0, {
                        "id": new_id(), "name": f"Авто: {host}", "enabled": True,
                        "match": "domain", "pattern": host, "source": "",
                        "browser": b.id, "profile": "",
                        "args": (rule or {}).get("args", ""),
                        "app_mode": bool((rule or {}).get("app_mode")),
                    })
                    save_config(cfg)
                    log.info("remembered %s -> %s", host, b.id)
            if rule and rule.get("browser") != "ask":
                rule = None

    argv, err = launch_browser(b, url, rule)
    if err:
        log.error("launch failed: %s", err)
        _notify(f"Не удалось запустить {b.name}: {err}")
        return 1
    log.info("exec: %s", shlex.join(argv))
    return 0
```

### `linktamer/cli.py`
```python
"""CLI: open / gui / list / test / set-default / restore-default / status / doctor."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from shutil import which

from . import __version__
from .config import APP_ID, CONFIG_PATH, LOG_PATH, load_config
from .desktop import DESKTOP_ID, applications_dir, current_default, is_default, restore_default, set_as_default
from .detect import detect_browsers
from .router import explain, handle_url


def _gui() -> int:
    from .ui.app import run
    return run()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # удобный шорткат: linktamer https://... == linktamer open https://...
    if argv and ("://" in argv[0] or argv[0].startswith("www.")):
        argv = ["open"] + argv

    p = argparse.ArgumentParser(prog="linktamer",
                                description="LinkTamer — маршрутизатор ссылок (аналог Browser Tamer)")
    p.add_argument("--version", action="version", version=f"linktamer {__version__}")
    sub = p.add_subparsers(dest="cmd")
    op = sub.add_parser("open", help="открыть ссылку (режим маршрутизатора)")
    op.add_argument("urls", nargs="*")
    sub.add_parser("gui", help="окно настроек")
    sub.add_parser("list", help="список найденных браузеров")
    tp = sub.add_parser("test", help="показать, какое правило сработает")
    tp.add_argument("url")
    tp.add_argument("--launch", action="store_true", help="и открыть по-настоящему")
    sub.add_parser("set-default", help="сделать обработчиком http/https")
    sub.add_parser("restore-default", help="вернуть прежний браузер по умолчанию")
    sub.add_parser("status", help="краткий статус")
    sub.add_parser("doctor", help="диагностика окружения")
    a = p.parse_args(argv)
    cmd = a.cmd or "gui"
    cfg = load_config()

    if cmd == "open":
        if not a.urls:
            return _gui()
        rc = 0
        for u in a.urls:
            rc |= handle_url(cfg, u)
        return rc
    if cmd == "gui":
        return _gui()
    if cmd == "list":
        bs = detect_browsers(cfg)
        print(f"{'ID':<30} {'ИМЯ':<30} {'ИСТОЧНИК':<10} ЗАПУСК")
        for b in bs:
            print(f"{b.id:<30} {b.name:<30} {b.source:<10} {b.exec_display}")
        print(f"\nВсего: {len(bs)}")
        return 0
    if cmd == "test":
        print("\n".join(explain(cfg, a.url)))
        return handle_url(cfg, a.url) if a.launch else 0
    if cmd == "set-default":
        ok, msg = set_as_default(cfg)
        print(msg)
        return 0 if ok else 1
    if cmd == "restore-default":
        ok, msg = restore_default(cfg)
        print(msg)
        return 0 if ok else 1
    if cmd == "status":
        print(f"Обработчик https: {current_default() or 'не определён'}")
        print(f"LinkTamer по умолчанию: {'да' if is_default() else 'нет'}")
        print(f"Конфиг: {CONFIG_PATH}")
        print(f"Правил: {len(cfg['rules'])}, браузеров: {len(detect_browsers(cfg))}")
        return 0
    if cmd == "doctor":
        return _doctor(cfg)
    return 0


def _doctor(cfg: dict) -> int:
    ok_all = True

    def check(ok, label, hint=""):
        nonlocal ok_all
        ok_all &= bool(ok)
        print(f"{'✓' if ok else '✗'} {label}" + (f" — {hint}" if hint and not ok else ""))

    print(f"LinkTamer {__version__}, Python {sys.version.split()[0]}\n")
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Gtk, Adw
        check(True, f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}, "
                    f"libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}")
    except Exception as e:
        check(False, "GTK4/libadwaita", f"{e}; sudo pacman -S python-gobject gtk4 libadwaita")
    check(which("xdg-mime"), "xdg-utils", "sudo pacman -S xdg-utils")
    desktop_ok = (applications_dir() / DESKTOP_ID).exists() or \
        Path(f"/usr/share/applications/{DESKTOP_ID}").exists()
    check(desktop_ok, ".desktop-файл", "выполните: linktamer set-default")
    check(is_default(), "LinkTamer — обработчик http/https", "выполните: linktamer set-default")
    bs = detect_browsers(cfg)
    check(bs, f"Найдено браузеров: {len(bs)}", "добавьте браузер вручную в GUI")
    print(f"\nКонфиг: {CONFIG_PATH}\nЖурнал: {LOG_PATH}")
    print("\nПримечание: при открытии ссылок через xdg-desktop-portal приложение-источник")
    print("может не определяться — это ограничение порталов, а не LinkTamer.")
    return 0 if ok_all else 1
```

---

## Интерфейс (GTK4 + libadwaita)

### `linktamer/ui/__init__.py`
```python
```

### `linktamer/ui/common.py`
```python
from __future__ import annotations

from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gdk, GLib

from ..config import APP_ID

DATA = Path(__file__).resolve().parent.parent / "data"
APP_ICON = APP_ID
_initialized = False


def ensure_ui_init() -> None:
    global _initialized
    if _initialized:
        return
    display = Gdk.Display.get_default()
    Gtk.IconTheme.get_for_display(display).add_search_path(str(DATA / "icons"))
    css = Gtk.CssProvider()
    css.load_from_path(str(DATA / "style.css"))
    Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.Window.set_default_icon_name(APP_ICON)
    _initialized = True


def apply_theme(cfg: dict) -> None:
    scheme = {"dark": Adw.ColorScheme.FORCE_DARK,
              "light": Adw.ColorScheme.FORCE_LIGHT}.get(
                  cfg["settings"].get("theme", "system"), Adw.ColorScheme.DEFAULT)
    Adw.StyleManager.get_default().set_color_scheme(scheme)


def esc(s) -> str:
    return GLib.markup_escape_text(str(s or ""))


def browser_image(b, size: int = 32) -> Gtk.Image:
    icon = b.icon or "web-browser-symbolic"
    if icon.startswith("/") and Path(icon).exists():
        img = Gtk.Image.new_from_file(icon)
    else:
        img = Gtk.Image.new_from_icon_name(icon)
    img.set_pixel_size(size)
    return img
```

### `linktamer/ui/app.py`
```python
from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio

from .. import config as cfgmod
from ..detect import detect_browsers
from .common import APP_ICON, apply_theme, ensure_ui_init
from .rules_page import RulesPage
from .browsers_page import BrowsersPage
from .settings_page import SettingsPage

SIDEBAR = [
    ("rules", "Правила", "view-list-symbolic"),
    ("browsers", "Браузеры", "web-browser-symbolic"),
    ("settings", "Настройки", "emblem-system-symbolic"),
]


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: "App"):
        super().__init__(application=app, title="LinkTamer",
                         default_width=1020, default_height=700)
        self.cfg = cfgmod.load_config()
        self.browsers = detect_browsers(self.cfg)

        self.overlay = Adw.ToastOverlay()
        self.set_content(self.overlay)
        split = Adw.NavigationSplitView()
        self.overlay.set_child(split)

        # --- сайдбар ---
        side_tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_title_widget(Adw.WindowTitle(title="LinkTamer", description="маршрутизатор ссылок"))
        hb.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic",
                                   menu_model=app.menu, tooltip_text="Меню"))
        side_tv.add_top_bar(hb)
        self.sidebar = Gtk.ListBox(css_classes=["navigation-sidebar"])
        for name, label, icon in SIDEBAR:
            row = Gtk.ListBoxRow()
            row.name = name
            box = Gtk.Box(spacing=12, margin_top=10, margin_bottom=10, margin_start=8, margin_end=8)
            box.append(Gtk.Image.new_from_icon_name(icon))
            box.append(Gtk.Label(label=label))
            row.set_child(box)
            self.sidebar.append(row)
        side_tv.set_content(self.sidebar)
        split.set_sidebar(Adw.NavigationPage(title="LinkTamer", child=side_tv))

        # --- контент ---
        self.stack = Gtk.Stack()
        self.pages = {"rules": RulesPage(self),
                      "browsers": BrowsersPage(self),
                      "settings": SettingsPage(self)}
        for name, page in self.pages.items():
            self.stack.add_named(page.widget, name)
        split.set_content(Adw.NavigationPage(title="LinkTamer", child=self.stack))
        self.sidebar.connect("row-selected", self._row_selected)
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))
        apply_theme(self.cfg)

    def _row_selected(self, _lb, row):
        if row:
            self.stack.set_visible_child_name(row.name)

    def save(self):
        cfgmod.save_config(self.cfg)

    def toast(self, text: str):
        self.overlay.add_toast(Adw.Toast(title=text, timeout=3))

    def rescan(self):
        self.browsers = detect_browsers(self.cfg)
        self.refresh_all()

    def refresh_all(self):
        for p in self.pages.values():
            p.rebuild()

    def apply_theme(self):
        apply_theme(self.cfg)

    def upsert_rule(self, rule: dict):
        rules = self.cfg["rules"]
        for i, r in enumerate(rules):
            if r.get("id") == rule.get("id"):
                rules[i] = rule
                break
        else:
            rules.append(rule)
        self.save()
        self.pages["rules"].rebuild()

    def delete_rule(self, rule: dict):
        self.cfg["rules"] = [r for r in self.cfg["rules"] if r.get("id") != rule.get("id")]
        self.save()
        self.pages["rules"].rebuild()


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=cfgmod.APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.menu = Gio.Menu()
        self.menu.append("О программе", "app.about")
        self.menu.append("Выход", "app.quit")
        for name, cb, accels in (("quit", lambda *_: self.quit(), ["<Primary>q"]),
                                 ("about", self._about, None)):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def do_activate(self):
        ensure_ui_init()
        win = self.props.active_window or MainWindow(self)
        win.present()

    def _about(self, *_):
        dlg = Adw.AboutDialog(
            application_name="LinkTamer", application_icon=APP_ICON,
            version=cfgmod.VERSION, developer_name="LinkTamer contributors",
            comments="Аналог Browser Tamer для Linux: открывает каждую ссылку в нужном браузере.",
            website="https://github.com/yourname/linktamer",
            license_type=Gtk.License.MIT_X11,
            developers=["LinkTamer contributors"],
        )
        dlg.present(self.props.active_window)


def run() -> int:
    return App().run(None)
```

### `linktamer/ui/rules_page.py`
```python
from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from ..rules import MATCH_LABELS
from .common import esc
from .rule_dialog import RuleDialog


class RulesPage:
    def __init__(self, win):
        self.win = win
        self._loading = False
        self._groups = []

        self.widget = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_title_widget(Adw.WindowTitle(title="Правила",
                                            description="сверху вниз · первое совпадение"))
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Новое правило")
        add.connect("clicked", lambda *_: self.edit(None))
        hb.pack_start(add)
        self.widget.add_top_bar(hb)

        self.inner = Gtk.Stack()
        empty = Adw.StatusPage(icon_name="view-list-symbolic", title="Правил пока нет",
                               description="Добавьте правило — и ссылки будут открываться "
                                           "в нужном браузере автоматически.")
        btn = Gtk.Button(label="Добавить правило",
                         css_classes=["suggested-action", "pill"], halign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda *_: self.edit(None))
        empty.set_child(btn)
        self.inner.add_named(empty, "empty")
        self.prefs = Adw.PreferencesPage()
        self.inner.add_named(self.prefs, "list")
        self.widget.set_content(self.inner)
        self.rebuild()

    def rebuild(self):
        self._loading = True
        for g in self._groups:
            self.prefs.remove(g)
        self._groups = []
        rules = self.win.cfg["rules"]
        self.inner.set_visible_child_name("list" if rules else "empty")

        if rules:
            g = Adw.PreferencesGroup(title="Правила маршрутизации")
            for i, r in enumerate(rules):
                g.add(self._row(i, r))
            self.prefs.add(g)
            self._groups.append(g)

        fg = Adw.PreferencesGroup(title="Если ничего не совпало",
                                  description="Действие, когда ни одно правило не подошло")
        self.fallback = Adw.ComboRow(title="Открывать в")
        names = ["Спрашивать каждый раз"] + [b.name for b in self.win.browsers]
        self.fallback.set_model(Gtk.StringList.new(names))
        s = self.win.cfg["settings"]
        sel = 0
        if not s.get("ask_when_no_match", True):
            ids = [b.id for b in self.win.browsers]
            if s.get("fallback_browser") in ids:
                sel = ids.index(s["fallback_browser"]) + 1
        self.fallback.set_selected(sel)
        self.fallback.connect("notify::selected", self._fallback_changed)
        fg.add(self.fallback)
        self.prefs.add(fg)
        self._groups.append(fg)
        self._loading = False

    def _row(self, i: int, r: dict) -> Adw.ActionRow:
        bmap = {b.id: b.name for b in self.win.browsers}
        title = r.get("name") or r.get("pattern") or "Правило"
        target = bmap.get(r.get("browser"), "Спросить" if r.get("browser") == "ask" else "—")
        subtitle = f"{MATCH_LABELS.get(r.get('match', 'contains'))}: {r.get('pattern', '')} → {target}"
        if r.get("profile"):
            subtitle += f" · профиль: {r['profile']}"
        if r.get("source"):
            subtitle += f" · источник: {r['source']}"
        row = Adw.ActionRow(title=esc(title), subtitle=esc(subtitle), activatable=True)
        row.connect("activated", lambda *_: self.edit(r))

        sw = Gtk.Switch(active=r.get("enabled", True), valign=Gtk.Align.CENTER)
        sw.connect("notify::active", lambda s, _p, rr=r: self._enabled(rr, s.get_active()))
        row.add_suffix(sw)
        up = Gtk.Button(icon_name="go-up-symbolic", css_classes=["flat"],
                        valign=Gtk.Align.CENTER, sensitive=i > 0, tooltip_text="Выше")
        up.connect("clicked", lambda *_: self._move(i, -1))
        down = Gtk.Button(icon_name="go-down-symbolic", css_classes=["flat"],
                          valign=Gtk.Align.CENTER,
                          sensitive=i < len(self.win.cfg["rules"]) - 1, tooltip_text="Ниже")
        down.connect("clicked", lambda *_: self._move(i, 1))
        row.add_suffix(up)
        row.add_suffix(down)
        return row

    def _enabled(self, r, active):
        r["enabled"] = bool(active)
        self.win.save()

    def _move(self, i, d):
        rules = self.win.cfg["rules"]
        rules.insert(i + d, rules.pop(i))
        self.win.save()
        self.rebuild()

    def _fallback_changed(self, row, _p):
        if self._loading:
            return
        idx = row.get_selected()
        s = self.win.cfg["settings"]
        if idx <= 0:
            s["ask_when_no_match"] = True
        else:
            s["ask_when_no_match"] = False
            s["fallback_browser"] = self.win.browsers[idx - 1].id
        self.win.save()

    def edit(self, rule):
        RuleDialog(self.win, rule).present(self.win)
```

### `linktamer/ui/rule_dialog.py`
```python
from __future__ import annotations

import re

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw

from ..config import new_id
from ..profiles import get_profiles
from ..router import normalize_url
from ..rules import MATCH_TYPES, pattern_error, pattern_matches
from .common import esc


class RuleDialog(Adw.PreferencesDialog):
    def __init__(self, win, rule: dict | None):
        super().__init__(title="Правило" if rule else "Новое правило")
        self.win = win
        self.rule = rule or {}
        self._profiles_list = []
        page = Adw.PreferencesPage()
        self.add(page)

        g1 = Adw.PreferencesGroup()
        self.name = Adw.EntryRow(title="Название (необязательно)")
        self.name.set_text(self.rule.get("name", ""))
        self.mtype = Adw.ComboRow(title="Тип совпадения")
        self.mtype.set_model(Gtk.StringList.new(
            ["Подстрока", "Домен (и поддомены)", "Маска (* и ?)", "Regex"]))
        self.mtype.set_selected(MATCH_TYPES.index(self.rule.get("match", "contains"))
                                if self.rule.get("match", "contains") in MATCH_TYPES else 0)
        self.pattern = Adw.EntryRow(title="Шаблон")
        self.pattern.set_text(self.rule.get("pattern", ""))
        for w in (self.name, self.mtype, self.pattern):
            g1.add(w)
        page.add(g1)

        g2 = Adw.PreferencesGroup(title="Действие")
        self.browser = Adw.ComboRow(title="Браузер")
        self.browser.set_model(Gtk.StringList.new(
            ["Спросить (окно выбора)"] + [b.name for b in win.browsers]))
        ids = [b.id for b in win.browsers]
        bid = self.rule.get("browser", "ask")
        self.browser.set_selected(ids.index(bid) + 1 if bid in ids else 0)
        self.profile = Adw.ComboRow(title="Профиль")
        self.args = Adw.EntryRow(title="Дополнительные аргументы")
        self.args.set_text(self.rule.get("args", ""))
        self.app = Adw.SwitchRow(title="Режим приложения",
                                 subtitle="Без вкладок и адресной строки (--app, только Chromium)",
                                 active=bool(self.rule.get("app_mode")))
        self.browser.connect("notify::selected", lambda *_: self._rebuild_profiles())
        for w in (self.browser, self.profile, self.args, self.app):
            g2.add(w)
        page.add(g2)

        g3 = Adw.PreferencesGroup(title="Приложение-источник")
        self.src = Adw.EntryRow(title="Regex по имени процесса (пусто — любой)")
        self.src.set_text(self.rule.get("source", ""))
        g3.add(self.src)
        hint = Adw.ActionRow(title="Например: telegram|slack",
                             subtitle="Best-effort: через порталы источник может не определяться")
        g3.add(hint)
        page.add(g3)

        g4 = Adw.PreferencesGroup(title="Проверка")
        self.test = Adw.EntryRow(title="Вставьте ссылку для проверки шаблона")
        self.test_res = Adw.ActionRow(title="Результат", subtitle="Введите ссылку выше")
        self.test.connect("changed", self._test)
        self.pattern.connect("changed", self._test)
        self.mtype.connect("notify::selected", self._test)
        g4.add(self.test)
        g4.add(self.test_res)
        page.add(g4)

        g5 = Adw.PreferencesGroup()
        save = Adw.ButtonRow(title="Сохранить")
        save.add_css_class("suggested-action")
        save.connect("activated", self._save)
        g5.add(save)
        if rule:
            dele = Adw.ButtonRow(title="Удалить правило")
            dele.add_css_class("destructive-action")
            dele.connect("activated", self._delete)
            g5.add(dele)
        page.add(g5)

        self._rebuild_profiles()

    def _selected_browser(self):
        idx = self.browser.get_selected()
        if idx <= 0 or idx > len(self.win.browsers):
            return None
        return self.win.browsers[idx - 1]

    def _rebuild_profiles(self):
        b = self._selected_browser()
        self._profiles_list = get_profiles(b) if b else []
        names = ["По умолчанию"] + [
            p["name"] + (" (основной)" if p["default"] else "") for p in self._profiles_list]
        self.profile.set_model(Gtk.StringList.new(names))
        stored = self.rule.get("profile", "")
        sel = 0
        for i, p in enumerate(self._profiles_list, 1):
            if p["value"] == stored:
                sel = i
                break
        self.profile.set_selected(sel)
        self.app.set_sensitive(bool(b and b.family == "chromium"))

    def _partial(self) -> dict:
        idx = self.mtype.get_selected()
        return {"match": MATCH_TYPES[idx] if 0 <= idx < len(MATCH_TYPES) else "contains",
                "pattern": self.pattern.get_text().strip()}

    def _test(self, *_):
        raw = self.test.get_text().strip()
        if not raw:
            self.test_res.set_subtitle("Введите ссылку выше")
            return
        r = self._partial()
        err = pattern_error(r)
        if err:
            self.test_res.set_subtitle(esc(f"Ошибка в шаблоне: {err}"))
            return
        url, uerr = normalize_url(raw, self.win.cfg)
        if uerr:
            self.test_res.set_subtitle(esc(f"✗ {uerr}"))
            return
        ok = pattern_matches(r, url)
        self.test_res.set_subtitle("✓ Ссылка подходит под шаблон" if ok else "✗ Не подходит")

    def _save(self, *_):
        r = self._partial()
        if not r["pattern"]:
            self.pattern.add_css_class("error")
            self.add_toast(Adw.Toast(title="Укажите шаблон"))
            return
        err = pattern_error(r)
        if err:
            self.pattern.add_css_class("error")
            self.add_toast(Adw.Toast(title=f"Ошибка в шаблоне: {err}"))
            return
        self.pattern.remove_css_class("error")
        b = self._selected_browser()
        pidx = self.profile.get_selected()
        profile = (self._profiles_list[pidx - 1]["value"]
                   if 0 < pidx <= len(self._profiles_list) else "")
        rule = {
            "id": self.rule.get("id") or new_id(),
            "name": self.name.get_text().strip(),
            "enabled": self.rule.get("enabled", True),
            "match": r["match"],
            "pattern": r["pattern"],
            "source": self.src.get_text().strip(),
            "browser": b.id if b else "ask",
            "profile": profile,
            "args": self.args.get_text().strip(),
            "app_mode": bool(self.app.get_active()),
        }
        self.win.upsert_rule(rule)
        self.win.toast("Правило сохранено")
        self.close()

    def _delete(self, *_):
        dlg = Adw.AlertDialog(heading="Удалить правило?", body="Действие нельзя отменить.")
        dlg.add_response("cancel", "Отмена")
        dlg.add_response("del", "Удалить")
        dlg.set_response_appearance("del", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_resp(_d, resp):
            if resp == "del":
                self.win.delete_rule(self.rule)
                self.win.toast("Правило удалено")
                self.close()

        dlg.connect("response", on_resp)
        dlg.present(self)
```

### `linktamer/ui/browsers_page.py`
```python
from __future__ import annotations

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib

from ..config import new_id
from ..router import launch_browser
from .common import browser_image, esc

GROUP_ORDER = [
    ("system", "Системные"), ("user", "Пользовательские (~/.local, ~/bin)"),
    ("flatpak", "Flatpak"), ("snap", "Snap"), ("appimage", "AppImage"),
    ("custom", "Добавленные вручную"),
]


class BrowsersPage:
    def __init__(self, win):
        self.win = win
        self._loading = False
        self._groups = []
        self.widget = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        self.title = Adw.WindowTitle(title="Браузеры")
        hb.set_title_widget(self.title)
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Пересканировать")
        refresh.connect("clicked", lambda *_: (self.win.rescan(), self.win.toast("Список обновлён")))
        hb.pack_start(refresh)
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Добавить свой браузер")
        add.connect("clicked", lambda *_: CustomDialog(self.win, None).present(self.win))
        hb.pack_start(add)
        self.widget.add_top_bar(hb)
        self.prefs = Adw.PreferencesPage()
        self.widget.set_content(self.prefs)
        self.rebuild()

    def rebuild(self):
        self._loading = True
        for g in self._groups:
            self.prefs.remove(g)
        self._groups = []
        self.title.set_description(f"Найдено: {len(self.win.browsers)}")
        if not self.win.browsers:
            g = Adw.PreferencesGroup()
            g.add(Adw.ActionRow(title="Ничего не найдено",
                                subtitle="Установите браузер или добавьте его вручную кнопкой «+»"))
            self.prefs.add(g)
            self._groups.append(g)
        for src, label in GROUP_ORDER:
            bs = [b for b in self.win.browsers if b.source == src]
            if not bs:
                continue
            g = Adw.PreferencesGroup(title=label)
            for b in bs:
                g.add(self._row(b))
            self.prefs.add(g)
            self._groups.append(g)
        self._loading = False

    def _row(self, b) -> Adw.ActionRow:
        row = Adw.ActionRow(title=esc(b.name), subtitle=esc(b.exec_display))
        row.add_prefix(browser_image(b))
        test = Gtk.Button(icon_name="media-playback-start-symbolic", css_classes=["flat"],
                          valign=Gtk.Align.CENTER, tooltip_text="Открыть example.com")
        test.connect("clicked", lambda _w, bb=b: self._test(bb))
        row.add_suffix(test)
        if b.source == "custom":
            edit = Gtk.Button(icon_name="document-edit-symbolic", css_classes=["flat"],
                              valign=Gtk.Align.CENTER, tooltip_text="Изменить")
            edit.connect("clicked", lambda _w, bb=b: CustomDialog(self.win, bb).present(self.win))
            row.add_suffix(edit)
        hidden = self.win.cfg["browsers"].get("hidden", [])
        sw = Gtk.Switch(active=b.id not in hidden, valign=Gtk.Align.CENTER,
                        tooltip_text="Показывать в окне выбора")
        sw.connect("notify::active", lambda s, _p, bb=b: self._visible(bb, s.get_active()))
        row.add_suffix(sw)
        return row

    def _test(self, b):
        _argv, err = launch_browser(b, "https://example.com")
        self.win.toast(f"Не удалось запустить {b.name}: {err}" if err else f"Запущен {b.name}")

    def _visible(self, b, active):
        if self._loading:
            return
        hidden = self.win.cfg["browsers"].setdefault("hidden", [])
        if active and b.id in hidden:
            hidden.remove(b.id)
        if not active and b.id not in hidden:
            hidden.append(b.id)
        self.win.save()


class CustomDialog(Adw.PreferencesDialog):
    def __init__(self, win, browser=None):
        super().__init__(title="Изменить браузер" if browser else "Свой браузер")
        self.win = win
        self.browser = browser
        self.stored = {}
        if browser:
            self.stored = next((c for c in win.cfg["browsers"]["custom"]
                                if c.get("id") == browser.id), {})
        page = Adw.PreferencesPage()
        self.add(page)
        g = Adw.PreferencesGroup()
        self.name = Adw.EntryRow(title="Название")
        self.name.set_text(self.stored.get("name", browser.name if browser else ""))
        self.exe = Adw.EntryRow(title="Команда или путь к исполняемому файлу")
        self.exe.set_text(self.stored.get("exec", ""))
        browse = Gtk.Button(icon_name="document-open-symbolic", css_classes=["flat"],
                            valign=Gtk.Align.CENTER, tooltip_text="Выбрать файл")
        browse.connect("clicked", self._browse)
        self.exe.add_suffix(browse)
        self.args = Adw.EntryRow(title="Аргументы (применяются всегда)")
        self.args.set_text(self.stored.get("args", ""))
        self.icon = Adw.EntryRow(title="Иконка: имя из темы или путь к файлу")
        self.icon.set_text(self.stored.get("icon", ""))
        for w in (self.name, self.exe, self.args, self.icon):
            g.add(w)
        page.add(g)
        g2 = Adw.PreferencesGroup()
        save = Adw.ButtonRow(title="Сохранить")
        save.add_css_class("suggested-action")
        save.connect("activated", self._save)
        g2.add(save)
        if browser:
            dele = Adw.ButtonRow(title="Удалить")
            dele.add_css_class("destructive-action")
            dele.connect("activated", self._delete)
            g2.add(dele)
        page.add(g2)

    def _browse(self, *_):
        fd = Gtk.FileDialog(title="Исполняемый файл браузера")

        def cb(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            path = f.get_path()
            self.exe.set_text(path)
            if not self.name.get_text().strip():
                self.name.set_text(f.get_basename())

        fd.open(self.win, None, cb)

    def _save(self, *_):
        name, exe = self.name.get_text().strip(), self.exe.get_text().strip()
        if not name or not exe:
            self.add_toast(Adw.Toast(title="Заполните название и команду"))
            return
        cid = self.stored.get("id") or new_id()
        entry = {"id": cid, "name": name, "exec": exe,
                 "args": self.args.get_text().strip(), "icon": self.icon.get_text().strip()}
        custom = self.win.cfg["browsers"]["custom"]
        for i, c in enumerate(custom):
            if c.get("id") == cid:
                custom[i] = entry
                break
        else:
            custom.append(entry)
        self.win.save()
        self.win.rescan()
        self.win.toast("Браузер сохранён")
        self.close()

    def _delete(self, *_):
        cid = self.stored.get("id")
        self.win.cfg["browsers"]["custom"] = [
            c for c in self.win.cfg["browsers"]["custom"] if c.get("id") != cid]
        self.win.save()
        self.win.rescan()
        self.win.toast("Браузер удалён")
        self.close()
```

### `linktamer/ui/settings_page.py`
```python
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, GLib

from .. import config as cfgmod
from .. import router
from ..desktop import current_default, is_default, restore_default, set_as_default
from .common import esc


def _open_path(path: Path):
    target = path if path.exists() else path.parent
    subprocess.Popen(["xdg-open", str(target)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


class SettingsPage:
    def __init__(self, win):
        self.win = win
        self._loading = False
        self._groups = []
        self.widget = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.set_title_widget(Adw.WindowTitle(title="Настройки"))
        self.widget.add_top_bar(hb)
        self.prefs = Adw.PreferencesPage()
        self.widget.set_content(self.prefs)
        self.rebuild()

    def rebuild(self):
        self._loading = True
        for g in self._groups:
            self.prefs.remove(g)
        self._groups = []
        s = self.win.cfg["settings"]

        g = Adw.PreferencesGroup(title="Оформление")
        self.theme = Adw.ComboRow(title="Тема")
        self.theme.set_model(Gtk.StringList.new(["Системная", "Тёмная", "Светлая"]))
        self.theme.set_selected({"system": 0, "dark": 1, "light": 2}.get(s.get("theme", "system"), 0))
        self.theme.connect("notify::selected", self._theme)
        g.add(self.theme)
        self._add(g)

        g = Adw.PreferencesGroup(title="Окно выбора")
        self.timeout = Adw.SpinRow.new_with_range(0, 120, 1)
        self.timeout.set_title("Таймаут автовыбора, с")
        self.timeout.set_subtitle("0 — ждать решения вручную; иначе откроется браузер по умолчанию")
        self.timeout.set_value(int(s.get("picker_timeout", 0) or 0))
        self.timeout.connect("notify::value",
                             lambda r, _p: self._set("picker_timeout", int(r.get_value())))
        self.remember = Adw.SwitchRow(title="«Запомнить для домена»",
                                      subtitle="Показывать флажок в окне выбора",
                                      active=bool(s.get("picker_remember", True)))
        self.remember.connect("notify::active",
                              lambda r, _p: self._set("picker_remember", r.get_active()))
        self.source = Adw.SwitchRow(title="Определять приложение-источник",
                                    subtitle="Через /proc; при запуске через порталы может не работать",
                                    active=bool(s.get("source_detection", True)))
        self.source.connect("notify::active",
                            lambda r, _p: self._set("source_detection", r.get_active()))
        for w in (self.timeout, self.remember, self.source):
            g.add(w)
        self._add(g)

        g = Adw.PreferencesGroup(title="Браузер по умолчанию")
        self.def_row = Adw.ActionRow(title="Обработчик http/https")
        self._update_default_row()
        btn = Gtk.Button(label="Сделать основным", css_classes=["suggested-action"],
                         valign=Gtk.Align.CENTER)
        btn.connect("clicked", self._set_default)
        self.def_row.add_suffix(btn)
        self.def_row.set_activatable_widget(btn)
        g.add(self.def_row)
        prev = self.win.cfg.get("previous_default", "")
        self.restore_row = Adw.ActionRow(title="Вернуть прежний браузер",
                                         subtitle=esc(prev or "нет сохранённого"))
        rb = Gtk.Button(label="Вернуть", valign=Gtk.Align.CENTER, sensitive=bool(prev))
        rb.connect("clicked", self._restore)
        self.restore_row.add_suffix(rb)
        g.add(self.restore_row)
        self._add(g)

        g = Adw.PreferencesGroup(title="Диагностика")
        test = Adw.ActionRow(title="Проверить ссылку",
                             subtitle="Показать, какое правило сработает", activatable=True)
        test.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        test.connect("activated", lambda *_: TestDialog(self.win).present(self.win))
        g.add(test)
        self.logsw = Adw.SwitchRow(title="Вести журнал", subtitle=str(cfgmod.LOG_PATH),
                                   active=bool(s.get("log_enabled", True)))
        self.logsw.connect("notify::active",
                           lambda r, _p: self._set("log_enabled", r.get_active()))
        g.add(self.logsw)
        openlog = Adw.ActionRow(title="Открыть журнал", activatable=True)
        openlog.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        openlog.connect("activated", lambda *_: _open_path(cfgmod.LOG_PATH))
        g.add(openlog)
        self._add(g)

        g = Adw.PreferencesGroup(title="Конфигурация", description=str(cfgmod.CONFIG_PATH))
        export = Adw.ButtonRow(title="Экспорт настроек…")
        export.connect("activated", self._export)
        imp = Adw.ButtonRow(title="Импорт настроек…")
        imp.connect("activated", self._import)
        opend = Adw.ButtonRow(title="Открыть папку конфигурации")
        opend.connect("activated", lambda *_: _open_path(cfgmod.CONFIG_DIR))
        reset = Adw.ButtonRow(title="Сбросить всё")
        reset.add_css_class("destructive-action")
        reset.connect("activated", self._reset)
        for w in (export, imp, opend, reset):
            g.add(w)
        self._add(g)
        self._loading = False

    def _add(self, g):
        self.prefs.add(g)
        self._groups.append(g)

    def _set(self, key, value):
        if self._loading:
            return
        self.win.cfg["settings"][key] = value
        self.win.save()

    def _theme(self, row, _p):
        if self._loading:
            return
        self._set("theme", ["system", "dark", "light"][row.get_selected()])
        self.win.apply_theme()

    def _update_default_row(self):
        if is_default():
            self.def_row.set_subtitle("LinkTamer — всё настроено ✓")
        else:
            self.def_row.set_subtitle(esc(f"Сейчас: {current_default() or 'не определён'}"))

    def _set_default(self, *_):
        ok, msg = set_as_default(self.win.cfg)
        self.win.toast(msg)
        self.rebuild()

    def _restore(self, *_):
        _ok, msg = restore_default(self.win.cfg)
        self.win.toast(msg)
        self.rebuild()

    def _export(self, *_):
        fd = Gtk.FileDialog(title="Экспорт настроек", initial_name="linktamer-config.json")

        def cb(d, res):
            try:
                f = d.save_finish(res)
            except GLib.Error:
                return
            try:
                Path(f.get_path()).write_text(
                    json.dumps(self.win.cfg, ensure_ascii=False, indent=2), encoding="utf-8")
                self.win.toast("Настройки экспортированы")
            except OSError as e:
                self.win.toast(f"Ошибка записи: {e}")

        fd.save(self.win, None, cb)

    def _import(self, *_):
        fd = Gtk.FileDialog(title="Импорт настроек")

        def cb(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            try:
                data = json.loads(Path(f.get_path()).read_text(encoding="utf-8"))
                if not isinstance(data, dict) or "rules" not in data:
                    raise ValueError("не похож на конфиг LinkTamer")
            except (OSError, ValueError, json.JSONDecodeError) as e:
                self.win.toast(f"Импорт не удался: {e}")
                return
            self.win.cfg = cfgmod.normalize(data)
            self.win.save()
            self.win.rescan()
            self.win.apply_theme()
            self.win.toast("Настройки импортированы")

        fd.open(self.win, None, cb)

    def _reset(self, *_):
        dlg = Adw.AlertDialog(heading="Сбросить настройки?",
                              body="Правила, свои браузеры и параметры будут удалены.")
        dlg.add_response("cancel", "Отмена")
        dlg.add_response("ok", "Сбросить")
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_resp(_d, resp):
            if resp == "ok":
                self.win.cfg = cfgmod.defaults()
                self.win.save()
                self.win.rescan()
                self.win.apply_theme()
                self.win.toast("Настройки сброшены")

        dlg.connect("response", on_resp)
        dlg.present(self.win)


class TestDialog(Adw.PreferencesDialog):
    def __init__(self, win):
        super().__init__(title="Проверка ссылки")
        self.win = win
        page = Adw.PreferencesPage()
        self.add(page)
        g = Adw.PreferencesGroup()
        self.entry = Adw.EntryRow(title="Ссылка")
        g.add(self.entry)
        page.add(g)
        g2 = Adw.PreferencesGroup(title="Трассировка решения")
        self.label = Gtk.Label(label="Введите ссылку — покажем весь путь решения.",
                               xalign=0, wrap=True, selectable=True,
                               css_classes=["dim-label", "monospace"],
                               margin_top=6, margin_bottom=12, margin_start=12, margin_end=12)
        g2.add(self.label)
        page.add(g2)
        self.entry.connect("changed", self._update)

    def _update(self, *_):
        u = self.entry.get_text().strip()
        if not u:
            self.label.set_text("Введите ссылку — покажем весь путь решения.")
            return
        self.label.set_text("\n".join(router.explain(self.win.cfg, u)))
```

### `linktamer/ui/picker.py`
```python
"""Окно выбора браузера: поиск, 1–9, Enter/Esc, таймаут, «запомнить для домена»."""
from __future__ import annotations

from urllib.parse import urlsplit


def run_picker(url: str, browsers: list, cfg: dict) -> dict | None:
    if not browsers:
        return None
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw, Gio, GLib, Gdk

    from ..config import APP_ID
    from ..detect import SOURCE_RU
    from .common import apply_theme, browser_image, ensure_ui_init, esc

    result: dict = {}

    class PickerApp(Adw.Application):
        def __init__(self):
            super().__init__(application_id=APP_ID + ".picker",
                             flags=Gio.ApplicationFlags.NON_UNIQUE)

        def do_activate(self):
            ensure_ui_init()
            apply_theme(cfg)
            win = Adw.ApplicationWindow(application=self, title="Открыть ссылку",
                                        default_width=500, resizable=False)
            tv = Adw.ToolbarView()
            tv.add_top_bar(Adw.HeaderBar())
            win.set_content(tv)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                          margin_top=6, margin_bottom=18, margin_start=18, margin_end=18)

            url_row = Adw.EntryRow(title="Ссылка (можно исправить)")
            url_row.set_text(url)
            copy = Gtk.Button(icon_name="edit-copy-symbolic", css_classes=["flat"],
                              valign=Gtk.Align.CENTER, tooltip_text="Копировать")
            copy.connect("clicked", lambda *_: Gdk.Display.get_default().get_clipboard()
                         .set_text(url_row.get_text(), -1))
            url_row.add_suffix(copy)
            box.append(url_row)

            search = Gtk.SearchEntry(
                placeholder_text="Фильтр · Enter — первый · 1–9 — выбор · Esc — отмена")
            box.append(search)

            lb = Gtk.ListBox(css_classes=["boxed-list"],
                             selection_mode=Gtk.SelectionMode.NONE)
            sc = Gtk.ScrolledWindow(vexpand=True, propagate_natural_height=True,
                                    max_content_height=380)
            sc.set_child(lb)
            box.append(sc)

            bottom = Gtk.Box(spacing=12)
            host = urlsplit(url).hostname or ""
            remember = None
            if cfg["settings"].get("picker_remember", True) and host:
                remember = Gtk.CheckButton(label=f"Запомнить для {host}")
                bottom.append(remember)
            cd_label = Gtk.Label(css_classes=["dim-label"], halign=Gtk.Align.END, hexpand=True)
            bottom.append(cd_label)
            box.append(bottom)
            tv.set_content(box)

            filtered: list = []
            timer = {"left": 0, "active": False}

            def refill():
                nonlocal filtered
                while True:
                    r = lb.get_row_at_index(0)
                    if r is None:
                        break
                    lb.remove(r)
                q = search.get_text().lower()
                filtered = [b for b in browsers if q in b.name.lower()]
                for i, b in enumerate(filtered):
                    row = Adw.ActionRow(title=esc(b.name),
                                        subtitle=esc(SOURCE_RU.get(b.source, b.source)),
                                        activatable=True)
                    row.add_prefix(browser_image(b))
                    if i < 9:
                        row.add_suffix(Gtk.Label(label=str(i + 1),
                                                 css_classes=["shortcut-badge"],
                                                 valign=Gtk.Align.CENTER))
                    row.connect("activated", lambda _r, bb=b: choose(bb))
                    lb.append(row)

            def cancel_timer():
                timer["active"] = False
                cd_label.set_text("")

            def choose(b, auto=False):
                cancel_timer()
                result["choice"] = {
                    "browser": b.id,
                    "url": url_row.get_text().strip() or url,
                    "remember": (not auto) and remember is not None and remember.get_active(),
                }
                win.close()

            search.connect("search-changed", lambda *_: (cancel_timer(), refill()))

            kc = Gtk.EventControllerKey()
            kc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

            def on_key(_c, keyval, _code, _state):
                cancel_timer()
                if keyval == Gdk.KEY_Escape:
                    win.close()
                    return True
                if not search.get_text() and Gdk.KEY_1 <= keyval <= Gdk.KEY_9:
                    i = keyval - Gdk.KEY_1
                    if i < len(filtered):
                        choose(filtered[i])
                        return True
                if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and filtered:
                    choose(filtered[0])
                    return True
                return False

            kc.connect("key-pressed", on_key)
            win.add_controller(kc)

            t = int(cfg["settings"].get("picker_timeout", 0) or 0)
            if t > 0:
                target = next((x for x in browsers
                               if x.id == cfg["settings"].get("fallback_browser")), browsers[0])
                timer.update(left=t, active=True)
                cd_label.set_text(f"{target.name} через {t} с")

                def tick():
                    if not timer["active"]:
                        return GLib.SOURCE_REMOVE
                    timer["left"] -= 1
                    if timer["left"] <= 0:
                        choose(target, auto=True)
                        return GLib.SOURCE_REMOVE
                    cd_label.set_text(f"{target.name} через {timer['left']} с")
                    return GLib.SOURCE_CONTINUE

                GLib.timeout_add_seconds(1, tick)

            refill()
            win.present()

    PickerApp().run(None)
    return result.get("choice")
```

---

## Ресурсы

### `linktamer/data/style.css`
```css
.shortcut-badge {
  background: alpha(currentColor, 0.08);
  border-radius: 9px;
  padding: 2px 9px;
  font-weight: 600;
}

.monospace {
  font-family: monospace;
}
```

### `linktamer/data/icons/hicolor/scalable/apps/dev.linktamer.svg`
```svg
<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#3584e4"/>
      <stop offset="1" stop-color="#9141ac"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="112" height="112" rx="28" fill="url(#g)"/>
  <path d="M40 64 H56 C66 64 70 56 76 48 C80 42 84 40 88 40"
        stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round"/>
  <path d="M56 64 C66 64 70 72 76 80 C80 86 84 88 88 88"
        stroke="#fff" stroke-width="8" fill="none" stroke-linecap="round" opacity="0.85"/>
  <circle cx="34" cy="64" r="9" fill="#fff"/>
  <circle cx="96" cy="40" r="9" fill="#fff"/>
  <circle cx="96" cy="88" r="9" fill="#fff"/>
</svg>
```

### `assets/dev.linktamer.desktop`
```ini
[Desktop Entry]
Type=Application
Name=LinkTamer
GenericName=Маршрутизатор ссылок
Comment=Открывает каждую ссылку в нужном браузере
Exec=linktamer open %u
TryExec=linktamer
Icon=dev.linktamer
Terminal=false
Categories=Network;Settings;
Keywords=browser;router;links;браузер;ссылки;
MimeType=x-scheme-handler/http;x-scheme-handler/https;
StartupNotify=true
```

> Один .desktop работает и как обработчик ссылок (`linktamer open %u`), и как ярлык меню: без URL команда `open` открывает окно настроек. `linktamer set-default` дополнительно перезаписывает `Exec` абсолютным путём — надёжно при запуске через порталы.

---

## Установка и пакетирование

### `Makefile`
```makefile
PREFIX  ?= $(HOME)/.local
LIBDIR  := $(PREFIX)/lib/linktamer
BINDIR  := $(PREFIX)/bin
APPDIR  := $(PREFIX)/share/applications
ICONDIR := $(PREFIX)/share/icons/hicolor/scalable/apps

.PHONY: install uninstall test

install:
	install -d "$(LIBDIR)" "$(BINDIR)" "$(APPDIR)" "$(ICONDIR)"
	rm -rf "$(LIBDIR)/linktamer"
	cp -r linktamer "$(LIBDIR)/"
	find "$(LIBDIR)" -name '__pycache__' -type d -exec rm -rf {} +
	sed 's|@LIBDIR@|$(LIBDIR)|g' packaging/linktamer.in > "$(BINDIR)/linktamer"
	chmod +x "$(BINDIR)/linktamer"
	install -m644 assets/dev.linktamer.desktop "$(APPDIR)/dev.linktamer.desktop"
	install -m644 linktamer/data/icons/hicolor/scalable/apps/dev.linktamer.svg "$(ICONDIR)/dev.linktamer.svg"
	-update-desktop-database "$(APPDIR)" 2>/dev/null
	@echo ""
	@echo "Готово! Далее: linktamer set-default && linktamer"

uninstall:
	rm -rf "$(LIBDIR)" "$(BINDIR)/linktamer"
	rm -f "$(APPDIR)/dev.linktamer.desktop" "$(ICONDIR)/dev.linktamer.svg"
	-update-desktop-database "$(APPDIR)" 2>/dev/null

test:
	python -m pytest -q
```

### `packaging/linktamer.in`
```sh
#!/bin/sh
export PYTHONPATH="@LIBDIR@${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m linktamer "$@"
```

### `packaging/PKGBUILD`
```bash
# Сборка из локального чекаута: cd packaging && makepkg -si
pkgname=linktamer
pkgver=1.0.0
pkgrel=1
pkgdesc="Умный маршрутизатор ссылок: выбирает браузер по правилам (аналог Browser Tamer)"
arch=(any)
url="https://github.com/yourname/linktamer"
license=(MIT)
depends=(python python-gobject gtk4 libadwaita xdg-utils)
makedepends=(python-build python-installer python-setuptools python-wheel)
install=linktamer.install
source=()
options=(!debug)

build() {
  cd "$startdir/.."
  python -m build --wheel --no-isolation --outdir "$srcdir/dist"
}

package() {
  python -m installer --destdir="$pkgdir" "$srcdir"/dist/*.whl
  cd "$startdir/.."
  install -Dm644 assets/dev.linktamer.desktop \
    "$pkgdir/usr/share/applications/dev.linktamer.desktop"
  install -Dm644 linktamer/data/icons/hicolor/scalable/apps/dev.linktamer.svg \
    "$pkgdir/usr/share/icons/hicolor/scalable/apps/dev.linktamer.svg"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
```

### `packaging/linktamer.install`
```bash
post_install() {
  update-desktop-database -q /usr/share/applications
  gtk-update-icon-cache -qtf /usr/share/icons/hicolor || true
}
post_upgrade() { post_install; }
post_remove()  { post_install; }
```

### `pyproject.toml`
```toml
[build-system]
requires = ["setuptools>=61", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "linktamer"
version = "1.0.0"
description = "Умный маршрутизатор ссылок для Linux (аналог Browser Tamer)"
readme = "README.md"
requires-python = ">=3.10"
license = { text = "MIT" }
# PyGObject/GTK ставятся системно: sudo pacman -S python-gobject gtk4 libadwaita
dependencies = []

[project.scripts]
linktamer = "linktamer.cli:main"

[tool.setuptools.packages.find]
include = ["linktamer*"]

[tool.setuptools.package-data]
linktamer = ["data/style.css", "data/icons/hicolor/scalable/apps/*.svg"]
```

### `.gitignore`
```
__pycache__/
*.py[cod]
build/
dist/
*.egg-info/
.pytest_cache/
packaging/pkg/
packaging/src/
packaging/*.pkg.tar.*
packaging/*.log
docs/screenshots/*.png
```

---

## Тесты

### `tests/test_rules.py`
```python
from linktamer.rules import find_rule, pattern_matches, rule_matches, wildcard_to_regex


def R(**kw):
    base = {"enabled": True, "match": "contains", "pattern": "", "source": ""}
    base.update(kw)
    return base


def test_contains_case_insensitive():
    assert pattern_matches(R(pattern="SoLaR"), "https://solar.company.ru/x")
    assert not pattern_matches(R(pattern="solar"), "https://example.com")


def test_domain_and_subdomains():
    r = R(match="domain", pattern="telemost.yandex.ru")
    assert pattern_matches(r, "https://telemost.yandex.ru/j/123")
    assert pattern_matches(r, "https://sub.telemost.yandex.ru:443/x")
    assert not pattern_matches(r, "https://evil-telemost.yandex.ru/x")
    assert not pattern_matches(r, "https://yandex.ru/telemost.yandex.ru")


def test_wildcard():
    r = R(match="wildcard", pattern="*jira*/browse/*")
    assert pattern_matches(r, "https://my.jira.host/browse/ABC-1")
    assert not pattern_matches(r, "https://jira.host/wiki")
    assert wildcard_to_regex("a?c*") == r"a.c.*"


def test_regex_and_invalid():
    r = R(match="regex", pattern=r"(solar|derscanner|10\.208)")
    assert pattern_matches(r, "http://10.208.1.5/")
    assert not pattern_matches(r, "https://10x208.example.com")
    assert not pattern_matches(R(match="regex", pattern="("), "https://a")


def test_source_and_enabled():
    r = R(pattern="docs", source="telegram")
    assert rule_matches(r, "https://docs.a", "TelegramDesktop telegram-desktop")
    assert not rule_matches(r, "https://docs.a", "slack")
    assert not rule_matches(r, "https://docs.a", "")
    assert not rule_matches(R(pattern="docs", enabled=False), "https://docs.a")


def test_first_match_wins():
    cfg = {"rules": [R(pattern="example", browser="a"), R(pattern="example.com", browser="b")]}
    assert find_rule(cfg, "https://example.com")["browser"] == "a"
```

### `tests/test_desktop.py`
```python
from linktamer.desktop import URL_TOKEN, build_launch_argv, exec_to_argv, split_exec


def test_split_exec_quotes_and_escapes():
    assert split_exec(r'"my app" --x "a \"b\""') == ["my app", "--x", 'a "b"']
    assert split_exec(r"a\ b c") == ["a b", "c"]


def test_exec_to_argv_field_codes():
    assert exec_to_argv("/usr/bin/brave-browser %U") == ["/usr/bin/brave-browser", URL_TOKEN]
    assert exec_to_argv("app --url=%u %%") == ["app", f"--url={URL_TOKEN}", "%"]
    assert exec_to_argv("app %f %i %c") == ["app"]


def test_flatpak_exec():
    argv = exec_to_argv("flatpak run --file-forwarding org.mozilla.firefox @@u %u @@")
    assert argv == ["flatpak", "run", "--file-forwarding", "org.mozilla.firefox", URL_TOKEN]


def test_build_launch_argv():
    assert build_launch_argv(["brave"], "https://x") == ["brave", "https://x"]
    assert build_launch_argv(["edge", URL_TOKEN], "https://x",
                             ["--new-window"], app_mode=True) == \
challenge := ["edge", "--new-window", "--app=https://x"]
    assert build_launch_argv(["z", URL_TOKEN], "u", ["-P", "work"]) == ["z", "-P", "work", "u"]
```

*(в третьей строке `test_build_launch_argv` уберите случайный артефакт — правильный вариант ниже)*

```python
def test_build_launch_argv():
    assert build_launch_argv(["brave"], "https://x") == ["brave", "https://x"]
    assert build_launch_argv(["edge", URL_TOKEN], "https://x",
                             ["--new-window"], app_mode=True) == ["edge", "--new-window", "--app=https://x"]
    assert build_launch_argv(["z", URL_TOKEN], "u", ["-P", "work"]) == ["z", "-P", "work", "u"]
```

### `tests/test_urls.py`
```python
from linktamer.config import defaults
from linktamer.router import normalize_url


def test_adds_https():
    cfg = defaults()
    assert normalize_url("example.com/x", cfg)[0] == "https://example.com/x"


def test_rejects_dangerous():
    cfg = defaults()
    assert normalize_url("javascript:alert(1)", cfg)[1]
    assert normalize_url("file:///etc/passwd", cfg)[1]
    assert normalize_url("http://a\nb", cfg)[1]
    assert normalize_url("just text", cfg)[1]
    assert normalize_url("", cfg)[1]


def test_extra_schemes():
    cfg = defaults()
    cfg["settings"]["extra_schemes"] = ["mailto"]
    assert normalize_url("mailto:a@b.c", cfg)[0] == "mailto:a@b.c"
```

---

## Документация

### `README.md`
````markdown
# LinkTamer

**Умный маршрутизатор ссылок для Linux — аналог [Browser Tamer](https://www.aloneguid.uk/projects/bt/) с Windows.**
LinkTamer становится «браузером по умолчанию», перехватывает каждую ссылку и открывает её
в нужном браузере по вашим правилам — с нужным профилем и аргументами запуска.

Интерфейс: GTK4 + libadwaita — скруглённый, минималистичный, адаптивный, с тёмной темой.

![screenshot](docs/screenshots/main.png)
> Скриншоты добавьте в `docs/screenshots/` после первого запуска.

## Возможности

- 🔎 **Автообнаружение браузеров любым способом установки**: pacman/AUR, Flatpak, Snap,
  AppImage (`~/Applications`, `~/AppImages`, `~/bin`, `~/.local/bin`), бинарники в `PATH`,
  плюс добавление своих вручную (путь + постоянные аргументы + иконка).
- 📏 **Правила**: подстрока, домен (включая поддомены), маска `*`/`?`, regex.
  Порядок «первое совпадение», включение/выключение, перестановка, живой тестер шаблона.
- 👤 **Профили**: автоматически читаются `profiles.ini` (Firefox, Zen, LibreWolf, Floorp,
  Waterfox…) и `Local State` (Chrome, Chromium, Brave, Edge, Vivaldi, Opera…), включая Flatpak.
- ⚙️ **Параметры запуска**: дополнительные аргументы и app-режим `--app=URL` для Chromium-браузеров.
- 🪟 **Окно выбора (picker)**: поиск, клавиши `1–9`, `Enter`, `Esc`, таймаут автовыбора,
  «запомнить для домена» (создаёт правило), редактирование и копирование ссылки.
- 📡 **Правило по приложению-источнику** (best-effort через `/proc`): «ссылки из Telegram — в Brave».
- 🌗 Тёмная / светлая / системная тема.
- 🧪 Тестер ссылок с полной трассировкой решения, журнал, экспорт/импорт конфигурации.
- 🔁 Установка себя обработчиком http/https в один клик и откат к прежнему браузеру.
- 🛡 Безопасность: запуск только через `argv` (никакого shell), белый список схем ссылок.

## Требования

Arch Linux (или любой дистрибутив с GTK4/libadwaita):

```bash
sudo pacman -S --needed python python-gobject gtk4 libadwaita xdg-utils
```

## Установка

### Вариант A — пользовательская, без root (рекомендуется)

```bash
git clone https://github.com/yourname/linktamer.git
cd linktamer
make install            # ставит в ~/.local (bin, lib, applications, icons)
linktamer set-default   # делает LinkTamer обработчиком http/https
linktamer               # открывает окно настроек
```

### Вариант B — системная, через pacman

```bash
sudo pacman -S --needed base-devel python-build python-installer python-setuptools python-wheel
cd linktamer/packaging
makepkg -si
linktamer set-default
```

Удаление: `sudo pacman -Rns linktamer`.

### Вариант C — pipx

```bash
pipx install --system-site-packages .   # флаг обязателен: gi берётся из системы
```

### Проверка

```bash
linktamer doctor
linktamer test "https://telemost.yandex.ru/j/123456"
xdg-open "https://example.com"
```

## Перенос вашего bash-скрипта

Ваш скрипт (solar/derscanner/10.208 → Brave; Телемост и МТС Линк → Edge в app-режиме;
остальное → Zen) переносится один в один. Узнайте id браузеров командой `linktamer list`
и создайте `~/.config/linktamer/config.json`:

```json
{
  "settings": { "ask_when_no_match": false, "fallback_browser": "zen-browser" },
  "rules": [
    { "id": "work", "name": "Работа", "enabled": true,
      "match": "regex", "pattern": "(solar|derscanner|10\\.208)",
      "browser": "brave-browser", "profile": "", "args": "", "app_mode": false, "source": "" },
    { "id": "telemost", "name": "Телемост", "enabled": true,
      "match": "domain", "pattern": "telemost.yandex.ru",
      "browser": "microsoft-edge", "profile": "", "args": "--new-window", "app_mode": true, "source": "" },
    { "id": "mts", "name": "МТС Линк", "enabled": true,
      "match": "contains", "pattern": "mts-link",
      "browser": "microsoft-edge", "profile": "", "args": "--new-window", "app_mode": true, "source": "" }
  ],
  "browsers": { "custom": [], "hidden": [] }
}
```

То же самое можно nakликать в GUI за пару минут.

## Как это работает

```
приложение → xdg-open / портал → LinkTamer (обработчик http/https)
   → нормализация и проверка ссылки
   → определение приложения-источника (/proc, best-effort)
   → правила сверху вниз, первое совпадение
   → браузер + профиль + аргументы (+ --app)  → запуск
   → если совпадений нет: браузер по умолчанию ИЛИ окно выбора
```

## Правила

| Тип | Что делает | Пример |
|---|---|---|
| Подстрока | ищет текст в ссылке (без учёта регистра) | `mts-link` |
| Домен | точный домен и все поддомены, с учётом порта | `telemost.yandex.ru` |
| Маска | `*` — любое число символов, `?` — один; на всю ссылку | `*jira*/browse/*` |
| Regex | `re.search`, без учёта регистра | `(solar\|derscanner\|10\.208)` |

Дополнительно у правила есть:
- **Браузер** — любой найденный или «Спросить» (окно выбора);
- **Профиль** — из автоопределённого списка (`-P имя` / `--profile-directory=Каталог`);
- **Аргументы** — например `--new-window`, `--incognito`;
- **Режим приложения** — `--app=URL` (только Chromium-семейство; у Firefox SSB удалён);
- **Источник** — regex по имени процесса, например `telegram|slack`.

Правила проверяются сверху вниз, срабатывает первое. В редакторе правила есть поле
«Вставьте ссылку для проверки» — результат обновляется на лету.

## Окно выбора

| Клавиша | Действие |
|---|---|
| ввод текста | фильтр по имени браузера |
| `1`–`9` | открыть N-й браузер (когда фильтр пуст) |
| `Enter` | открыть первый в списке |
| `Esc` | отменить |

Ссылку можно исправить прямо в окне, скопировать кнопкой, а флажок
«Запомнить для домена» создаст доменное правило в начале списка.
Таймаут автовыбора настраивается (0 — ждать вечно).

## Приложение-источник: ограничения

LinkTamer идёт по цепочке родительских процессов (`/proc`) и находит приложение,
вызвавшее `xdg-open` (Telegram, Slack, почтовый клиент…). Если ссылка открывается через
**xdg-desktop-portal** (часто в GNOME/Flatpak-приложениях), цепочка обрывается на
портале — источник определить нельзя, и правила с источником не сработают.
Это ограничение всех подобных программ на Linux. Отключить определение можно в настройках.

## CLI

| Команда | Описание |
|---|---|
| `linktamer` / `linktamer gui` | окно настроек |
| `linktamer open URL…` | открыть ссылки по правилам (режим обработчика) |
| `linktamer URL` | то же, шорткат |
| `linktamer list` | найденные браузеры и их **id** |
| `linktamer test URL [--launch]` | трассировка решения (и опционально запуск) |
| `linktamer set-default` | стать обработчиком http/https |
| `linktamer restore-default` | вернуть прежний браузер |
| `linktamer status` | краткий статус |
| `linktamer doctor` | диагностика окружения |

## Конфигурация и данные

| Что | Где |
|---|---|
| Конфиг | `~/.config/linktamer/config.json` (атомарная запись, экспорт/импорт в GUI) |
| Журнал | `~/.local/state/linktamer/linktamer.log` (ротация 256 КБ × 3) |
| .desktop | `~/.local/share/applications/dev.linktamer.desktop` |

Полная схема — см. `linktamer/config.py::defaults()`. Битый конфиг автоматически
откладывается в `config.json.bad`, открытие ссылок не ломается.

## Безопасность

- Запуск браузеров только списком `argv`, **без shell** — инъекции команд невозможны.
- Разрешены только схемы `http`/`https` (дополнительные — через `settings.extra_schemes`).
- Ссылки с управляющими символами отклоняются; строки `Exec` разбираются по спецификации
  freedesktop (кавычки, экранирование, field-коды, `@@` у Flatpak).

## FAQ / Решение проблем

- **GUI не запускается** — `linktamer doctor`; доустановите `python-gobject gtk4 libadwaita`.
- **Ссылки открываются в старом браузере** — `linktamer status`, затем `linktamer set-default`;
  в GNOME проверьте «Приложения по умолчанию → Веб». Firefox/KDE иногда кэшируют обработчик — перелогиньтесь.
- **Ссылки внутри браузера не перехватываются** — так и задумано: браузер открывает свои
  ссылки сам. Это ограничение всех роутеров (включая Browser Tamer).
- **AppImage не найден** — положите его в `~/Applications` или добавьте вручную («Браузеры → +»).
- **Профили Flatpak-браузера** — читаются из `~/.var/app/<AppID>/…` автоматически.
- **Нужен портативный браузер с флагами** — добавьте его вручную: команда + постоянные аргументы.

## Удаление

```bash
linktamer restore-default   # вернуть прежний браузер
make uninstall              # или: sudo pacman -Rns linktamer
rm -rf ~/.config/linktamer ~/.local/state/linktamer   # данные (по желанию)
```

## Разработка

```bash
python -m pytest -q         # или: make test
python -m linktamer         # запуск GUI из чекаута
```

Ядро (`config/desktop/detect/profiles/rules/source/router/cli`) не зависит от GTK —
GTK импортируется лениво только для GUI и окна выбора.

**Roadmap:** иконка в трее, глобальный хоткей «открыть буфер обмена»,
правила-цепочки (открыть в нескольких браузерах), CLI-редактор правил.

## Лицензия

MIT — см. [LICENSE](LICENSE).
````

### `CHANGELOG.md`
```markdown
# Changelog

## 1.0.0
- Первый релиз: автообнаружение браузеров (pacman/Flatpak/Snap/AppImage/PATH/custom),
  правила (подстрока/домен/маска/regex + источник), профили Firefox/Chromium,
  аргументы и app-режим, окно выбора (1–9/Enter/Esc/таймаут/запомнить),
  тёмная тема, тестер с трассировкой, журнал, экспорт/импорт,
  set-default/restore-default, PKGBUILD и make install.
```

### `LICENSE`
```
MIT License

Copyright (c) 2026 LinkTamer contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## Быстрый старт (сборка репозитория и установка)

```bash
mkdir linktamer && cd linktamer
# ...создать файлы из ответа выше...
sudo pacman -S --needed python python-gobject gtk4 libadwaita xdg-utils
make test                 # юнит-тесты ядра (GTK не нужен)
make install              # установка в ~/.local
linktamer set-default     # перехват http/https
linktamer                 # GUI: правила, браузеры, тёмная тема

git init && git add -A && git commit -m "LinkTamer 1.0.0"
```

**Важные замечания:**
1. В `tests/test_desktop.py` используйте исправленную версию `test_build_launch_argv` (второй блок).
2. Замените `yourname` в URL репозитория (`pyproject` не содержит URL, но `PKGBUILD`, `app.py`, README — содержат).
3. Ваш исходный скрипт переносится 1-в-1 — готовый JSON есть в README («Перенос вашего bash-скрипта»), включая `--new-window --app=` для Телемоста/МТС Линк и Zen как fallback.
4. Честные отличия от Browser Tamer, вынесенные в roadmap: трей-иконка и автообновление (в Arch эту роль выполняет pacman/AUR). Определение источника через порталы ограничено самой архитектурой Linux — это документировано.

Если хотите, следующим шагом могу добавить: трей-иконку (через StatusNotifierItem), правила «открыть в нескольких браузерах сразу», или перевод интерфейса на английский через gettext.