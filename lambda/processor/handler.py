"""Lambda: triggered by SQS. Runs entity extraction on the parsed text and
writes results to DynamoDB.

Uses a lightweight regex-based extractor so the Lambda has no ML dependencies
and stays within the 250 MB deployment limit. Swap extract_entities() for any
model you prefer; the rest of the pipeline doesn't change.
"""

import json
import os
import re
import time
import uuid

import boto3

dynamo = boto3.resource("dynamodb")

TABLE_NAME = os.environ["RESULTS_TABLE"]
table = dynamo.Table(TABLE_NAME)

# Patterns for the default extractor. Good enough to demo the pipeline; replace
# with spaCy or a Comprehend call for production quality.
_PATTERNS = {
    "gene":     re.compile(r"\b[A-Z][A-Z0-9]{2,5}\b"),
    "doi":      re.compile(r"10\.\d{4,}/\S+"),
    "pmid":     re.compile(r"PMID:?\s*(\d{6,8})"),
}


def extract_entities(text):
    entities = {}
    for kind, pattern in _PATTERNS.items():
        matches = list({m.group() for m in pattern.finditer(text)})
        if matches:
            entities[kind] = matches[:20]   # cap per-type for DynamoDB item size
    return entities


def handler(event, context):
    for record in event["Records"]:
        body = json.loads(record["body"])
        text = body.get("text", "")
        entities = extract_entities(text)

        table.put_item(Item={
            "doc_id": str(uuid.uuid4()),
            "s3_key": body.get("key", ""),
            "bucket": body.get("bucket", ""),
            "entities": entities,
            "entity_count": sum(len(v) for v in entities.values()),
            "text_size": body.get("size", len(text)),
            "processed_at": int(time.time()),
        })

    return {"batchItemFailures": []}   # empty = all records succeeded
