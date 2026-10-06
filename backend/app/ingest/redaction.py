import re
import urllib.parse
from typing import Dict, Any, Tuple

# Major Industry Identifier (MII) Issuer Prefixes for PANs:
# Visa: 4xxx (13 or 16 digits)
# Mastercard: 51-55 or 2221-2720 (16 digits)
# Amex: 34 or 37 (15 digits)
# Discover: 6011, 65, 644-649, 622126-622925 (16 digits)
RE_VISA = re.compile(r"^4\d{12}(?:\d{3})?$")
RE_MASTERCARD = re.compile(r"^(?:5[1-5]\d{2}|222[1-9]|22[3-9]\d|2[3-6]\d{2}|27[01]\d|2720)\d{12}$")
RE_AMEX = re.compile(r"^3[47]\d{13}$")
RE_DISCOVER = re.compile(r"^6(?:011|5\d{2})\d{12}$")

# Sensitive attribute key patterns (case-insensitive substring or match)
SENSITIVE_KEY_PATTERN = re.compile(
    r"(?:authorization|cookie|set-cookie|x-api-key|jwt|token|secret|password|ssn|private_key)",
    re.IGNORECASE
)

# Sensitive URL query parameter keys
SENSITIVE_URL_QUERY_PARAMS = {
    "token", "key", "secret", "auth", "password", "code", "access_token", "refresh_token"
}

# Regex to detect SQL string literals and numeric constants in db.statement
RE_SQL_STRINGS = re.compile(r"'[^']*'")
RE_SQL_NUMBERS = re.compile(r"(?<=[=><,\s(])\b\d+(?:\.\d+)?\b(?=[=><,\s);]|$)")


def validate_luhn(digits: str) -> bool:
    """Standard Luhn (mod 10) checksum algorithm."""
    total = 0
    reverse_digits = digits[::-1]
    for i, char in enumerate(reverse_digits):
        d = ord(char) - ord('0')
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def is_valid_pan(candidate: str) -> bool:
    """
    Checks if a numeric string strictly matches an issuer prefix AND passes Luhn.
    Guarantees that timestamps (e.g. Unix ms/ns starting with 1...) are never treated as PANs.
    """
    # Quick length check: PANs are 13 to 19 digits
    if not (13 <= len(candidate) <= 19) or not candidate.isdigit():
        return False

    # Must match at least one Major Industry Identifier prefix
    if not (
        RE_VISA.match(candidate)
        or RE_MASTERCARD.match(candidate)
        or RE_AMEX.match(candidate)
        or RE_DISCOVER.match(candidate)
    ):
        return False

    return validate_luhn(candidate)


def redact_pan_in_string(text: str) -> str:
    """Finds numeric digit sequences in text and redacts valid issuer PANs."""
    def _replace_match(match: re.Match) -> str:
        num = match.group(0)
        if is_valid_pan(num):
            return "[REDACTED_PAN]"
        return num

    # Match sequences of 13 to 19 digits bounded by word boundaries or non-digits
    return re.sub(r"\b\d{13,19}\b", _replace_match, text)


def scrub_url_query_parameters(url: str) -> str:
    """Scrubs sensitive query parameter values in http.url or url.query."""
    try:
        parsed = urllib.parse.urlsplit(url)
        if not parsed.query:
            return url
        
        query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        scrubbed_pairs = []
        for k, v in query_pairs:
            if k.lower() in SENSITIVE_URL_QUERY_PARAMS or SENSITIVE_KEY_PATTERN.search(k):
                scrubbed_pairs.append((k, "[REDACTED]"))
            else:
                scrubbed_pairs.append((k, redact_pan_in_string(v)))
        
        new_query = urllib.parse.urlencode(scrubbed_pairs, safe="[]")
        return urllib.parse.urlunsplit((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            new_query,
            parsed.fragment
        ))
    except Exception:
        return url


def scrub_db_statement(statement: str) -> str:
    """Best-effort regex sanitization for db.statement (constants replaced with ?)."""
    # 1. Replace string literals '...' with ?
    scrubbed = RE_SQL_STRINGS.sub("?", statement)
    # 2. Replace numeric constants with ?
    scrubbed = RE_SQL_NUMBERS.sub("?", scrubbed)
    return scrubbed


def redact_and_truncate_attributes(attributes: Dict[str, Any]) -> Dict[str, str]:
    """
    Applies the full redaction pipeline:
    1. Redact Before Truncate:
       - Sensitive key-name match -> [REDACTED]
       - URL query scrubbing for url keys
       - db.statement parameter scrubbing
       - Issuer-prefixed Luhn PAN scrubbing for string values
    2. Attribute limits:
       - Truncate attribute count to 32 entries max
       - Truncate attribute string values to 512 bytes max
    """
    cleaned: Dict[str, str] = {}
    
    # Process up to 32 items
    for i, (key, raw_val) in enumerate(attributes.items()):
        if i >= 32:
            break
        
        # Drop nested dicts / lists if non-primitive
        if isinstance(raw_val, (dict, list)):
            continue
        
        val_str = str(raw_val)
        lower_key = key.lower()
        
        # 1. Sensitive key-name match
        if SENSITIVE_KEY_PATTERN.search(lower_key):
            cleaned[key] = "[REDACTED]"
            continue
        
        # 2. URL scrubbing
        if lower_key in ("http.url", "url.full", "url.query") or "url" in lower_key:
            val_str = scrub_url_query_parameters(val_str)
        
        # 3. DB statement scrubbing
        if lower_key in ("db.statement", "db.query.text"):
            val_str = scrub_db_statement(val_str)
        
        # 4. PAN redaction in value
        val_str = redact_pan_in_string(val_str)
        
        # 5. Post-redaction truncation (max 512 bytes)
        if len(val_str.encode("utf-8")) > 512:
            val_str = val_str[:512]
        
        cleaned[key] = val_str
        
    return cleaned
