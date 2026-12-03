"""Audit and remove public ACL grants from an explicitly selected bucket."""
import argparse

from botocore.exceptions import ClientError

import config
from fitstars.s3 import S3

_PUBLIC_GROUPS = {
    "http://acs.amazonaws.com/groups/global/AllUsers",
    "http://acs.amazonaws.com/groups/global/AuthenticatedUsers",
}


def _private_acl(acl: dict) -> dict | None:
    grants = [grant for grant in acl["Grants"] if grant["Grantee"].get("URI") not in _PUBLIC_GROUPS]
    return {"Owner": acl["Owner"], "Grants": grants} if len(grants) != len(acl["Grants"]) else None


def migrate(client, bucket: str, *, apply: bool) -> tuple[int, int, bool]:
    if client.get_bucket_versioning(Bucket=bucket).get("Status") in {"Enabled", "Suspended"}:
        raise RuntimeError("Bucket has object version history; inspect it before migration")
    try:
        public = client.get_bucket_policy_status(Bucket=bucket)["PolicyStatus"]["IsPublic"]
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchBucketPolicy":
            raise
        public = False
    if public:
        raise RuntimeError("Bucket policy grants public access; review it before migration")

    bucket_acl = _private_acl(client.get_bucket_acl(Bucket=bucket))
    count = public_objects = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        for item in page.get("Contents", []):
            key = item["Key"]
            count += 1
            acl = _private_acl(client.get_object_acl(Bucket=bucket, Key=key))
            if acl is not None:
                public_objects += 1
                if apply:
                    client.put_object_acl(Bucket=bucket, Key=key, AccessControlPolicy=acl)
    if apply and bucket_acl is not None:
        client.put_bucket_acl(Bucket=bucket, AccessControlPolicy=bucket_acl)
    return count, public_objects, bucket_acl is not None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", required=True, help="Name of the dedicated FitStars bucket")
    parser.add_argument("--apply", action="store_true", help="Remove public grants after release approval")
    args = parser.parse_args()
    storage = S3(config.S3_MEDIA_BASE_URL, config.S3_ACCESS_KEY, config.S3_SECRET_KEY)
    if args.bucket != storage.bucket:
        parser.error("--bucket does not match the configured storage bucket")
    count, public_objects, bucket_public = migrate(storage.client, args.bucket, apply=args.apply)
    print(f"{'Applied' if args.apply else 'Audit only'}: {count} objects, "
          f"{public_objects} public object ACLs, public bucket ACL: {bucket_public}")
