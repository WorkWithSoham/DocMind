import pytest

from ingestion_worker.errors import PermanentIngestionError
from ingestion_worker.storage import resolve_local_file
from tests.conftest import sha256_of


def test_resolves_file_inside_root_with_matching_hash(storage_root):
    path = storage_root / "a.pdf"
    path.write_bytes(b"%PDF-1.4 hello")

    assert resolve_local_file(path.as_uri(), storage_root, sha256_of(path)) == path.resolve()


def test_rejects_hash_mismatch(storage_root):
    path = storage_root / "a.pdf"
    path.write_bytes(b"%PDF-1.4 hello")

    with pytest.raises(PermanentIngestionError, match="sha256 mismatch"):
        resolve_local_file(path.as_uri(), storage_root, "0" * 64)


def test_rejects_missing_file(storage_root):
    with pytest.raises(PermanentIngestionError, match="not found"):
        resolve_local_file((storage_root / "gone.pdf").as_uri(), storage_root, "0" * 64)


def test_rejects_non_file_scheme(storage_root):
    with pytest.raises(PermanentIngestionError, match="scheme"):
        resolve_local_file("s3://bucket/a.pdf", storage_root, "0" * 64)


@pytest.mark.parametrize("relative", ["../outside.pdf", "sub/nested.pdf"])
def test_rejects_paths_not_directly_in_root(storage_root, relative):
    target = storage_root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"secret")
    # Built by hand so "../" survives into the URI, as it would in a malicious message.
    uri = f"file://{storage_root}/{relative}"

    with pytest.raises(PermanentIngestionError, match="outside the storage root"):
        resolve_local_file(uri, storage_root, sha256_of(target))
