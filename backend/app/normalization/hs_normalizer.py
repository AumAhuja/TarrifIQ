"""HS / CTH / HTS / CN code validation and hierarchical decomposition."""

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class NormalizedHSCode:
    raw: str
    digits: str
    chapter: str
    heading: str
    subheading: Optional[str]
    national_code: str
    formatted: str


def normalize_hs_code(raw_code: str) -> NormalizedHSCode:
    """
    Validate and normalize an HS/CTH/HTS/CN code (4 to 10 digits).
    Preserves leading zeros (e.g. '0808.10' -> '080810').
    """
    if not raw_code or not isinstance(raw_code, str):
        raise ValueError("HS code must be a non-empty string.")

    digits = re.sub(r"[^0-9]", "", raw_code.strip())
    if len(digits) < 4 or len(digits) > 10:
        raise ValueError(f"HS code '{raw_code}' must contain between 4 and 10 digits (got {len(digits)}).")

    chapter_num = int(digits[:2])
    if chapter_num < 1 or chapter_num > 99:
        raise ValueError(f"Invalid HS chapter '{digits[:2]}' in HS code '{raw_code}'.")

    chapter = digits[:2]
    heading = digits[:4]
    subheading = digits[:6] if len(digits) >= 6 else None

    if len(digits) <= 4:
        formatted = heading
    elif len(digits) <= 6:
        formatted = f"{digits[:4]}.{digits[4:]}"
    elif len(digits) <= 8:
        formatted = f"{digits[:4]}.{digits[4:6]}.{digits[6:]}"
    else:
        formatted = f"{digits[:4]}.{digits[4:6]}.{digits[6:8]}.{digits[8:]}"

    return NormalizedHSCode(
        raw=raw_code,
        digits=digits,
        chapter=chapter,
        heading=heading,
        subheading=subheading,
        national_code=digits,
        formatted=formatted,
    )


def try_normalize_hs_code(raw_code: Optional[str]) -> Optional[NormalizedHSCode]:
    if not raw_code:
        return None
    try:
        return normalize_hs_code(raw_code)
    except ValueError:
        return None


def hs_codes_share_level(code_a: Optional[str], code_b: Optional[str], level: str) -> Optional[bool]:
    """
    Check whether two HS codes share the same chapter (CC=2), heading (CTH=4), or subheading (CTSH=6).
    Returns None if either code is missing or too short for the requested level.
    """
    norm_a = try_normalize_hs_code(code_a)
    norm_b = try_normalize_hs_code(code_b)
    if not norm_a or not norm_b:
        return None

    level_upper = level.upper()
    prefix_len = {"CC": 2, "CTH": 4, "CTSH": 6}.get(level_upper)
    if prefix_len is None:
        raise ValueError(f"Unsupported tariff shift level: {level}")

    if len(norm_a.digits) < prefix_len or len(norm_b.digits) < prefix_len:
        return None

    return norm_a.digits[:prefix_len] == norm_b.digits[:prefix_len]
