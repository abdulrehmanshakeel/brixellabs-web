"""
Safe phone validation and WhatsApp link normalization helpers.
Never invents a phone number and rejects malformed inputs.
"""

import re
import urllib.parse

# Permit digits, optional leading +, spaces, dashes, parentheses, and dots
ALLOWED_PHONE_CHARS = re.compile(r'^\+?[\d\s\-().]+$')


def normalize_phone_digits(raw_phone: str):
    """
    Normalize a raw phone number into E.164 digits (no '+').
    Returns None if missing, contains invalid characters, or falls outside 7-15 digits.
    """
    if not raw_phone or not isinstance(raw_phone, str):
        return None
    stripped = raw_phone.strip()
    if not stripped:
        return None
    if not ALLOWED_PHONE_CHARS.match(stripped):
        return None

    # Only allow a single leading '+' if present
    if stripped.count('+') > 1 or ('+' in stripped and not stripped.startswith('+')):
        return None

    digits = re.sub(r'\D', '', stripped)
    # Convert international 00 prefix (e.g. 0092...) to country code digits
    if not stripped.startswith('+') and digits.startswith('00'):
        digits = digits[2:]

    if len(digits) < 7 or len(digits) > 15:
        return None
    return digits


def build_whatsapp_url(raw_phone: str, recipient_name: str = ''):
    """
    Build a safe https://wa.me/ link ONLY when raw_phone is a valid phone number.
    Returns None otherwise.
    """
    digits = normalize_phone_digits(raw_phone)
    if not digits:
        return None
    clean_name = (recipient_name or '').strip()
    greeting = (
        f"Hi {clean_name}, thanks for contacting BrixelLabs!"
        if clean_name
        else "Hi, thanks for contacting BrixelLabs!"
    )
    return f"https://wa.me/{digits}?text={urllib.parse.quote(greeting)}"
