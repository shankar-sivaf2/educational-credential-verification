"""Printable certificate PDF, generated from the stored record only.

Every value on the page comes from the database row, never from the browser. The QR code and
the printed link both point at the public verification page for THIS certificate.

Each fact is printed as its own "Label: value" line so that the text can be read back out of
the PDF (the employer portal uses this to compare an uploaded PDF with the stored record).

Fonts: Arial (Windows) or DejaVu/Liberation (Linux) when found, otherwise the built-in
Helvetica. Latin-script names work everywhere. Other scripts need a font that contains them.
"""
import io
from pathlib import Path
from typing import Optional

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.core.config import settings

NAVY = HexColor("#0f3a63")
GOLD = HexColor("#b08d3c")
INK = HexColor("#1b2430")
MUTED = HexColor("#5b6b80")
RED = HexColor("#b3261e")

_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]
_fonts: Optional[tuple[str, str]] = None


def _font_names() -> tuple[str, str]:
    global _fonts
    if _fonts is None:
        _fonts = ("Helvetica", "Helvetica-Bold")
        for regular, bold in _FONT_CANDIDATES:
            if Path(regular).exists() and Path(bold).exists():
                try:
                    pdfmetrics.registerFont(TTFont("ECV-Regular", regular))
                    pdfmetrics.registerFont(TTFont("ECV-Bold", bold))
                    _fonts = ("ECV-Regular", "ECV-Bold")
                    break
                except Exception:  # noqa: BLE001  (a broken font file must not break the PDF)
                    continue
    return _fonts


def _centered(c, text, y, font, size, color=INK, width=None):
    c.setFillColor(color)
    c.setFont(font, size)
    c.drawCentredString((width or c._pagesize[0]) / 2, y, text)


def _wrapped(c, text, x, y, max_width, font, size, color=MUTED, leading=None):
    c.setFillColor(color)
    c.setFont(font, size)
    leading = leading or size * 1.3
    for line in simpleSplit(text, font, size, max_width):
        c.drawString(x, y, line)
        y -= leading
    return y


def _hard_wrap(text: str, font: str, size: float, max_width: float) -> list[str]:
    """Break text with no spaces (a URL) into lines that fit, character by character."""
    lines, current = [], ""
    for ch in text:
        if current and pdfmetrics.stringWidth(current + ch, font, size) > max_width:
            lines.append(current)
            current = ""
        current += ch
    return lines + [current] if current else lines


def render_certificate_pdf(row, verify_url: str, *, revoked: bool = False) -> bytes:
    """`row` is a Certificate record. Returns the PDF as bytes."""
    regular, bold = _font_names()
    page_w, page_h = landscape(A4)  # 297 x 210 mm
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(page_w, page_h))
    c.setTitle(f"Certificate {row.certificate_id}")
    c.setAuthor(row.institution_name)
    c.setSubject("Educational credential verifiable on a blockchain")

    # border
    c.setStrokeColor(NAVY)
    c.setLineWidth(3)
    c.rect(10 * mm, 10 * mm, page_w - 20 * mm, page_h - 20 * mm)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.rect(13 * mm, 13 * mm, page_w - 26 * mm, page_h - 26 * mm)

    # header (logo is optional)
    top = page_h - 27 * mm
    logo = settings.institution_logo_path.strip()
    if logo and Path(logo).is_file():
        try:
            c.drawImage(ImageReader(logo), 22 * mm, page_h - 38 * mm, width=22 * mm, height=22 * mm,
                        preserveAspectRatio=True, mask="auto")
        except Exception:  # noqa: BLE001
            pass
    _centered(c, row.institution_name.upper(), top, bold, 17, NAVY)
    _centered(c, "CERTIFICATE OF ACADEMIC ACHIEVEMENT", top - 9 * mm, bold, 12, GOLD)

    _centered(c, "This is to certify that", top - 19 * mm, regular, 10.5, MUTED)
    _centered(c, row.student_name, top - 29 * mm, bold, 24, INK)
    _centered(c, "has been awarded", top - 37 * mm, regular, 10.5, MUTED)
    _centered(c, row.degree, top - 46 * mm, bold, 16, NAVY)
    _centered(c, row.department, top - 53 * mm, regular, 11.5, INK)

    # fact lines: one "Label: value" string each, so they can be read back from the PDF
    facts = [
        ("Certificate ID", row.certificate_id),
        ("Student ID", row.student_id),
        ("Percentage obtained", f"{row.percentage}%" if row.percentage else "Not recorded"),
        ("Academic year", str(row.graduation_year)),
        ("Issue date", row.registered_at.strftime("%d %B %Y") if row.registered_at else "Pending"),
    ]
    x_left, y = 24 * mm, top - 66 * mm
    for label, value in facts:
        c.setFillColor(MUTED)
        c.setFont(regular, 10)
        c.drawString(x_left, y, f"{label}:")
        c.setFillColor(INK)
        c.setFont(bold, 10)
        c.drawString(x_left + 42 * mm, y, value)
        y -= 6.2 * mm

    # issuer + blockchain reference
    y -= 2 * mm
    ref_width = 150 * mm
    issuer = row.issuer_address or "Not available"
    y = _wrapped(c, f"Issuer account: {issuer}", x_left, y, ref_width, regular, 7.5)
    y = _wrapped(c, f"Commitment (SHA-256): {row.commitment}", x_left, y, ref_width, regular, 7.5)
    if row.tx_hash:
        y = _wrapped(c, f"Blockchain transaction: {row.tx_hash}", x_left, y, ref_width, regular, 7.5)

    # QR code + link
    qr_size = 40 * mm
    qr_x, qr_y = page_w - 28 * mm - qr_size, 62 * mm
    widget = QrCodeWidget(verify_url, barLevel="M", barBorder=4)  # 4-module quiet zone
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(qr_size, qr_size, transform=[qr_size / (x1 - x0), 0, 0, qr_size / (y1 - y0), 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, c, qr_x, qr_y)
    c.setFillColor(NAVY)
    c.setFont(bold, 8.5)
    c.drawCentredString(qr_x + qr_size / 2, qr_y - 4 * mm, "Scan to verify online")
    link_y = qr_y - 9 * mm
    c.setFillColor(MUTED)
    c.setFont(regular, 6.5)
    for line in _hard_wrap(verify_url, regular, 6.5, qr_size + 12 * mm):
        c.drawCentredString(qr_x + qr_size / 2, link_y, line)
        link_y -= 7.5

    # footer
    _wrapped(
        c,
        "Authenticity can be checked at any time using the QR code or the link above. The check "
        "compares this certificate with a record registered on a blockchain and shows whether it "
        "has been altered or revoked.",
        24 * mm, 29 * mm, 170 * mm, regular, 7.5, MUTED,
    )

    if revoked:
        c.saveState()
        c.setFillColor(Color(0.70, 0.15, 0.12, alpha=0.18))
        c.setFont(bold, 90)
        c.translate(page_w / 2, page_h / 2 - 10 * mm)
        c.rotate(25)
        c.drawCentredString(0, 0, "REVOKED")
        c.restoreState()
        _centered(c, "THIS CERTIFICATE HAS BEEN REVOKED AND IS NOT VALID", 18 * mm, bold, 9.5, RED)

    c.showPage()
    c.save()
    return buffer.getvalue()
