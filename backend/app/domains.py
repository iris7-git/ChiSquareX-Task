"""Domain/email normalisation shared by extraction grounding (Stage 2) and enrichment (Stage 3)."""

import re

FREE_EMAIL_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "ymail.com",
        "rocketmail.com", "outlook.com", "outlook.in", "hotmail.com", "hotmail.co.uk", "live.com",
        "live.in", "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me",
        "protonmail.com", "pm.me", "zoho.com", "zohomail.in", "gmx.com", "gmx.net", "mail.com",
        "yandex.com", "yandex.ru", "mail.ru", "rediffmail.com", "tutanota.com", "tuta.com",
        "fastmail.com", "hey.com", "inbox.com", "qq.com", "163.com", "126.com",
    }
)

# Labels of 1-63 chars, at least two labels, alphabetic TLD. Punycode (xn--) TLDs are
# intentionally unsupported (documented limitation).
_DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://")


def normalize_domain(value: str) -> str | None:
    """'https://www.Example.com:8080/a?b' -> 'example.com'; None if not a plausible hostname."""
    v = value.strip().strip("\"'<>()[]{}.,;:").lower()
    v = _SCHEME_RE.sub("", v)
    v = re.split(r"[/?#]", v, maxsplit=1)[0]
    v = v.rsplit("@", 1)[-1]  # drop userinfo
    v = v.split(":", 1)[0]  # drop port
    v = v.rstrip(".")
    if v.startswith("www."):
        v = v[4:]
    if len(v) > 253 or not _DOMAIN_RE.fullmatch(v):
        return None
    return v


def is_free_email_domain(domain: str) -> bool:
    return domain.lower() in FREE_EMAIL_DOMAINS


def email_domain(email: str) -> str | None:
    _, _, d = email.rpartition("@")
    return normalize_domain(d) if d else None