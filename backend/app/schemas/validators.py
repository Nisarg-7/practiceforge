def ensure_storable_text(value: str) -> str:
    """Reject text that PostgreSQL or UTF-8 cannot store (these used to cause 500 errors).

    - NUL (\\x00): PostgreSQL text columns cannot contain it.
    - Lone surrogates (JSON \\ud800): they cannot be encoded as UTF-8.
    """
    if "\x00" in value:
        raise ValueError("Text must not contain NUL characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Text must be valid Unicode")
    return value