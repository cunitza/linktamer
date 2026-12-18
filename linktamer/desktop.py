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
