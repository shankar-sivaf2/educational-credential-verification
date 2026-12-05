"""QR codes. They contain ONLY a verification URL with the certificate ID, never personal data.

The quiet zone (blank border) is 4 modules, as the QR standard requires. The earlier version
used 2, which many phone cameras fail to read. Error correction M survives print smudges.
"""
import io

import qrcode
from qrcode.constants import ERROR_CORRECT_M


def make_qr_png(url: str) -> bytes:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
