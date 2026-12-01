from app.dedup import dedup_hash, normalize_text


def test_case_and_whitespace_are_ignored():
    assert dedup_hash("Hello   World\n") == dedup_hash("  hello world ")


def test_different_text_gives_different_hash():
    assert dedup_hash("I need a quote") != dedup_hash("I need a demo")


def test_unicode_lookalikes_are_folded():
    assert normalize_text("ＨＥＬＬＯ") == "hello"


def test_hash_is_sha256_hex():
    h = dedup_hash("x")
    assert len(h) == 64 and all(c in "0123456789abcdef" for c in h)