"""Phase 2 through the real API: percentage on issue, ID verification, database tampering,
and the upgrade of an old database. (Needs the backend packages installed: run with pytest.)"""
from sqlalchemy import create_engine, inspect, text
from sqlalchemy import select

from app.core.database import upgrade_schema
from app.models.certificate import Certificate


def issue(client, headers, payload):
    return client.post("/api/certificates", json=payload, headers=headers)


def by_id(client, cert_id):
    return client.get("/api/verify/certificate", params={"certificate_id": cert_id})


# ------------------------------------------------------------ percentage on issue
def test_percentage_is_required_stored_and_returned(client, auth_headers, sample_payload):
    body = issue(client, auth_headers, sample_payload).json()
    assert body["certificate"]["percentage"] == "85.50"
    assert body["certificate"]["schema_version"] == "ecv-cert/2"
    assert body["package"]["percentage"] == "85.50"
    listed = client.get("/api/certificates", headers=auth_headers).json()["items"][0]
    assert listed["percentage"] == "85.50"


def test_decimal_percentage_is_stored_with_two_decimals(client, auth_headers, sample_payload):
    body = issue(client, auth_headers, {**sample_payload, "percentage": 72.5}).json()
    assert body["certificate"]["percentage"] == "72.50"


def test_bad_percentages_are_rejected(client, auth_headers, sample_payload):
    for bad in ["-1", -0.01, "100.01", 101, "85.555", "abc", "", None]:
        resp = issue(client, auth_headers, {**sample_payload, "percentage": bad})
        assert resp.status_code == 422, bad
    missing = {k: v for k, v in sample_payload.items() if k != "percentage"}
    assert issue(client, auth_headers, missing).status_code == 422
    assert client.get("/api/certificates", headers=auth_headers).json()["total"] == 0


def test_boundary_percentages_are_accepted(client, auth_headers, sample_payload):
    for i, value in enumerate(["0", "100", "0.01", "99.99"]):
        payload = {**sample_payload, "certificate_id": f"CERT-2026-70{i}", "percentage": value}
        assert issue(client, auth_headers, payload).status_code == 201, value


def test_modified_percentage_in_uploaded_file_is_altered(client, auth_headers, sample_payload):
    package = issue(client, auth_headers, sample_payload).json()["package"]
    resp = client.post("/api/verify", json={**package, "percentage": "99.50"})
    assert resp.json()["label"] == "ALTERED / INVALID"
    assert client.post("/api/verify", json=package).json()["label"] == "VALID"


# ---------------------------------------------------------- verification by ID / QR
def test_by_id_valid_masks_name_and_hides_percentage(client, auth_headers, sample_payload):
    issue(client, auth_headers, sample_payload)
    body = by_id(client, "CERT-2026-0001").json()
    assert body["label"] == "VALID" and body["valid"] is True
    assert body["basis"] == "institution_record"
    assert body["details"]["student_name"] == "A**a R***n"
    assert body["details"]["percentage"] is None
    assert "STU1001" not in str(body) and "salt" not in str(body)


def test_by_id_unknown_is_not_found(client):
    body = by_id(client, "CERT-2026-4040").json()
    assert body["label"] == "NOT FOUND" and body["valid"] is False


def test_by_id_malformed_is_a_validation_error(client):
    assert client.get("/api/verify/certificate", params={"certificate_id": ""}).status_code == 422
    assert client.get("/api/verify/certificate", params={"certificate_id": "a b!"}).status_code == 422
    assert client.get("/api/verify/certificate").status_code == 422


def test_by_id_detects_database_tampering(client, auth_headers, sample_payload, session_factory):
    issue(client, auth_headers, sample_payload)
    with session_factory() as db:
        row = db.scalar(select(Certificate))
        row.percentage = "99.99"  # someone edits the institution database afterwards
        db.commit()
    body = by_id(client, "CERT-2026-0001").json()
    assert body["label"] == "ALTERED / INVALID" and body["valid"] is False
    assert body["details"] is None


def test_by_id_revoked_down_and_issuer(client, auth_headers, sample_payload, chain):
    issue(client, auth_headers, sample_payload)
    chain.issuer_authorized = False
    assert by_id(client, "CERT-2026-0001").json()["valid"] is False
    chain.issuer_authorized = True
    chain.available = False
    assert by_id(client, "CERT-2026-0001").json()["label"] == "UNABLE TO VERIFY"
    chain.available = True
    assert client.post("/api/certificates/CERT-2026-0001/revoke", headers=auth_headers).status_code == 200
    assert by_id(client, "CERT-2026-0001").json()["label"] == "REVOKED"


def test_by_id_ignores_unconfirmed_rows(client, auth_headers, sample_payload, chain):
    chain.available = False
    assert issue(client, auth_headers, sample_payload).status_code == 503
    chain.available = True
    assert by_id(client, "CERT-2026-0001").json()["valid"] is False


# --------------------------------------------------------------- database upgrade
def test_old_database_is_upgraded_without_losing_rows():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE certificates (id INTEGER PRIMARY KEY, certificate_id VARCHAR(64))"))
        conn.execute(text("INSERT INTO certificates (certificate_id) VALUES ('CERT-OLD-0001')"))
    upgrade_schema(engine)
    upgrade_schema(engine)  # safe to run twice
    columns = {c["name"] for c in inspect(engine).get_columns("certificates")}
    assert {"percentage", "schema_version"} <= columns
    with engine.connect() as conn:
        row = conn.execute(text("SELECT certificate_id, percentage, schema_version FROM certificates")).one()
    assert tuple(row) == ("CERT-OLD-0001", None, "ecv-cert/1")
