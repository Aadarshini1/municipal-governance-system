"""
app/core/object_storage.py

Thin wrapper over an S3-compatible client (works against real S3 or MinIO
identically, since MinIO speaks the S3 API). Modules never import boto3
directly — they go through this, so swapping storage backends later
touches one file.
"""

import uuid
from datetime import timedelta

import boto3
from botocore.client import Config

from app.core.config import get_settings

settings = get_settings()

_client = boto3.client(
    "s3",
    endpoint_url=f"{'https' if settings.object_storage_use_ssl else 'http'}://{settings.object_storage_endpoint}",
    aws_access_key_id=settings.object_storage_access_key,
    aws_secret_access_key=settings.object_storage_secret_key,
    config=Config(signature_version="s3v4"),
)


def build_object_key(*, entity: str, entity_id: str, original_filename: str) -> str:
    """e.g. complaints/<complaint_id>/a1b2c3d4-photo.jpg — namespaced by
    entity so storage lifecycle rules / access policies can target a prefix."""
    ext = original_filename.rsplit(".", 1)[-1].lower() if "." in original_filename else "bin"
    return f"{entity}/{entity_id}/{uuid.uuid4().hex}.{ext}"


def upload_bytes(*, key: str, data: bytes, content_type: str) -> str:
    _client.put_object(
        Bucket=settings.object_storage_bucket, Key=key, Body=data, ContentType=content_type
    )
    return key


def get_presigned_url(*, key: str, expires_in: timedelta = timedelta(hours=1)) -> str:
    """Citizens/workers/councillors view images via a short-lived signed URL,
    not a public bucket — this is what makes access control enforceable
    (a URL can be denied/regenerated; a public object can't be un-leaked)."""
    return _client.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.object_storage_bucket, "Key": key},
        ExpiresIn=int(expires_in.total_seconds()),
    )


def delete_object(*, key: str) -> None:
    _client.delete_object(Bucket=settings.object_storage_bucket, Key=key)
