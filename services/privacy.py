"""Local checks for high-confidence personal identifiers in complaint text."""

import re

_DIGIT_TRANSLATION = str.maketrans(
    {
        **dict(zip("۰۱۲۳۴۵۶۷۸۹", "0123456789")),
        **dict(zip("٠١٢٣٤٥٦٧٨٩", "0123456789")),
    }
)

_SENSITIVE_PATTERNS = (
    re.compile(r"(?<!\d)(?:\d{5}[-\s]?\d{7}[-\s]?\d|\d{13})(?!\d)"),
    re.compile(r"(?<!\d)(?:(?:\+?92|0092)[-\s]?)?0?3\d{2}[-\s]?\d{7}(?!\d)"),
)


def contains_sensitive_identifier(text: str) -> bool:
    """Return whether text contains a likely Pakistani CNIC or mobile number."""
    normalized = (text or "").translate(_DIGIT_TRANSLATION)
    return any(pattern.search(normalized) for pattern in _SENSITIVE_PATTERNS)


def validate_no_sensitive_identifier(text: str) -> str:
    """Reject likely CNIC/mobile numbers before personal text is processed."""
    if contains_sensitive_identifier(text):
        raise ValueError(
            "Please remove CNIC or mobile numbers before continuing. "
            "These details are not needed for this guide."
        )
    return text
