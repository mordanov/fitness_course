"""Thin boto3 wrapper. Endpoint and bucket come from S3_MEDIA_BASE_URL (https://<endpoint>/<bucket>)."""

from pathlib import Path
from urllib.parse import urlparse

import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import ClientError

_EXTRA = {"ACL": "public-read", "CacheControl": "public, max-age=31536000, immutable"}
_MB = 1024 * 1024


class S3:
    def __init__(self, base_url: str, access_key: str, secret_key: str):
        if not (base_url and access_key and secret_key):
            raise SystemExit("S3_MEDIA_BASE_URL, S3_ACCESS_KEY and S3_SECRET_KEY must be set in .env")
        u = urlparse(base_url.rstrip("/"))
        self.base = base_url.rstrip("/")
        self.bucket = u.path.strip("/")
        if not self.bucket:
            raise SystemExit("S3_MEDIA_BASE_URL must look like https://<endpoint>/<bucket>")
        self.client = boto3.client(
            "s3", endpoint_url=f"{u.scheme}://{u.netloc}",
            aws_access_key_id=access_key, aws_secret_access_key=secret_key,
            config=Config(request_checksum_calculation="when_required",
                          response_checksum_validation="when_required",
                          retries={"max_attempts": 8, "mode": "standard"},
                          s3={"addressing_style": "path"}))
        self.transfer = TransferConfig(multipart_threshold=64 * _MB, multipart_chunksize=64 * _MB,
                                       max_concurrency=4)

    def url(self, key: str) -> str:
        return f"{self.base}/{key}"

    def check(self) -> None:
        self.client.head_bucket(Bucket=self.bucket)

    def size(self, key: str) -> int | None:
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, **_EXTRA)

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        self.client.upload_file(str(path), self.bucket, key, Config=self.transfer,
                                ExtraArgs={"ContentType": content_type, **_EXTRA})

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)
