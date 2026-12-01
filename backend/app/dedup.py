import hashlib
import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Canonical form used ONLY for dedup. The stored raw_text is never altered by this.

    NFKC folds look-alike characters (full-width letters, ligatures), whitespace is
    collapsed, and casefold handles case more thoroughly than lower().
    """
    text = unicodedata.normalize("NFKC", text)
    return _WHITESPACE.sub(" ", text).strip().casefold()


def dedup_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()