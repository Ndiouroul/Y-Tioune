"""Adaptateur de stockage de fichiers — SeaweedFS (S3) avec repli local.

Les photos de profil et de carte d'identité sont stockées sur SeaweedFS
(README §5 et §9.3). Si SeaweedFS n'est pas joignable (exécution locale hors
Docker), le fichier est écrit dans `storage/uploads/` et la référence est
préfixée par `local:`.
"""

from __future__ import annotations

import io
import os
import uuid

from .db import STORAGE_PATH

try:  # boto3 est installé dans l'image ; on reste tolérant en local.
    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError
except Exception:  # pragma: no cover
    boto3 = None
    Config = None
    BotoCoreError = ClientError = Exception


BUCKET = os.getenv("SEAWEED_CLIENTS_BUCKET", "y-tioune-documents")
UPLOAD_DIR = os.path.join(STORAGE_PATH, "uploads")


def _client():
    if boto3 is None:
        return None
    endpoint = os.getenv("SEAWEED_ENDPOINT", "http://seaweedfs:8333")
    access = os.getenv("SEAWEED_ACCESS_KEY", "cons")
    secret = os.getenv("SEAWEED_SECRET_KEY", "cons-secret")
    region = os.getenv("SEAWEED_REGION", "us-east-1")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access,
        aws_secret_access_key=secret,
        region_name=region,
        config=Config(signature_version="s3v4",
                      s3={"addressing_style": "path"},
                      connect_timeout=2, read_timeout=5,
                      retries={"max_attempts": 1}),
    )


def _ensure_bucket(client) -> None:
    try:
        client.head_bucket(Bucket=BUCKET)
    except ClientError:
        try:
            client.create_bucket(Bucket=BUCKET)
        except ClientError:
            pass


def _extension(filename: str) -> str:
    _, ext = os.path.splitext(filename or "")
    return ext.lower() if ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf"} else ".bin"


def save_upload(file_storage, prefix: str) -> str:
    """Enregistre un fichier et retourne sa référence de stockage."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        return ""

    data = file_storage.read()
    if not data:
        return ""

    key = f"clients/{prefix}/{uuid.uuid4().hex}{_extension(file_storage.filename)}"

    client = _client()
    if client is not None:
        try:
            _ensure_bucket(client)
            client.put_object(Bucket=BUCKET, Key=key, Body=data,
                              ContentType=getattr(file_storage, "mimetype", None)
                              or "application/octet-stream")
            return f"seaweed:{key}"
        except (BotoCoreError, ClientError, OSError):
            pass

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    local_name = key.replace("/", "_")
    with open(os.path.join(UPLOAD_DIR, local_name), "wb") as fh:
        fh.write(data)
    return f"local:{local_name}"


def read_stored(reference: str) -> tuple[bytes, str] | tuple[None, None]:
    """Lit un fichier stocké. Retourne (contenu, content_type)."""
    if not reference:
        return None, None

    if reference.startswith("local:"):
        filename = reference[len("local:"):]
        path = os.path.join(UPLOAD_DIR, filename)
        if not os.path.isfile(path):
            return None, None
        with open(path, "rb") as fh:
            return fh.read(), _guess_type(filename)

    key = reference[len("seaweed:"):] if reference.startswith("seaweed:") else reference
    client = _client()
    if client is None:
        return None, None
    try:
        obj = client.get_object(Bucket=BUCKET, Key=key)
        return obj["Body"].read(), obj.get("ContentType") or "application/octet-stream"
    except (BotoCoreError, ClientError, OSError):
        return None, None


def _guess_type(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    return {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".gif": "image/gif", ".pdf": "application/pdf",
    }.get(ext, "application/octet-stream")
