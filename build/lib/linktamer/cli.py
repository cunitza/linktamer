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
