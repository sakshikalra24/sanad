"""S3 upload -> SQS job. Triggered for every object created in the uploads bucket.

Checks the size and the first bytes before anything opens the file. A rejected file still
produces a job, so the person who uploaded it sees why. Uses only boto3, which Lambda provides.
"""

import json
import os
import re
from urllib.parse import unquote_plus

import boto3

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
KEY = re.compile(rf"({UUID})/(contracts|invoices)/({UUID})")
MAX_BYTES = 10_000_000


def problem(head: bytes, size: int) -> str | None:
    if size > MAX_BYTES:
        return f"Files can be up to {MAX_BYTES // 1_000_000} MB."
    if head.startswith(b"%PDF-"):
        return None
    if b"\x00" in head:
        return "Upload a PDF or a text file."
    try:
        # The sample may end in the middle of a character, so forgive the last few bytes.
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(head) - 3:
            return "Upload a PDF or a UTF-8 text file."
    return None


def handler(event: dict, context: object) -> dict:
    s3, sqs = boto3.client("s3"), boto3.client("sqs")
    queued = 0
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
        match = KEY.fullmatch(key)
        if match is None:
            print(json.dumps({"message": "ignored unexpected key", "key": key}))
            continue
        head = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-1023")["Body"].read()
        tenant_id, kind, record_id = match.groups()
        job = {
            "tenant_id": tenant_id,
            "kind": kind,
            "record_id": record_id,
            "key": key,
            "rejected": problem(head, record["s3"]["object"]["size"]),
        }
        sqs.send_message(QueueUrl=os.environ["JOBS_QUEUE_URL"], MessageBody=json.dumps(job))
        queued += 1
    return {"queued": queued}
