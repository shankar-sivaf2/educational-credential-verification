"""Phase 3 without a web server: public links, the PDF and the QR code inside it."""
import io
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.pdf_service import render_certificate_pdf
from app.utils.links import base_url_is_local, public_base_url, verify_url_for


def row(**over):
    base = dict(
        certificate_id="CERT-2026-8001", student_name="Asha Raman", student_id="STU1001",
        institution_name="Demo Institute of Technology", degree="B.Tech",
        department="Computer Science and Engineering", graduation_year=2026, percentage="85.50",
        registered_at=datetime(2026, 11, 26, 9, 30), issuer_address="0x" + "11" * 20,
        commitment="0x" + "ab" * 32, tx_hash="0x" + "cd" * 32,
    )
    return SimpleNamespace(**{**base, **over})


class Public:
    """Temporarily set PUBLIC_BASE_URL / FRONTEND_ORIGIN."""
    def __init__(self, public="", origin="http://localhost:5173"):
        self.new = (public, origin)

    def __enter__(self):
        self.old = (settings.public_base_url, settings.frontend_origin)
        settings.public_base_url, settings.frontend_origin = self.new

    def __exit__(self, *exc):
        settings.public_base_url, settings.frontend_origin = self.old


# ---------------------------------------------------------------- public link
def test_link_uses_public_base_url_and_certificate_id_parameter():
    with Public(public="https://credentials.example.edu/"):
        assert verify_url_for("CERT-2026-8001") == (
            "https://credentials.example.edu/verify?certificate_id=CERT-2026-8001"
        )
        assert public_base_url() == "https://credentials.example.edu"


def test_link_falls_back_to_frontend_origin_when_public_url_is_empty():
    with Public(public="", origin="http://localhost:5173"):
        assert verify_url_for("CERT-1").startswith("http://localhost:5173/verify?certificate_id=")


def test_ids_with_special_characters_are_encoded():
    with Public(public="https://x.example"):
        assert verify_url_for("CERT/2026/1") == "https://x.example/verify?certificate_id=CERT%2F2026%2F1"


def test_local_addresses_are_detected():
    for url in ["http://localhost:5173", "http://127.0.0.1:5173", "http://0.0.0.0:5173", "http://pc.local:5173"]:
        assert base_url_is_local(url), url
    for url in ["https://credentials.example.edu", "https://abc-def.trycloudflare.com", "http://192.168.1.20:5173"]:
        assert not base_url_is_local(url), url


# ------------------------------------------------------------------------ PDF
def pdf_text(data: bytes) -> str:
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_pdf_is_a_pdf_and_contains_the_stored_facts():
    data = render_certificate_pdf(row(), "https://x.example/verify?certificate_id=CERT-2026-8001")
    assert data.startswith(b"%PDF") and len(data) > 2000
    text = pdf_text(data)
    for expected in ["DEMO INSTITUTE OF TECHNOLOGY", "Asha Raman", "B.Tech", "Computer Science and Engineering",
                     "Certificate ID:", "CERT-2026-8001", "STU1001", "Percentage obtained:", "85.50%",
                     "Academic year:", "2026", "26 November 2026", "0x" + "11" * 20, "0x" + "cd" * 32]:
        assert expected in text, expected
    assert "REVOKED" not in text


def test_revoked_certificate_is_marked_on_the_pdf():
    text = pdf_text(render_certificate_pdf(row(), "https://x.example/v", revoked=True))
    assert "REVOKED" in text


def test_pdf_handles_old_certificates_without_percentage_and_odd_names():
    data = render_certificate_pdf(row(percentage=None, student_name="José Ñandú O'Brien-Çelik"), "https://x.example/v")
    assert data.startswith(b"%PDF")
    assert "Not recorded" in pdf_text(data)


def test_qr_code_inside_the_pdf_decodes_to_the_verification_link():
    cv2 = pytest.importorskip("cv2")
    import subprocess, tempfile, pathlib
    url = "https://demo-tunnel-name-example.trycloudflare.com/verify?certificate_id=CERT-2026-8001"
    with tempfile.TemporaryDirectory() as tmp:
        pdf = pathlib.Path(tmp) / "c.pdf"
        pdf.write_bytes(render_certificate_pdf(row(), url))
        try:
            subprocess.run(["pdftoppm", "-r", "110", "-png", str(pdf), str(pdf.with_suffix(""))], check=True)
        except (FileNotFoundError, subprocess.CalledProcessError):
            pytest.importorskip("pdftoppm_not_installed")
        image = cv2.imread(str(next(pathlib.Path(tmp).glob("*.png"))))
        decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
    assert decoded == url
