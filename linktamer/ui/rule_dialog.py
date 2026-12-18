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
