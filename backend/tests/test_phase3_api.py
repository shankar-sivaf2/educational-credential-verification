"""Phase 3 through the real API: student sessions, PDF downloads, QR and shareable links.
(Needs the backend packages installed: run with pytest.)"""
import io

import pytest

from app.core.config import settings
from app.core.security import create_access_token


def issue(client, headers, payload):
    resp = client.post("/api/certificates", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def student_login(client, student_id, code):
    return client.post("/api/student/records", json={"student_id": student_id, "access_code": code})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def pdf_get(client, token, cert_id):
    headers = bearer(token) if token else {}
    return client.get("/api/student/certificate.pdf", params={"certificate_id": cert_id}, headers=headers)


def pdf_text(data):
    pypdf = pytest.importorskip("pypdf")
    return "\n".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(data)).pages)


# ---------------------------------------------------------- student session + PDF
def test_student_gets_a_session_and_can_download_own_pdf(client, auth_headers, sample_payload):
    issued = issue(client, auth_headers, sample_payload)
    resp = student_login(client, "STU1001", issued["access_code"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["access_token"] and body["expires_in_minutes"] == settings.student_token_minutes
    assert body["records"][0]["verify_url"].endswith("/verify?certificate_id=CERT-2026-0001")

    pdf = pdf_get(client, body["access_token"], "CERT-2026-0001")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "attachment" in pdf.headers["content-disposition"]
    assert pdf.content.startswith(b"%PDF")
    text = pdf_text(pdf.content)
    assert "Asha Raman" in text and "85.50%" in text and "CERT-2026-0001" in text


def test_pdf_needs_a_student_session(client, auth_headers, sample_payload):
    issue(client, auth_headers, sample_payload)
    assert pdf_get(client, None, "CERT-2026-0001").status_code == 401
    assert pdf_get(client, "not-a-token", "CERT-2026-0001").status_code == 401


def test_wrong_code_gives_no_session(client, auth_headers, sample_payload):
    issue(client, auth_headers, sample_payload)
    assert student_login(client, "STU1001", "wrong-code").status_code == 404


def test_a_student_cannot_download_someone_elses_certificate(client, auth_headers, sample_payload):
    a = issue(client, auth_headers, sample_payload)
    b = issue(client, auth_headers, {**sample_payload, "certificate_id": "CERT-2026-0002", "student_id": "STU2002"})
    token_a = student_login(client, "STU1001", a["access_code"]).json()["access_token"]
    assert pdf_get(client, token_a, "CERT-2026-0001").status_code == 200
    assert pdf_get(client, token_a, "CERT-2026-0002").status_code == 404  # same answer as "does not exist"
    assert pdf_get(client, token_a, "CERT-2026-9999").status_code == 404
    # B's own code works only for B
    token_b = student_login(client, "STU2002", b["access_code"]).json()["access_token"]
    assert pdf_get(client, token_b, "CERT-2026-0001").status_code == 404


def test_a_session_only_covers_the_certificate_its_code_unlocked(client, auth_headers, sample_payload):
    first = issue(client, auth_headers, sample_payload)
    issue(client, auth_headers, {**sample_payload, "certificate_id": "CERT-2026-0002"})  # same student, other code
    token = student_login(client, "STU1001", first["access_code"]).json()["access_token"]
    assert pdf_get(client, token, "CERT-2026-0001").status_code == 200
    assert pdf_get(client, token, "CERT-2026-0002").status_code == 404


def test_expired_student_session_is_refused(client, auth_headers, sample_payload):
    issue(client, auth_headers, sample_payload)
    expired = create_access_token("STU1001", role="student", expires_minutes=-1, extra={"certs": ["CERT-2026-0001"]})
    assert pdf_get(client, expired, "CERT-2026-0001").status_code == 401


def test_student_token_cannot_reach_admin_endpoints_and_admin_token_cannot_download_as_student(
    client, auth_headers, sample_payload
):
    issued = issue(client, auth_headers, sample_payload)
    token = student_login(client, "STU1001", issued["access_code"]).json()["access_token"]
    assert client.get("/api/certificates", headers=bearer(token)).status_code == 403
    assert client.get("/api/audit", headers=bearer(token)).status_code == 403
    assert client.post("/api/certificates/CERT-2026-0001/revoke", headers=bearer(token)).status_code == 403
    admin_token = auth_headers["Authorization"].split()[1]
    assert pdf_get(client, admin_token, "CERT-2026-0001").status_code == 403


def test_student_whose_id_equals_the_admin_username_gains_nothing(client, auth_headers, sample_payload):
    issued = issue(client, auth_headers, {**sample_payload, "student_id": "admin"})
    token = student_login(client, "admin", issued["access_code"]).json()["access_token"]
    assert client.get("/api/certificates", headers=bearer(token)).status_code == 403


def test_revoked_certificate_pdf_is_marked_revoked(client, auth_headers, sample_payload):
    issued = issue(client, auth_headers, sample_payload)
    token = student_login(client, "STU1001", issued["access_code"]).json()["access_token"]
    assert client.post("/api/certificates/CERT-2026-0001/revoke", headers=auth_headers).status_code == 200
    resp = pdf_get(client, token, "CERT-2026-0001")
    assert resp.status_code == 200
    assert "REVOKED" in pdf_text(resp.content)


def test_pdf_downloads_are_audited_without_personal_data(client, auth_headers, sample_payload):
    issued = issue(client, auth_headers, sample_payload)
    token = student_login(client, "STU1001", issued["access_code"]).json()["access_token"]
    pdf_get(client, token, "CERT-2026-0001")
    pdf_get(client, token, "CERT-2026-9999")
    events = client.get("/api/audit", params={"event_type": "PDF_DOWNLOAD"}, headers=auth_headers).json()["items"]
    assert sorted(e["outcome"] for e in events) == ["DENIED", "SUCCESS"]
    assert "Asha" not in str(events)


# --------------------------------------------------------------- admin PDF / QR
def test_admin_pdf_and_qr_by_query_including_ids_with_slashes(client, auth_headers, sample_payload):
    issue(client, auth_headers, {**sample_payload, "certificate_id": "CERT/2026/001"})
    pdf = client.get("/api/certificates/pdf", params={"certificate_id": "CERT/2026/001"}, headers=auth_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    qr = client.get("/api/certificates/qr.png", params={"certificate_id": "CERT/2026/001"}, headers=auth_headers)
    assert qr.status_code == 200 and qr.content.startswith(b"\x89PNG")
    # the public check opens with the same ID
    body = client.get("/api/verify/certificate", params={"certificate_id": "CERT/2026/001"}).json()
    assert body["label"] == "VALID"


def test_admin_pdf_and_qr_require_login(client, auth_headers, sample_payload):
    issue(client, auth_headers, sample_payload)
    assert client.get("/api/certificates/pdf", params={"certificate_id": "CERT-2026-0001"}).status_code == 401
    assert client.get("/api/certificates/qr.png", params={"certificate_id": "CERT-2026-0001"}).status_code == 401
    assert client.get("/api/certificates/pdf", params={"certificate_id": "CERT-2026-4040"},
                      headers=auth_headers).status_code == 404


# ------------------------------------------------------------- shareable links
def test_links_use_the_configured_public_base_url(client, auth_headers, sample_payload):
    old = settings.public_base_url
    settings.public_base_url = "https://credentials.example.edu"
    try:
        body = issue(client, auth_headers, sample_payload)
        expected = "https://credentials.example.edu/verify?certificate_id=CERT-2026-0001"
        assert body["verify_url"] == expected
        assert body["certificate"]["verify_url"] == expected
        listed = client.get("/api/certificates", headers=auth_headers).json()["items"][0]
        assert listed["verify_url"] == expected
        health = client.get("/api/health").json()["verification_link"]
        assert health == {"base_url": "https://credentials.example.edu", "only_works_on_this_computer": False}
    finally:
        settings.public_base_url = old


def test_health_warns_when_links_only_work_on_this_computer(client):
    old = (settings.public_base_url, settings.frontend_origin)
    settings.public_base_url, settings.frontend_origin = "", "http://localhost:5173"
    try:
        assert client.get("/api/health").json()["verification_link"]["only_works_on_this_computer"] is True
    finally:
        settings.public_base_url, settings.frontend_origin = old
