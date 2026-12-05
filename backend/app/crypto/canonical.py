"""Canonical serialization of a certificate.

Issuance and verification MUST use exactly this function, otherwise the same
certificate would produce different commitments.

Two schema versions exist. The version is chosen by the CALLER and written into the
hashed data, so a v2 certificate cannot be re-presented as v1 (or the other way round):
  ecv-cert/1  original certificates (no percentage). Kept so old certificates still verify.
  ecv-cert/2  current. Adds "percentage" to the protected data.

Rules:

1. Exactly these fields are used, in a JSON object with sorted keys:
   schema, certificate_id, student_name, student_id, institution_name,
   degree, department, graduation_year, [percentage: v2 only], salt.
2. Text fields: Unicode NFC normalised, leading/trailing whitespace removed,
   runs of internal whitespace collapsed to one space. Case is preserved.
3. graduation_year is a JSON integer (booleans and strings are rejected).
4. salt is 32 random bytes as 64 lowercase hex characters.
5. No optional fields: every field of the chosen version is required.
5a. v2 percentage: a decimal between 0 and 100 with at most two decimal places, written
   as a fixed two-decimal STRING ("85.50"), never as a float, so 85.5 and 85.50 are the
   same value and no binary rounding can occur. Anything else is rejected, not rounded.
6. JSON is written compactly (no spaces), ASCII-escaped, then UTF-8 encoded.
"""
import json
import re
import unicodedata
from typing import Any, Mapping

from decimal import Decimal, InvalidOperation

LEGACY_SCHEMA = "ecv-cert/1"
CURRENT_SCHEMA = "ecv-cert/2"
SCHEMA_VERSION = CURRENT_SCHEMA  # what newly issued certificates use
SUPPORTED_SCHEMAS = (LEGACY_SCHEMA, CURRENT_SCHEMA)

TEXT_FIELDS = (
    "certificate_id",
    "student_name",
    "student_id",
    "institution_name",
    "degree",
    "department",
)
FIELDS = TEXT_FIELDS + ("graduation_year",)

_SALT_RE = re.compile(r"^[0-9a-f]{64}$")


class CanonicalizationError(ValueError):
    """Input cannot be turned into a canonical certificate."""


def normalize_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def normalize_percentage(value: Any) -> str:
    """Return the canonical text ("85.50") or raise CanonicalizationError. Never rounds."""
    if isinstance(value, bool) or value is None:
        raise CanonicalizationError("Field 'percentage' is required and must be a number.")
    try:
        number = Decimal(str(value).strip() if isinstance(value, (str, float)) else value)
    except (InvalidOperation, ValueError, TypeError):
        raise CanonicalizationError("Field 'percentage' must be a number such as 85.50.") from None
    if not number.is_finite():
        raise CanonicalizationError("Field 'percentage' must be a finite number.")
    if number < 0 or number > 100:
        raise CanonicalizationError("Field 'percentage' must be between 0 and 100.")
    fixed = number.quantize(Decimal("0.01"))
    if fixed != number:
        raise CanonicalizationError("Field 'percentage' may have at most two decimal places.")
    return format(fixed, "f")


def canonical_payload(data: Mapping[str, Any], salt: str, schema: str = LEGACY_SCHEMA) -> dict:
    """`schema` is always passed explicitly by the caller (the data's own "schema" key is ignored)."""
    if schema not in SUPPORTED_SCHEMAS:
        raise CanonicalizationError(f"Unsupported certificate schema '{schema}'.")
    payload: dict[str, Any] = {"schema": schema}
    for name in TEXT_FIELDS:
        value = data.get(name)
        if not isinstance(value, str):
            raise CanonicalizationError(f"Field '{name}' is required and must be text.")
        value = normalize_text(value)
        if not value:
            raise CanonicalizationError(f"Field '{name}' must not be empty.")
        payload[name] = value

    year = data.get("graduation_year")
    if isinstance(year, bool) or not isinstance(year, int):
        raise CanonicalizationError("Field 'graduation_year' must be an integer.")
    payload["graduation_year"] = year
    if schema == CURRENT_SCHEMA:
        payload["percentage"] = normalize_percentage(data.get("percentage"))

    if not isinstance(salt, str) or not _SALT_RE.match(salt.lower()):
        raise CanonicalizationError("Salt must be 64 hexadecimal characters.")
    payload["salt"] = salt.lower()
    return payload


def canonical_bytes(data: Mapping[str, Any], salt: str, schema: str = LEGACY_SCHEMA) -> bytes:
    payload = canonical_payload(data, salt, schema)
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return text.encode("utf-8")
