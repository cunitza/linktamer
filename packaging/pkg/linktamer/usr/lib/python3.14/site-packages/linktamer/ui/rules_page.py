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
        wt = Adw.WindowTitle(title="Правила")
        try:
            wt.set_property("subtitle", "сверху вниз · первое совпадение")
        except TypeError:
            pass
        hb.set_title_widget(wt)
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
