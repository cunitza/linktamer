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
