"""Lambda: API Gateway proxy. Queries DynamoDB for processed documents.

Routes:
  GET /documents           list recent documents (limit, offset)
  GET /documents/{doc_id}  fetch one document
  GET /search?q=TERM       find documents by entity (GSI scan)
"""

import json
import os

import boto3
from boto3.dynamodb.conditions import Attr

dynamo = boto3.resource("dynamodb")
table = dynamo.Table(os.environ["RESULTS_TABLE"])


def ok(body, status=200):
    return {"statusCode": status, "body": json.dumps(body),
            "headers": {"Content-Type": "application/json"}}


def err(msg, status=400):
    return {"statusCode": status, "body": json.dumps({"error": msg}),
            "headers": {"Content-Type": "application/json"}}


def list_documents(qs):
    limit = min(int(qs.get("limit", 20)), 100)
    resp = table.scan(Limit=limit, Select="ALL_ATTRIBUTES")
    return ok({"items": resp.get("Items", []), "count": resp.get("Count", 0)})


def get_document(doc_id):
    resp = table.get_item(Key={"doc_id": doc_id})
    item = resp.get("Item")
    if not item:
        return err("not found", 404)
    return ok(item)


def search_documents(term):
    resp = table.scan(
        FilterExpression=Attr("s3_key").contains(term),
        Limit=50,
    )
    return ok({"items": resp.get("Items", []), "count": resp.get("Count", 0)})


def handler(event, context):
    method = event.get("httpMethod", "GET")
    path = event.get("path", "/")
    qs = event.get("queryStringParameters") or {}
    path_params = event.get("pathParameters") or {}

    if method != "GET":
        return err("method not allowed", 405)

    if "doc_id" in path_params:
        return get_document(path_params["doc_id"])
    if "q" in qs:
        return search_documents(qs["q"])
    return list_documents(qs)
