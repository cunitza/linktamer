from linktamer.config import defaults
from linktamer.router import normalize_url


def test_adds_https():
    cfg = defaults()
    assert normalize_url("example.com/x", cfg)[0] == "https://example.com/x"


def test_rejects_dangerous():
    cfg = defaults()
    assert normalize_url("javascript:alert(1)", cfg)[1]
    assert normalize_url("file:///etc/passwd", cfg)[1]
    assert normalize_url("http://a\nb", cfg)[1]
    assert normalize_url("just text", cfg)[1]
    assert normalize_url("", cfg)[1]


def test_extra_schemes():
    cfg = defaults()
    cfg["settings"]["extra_schemes"] = ["mailto"]
    assert normalize_url("mailto:a@b.c", cfg)[0] == "mailto:a@b.c"
