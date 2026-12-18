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
