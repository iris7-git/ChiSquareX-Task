import pytest

from app.domains import email_domain, is_free_email_domain, normalize_domain


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://www.Example.com/path?x=1", "example.com"),
        ("example.com.", "example.com"),
        ("http://example.com:8080", "example.com"),
        ("sub.example.co.uk", "sub.example.co.uk"),
        ("a@b.co", "b.co"),
        ("not a domain", None),
        ("localhost", None),
        ("-bad-.com", None),
        ("", None),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


def test_free_email_detection():
    assert is_free_email_domain("Gmail.com")
    assert not is_free_email_domain("freightpulse.com")


def test_email_domain():
    assert email_domain("neha@FreightPulse.com") == "freightpulse.com"
    assert email_domain("garbage") is None