"""Public verification links. One place decides the address used in QR codes, PDFs and sharing."""
from urllib.parse import quote, urlparse

from app.core.config import settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def public_base_url() -> str:
    return (settings.public_base_url.strip() or settings.frontend_origin).rstrip("/")


def verify_url_for(certificate_id: str) -> str:
    """e.g. https://YOUR-DOMAIN/verify?certificate_id=CERT-2026-8001"""
    return f"{public_base_url()}/verify?certificate_id={quote(certificate_id, safe='')}"


def base_url_is_local(url: str | None = None) -> bool:
    """True when the address only works on this computer, so a phone could not open it."""
    host = (urlparse(url or public_base_url()).hostname or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".local")
