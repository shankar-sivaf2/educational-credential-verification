"""Certificate verification.

Two ways in, one rule: the backend ALWAYS recomputes the commitment itself and compares it
with the commitment read from the blockchain. A caller can never supply a hash or a verdict.

  verify_package(...)    the data comes from the verifier (uploaded file / JSON).
  verify_record(...)     the data comes from the institution's stored record (QR code or
                         certificate ID). Because the stored record is re-hashed and compared
                         with the chain, someone who edits the institution database after
                         issuing is caught (ALTERED), instead of being trusted.

Fail-closed: every path that cannot complete all checks returns a non-valid status.

What a positive result means: the supplied data is exactly what an account that is currently
an authorised issuer registered, and it has not been revoked. It does not, by itself, prove
that the underlying educational claim is true.
"""
from datetime import datetime, timezone
from typing import Optional

from app.blockchain.contract_service import ChainClient, ChainUnavailableError
from app.core.config import settings
from app.crypto.canonical import CanonicalizationError
from app.crypto.hashing import certificate_key, commitments_equal, compute_commitment
from app.schemas.certificate import CertificatePackage
from app.schemas.verification import (
    StatusLookupResult,
    VerificationDetails,
    VerificationChecks,
    VerificationResult,
    VerificationStatus,
)
from app.services.package_builder import build_package
from app.utils.exceptions import AppError

NOTE = (
    "Verification confirms that the data is unchanged since it was registered by an authorised "
    "issuer account and shows its current status. It does not by itself prove that the "
    "underlying educational claim is true."
)

MESSAGES = {
    VerificationStatus.AUTHENTIC_VALID: (
        "Authentic and currently valid. The certificate matches the record registered by an "
        "authorised issuer and has not been revoked."
    ),
    VerificationStatus.REVOKED: (
        "This certificate was issued but has since been revoked. It is NOT currently valid."
    ),
    VerificationStatus.UNKNOWN: "No record of this certificate exists on the blockchain.",
    VerificationStatus.COMMITMENT_MISMATCH: (
        "A certificate with this ID is registered, but the data supplied does not match it. "
        "The document may have been altered, or the wrong file was supplied."
    ),
    VerificationStatus.INVALID_ISSUER: (
        "The account that registered this certificate is no longer an authorised issuer. "
        "Treat the certificate as unverified."
    ),
    VerificationStatus.SERVICE_UNAVAILABLE: (
        "The verification service could not reach the blockchain, so no conclusion can be drawn. "
        "Please try again later."
    ),
}


LABELS = {
    VerificationStatus.AUTHENTIC_VALID: "VALID",
    VerificationStatus.REVOKED: "REVOKED",
    VerificationStatus.UNKNOWN: "NOT FOUND",
    VerificationStatus.COMMITMENT_MISMATCH: "ALTERED / INVALID",
    VerificationStatus.INVALID_ISSUER: "INVALID",
    VerificationStatus.SERVICE_UNAVAILABLE: "UNABLE TO VERIFY",
}


def mask_name(name: str) -> str:
    """'Asha Raman' -> 'A**a R***n'. Enough for the holder to recognise, not enough to harvest."""
    def one(word: str) -> str:
        return word[0] + "*" if len(word) <= 2 else word[0] + "*" * (len(word) - 2) + word[-1]
    return " ".join(one(w) for w in name.split())


def _details(fields: dict, public: bool) -> VerificationDetails:
    name = fields["student_name"]
    shown_name: Optional[str] = name
    shown_percentage = fields.get("percentage")
    if public:
        mode = settings.public_name_mode.lower()
        shown_name = name if mode == "full" else mask_name(name) if mode == "masked" else None
        if not settings.public_show_percentage:
            shown_percentage = None
    return VerificationDetails(
        institution_name=fields["institution_name"],
        degree=fields["degree"],
        department=fields["department"],
        graduation_year=fields["graduation_year"],
        student_name=shown_name,
        percentage=shown_percentage,
    )


def _iso(unix_seconds: int) -> str:
    return datetime.fromtimestamp(unix_seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _result(
    status: VerificationStatus,
    certificate_id: str,
    checks: VerificationChecks,
    issuer: Optional[str] = None,
    issued_at: Optional[int] = None,
    details: Optional[VerificationDetails] = None,
    basis: str = "submitted_data",
    message: Optional[str] = None,
) -> VerificationResult:
    if status not in (VerificationStatus.AUTHENTIC_VALID, VerificationStatus.REVOKED):
        details = None  # never describe a certificate that did not check out
    return VerificationResult(
        status=status,
        label=LABELS[status],
        valid=status == VerificationStatus.AUTHENTIC_VALID,
        message=message or MESSAGES[status],
        note=NOTE,
        certificate_id=certificate_id,
        checks=checks,
        issuer=issuer,
        registered_at=_iso(issued_at) if issued_at else None,
        verified_at=_now(),
        details=details,
        basis=basis,
    )


def _verify(
    chain: ChainClient,
    fields: dict,
    schema: str,
    salt: str,
    public: bool,
    basis: str,
) -> VerificationResult:
    cert_id = fields["certificate_id"]
    try:
        commitment = compute_commitment(fields, salt, schema)
        key = certificate_key(cert_id)
    except CanonicalizationError as exc:
        raise AppError(422, "INVALID_INPUT", str(exc)) from exc

    checks = VerificationChecks()
    try:
        record = chain.get(key)
        if not record.exists:
            checks.registered = False
            return _result(VerificationStatus.UNKNOWN, cert_id, checks, basis=basis)
        checks.registered = True

        if not commitments_equal(commitment, record.commitment):
            checks.commitment_matches = False
            return _result(
                VerificationStatus.COMMITMENT_MISMATCH, cert_id, checks, record.issuer, record.issued_at,
                basis=basis,
                message=(
                    MESSAGES[VerificationStatus.COMMITMENT_MISMATCH]
                    if basis == "submitted_data"
                    else "The institution's stored record no longer matches what was registered on the "
                    "blockchain. The record has been altered, so the certificate cannot be trusted."
                ),
            )
        checks.commitment_matches = True

        checks.issuer_authorized = chain.is_authorized_issuer(record.issuer)
    except ChainUnavailableError:
        return _result(VerificationStatus.SERVICE_UNAVAILABLE, cert_id, VerificationChecks(), basis=basis)

    checks.not_revoked = not record.revoked
    if record.revoked:
        status = VerificationStatus.REVOKED
    elif not checks.issuer_authorized:
        status = VerificationStatus.INVALID_ISSUER
    else:
        status = VerificationStatus.AUTHENTIC_VALID
    return _result(
        status, cert_id, checks, record.issuer, record.issued_at,
        details=_details(fields, public), basis=basis,
    )


def verify_package(chain: ChainClient, package: CertificatePackage) -> VerificationResult:
    """Verify certificate data supplied by the verifier (uploaded file or pasted JSON)."""
    return _verify(
        chain, package.model_dump(), package.schema_version, package.salt, public=False,
        basis="submitted_data",
    )


def verify_record(chain: ChainClient, row) -> VerificationResult:
    """Verify the institution's stored record for a certificate ID (QR code / ID lookup)."""
    package = build_package(row)
    return _verify(
        chain, package, package["schema"], package["salt"], public=True, basis="institution_record"
    )


def verify_unlisted(chain: ChainClient, certificate_id: str) -> VerificationResult:
    """The ID has no institutional record. The chain is still asked, only to word the answer."""
    try:
        record = chain.get(certificate_key(certificate_id))
    except ChainUnavailableError:
        return _result(
            VerificationStatus.SERVICE_UNAVAILABLE, certificate_id, VerificationChecks(),
            basis="institution_record",
        )
    checks = VerificationChecks(registered=record.exists or False)
    message = None
    if record.exists:
        message = (
            "A blockchain record exists for this ID, but the institution's record needed to check "
            "the certificate's contents was not found, so it cannot be verified."
        )
    return _result(
        VerificationStatus.UNKNOWN, certificate_id, checks, basis="institution_record", message=message
    )


def lookup_status(chain: ChainClient, certificate_id: str) -> StatusLookupResult:
    """QR-code lookup: is there an active record for this ID? (No contents are checked.)"""
    key = certificate_key(certificate_id)
    try:
        record = chain.get(key)
        if not record.exists:
            return StatusLookupResult(
                certificate_id=certificate_id,
                status="UNKNOWN",
                message="No record of this certificate ID exists on the blockchain.",
            )
        authorized = chain.is_authorized_issuer(record.issuer)
    except ChainUnavailableError:
        return StatusLookupResult(
            certificate_id=certificate_id,
            status="SERVICE_UNAVAILABLE",
            message=MESSAGES[VerificationStatus.SERVICE_UNAVAILABLE],
        )

    if record.revoked:
        status, message = "REVOKED", "This certificate has been revoked and is NOT currently valid."
    elif not authorized:
        status, message = "INVALID_ISSUER", MESSAGES[VerificationStatus.INVALID_ISSUER]
    else:
        status = "REGISTERED"
        message = (
            "A record exists and is currently active. This lookup does NOT check the certificate "
            "contents: use full verification with the certificate file to confirm it is authentic."
        )
    return StatusLookupResult(
        certificate_id=certificate_id,
        status=status,
        message=message,
        issuer=record.issuer,
        registered_at=_iso(record.issued_at),
    )
