import importlib.util
import json
from pathlib import Path
from uuid import uuid4

import boto3
import pytest
from moto import mock_aws

spec = importlib.util.spec_from_file_location("handler", Path(__file__).parents[1] / "handler.py")
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)


@pytest.fixture
def upload(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        s3, sqs = boto3.client("s3"), boto3.client("sqs")
        s3.create_bucket(Bucket="uploads")
        queue = sqs.create_queue(QueueName="jobs")["QueueUrl"]
        monkeypatch.setenv("JOBS_QUEUE_URL", queue)

        def run(key: str, content: bytes) -> list[dict]:
            s3.put_object(Bucket="uploads", Key=key, Body=content)
            obj = {"key": key, "size": len(content)}
            record = {"s3": {"bucket": {"name": "uploads"}, "object": obj}}
            ingest.handler({"Records": [record]}, None)
            messages = sqs.receive_message(QueueUrl=queue).get("Messages", [])
            return [json.loads(m["Body"]) for m in messages]

        yield run


def key(kind="invoices"):
    return f"{uuid4()}/{kind}/{uuid4()}"


def test_queues_a_job_for_an_upload(upload):
    path = key("contracts")
    [job] = upload(path, b"%PDF-1.7 ...")
    assert "/".join([job["tenant_id"], job["kind"], job["record_id"]]) == path
    assert job["rejected"] is None


def test_accepts_arabic_text_cut_in_the_middle_of_a_character(upload):
    [job] = upload(key(), b"x" + "فاتورة".encode() * 200)
    assert job["rejected"] is None


@pytest.mark.parametrize("content", [b"MZ\x90\x00\x03\x00", b"\xff\xfe" * 600])
def test_tells_the_uploader_why_a_file_was_rejected(upload, content):
    [job] = upload(key(), content)
    assert "Upload a PDF" in job["rejected"]


@pytest.mark.parametrize("path", ["notes.txt", "../contracts/x", "a/invoices/b"])
def test_ignores_keys_it_did_not_expect(upload, path):
    assert upload(path, b"hello") == []
