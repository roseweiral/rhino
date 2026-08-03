import hashlib
import re

# Matches single- or double-quoted string literals, including simple
# backslash-escaped characters inside them.
_STRING_LITERAL_RE = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")

# Matches standalone numeric literals (integer or decimal), but not digits
# that are part of an identifier (e.g. "table2", "col1") -- those are left
# untouched by the negative lookaround on both sides.
_NUMERIC_LITERAL_RE = re.compile(r"(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?![A-Za-z0-9_])")

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_sql(sql: str) -> str:
    """Normalizes SQL text for fingerprinting. Exact algorithm, applied in order:

    1. Lowercase the entire string.
    2. Replace every quoted string literal ('...' or "...") with a single `?`.
    3. Replace every standalone numeric literal with a single `?` (identifiers
       containing digits, like "table2", are left alone).
    4. Collapse all runs of whitespace to a single space and strip the ends.
    5. Strip one trailing semicolon (and any whitespace before it), if present.

    This is intentionally simple textual normalization, not a SQL parser --
    it's sufficient to make equivalent statements (differing only in case,
    spacing, literal values, or a trailing semicolon) collapse to the same
    fingerprint, which is all sql_fingerprint is required to do.
    """
    text = sql.lower()
    text = _STRING_LITERAL_RE.sub("?", text)
    text = _NUMERIC_LITERAL_RE.sub("?", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if text.endswith(";"):
        text = text[:-1].rstrip()
    return text


def sql_fingerprint(sql: str) -> str:
    """SHA-256 hex digest of the normalized SQL text. Deterministic: the same
    normalized text always produces the same fingerprint."""
    normalized = normalize_sql(sql)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
