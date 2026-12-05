"""Percentage, schema versions and verification logic: no web server or database needed.

These tests use the real hashing and the real verification code against the simulated
chain, so they run quickly and exercise exactly the production logic.
"""
from types import SimpleNamespace

import pytest

from app.blockchain.contract_service import InMemoryChainClient
from app.crypto.canonical import (
    CURRENT_SCHEMA,
    LEGACY_SCHEMA,
    CanonicalizationError,
    canonical_bytes,
    normalize_percentage,
)
from app.crypto.hashing import certificate_key, compute_commitment
from app.schemas.certificate import CertificateCreate, CertificatePackage
from app.services import verification_service as vs
from app.services.package_builder import build_package

SALT = "ab" * 32
BASE = {
    "certificate_id": "CERT-2026-8001",
    "student_name": "Asha Raman",
    "student_id": "STU1001",
    "institution_name": "Demo Institute of Technology",
    "degree": "B.Tech",
    "department": "Computer Science and Engineering",
    "graduation_year": 2026,
}
V2 = {**BASE, "percentage": "85.50"}


def make_row(schema=CURRENT_SCHEMA, **over):
    data = {**V2, **over}
    return SimpleNamespace(
        schema_version=schema, salt=SALT,
        percentage=data["percentage"] if schema == CURRENT_SCHEMA else None,
        **{k: v for k, v in data.items() if k != "percentage"},
    )


def register(chain, row):
    package = build_package(row)
    chain.register(certificate_key(row.certificate_id),
                   compute_commitment(package, SALT, package["schema"]))
    return package


# ---------------------------------------------------------------- percentage rules
@pytest.mark.parametrize("value,expected", [
    ("85.50", "85.50"), ("85.5", "85.50"), (85.5, "85.50"), (85, "85.00"),
    ("0", "0.00"), ("100", "100.00"), (" 72.25 ", "72.25"),
])
def test_percentage_is_normalised_to_two_decimals(value, expected):
    assert normalize_percentage(value) == expected


@pytest.mark.parametrize("bad", ["-0.01", -1, "100.01", 101, "85.555", "abc", "", "NaN",
                                 "Infinity", None, True, "1e400"])
def test_bad_percentages_are_rejected_not_rounded(bad):
    with pytest.raises(CanonicalizationError):
        normalize_percentage(bad)


def test_85_5_and_85_50_hash_identically_but_85_51_does_not():
    a = compute_commitment({**V2, "percentage": "85.5"}, SALT, CURRENT_SCHEMA)
    b = compute_commitment({**V2, "percentage": "85.50"}, SALT, CURRENT_SCHEMA)
    c = compute_commitment({**V2, "percentage": "85.51"}, SALT, CURRENT_SCHEMA)
    assert a == b and a != c


def test_percentage_is_part_of_the_hashed_bytes():
    assert b'"percentage":"85.50"' in canonical_bytes(V2, SALT, CURRENT_SCHEMA)
    assert b"percentage" not in canonical_bytes(BASE, SALT, LEGACY_SCHEMA)


def test_create_schema_validates_percentage():
    ok = CertificateCreate(**{**V2, "percentage": "85.50"})
    assert str(ok.percentage) == "85.50"
    for bad in ["-1", "100.5", "85.555", "", "abc"]:
        with pytest.raises(ValueError):
            CertificateCreate(**{**V2, "percentage": bad})
    with pytest.raises(ValueError):
        CertificateCreate(**BASE)  # percentage is mandatory


def test_legacy_v1_known_answer_is_unchanged():
    # The commitment of every certificate issued before the percentage existed.
    legacy = {**BASE, "certificate_id": "CERT-2026-0001"}
    assert compute_commitment(legacy, SALT) == (
        "0x5eab671ee34e8fc38765cbcd0d843cf95975d361de447566478efa523d802748"
    )


# ------------------------------------------------- package shape / downgrade attacks
def test_v2_package_requires_percentage_and_v1_forbids_it():
    pkg = build_package(make_row())
    assert pkg["schema"] == CURRENT_SCHEMA and pkg["percentage"] == "85.50"
    CertificatePackage.model_validate(pkg)
    with pytest.raises(ValueError):
        CertificatePackage.model_validate({k: v for k, v in pkg.items() if k != "percentage"})
    legacy = build_package(make_row(schema=LEGACY_SCHEMA))
    assert "percentage" not in legacy
    CertificatePackage.model_validate(legacy)
    with pytest.raises(ValueError):
        CertificatePackage.model_validate({**legacy, "percentage": "99.00"})


# ----------------------------------------------------------- verification outcomes
def verify(chain, package):
    return vs.verify_package(chain, CertificatePackage.model_validate(package))


def test_1_original_is_valid():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    r = verify(chain, pkg)
    assert (r.status.value, r.label, r.valid) == ("AUTHENTIC_VALID", "VALID", True)
    assert r.details.percentage == "85.50" and r.details.student_name == "Asha Raman"


@pytest.mark.parametrize("field,value", [
    ("student_name", "Mallory"), ("percentage", "99.00"), ("percentage", "85.51"),
    ("degree", "M.Tech"), ("graduation_year", 2020), ("student_id", "STU9"),
    ("department", "Law"), ("institution_name", "Fake University"),
])
def test_2_to_5_any_protected_field_change_is_altered(field, value):
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    r = verify(chain, {**pkg, field: value})
    assert r.status.value == "COMMITMENT_MISMATCH" and r.label == "ALTERED / INVALID"
    assert not r.valid and r.details is None


def test_certificate_id_change_is_not_found():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    r = verify(chain, {**pkg, "certificate_id": "CERT-2026-8002"})
    assert r.label == "NOT FOUND" and not r.valid


def test_percentage_downgrade_attacks_fail():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    # claim it is an old v1 certificate without a percentage: different hashed bytes
    r = verify(chain, {k: v for k, v in {**pkg, "schema": LEGACY_SCHEMA}.items() if k != "percentage"})
    assert r.status.value == "COMMITMENT_MISMATCH"
    # claim it is v1 but keep a percentage: rejected as malformed before any hashing
    with pytest.raises(ValueError):
        CertificatePackage.model_validate({**pkg, "schema": LEGACY_SCHEMA})


def test_7_revoked():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    chain.revoke(certificate_key(pkg["certificate_id"]))
    r = verify(chain, pkg)
    assert r.label == "REVOKED" and not r.valid and r.checks.not_revoked is False


def test_8_unauthorised_issuer():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    chain.issuer_authorized = False
    r = verify(chain, pkg)
    assert r.status.value == "INVALID_ISSUER" and not r.valid and r.details is None


def test_9_blockchain_down_is_unable_to_verify_never_valid():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row())
    chain.available = False
    r = verify(chain, pkg)
    assert r.label == "UNABLE TO VERIFY" and not r.valid


def test_legacy_certificate_still_verifies_and_rejects_tampering():
    chain = InMemoryChainClient()
    pkg = register(chain, make_row(schema=LEGACY_SCHEMA))
    assert verify(chain, pkg).valid
    assert not verify(chain, {**pkg, "degree": "M.Tech"}).valid


# ------------------------------------------- verification from the institution record
def test_record_check_valid_and_masks_public_data():
    chain = InMemoryChainClient()
    row = make_row()
    register(chain, row)
    r = vs.verify_record(chain, row)
    assert r.valid and r.basis == "institution_record"
    assert r.details.student_name == "A**a R***n"
    assert r.details.percentage is None  # hidden by default in public lookups


def test_record_check_detects_database_tampering():
    chain = InMemoryChainClient()
    row = make_row()
    register(chain, row)
    for field, value in [("percentage", "99.99"), ("student_name", "Mallory"),
                         ("degree", "PhD"), ("graduation_year", 2019)]:
        edited = make_row(**{field: value})
        r = vs.verify_record(chain, edited)
        assert r.label == "ALTERED / INVALID", field
        assert "stored record no longer matches" in r.message


def test_record_check_revoked_down_and_unissuer():
    chain = InMemoryChainClient()
    row = make_row()
    register(chain, row)
    chain.available = False
    assert vs.verify_record(chain, row).label == "UNABLE TO VERIFY"
    chain.available = True
    chain.issuer_authorized = False
    assert not vs.verify_record(chain, row).valid
    chain.issuer_authorized = True
    chain.revoke(certificate_key(row.certificate_id))
    assert vs.verify_record(chain, row).label == "REVOKED"


def test_unlisted_ids():
    chain = InMemoryChainClient()
    assert vs.verify_unlisted(chain, "CERT-2026-9999").label == "NOT FOUND"
    # on chain but no institutional record: still not valid, with an honest message
    row = make_row()
    register(chain, row)
    r = vs.verify_unlisted(chain, row.certificate_id)
    assert not r.valid and "cannot be verified" in r.message
    chain.available = False
    assert vs.verify_unlisted(chain, row.certificate_id).label == "UNABLE TO VERIFY"
