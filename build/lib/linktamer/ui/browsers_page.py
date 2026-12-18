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
        # У Adw.WindowTitle свойство называется subtitle, а не description
        try:
            self.title.set_subtitle(f"Найдено: {len(self.win.browsers)}")
        except Exception:
            pass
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
