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
