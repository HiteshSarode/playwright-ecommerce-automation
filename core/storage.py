import os
import boto3
from botocore.exceptions import ClientError


def get_s3_client(
    endpoint_url: str,
    access_key: str,
    secret_key: str,
):
    """
    Returns a boto3 S3 client. Works with AWS S3 and S3-compatible stores
    (MinIO, Cloudflare R2) via endpoint_url.
    """
    return boto3.client(
        service_name="s3",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        endpoint_url=endpoint_url,
    )


def upload_to_s3(
    s3_client,
    local_path: str,
    bucket: str,
    s3_key: str,
    content_type: str = "text/csv",
    delete_local: bool = True,
) -> str:
    """
    Uploads a local file to S3 and optionally removes the local copy.

    Returns the full S3 key of the uploaded object.
    """
    s3_client.upload_file(
        local_path,
        bucket,
        s3_key,
        ExtraArgs={"ContentType": content_type},
    )
    print(f"Uploaded: {os.path.basename(local_path)} → s3://{bucket}/{s3_key}")

    if delete_local and os.path.exists(local_path):
        os.remove(local_path)
        print(f"Deleted local file: {local_path}")

    return s3_key


def download_from_s3(
    s3_client,
    bucket: str,
    s3_key: str,
    local_path: str,
) -> str:
    """
    Downloads a file from S3 to a local path.

    Returns the local_path on success.
    """
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    s3_client.download_file(bucket, s3_key, local_path)
    print(f"Downloaded: s3://{bucket}/{s3_key} → {local_path}")
    return local_path
