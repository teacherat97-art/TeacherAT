from __future__ import annotations

import mimetypes
import os
import uuid
from pathlib import Path
from typing import Optional, Tuple

import requests
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
LOCAL_PRIVATE_ROOT = BASE_DIR / "private_uploads"


class StorageError(RuntimeError):
    pass


def is_vercel_runtime() -> bool:
    return bool(os.getenv("VERCEL"))


def storage_backend() -> str:
    explicit = (os.getenv("STORAGE_BACKEND") or "").strip().lower()
    if explicit in {"local", "vercel_blob"}:
        return explicit
    if is_vercel_runtime():
        return "vercel_blob"
    return "local"


def _blob_read_write_token() -> str:
    return (os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("VERCEL_BLOB_READ_WRITE_TOKEN") or "").strip()


def _blob_oidc_store_id() -> str:
    return (os.getenv("BLOB_STORE_ID") or "").strip()


def _blob_oidc_configured() -> bool:
    """A Blob store connected to a Vercel project authenticates with
    BLOB_STORE_ID + the runtime VERCEL_OIDC_TOKEN. BLOB_READ_WRITE_TOKEN is only
    added when opted in, so a token-only check wrongly rejects connected stores.
    """
    runtime_token = (os.getenv("VERCEL_OIDC_TOKEN") or os.getenv("VERCEL_OIDC_TOKEN_V2") or "").strip()
    return bool(_blob_oidc_store_id() and (runtime_token or is_vercel_runtime()))


def storage_is_configured() -> bool:
    backend = storage_backend()
    if backend == "local":
        return not is_vercel_runtime()
    return bool(_blob_read_write_token() or _blob_oidc_configured())


def _vercel_blob_sdk():
    try:
        from vercel import blob as blob_module  # type: ignore
    except Exception as exc:
        raise StorageError("The Vercel Blob Python SDK is not installed.") from exc
    return blob_module


def _sdk_surface(blob_module) -> str:
    if hasattr(blob_module, "BlobClient"):
        return "client"
    sync_module = getattr(blob_module, "sync", None)
    if sync_module is not None and hasattr(sync_module, "put_blob"):
        return "sync"
    raise StorageError("Unsupported Vercel Blob SDK surface. Pin the vercel package version.")


def _new_blob_client(blob_module):
    token = _blob_read_write_token() or _blob_oidc_token()
    return blob_module.BlobClient(token=token) if token else blob_module.BlobClient()


def _blob_oidc_token() -> str:
    return (os.getenv("VERCEL_OIDC_TOKEN") or os.getenv("VERCEL_OIDC_TOKEN_V2") or "").strip()


def _close_quietly(resource) -> None:
    close = getattr(resource, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _blob_upload(pathname: str, data: bytes, content_type: str) -> str:
    blob_module = _vercel_blob_sdk()
    if _sdk_surface(blob_module) == "client":
        client = _new_blob_client(blob_module)
        try:
            uploaded = client.put(
                pathname,
                data,
                access="private",
                content_type=content_type,
                add_random_suffix=False,
            )
        finally:
            _close_quietly(client)
        return uploaded.url

    uploaded = blob_module.sync.put_blob(
        pathname,
        data,
        access="private",
        content_type=content_type,
        add_random_suffix=False,
    )
    return uploaded.url


def _blob_read(url: str) -> Tuple[bytes, str]:
    blob_module = _vercel_blob_sdk()
    if _sdk_surface(blob_module) == "client":
        headers = _blob_auth_headers()
        response = requests.get(url, headers=headers, timeout=30)
        if response.status_code == 404:
            raise FileNotFoundError(url)
        if response.status_code >= 400:
            raise StorageError(f"Vercel Blob read failed with HTTP {response.status_code}")
        content_type = response.headers.get("Content-Type") or "application/octet-stream"
        return response.content, content_type

    if not _blob_oidc_configured() and not _blob_read_write_token():
        raise StorageError("Vercel Blob is not connected. Missing Blob credentials.")
    try:
        result = blob_module.sync.get_blob(url, access="private")
    except Exception as exc:
        if type(exc).__name__ == "BlobNotFoundError" or "not found" in str(exc).lower():
            raise FileNotFoundError(url) from exc
        raise StorageError(f"Vercel Blob read failed: {exc}") from exc
    metadata = getattr(result, "metadata", None)
    content_type = getattr(metadata, "content_type", None) or "application/octet-stream"
    return result.body, content_type


def _blob_auth_headers() -> dict:
    token = _blob_read_write_token()
    if not token and _blob_oidc_configured():
        token = _blob_oidc_token()
    if not token:
        raise StorageError("Vercel Blob is not connected. Missing Blob credentials.")
    return {"Authorization": f"Bearer {token}"}


def _blob_delete(url: str) -> None:
    blob_module = _vercel_blob_sdk()
    if _sdk_surface(blob_module) == "client":
        client = _new_blob_client(blob_module)
        try:
            client.delete([url])
        finally:
            _close_quietly(client)
        return
    blob_module.sync.delete_blob(url)


def _safe_name(filename: str) -> str:
    name = secure_filename(filename or "file") or "file"
    stem = Path(name).stem[:80] or "file"
    suffix = Path(name).suffix.lower()[:16]
    return f"{stem}-{uuid.uuid4().hex}{suffix}"


def _local_path_from_reference(reference: str) -> Optional[Path]:
    if not reference or reference.startswith("blob:"):
        return None

    raw = reference.replace("\\", "/").lstrip("/")
    candidate = (BASE_DIR / raw).resolve()
    base = BASE_DIR.resolve()
    if candidate != base and base not in candidate.parents:
        raise StorageError("Unsafe local storage path")
    return candidate


def save_private_upload(file: FileStorage, category: str, *, content_type: Optional[str] = None) -> str:
    if not file or not file.filename:
        raise StorageError("No file was provided")

    filename = _safe_name(file.filename)
    category = secure_filename(category or "uploads") or "uploads"
    content_type = content_type or file.mimetype or mimetypes.guess_type(filename)[0] or "application/octet-stream"

    backend = storage_backend()
    if backend == "local":
        folder = LOCAL_PRIVATE_ROOT / category
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / filename
        file.save(path)
        return str(path.relative_to(BASE_DIR)).replace("\\", "/")

    if backend == "vercel_blob":
        if not storage_is_configured():
            raise StorageError(
                "Vercel Blob is not connected. Connect a private Blob store "
                "(BLOB_STORE_ID + VERCEL_OIDC_TOKEN) or set BLOB_READ_WRITE_TOKEN."
            )
        file.stream.seek(0)
        data = file.stream.read()
        try:
            url = _blob_upload(f"teacherat/{category}/{filename}", data, content_type)
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(f"Vercel Blob upload failed: {exc}") from exc
        return f"blob:{url}"

    raise StorageError(f"Unsupported storage backend: {backend}")


def read_private_reference(reference: str) -> Tuple[bytes, str, str]:
    """Return (body, content_type, filename) for a private reference."""
    if not reference:
        raise StorageError("Missing file reference")

    if reference.startswith("blob:"):
        url = reference[5:]
        if not storage_is_configured():
            raise StorageError("Vercel Blob is not connected. Missing Blob credentials.")
        body, content_type = _blob_read(url)
        filename = Path(url.split("?", 1)[0]).name or "file"
        return body, content_type, filename

    path = _local_path_from_reference(reference)
    if path is None or not path.exists() or not path.is_file():
        raise FileNotFoundError(reference)
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return path.read_bytes(), content_type, path.name


def delete_private_reference(reference: str) -> bool:
    """Delete a stored private file and return True when deletion succeeds.

    Missing files are treated as already deleted. This keeps account/content
    cleanup idempotent and prevents abandoned uploads from consuming storage.
    """
    if not reference:
        return True

    if reference.startswith("blob:"):
        url = reference[5:]
        if not storage_is_configured():
            raise StorageError("Vercel Blob is not connected. Missing Blob credentials.")
        try:
            _blob_delete(url)
            return True
        except StorageError:
            raise
        except Exception as exc:
            # A second cleanup attempt should not break database cleanup solely
            # because an object is already absent.
            message = str(exc).lower()
            if "404" in message or "not found" in message:
                return True
            raise StorageError(f"Vercel Blob delete failed: {exc}") from exc

    path = _local_path_from_reference(reference)
    if path is None:
        return True
    try:
        if path.exists() and path.is_file():
            path.unlink()
        return True
    except OSError as exc:
        raise StorageError(f"Local file delete failed: {exc}") from exc


def storage_status() -> dict:
    backend = storage_backend()
    return {
        "backend": backend,
        "configured": storage_is_configured(),
        "vercel_runtime": is_vercel_runtime(),
        "blob_token_present": bool(_blob_read_write_token()),
        "blob_oidc_configured": _blob_oidc_configured(),
    }
