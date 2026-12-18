from linktamer.rules import find_rule, pattern_matches, rule_matches, wildcard_to_regex


def R(**kw):
    base = {"enabled": True, "match": "contains", "pattern": "", "source": ""}
    base.update(kw)
    return base


def test_contains_case_insensitive():
    assert pattern_matches(R(pattern="SoLaR"), "https://solar.company.ru/x")
    assert not pattern_matches(R(pattern="solar"), "https://example.com")


def test_domain_and_subdomains():
    r = R(match="domain", pattern="telemost.yandex.ru")
    assert pattern_matches(r, "https://telemost.yandex.ru/j/123")
    assert pattern_matches(r, "https://sub.telemost.yandex.ru:443/x")
    assert not pattern_matches(r, "https://evil-telemost.yandex.ru/x")
    assert not pattern_matches(r, "https://yandex.ru/telemost.yandex.ru")


def test_wildcard():
    r = R(match="wildcard", pattern="*jira*/browse/*")
    assert pattern_matches(r, "https://my.jira.host/browse/ABC-1")
    assert not pattern_matches(r, "https://jira.host/wiki")
    assert wildcard_to_regex("a?c*") == r"a.c.*"


def test_regex_and_invalid():
    r = R(match="regex", pattern=r"(solar|derscanner|10\.208)")
    assert pattern_matches(r, "http://10.208.1.5/")
    assert not pattern_matches(r, "https://10x208.example.com")
    assert not pattern_matches(R(match="regex", pattern="("), "https://a")


def test_source_and_enabled():
    r = R(pattern="docs", source="telegram")
    assert rule_matches(r, "https://docs.a", "TelegramDesktop telegram-desktop")
    assert not rule_matches(r, "https://docs.a", "slack")
    assert not rule_matches(r, "https://docs.a", "")
    assert not rule_matches(R(pattern="docs", enabled=False), "https://docs.a")


def test_first_match_wins():
    cfg = {"rules": [R(pattern="example", browser="a"), R(pattern="example.com", browser="b")]}
    assert find_rule(cfg, "https://example.com")["browser"] == "a"
