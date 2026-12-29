"""Stands in for the AWS wiring on a laptop.

`init` creates the bucket and queues. `ingest` receives S3 upload events and calls the same Lambda
handler that runs on AWS. Moto provides S3 and SQS.
"""

import json
import sys
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError

BUCKET, EVENTS, JOBS, DEAD = "sanad-uploads", "sanad-s3-events", "sanad-jobs", "sanad-jobs-dead"


def init() -> None:
    s3, sqs = boto3.client("s3"), boto3.client("sqs")
    for _ in range(30):
        try:
            s3.list_buckets()
            break
        except (BotoCoreError, ClientError):
            time.sleep(1)
    arn = {}
    for name in (EVENTS, DEAD):
        url = sqs.create_queue(QueueName=name)["QueueUrl"]
        reply = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])
        arn[name] = reply["Attributes"]["QueueArn"]
    redrive = json.dumps({"deadLetterTargetArn": arn[DEAD], "maxReceiveCount": 3})
    sqs.create_queue(
        QueueName=JOBS, Attributes={"VisibilityTimeout": "30", "RedrivePolicy": redrive}
    )
    s3.create_bucket(Bucket=BUCKET)
    s3.put_bucket_notification_configuration(
        Bucket=BUCKET,
        NotificationConfiguration={
            "QueueConfigurations": [{"QueueArn": arn[EVENTS], "Events": ["s3:ObjectCreated:*"]}]
        },
    )
    print("local bucket and queues are ready")


def ingest() -> None:
    from handler import handler

    sqs = boto3.client("sqs")
    url = sqs.get_queue_url(QueueName=EVENTS)["QueueUrl"]
    while True:
        for message in sqs.receive_message(QueueUrl=url, WaitTimeSeconds=5).get("Messages", []):
            print(handler(json.loads(message["Body"]), None), flush=True)
            sqs.delete_message(QueueUrl=url, ReceiptHandle=message["ReceiptHandle"])


if __name__ == "__main__":
    {"init": init, "ingest": ingest}[sys.argv[1]]()
