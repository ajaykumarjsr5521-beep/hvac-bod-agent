"""File transfer: S3 in AWS, plain local paths when LOCAL_STORAGE=1."""
from __future__ import annotations

import shutil
from pathlib import Path

from config import get_settings


def _split(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        raise ValueError(f"Expected s3://bucket/key, got {uri!r}")
    bucket, _, key = uri[5:].partition("/")
    if not bucket or not key or key.endswith("/"):
        raise ValueError(f"Expected s3://bucket/key, got {uri!r}")
    return bucket, key


def check_uri(uri: str) -> None:
    """Raise ValueError for an address that could not be used, before any model call is paid for."""
    if not get_settings().local_storage:
        _split(uri)


def download(uri: str, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    if get_settings().local_storage:
        src = Path(uri)
        target = dest_dir / src.name
        shutil.copy(src, target)
        return target
    import boto3

    bucket, key = _split(uri)
    target = dest_dir / Path(key).name
    boto3.client("s3", region_name=get_settings().aws_region).download_file(bucket, key, str(target))
    return target


def upload(local_path: Path, uri: str) -> str:
    if get_settings().local_storage:
        out = Path(uri)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(local_path, out)
        return str(out)
    import boto3

    bucket, key = _split(uri)
    boto3.client("s3", region_name=get_settings().aws_region).upload_file(
        str(local_path), bucket, key,
        ExtraArgs={"ContentType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    )
    return uri
