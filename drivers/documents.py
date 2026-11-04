"""Bounded, private verification documents that survive serverless restarts."""

from pathlib import Path

from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404


MAX_DOCUMENT_BYTES = 3 * 1024 * 1024
DOCUMENT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


def validate_document(upload):
    if not upload.size or upload.size > MAX_DOCUMENT_BYTES:
        raise ValidationError("Choose a document up to 3 MB.")
    if Path(upload.name).suffix.lower() not in DOCUMENT_EXTENSIONS:
        raise ValidationError("Choose a JPEG, PNG, WebP, or PDF document.")


def document_response(document):
    try:
        response = FileResponse(
            document.open_file(), as_attachment=True,
            filename=Path(document.file.name).name,
            content_type="application/octet-stream",
        )
    except (FileNotFoundError, OSError) as error:
        raise Http404("The document file is unavailable. Ask the driver to upload it again.") from error
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
