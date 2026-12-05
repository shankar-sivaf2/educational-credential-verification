"""Builds the certificate file (the "package") from a stored record.

Kept free of database imports so verification and PDF code can use it without cycles.
`row` is any object with the Certificate attributes.
"""
from app.crypto.canonical import CURRENT_SCHEMA


def build_package(row) -> dict:
    """The certificate file given to the student (includes the private salt)."""
    package = {
        "schema": row.schema_version,
        "certificate_id": row.certificate_id,
        "student_name": row.student_name,
        "student_id": row.student_id,
        "institution_name": row.institution_name,
        "degree": row.degree,
        "department": row.department,
        "graduation_year": row.graduation_year,
    }
    if row.schema_version == CURRENT_SCHEMA:
        package["percentage"] = row.percentage
    package["salt"] = row.salt
    return package
