"""Private Supabase Storage helpers for YourFleetAI compliance documents.

The backend talks to Supabase Storage with the server-side secret key. The
bucket remains private; clients never receive the secret key or a public file
URL. Database rows store a storage:// reference that can be resolved through
the authenticated API endpoints in server.py.
"""
import asyncio
import os
import re
from typing import Optional

import requests

BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "compliance-docs")
MAX_FILE_SIZE = 50 * 1024 * 1024  # matches the current Supabase bucket limit
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}


def _config():
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
    return url, key


def _headers(key: str, content_type: Optional[str] = None):
    headers = {
        "Authorization": f"Bearer {key}",
        "apikey": key,
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def safe_filename(name: str) -> str:
    name = os.path.basename(name or "document")
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name[:160] or "document"


def safe_segment(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "unknown"))
    return value[:120] or "unknown"


def make_path(company_id: str, doc_type: str, truck_id: Optional[str], driver_id: Optional[str], filename: str) -> str:
    target_type = "trucks" if truck_id else "drivers" if driver_id else "unassigned"
    target_id = truck_id or driver_id or "general"
    # UUID prevents accidental overwrites and keeps old versions available if a
    # document is replaced. We import here so the path helper stays lightweight.
    from uuid import uuid4
    return "/".join([
        safe_segment(company_id),
        target_type,
        safe_segment(target_id),
        safe_segment(doc_type),
        f"{uuid4().hex}-{safe_filename(filename)}",
    ])


def ref_for(path: str) -> str:
    return f"storage://{BUCKET}/{path}"


def parse_ref(ref: str):
    prefix = f"storage://{BUCKET}/"
    if not ref or not ref.startswith(prefix):
        raise ValueError("Unsupported storage reference")
    path = ref[len(prefix):].lstrip("/")
    if not path or ".." in path.split("/"):
        raise ValueError("Invalid storage path")
    return BUCKET, path


def _upload_sync(path: str, content: bytes, content_type: str):
    url, key = _config()
    endpoint = f"{url}/storage/v1/object/{BUCKET}/{path}"
    response = requests.post(
        endpoint,
        headers={**_headers(key, content_type), "x-upsert": "false"},
        data=content,
        timeout=120,
    )
    if not response.ok:
        raise RuntimeError(f"Supabase upload failed ({response.status_code}): {response.text[:500]}")
    return ref_for(path)


async def upload(path: str, content: bytes, content_type: str):
    return await asyncio.to_thread(_upload_sync, path, content, content_type)


def _download_sync(ref: str):
    bucket, path = parse_ref(ref)
    url, key = _config()
    endpoint = f"{url}/storage/v1/object/{bucket}/{path}"
    response = requests.get(endpoint, headers=_headers(key), timeout=120)
    if not response.ok:
        raise RuntimeError(f"Supabase download failed ({response.status_code}): {response.text[:500]}")
    return response.content


async def download(ref: str):
    return await asyncio.to_thread(_download_sync, ref)


def _delete_sync(ref: str):
    bucket, path = parse_ref(ref)
    url, key = _config()
    endpoint = f"{url}/storage/v1/object/{bucket}/{path}"
    response = requests.delete(endpoint, headers=_headers(key), timeout=60)
    if not response.ok and response.status_code != 404:
        raise RuntimeError(f"Supabase delete failed ({response.status_code}): {response.text[:500]}")


async def delete(ref: str):
    return await asyncio.to_thread(_delete_sync, ref)
