"""Bulletproof normalization parsers for messy dates, currencies, carriers, statuses, and renamed columns."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from pipeline.config import CARRIER_ALIASES, FX_RATES_TO_USD, VALID_STATUSES

CURRENCY_SYMBOLS = {
    "$": "USD",
    "US$": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "C$": "CAD",
    "CA$": "CAD",
    "CAD": "CAD",
    "USD": "USD",
}

DATE_FORMATS = [
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d-%b-%Y %H:%M:%S",
    "%d-%b-%Y %H:%M",
    "%d-%b-%Y",
    "%d %b %Y %H:%M:%S",
    "%d %b %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y",
]


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_datetime(raw: Any, default_end_of_day: bool = False) -> tuple[str | None, str | None]:
    """Parse messy date/timestamp strings or unix epochs into canonical UTC ISO-8601."""
    if raw is None:
        return None, "Date/timestamp value is missing"

    if isinstance(raw, (int, float)):
        # Accept realistic epoch seconds (2020–2035) or milliseconds.
        try:
            val = float(raw)
            if val > 1e12:
                val /= 1000.0
            if 1577836800 <= val <= 2051222400:
                return _iso_utc(datetime.fromtimestamp(val, tz=timezone.utc)), None
            return None, f"Numeric timestamp out of valid range: {raw}"
        except (ValueError, OSError):
            return None, f"Unparseable numeric timestamp: {raw}"

    s = str(raw).strip()
    if not s or s.lower() in {"null", "none", "n/a", "na", "tbd", "-"}:
        return None, f"Empty or placeholder date value: {raw!r}"

    # Handle ISO strings with trailing colon-less offsets or 'Z'
    normalized = s.replace(" UTC", "Z").replace(" utc", "Z")
    # Check pure digits (epoch string)
    if re.fullmatch(r"\d{10,13}", normalized):
        return parse_datetime(int(normalized), default_end_of_day=default_end_of_day)

    # First try Python native ISO parser for timezone-aware strings
    try:
        iso_try = normalized[:-1] + "+00:00" if normalized.endswith("Z") else normalized
        dt = datetime.fromisoformat(iso_try)
        if default_end_of_day and "T" not in normalized and " " not in normalized:
            dt = dt.replace(hour=23, minute=59, second=0)
        return _iso_utc(dt), None
    except ValueError:
        pass

    # Handle explicit ambiguous DD/MM/YYYY only when day > 12 (fallback list handles it)
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(normalized, fmt)
            has_time = any(tok in fmt for tok in ("%H", "%M"))
            if default_end_of_day and not has_time:
                dt = dt.replace(hour=23, minute=59, second=0)
            return _iso_utc(dt), None
        except ValueError:
            continue

    return None, f"Unparseable date format: {raw!r}"


def parse_money(
    raw_amount: Any,
    raw_currency: Any = None,
    allow_negative: bool = False,
) -> tuple[float | None, str | None, float | None, str | None]:
    """
    Parse messy monetary strings/numbers and currency indicators.
    Returns (amount_orig, currency_code, amount_usd, error_reason).
    """
    if raw_amount is None:
        return None, None, None, "Amount is missing"

    detected_ccy: str | None = None
    s = str(raw_amount).strip()
    if not s or s.lower() in {"null", "none", "n/a", "na", "tbd"}:
        return None, None, None, f"Empty or invalid amount: {raw_amount!r}"

    # Detect currency prefix/suffix symbols inside amount string
    prefix_match = re.match(r"^(US\$|CA\$|C\$|\$|€|£|USD|EUR|GBP|CAD)\s*", s, re.IGNORECASE)
    if prefix_match:
        sym = prefix_match.group(1).upper()
        detected_ccy = CURRENCY_SYMBOLS.get(sym)
        s = s[prefix_match.end():].strip()

    suffix_match = re.search(r"\s*(USD|EUR|GBP|CAD|€|£|\$)$", s, re.IGNORECASE)
    if suffix_match:
        sym = suffix_match.group(1).upper()
        detected_ccy = detected_ccy or CURRENCY_SYMBOLS.get(sym)
        s = s[: suffix_match.start()].strip()

    # Check accounting parentheses e.g. (120.50)
    is_paren_neg = False
    if s.startswith("(") and s.endswith(")"):
        is_paren_neg = True
        s = s[1:-1].strip()

    # Handle European decimal format like "1.234,56" vs standard "1,234.56"
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) == 2 and len(parts[1]) == 2:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")

    try:
        amount = float(s)
    except ValueError:
        return None, None, None, f"Unparseable monetary amount: {raw_amount!r}"

    if is_paren_neg:
        amount = -amount

    if not allow_negative and amount < 0:
        return None, None, None, f"Negative amount not allowed: {raw_amount!r}"
    if amount == 0 and not allow_negative:
        return None, None, None, f"Zero amount requires review: {raw_amount!r}"

    # Determine final currency
    explicit_ccy: str | None = None
    if raw_currency is not None and str(raw_currency).strip():
        ccy_norm = str(raw_currency).strip().upper()
        explicit_ccy = CURRENCY_SYMBOLS.get(ccy_norm, ccy_norm)

    if explicit_ccy and detected_ccy and explicit_ccy != detected_ccy:
        # Prefer explicit symbol only if currency field is missing; conflict is worth quarantining
        return None, None, None, f"Currency mismatch between amount ({detected_ccy}) and field ({explicit_ccy})"

    final_ccy = explicit_ccy or detected_ccy or "USD"
    if final_ccy not in FX_RATES_TO_USD:
        return None, None, None, f"Unsupported currency code: {final_ccy!r}"

    fx_rate = FX_RATES_TO_USD[final_ccy]
    amount_usd = round(amount * fx_rate, 2)
    return round(amount, 2), final_ccy, amount_usd, None


def normalize_carrier(raw: Any) -> tuple[str | None, str | None]:
    """Normalize carrier name/alias to canonical code."""
    if raw is None:
        return None, "Missing required field: carrier_code"
    cleaned = re.sub(r"\s+", " ", str(raw).strip()).upper()
    if not cleaned or cleaned in {"NULL", "NONE", "N/A", "UNKNOWN", "-"}:
        return None, "Missing required field: carrier_code"
    code = CARRIER_ALIASES.get(cleaned)
    if not code:
        return None, f"Unknown carrier code: {raw!r}"
    return code, None


def normalize_status(raw: Any) -> tuple[str | None, str | None]:
    """Normalize webhook tracking event status."""
    if raw is None:
        return None, "Missing tracking status"
    cleaned = re.sub(r"\s+", " ", str(raw).strip()).upper()
    status = VALID_STATUSES.get(cleaned)
    if not status:
        return None, f"Unrecognized tracking status: {raw!r}"
    return status, None


def normalize_tier(raw: Any) -> tuple[str | None, str | None]:
    """Normalize customer SLA tier."""
    if raw is None:
        return None, "Missing customer_tier"
    s = str(raw).strip().lower()
    if s in {"enterprise", "ent", "platinum", "tier1", "tier 1", "key"}:
        return "Enterprise", None
    if s in {"standard", "std", "smb", "tier2", "tier 2", "regular", "basic"}:
        return "Standard", None
    return None, f"Invalid customer_tier: {raw!r}"


def normalize_erp_status(raw: Any) -> str:
    """Normalize ERP order status."""
    if raw is None or not str(raw).strip():
        return "Active"
    s = str(raw).strip().lower()
    if s in {"cancelled", "canceled", "void", "abort"}:
        return "Cancelled"
    if s in {"delivered", "complete", "completed", "closed"}:
        return "Delivered"
    if s in {"pending", "open", "created", "booked"}:
        return "Open"
    return "Active"


def map_record_columns(
    record: dict[str, Any],
    alias_map: dict[str, list[str]],
) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Map incoming record keys to canonical field names using known aliases.
    Returns (canonical_dict, detected_drift_mappings {original_col: canonical_col}).
    """
    lower_lookup = {str(k).strip().lower(): k for k in record.keys()}
    canonical: dict[str, Any] = {}
    drift: dict[str, str] = {}

    for target_field, candidates in alias_map.items():
        for alias in candidates:
            if alias.lower() in lower_lookup:
                orig_key = lower_lookup[alias.lower()]
                canonical[target_field] = record[orig_key]
                if orig_key != target_field:
                    drift[orig_key] = target_field
                break

    return canonical, drift


def parse_iso_to_dt(iso_str: str) -> datetime:
    """Parse canonical ISO UTC string back to timezone-aware datetime."""
    if iso_str.endswith("Z"):
        iso_str = iso_str[:-1] + "+00:00"
    return datetime.fromisoformat(iso_str).astimezone(timezone.utc)
