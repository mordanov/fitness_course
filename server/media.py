from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import boto3
from botocore.config import Config

from .contracts import MediaLink


class HetznerSigner:
    def __init__(self, base: str, access_key: str, secret_key: str, *, lifetime: int = 900):
        parsed = urlparse(base)
        self.bucket = parsed.path.strip("/")
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or not self.bucket or "/" in self.bucket):
            raise ValueError("S3_MEDIA_BASE_URL must have the form https://endpoint/bucket")
        self.client = boto3.client(
            "s3", endpoint_url=f"{parsed.scheme}://{parsed.netloc}",
            aws_access_key_id=access_key, aws_secret_access_key=secret_key,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        self.lifetime = lifetime

    def sign(self, key: str) -> MediaLink:
        return MediaLink(
            url=self.client.generate_presigned_url(
                "get_object", Params={
                    "Bucket": self.bucket, "Key": key, "ResponseCacheControl": "private, no-store",
                }, ExpiresIn=self.lifetime,
            ),
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=self.lifetime),
        )
