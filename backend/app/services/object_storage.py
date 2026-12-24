from functools import lru_cache
import re

import boto3
from botocore.config import Config


@lru_cache(maxsize=1)
def client(endpoint, region, access_key, secret_key):
    return boto3.client(
        "s3", endpoint_url=endpoint, region_name=region,
        aws_access_key_id=access_key, aws_secret_access_key=secret_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=5, read_timeout=20),
    )


class ObjectStorage:
    def __init__(self, settings):
        self.bucket = settings.vault_s3_bucket
        self.client = client(settings.vault_s3_endpoint, settings.vault_s3_region,
                             settings.vault_s3_access_key, settings.vault_s3_secret_key)

    def mkdir(self, *, parents=False, exist_ok=False):
        # Provision the private bucket separately from the application.
        pass

    def __truediv__(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}\.enc", key):
            raise ValueError("Invalid vault object key")
        return VaultObject(self, key)


class VaultObject:
    def __init__(self, storage, key):
        self.storage = storage
        self.key = key

    def read_bytes(self):
        response = self.storage.client.get_object(Bucket=self.storage.bucket, Key=self.key)
        with response["Body"] as stream:
            return stream.read()

    def write_bytes(self, content):
        self.storage.client.put_object(Bucket=self.storage.bucket, Key=self.key, Body=content,
                                       ContentType="application/octet-stream")

    def unlink(self, *, missing_ok=False):
        self.storage.client.delete_object(Bucket=self.storage.bucket, Key=self.key)
