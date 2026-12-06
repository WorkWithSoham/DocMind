"""Reads uploaded files from the shared volume: the worker's side of the S3 seam."""

import hashlib
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from ingestion_worker.errors import PermanentIngestionError

_CHUNK_BYTES = 1024 * 1024


def resolve_local_file(storage_uri: str, root: Path, expected_sha256: str) -> Path:
    """Maps a ``file:`` URI from the event to a path, and proves it is the file that was uploaded.

    Why each check exists:
    - Inside ``root`` only: the URI comes from a message, and a bad or malicious one must not
      make the worker read arbitrary files (the same guard api-service applies on delete).
    - sha256 match: the event carries the hash api-service computed while storing. Re-hashing
      here catches corruption or a swapped file before anything is indexed. It costs one
      extra read of the file, cheap next to parsing and embedding it.

    Raises:
        PermanentIngestionError: unsupported scheme, outside root, missing, or hash mismatch.
    """
    parsed = urlparse(storage_uri)
    if parsed.scheme != "file":
        # An s3:// URI would be handled by an S3 reader here; not built (no AWS dependency).
        raise PermanentIngestionError(f"Unsupported storage URI scheme: {storage_uri}")

    path = Path(url2pathname(parsed.path)).resolve()
    if path.parent != root.resolve():
        raise PermanentIngestionError(f"Storage URI is outside the storage root: {storage_uri}")
    if not path.is_file():
        # api-service publishes only after the file and row are committed, so a missing file
        # means it was deleted afterwards: waiting will not bring it back.
        raise PermanentIngestionError(f"Stored file not found: {path}")

    actual = _sha256_of(path)
    if actual != expected_sha256:
        raise PermanentIngestionError(
            f"sha256 mismatch for {path}: event says {expected_sha256}, file is {actual}"
        )
    return path


def _sha256_of(path: Path) -> str:
    """Streams the file in 1 MiB blocks so memory use doesn't grow with file size."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(_CHUNK_BYTES):
            digest.update(block)
    return digest.hexdigest()
