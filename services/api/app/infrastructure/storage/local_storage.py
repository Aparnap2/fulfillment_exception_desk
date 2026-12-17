"""Local file storage abstraction for evidence attachments."""

import re
import uuid
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".csv", ".txt", ".json"}


class LocalStorageService:
    """Saves uploaded evidence files safely under configured base directory."""

    def __init__(self, base_path: Path | None = None, max_bytes: int | None = None) -> None:
        settings = get_settings()
        self.base_path = (base_path or settings.storage_base_path).resolve()
        self.max_bytes = max_bytes or settings.max_upload_bytes
        self.base_path.mkdir(parents=True, exist_ok=True)

    def save_file(self, filename: str, content: bytes) -> str:
        """Validate extension and size, then write file and return relative reference."""
        if len(content) > self.max_bytes:
            raise ValidationDomainError(
                f"File exceeds maximum allowed size of {self.max_bytes} bytes."
            )
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValidationDomainError(
                f"Unsupported file extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
            )
        safe_stem = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(filename).stem)[:64] or "file"
        stored_name = f"{uuid.uuid4().hex}_{safe_stem}{ext}"
        target = (self.base_path / stored_name).resolve()
        if self.base_path not in target.parents:
            raise ValidationDomainError("Invalid storage path.")
        target.write_bytes(content)
        return stored_name
