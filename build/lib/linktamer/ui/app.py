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
        # У Adw.WindowTitle нет свойства description (это из Gtk.HeaderBar/set_show_title_buttons):
        # есть только title и subtitle. subtitle появился в libadwaita 1.4.
        title = Adw.WindowTitle(title="LinkTamer")
        try:
            title.set_subtitle("маршрутизатор ссылок")
        except Exception:
            pass
        hb.set_title_widget(title)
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
