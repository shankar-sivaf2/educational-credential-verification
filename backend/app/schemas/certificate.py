from decimal import Decimal
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.crypto.canonical import CURRENT_SCHEMA, LEGACY_SCHEMA, SCHEMA_VERSION, SUPPORTED_SCHEMAS, normalize_text
from app.schemas.common import UtcDatetime
from app.utils.links import verify_url_for
from app.utils.validators import CERT_ID_PATTERN, SALT_PATTERN, STUDENT_ID_PATTERN, has_control_chars


class CertificateCreate(BaseModel):
    """Data the administrator types in when issuing a certificate."""

    model_config = ConfigDict(str_strip_whitespace=True)

    certificate_id: str = Field(pattern=CERT_ID_PATTERN, examples=["CERT-2026-0001"])
    student_name: str = Field(min_length=1, max_length=120)
    student_id: str = Field(pattern=STUDENT_ID_PATTERN, examples=["STU1001"])
    institution_name: str = Field(min_length=1, max_length=160)
    degree: str = Field(min_length=1, max_length=160)
    department: str = Field(min_length=1, max_length=160)
    graduation_year: int = Field(ge=1950, le=2100)
    percentage: Decimal = Field(
        ge=0, le=100, max_digits=5, decimal_places=2, examples=["85.50"],
        description="Percentage obtained, 0 to 100, at most two decimal places.",
    )

    @field_validator("student_name", "institution_name", "degree", "department")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        if has_control_chars(value):
            raise ValueError("control or invisible characters are not allowed")
        value = normalize_text(value)
        if not value:
            raise ValueError("must not be empty")
        return value


class CertificatePackage(BaseModel):
    """The certificate file handed to the student and later shown to a verifier.

    Used both as the downloadable file and as the verification request body.
    Validation is deliberately lenient (length caps only): a tampered certificate
    must reach the verifier and fail as COMMITMENT_MISMATCH, not be bounced as bad input.
    """

    model_config = ConfigDict(populate_by_name=True)

    schema_version: str = Field(default=SCHEMA_VERSION, alias="schema")
    certificate_id: str = Field(min_length=1, max_length=64)
    student_name: str = Field(min_length=1, max_length=120)
    student_id: str = Field(min_length=1, max_length=40)
    institution_name: str = Field(min_length=1, max_length=160)
    degree: str = Field(min_length=1, max_length=160)
    department: str = Field(min_length=1, max_length=160)
    graduation_year: int = Field(ge=0, le=9999)
    percentage: Optional[str] = Field(default=None, max_length=16)
    salt: str = Field(pattern=SALT_PATTERN)

    @field_validator("schema_version")
    @classmethod
    def _known_schema(cls, value: str) -> str:
        if value not in SUPPORTED_SCHEMAS:
            raise ValueError(f"unsupported schema, expected one of {list(SUPPORTED_SCHEMAS)}")
        return value

    @field_validator("percentage", mode="before")
    @classmethod
    def _percentage_as_text(cls, value: Union[str, int, float, None]) -> Optional[str]:
        if value is None or isinstance(value, str):
            return value
        if isinstance(value, bool):
            raise ValueError("percentage must be a number")
        return str(value)

    @model_validator(mode="after")
    def _percentage_matches_schema(self) -> "CertificatePackage":
        # A v1 certificate was hashed WITHOUT a percentage, so a percentage on it could never be
        # checked. Reject it instead of letting an unprotected number appear on a "valid" result.
        if self.schema_version == CURRENT_SCHEMA and self.percentage is None:
            raise ValueError("percentage is required for this certificate version")
        if self.schema_version == LEGACY_SCHEMA and self.percentage is not None:
            raise ValueError("this certificate version has no percentage field")
        return self


class CertificateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    certificate_id: str
    student_id: str
    student_name: str
    institution_name: str
    degree: str
    department: str
    graduation_year: int
    percentage: Optional[str] = None
    schema_version: str = LEGACY_SCHEMA
    commitment: str
    status: str
    tx_hash: Optional[str] = None
    revoke_tx_hash: Optional[str] = None
    issuer_address: Optional[str] = None
    failure_reason: Optional[str] = None
    created_at: UtcDatetime
    registered_at: Optional[UtcDatetime] = None
    revoked_at: Optional[UtcDatetime] = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verify_url(self) -> str:
        """Shareable public verification link (also the address inside the QR code)."""
        return verify_url_for(self.certificate_id)


class CertificateListResponse(BaseModel):
    items: list[CertificateOut]
    total: int


class IssueResponse(BaseModel):
    certificate: CertificateOut
    access_code: str = Field(description="Shown once. Give it to the student.")
    package: CertificatePackage
    verify_url: str
