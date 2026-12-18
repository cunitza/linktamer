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
