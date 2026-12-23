"""ObjectStore adapter: a folder. It works like S3, with signed links for direct uploads."""

from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path

from ..ports import UploadLink


class LocalStore:
    """Files in a folder. Upload links point back at our own API and are signed, like S3's are."""

    def __init__(self, folder: Path, secret: str):
        self.folder, self.secret = folder, secret.encode()
        folder.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.folder / key).resolve()
        if not path.is_relative_to(self.folder.resolve()):       # a key like ../../etc/passwd stops here
            raise ValueError("Bad storage key")
        return path

    def sign(self, key: str, sha256: str, expires: int) -> str:
        return hmac.new(self.secret, f"{key}|{sha256}|{expires}".encode(), hashlib.sha256).hexdigest()

    def verify(self, key: str, data: bytes, expires: int, signature: str) -> bool:
        """The link is only good for the file it was made for, and only until it expires."""
        return expires > time.time() and hmac.compare_digest(signature, self.sign(key, hashlib.sha256(data).hexdigest(), expires))

    def upload_link(self, key: str, sha256: str, size: int) -> UploadLink:
        expires = int(time.time()) + 300
        return UploadLink(f"/uploads/{key}?expires={expires}&signature={self.sign(key, sha256, expires)}", {"Content-Type": "application/pdf"})

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
