"""Модель правил и сопоставление ссылок."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

MATCH_TYPES = ["contains", "domain", "wildcard", "regex"]
MATCH_LABELS = {"contains": "подстрока", "domain": "домен", "wildcard": "маска", "regex": "regex"}


def wildcard_to_regex(pattern: str) -> str:
    return re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")


def get_host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def pattern_error(rule: dict) -> str | None:
    t, p = rule.get("match", "contains"), rule.get("pattern", "")
    if t in ("regex", "wildcard") and p:
        try:
            re.compile(p if t == "regex" else wildcard_to_regex(p))
        except re.error as e:
            return str(e)
    return None


def pattern_matches(rule: dict, url: str) -> bool:
    p = rule.get("pattern", "")
    if not p:
        return False
    t = rule.get("match", "contains")
    try:
        if t == "contains":
            return p.lower() in url.lower()
        if t == "domain":
            h, d = get_host(url), p.lower().strip().lstrip(".")
            return bool(h) and (h == d or h.endswith("." + d))
        if t == "wildcard":
            return re.fullmatch(wildcard_to_regex(p), url, re.IGNORECASE) is not None
        if t == "regex":
            return re.search(p, url, re.IGNORECASE) is not None
    except re.error:
        return False
    return False


def source_matches(rule: dict, source: str) -> bool:
    sp = (rule.get("source") or "").strip()
    if not sp:
        return True
    if not source:
        return False
    try:
        return re.search(sp, source, re.IGNORECASE) is not None
    except re.error:
        return False


def rule_matches(rule: dict, url: str, source: str = "") -> bool:
    return (rule.get("enabled", True)
            and source_matches(rule, source)
            and pattern_matches(rule, url))


def find_rule(cfg: dict, url: str, source: str = "") -> dict | None:
    for r in cfg["rules"]:
        if rule_matches(r, url, source):
            return r
    return None
