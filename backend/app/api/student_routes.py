"""Student access: a student sees only their own certificates, using the access code
the institution gave them when the certificate was issued."""
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_student_token, student_limiter
from app.schemas.certificate import CertificateOut, CertificatePackage
from app.schemas.verification import StudentRecord, StudentRecordsRequest, StudentRecordsResponse
from app.models.certificate import CertificateStatus
from app.services import audit_service, certificate_service, pdf_service
from app.utils.exceptions import AppError
from app.utils.validators import CERT_ID_PATTERN

router = APIRouter(prefix="/student", tags=["student"])


@router.post("/records", response_model=StudentRecordsResponse)
def student_records(body: StudentRecordsRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    limiter_key = f"{client_ip}:{body.student_id.lower()}"
    if student_limiter.is_blocked(limiter_key):
        raise AppError(429, "TOO_MANY_ATTEMPTS", "Too many failed attempts. Try again in a few minutes.")

    rows = certificate_service.student_records(db, body.student_id, body.access_code)
    if not rows:
        student_limiter.record_failure(limiter_key)
        audit_service.log_event(db, "STUDENT_ACCESS", "FAILED", "student")
        # Same message for "unknown student" and "wrong code", so IDs cannot be probed.
        raise AppError(404, "NO_RECORDS", "No records found for that student ID and access code.")

    student_limiter.reset(limiter_key)
    audit_service.log_event(db, "STUDENT_ACCESS", "SUCCESS", "student", detail=f"{len(rows)} record(s)")
    return StudentRecordsResponse(
        records=[
            StudentRecord(
                certificate=CertificateOut.model_validate(r),
                package=CertificatePackage.model_validate(certificate_service.build_package(r)),
                verify_url=certificate_service.verify_url(r.certificate_id),
            )
            for r in rows
        ],
        access_token=create_student_token(body.student_id, [r.certificate_id for r in rows]),
        expires_in_minutes=settings.student_token_minutes,
    )


@router.get("/certificate.pdf")
def download_certificate_pdf(
    certificate_id: str = Query(pattern=CERT_ID_PATTERN),
    claims: dict = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """The student's own certificate as a PDF.

    Allowed only when (1) the student session was opened with the right access code for THIS
    certificate and (2) the stored record belongs to that same student. Knowing or guessing a
    certificate ID is not enough, and every refusal looks the same.
    """
    row = None
    if certificate_id in claims.get("certs", []):
        row = certificate_service.find_public_record(db, certificate_id)
    if row is None or row.student_id != claims["sub"]:
        audit_service.log_event(db, "PDF_DOWNLOAD", "DENIED", "student", certificate_id)
        raise AppError(404, "NO_RECORDS", "No such certificate for this student session.")

    pdf = pdf_service.render_certificate_pdf(
        row, certificate_service.verify_url(row.certificate_id), revoked=row.status == CertificateStatus.REVOKED
    )
    audit_service.log_event(db, "PDF_DOWNLOAD", "SUCCESS", "student", certificate_id)
    return Response(content=pdf, media_type="application/pdf", headers=_pdf_headers(row.certificate_id))


def _pdf_headers(certificate_id: str) -> dict:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in certificate_id)
    return {"Content-Disposition": f'attachment; filename="certificate-{safe}.pdf"', "Cache-Control": "no-store"}
