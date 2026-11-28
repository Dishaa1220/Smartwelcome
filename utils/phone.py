
"""Indian mobile-number normalization and validation helpers."""

import re

INDIAN_E164_RE = re.compile(r"^\+91[6-9]\d{9}$")


class PhoneNumberError(ValueError):
    """Raised when a phone number is not a valid Indian mobile number."""


def normalize_indian_phone(value: str) -> str:
    """Normalize an Indian mobile number to +91XXXXXXXXXX."""

    if not isinstance(value, str):
        raise PhoneNumberError("Enter a valid Indian mobile number.")

    compact = re.sub(r"[\s-]", "", value.strip())

    if re.fullmatch(r"[6-9]\d{9}", compact):
        compact = "+91" + compact
    elif re.fullmatch(r"91[6-9]\d{9}", compact):
        compact = "+" + compact

    if not INDIAN_E164_RE.fullmatch(compact):
        raise PhoneNumberError(
            "Enter a valid 10-digit Indian mobile number beginning with 6, 7, 8 or 9."
        )

    return compact
