"""Lambda: triggered by S3 PutObject. Parses the uploaded document, extracts
text and metadata, and puts a message on the processing queue.

Input:  S3 event (one record per invocation from SQS trigger)
Output: SQS message to PROCESSOR_QUEUE_URL with {key, text, metadata}
"""

import json
import os
import urllib.parse

import boto3

s3 = boto3.client("s3")
sqs = boto3.client("sqs")

QUEUE_URL = os.environ["PROCESSOR_QUEUE_URL"]


def parse_document(bucket, key, body):
    """Extract text and basic metadata. Extend for PDF/docx as needed."""
    content_type = body.get("ContentType", "text/plain")
    raw = body["Body"].read().decode("utf-8", errors="replace")
    return {
        "key": key,
        "bucket": bucket,
        "text": raw,
        "content_type": content_type,
        "size": len(raw),
    }


def handler(event, context):
    results = []
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])

        obj = s3.get_object(Bucket=bucket, Key=key)
        doc = parse_document(bucket, key, obj)

        sqs.send_message(
            QueueUrl=QUEUE_URL,
            MessageBody=json.dumps(doc),
        )
        results.append({"key": key, "queued": True})

    return {"processed": results}
