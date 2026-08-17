"""Unit tests for the three Lambda handlers. All AWS calls are replaced with
simple stubs — no credentials, no network, no moto overhead."""

import json
import sys
import types
import os

import pytest


# ---------------------------------------------------------------------------
# Stubs shared across all handler imports
# ---------------------------------------------------------------------------

def make_boto3_stub():
    stub = types.ModuleType("boto3")
    stub.client = lambda *a, **kw: types.SimpleNamespace(
        get_object=lambda **kw: {
            "Body": types.SimpleNamespace(read=lambda: b"BRAF V600E. PMID:12345678"),
            "ContentType": "text/plain",
        },
        send_message=lambda **kw: None,
    )
    stub.resource = lambda *a, **kw: types.SimpleNamespace(
        Table=lambda n: types.SimpleNamespace(
            put_item=lambda **kw: None,
            scan=lambda **kw: {"Items": [{"doc_id": "x"}], "Count": 1},
            get_item=lambda **kw: {"Item": {"doc_id": kw["Key"]["doc_id"]}},
        )
    )
    return stub


# ---------------------------------------------------------------------------
# Parser tests
# ---------------------------------------------------------------------------

class TestParser:
    def setup_method(self):
        boto3_stub = make_boto3_stub()
        sys.modules.setdefault("boto3", boto3_stub)
        os.environ.setdefault("PROCESSOR_QUEUE_URL", "http://sqs/test")
        os.environ.setdefault("RESULTS_TABLE", "test")

        # import fresh so env vars are picked up
        if "handler" in sys.modules:
            del sys.modules["handler"]
        sys.path.insert(0, "lambda/parser")
        import handler as h
        self.h = h

    def test_parse_document_extracts_text(self):
        body = {
            "Body": types.SimpleNamespace(read=lambda: b"hello world"),
            "ContentType": "text/plain",
        }
        doc = self.h.parse_document("bucket", "key.txt", body)
        assert doc["text"] == "hello world"
        assert doc["key"] == "key.txt"

    def test_handler_queues_one_message_per_record(self):
        sent = []
        self.h.sqs = types.SimpleNamespace(
            send_message=lambda **kw: sent.append(kw))
        self.h.s3 = types.SimpleNamespace(
            get_object=lambda **kw: {
                "Body": types.SimpleNamespace(read=lambda: b"text"),
                "ContentType": "text/plain",
            }
        )
        event = {"Records": [
            {"s3": {"bucket": {"name": "b"}, "object": {"key": "a.txt"}}},
        ]}
        result = self.h.handler(event, None)
        assert len(sent) == 1
        assert result["processed"][0]["queued"]


# ---------------------------------------------------------------------------
# Processor tests
# ---------------------------------------------------------------------------

class TestProcessor:
    def setup_method(self):
        boto3_stub = make_boto3_stub()
        sys.modules["boto3"] = boto3_stub
        cond_mod = types.ModuleType("boto3.dynamodb.conditions")
        cond_mod.Attr = lambda n: types.SimpleNamespace(contains=lambda v: True)
        sys.modules["boto3.dynamodb"] = types.ModuleType("boto3.dynamodb")
        sys.modules["boto3.dynamodb.conditions"] = cond_mod
        os.environ["RESULTS_TABLE"] = "test"
        if "handler" in sys.modules:
            del sys.modules["handler"]
        sys.path.insert(0, "lambda/processor")
        import handler as h
        self.h = h

    def test_extracts_gene_entities(self):
        entities = self.h.extract_entities("BRAF and EGFR mutations are common.")
        assert "gene" in entities
        assert "BRAF" in entities["gene"]

    def test_extracts_pmid(self):
        entities = self.h.extract_entities("See PMID:12345678 for details.")
        assert "pmid" in entities

    def test_caps_per_type_at_20(self):
        text = " ".join(f"GENE{i:02d}" for i in range(30))
        entities = self.h.extract_entities(text)
        assert len(entities.get("gene", [])) <= 20


# ---------------------------------------------------------------------------
# Query handler tests
# ---------------------------------------------------------------------------

class TestQuery:
    def setup_method(self):
        boto3_stub = make_boto3_stub()
        sys.modules["boto3"] = boto3_stub
        cond_mod = types.ModuleType("boto3.dynamodb.conditions")
        cond_mod.Attr = lambda n: types.SimpleNamespace(contains=lambda v: True)
        sys.modules["boto3.dynamodb"] = types.ModuleType("boto3.dynamodb")
        sys.modules["boto3.dynamodb.conditions"] = cond_mod
        os.environ["RESULTS_TABLE"] = "test"
        if "handler" in sys.modules:
            del sys.modules["handler"]
        sys.path.insert(0, "lambda/query")
        import handler as h
        self.h = h

    def _event(self, qs=None, path_params=None, method="GET"):
        return {"httpMethod": method, "path": "/",
                "queryStringParameters": qs or {},
                "pathParameters": path_params or {}}

    def test_list_returns_200(self):
        r = self.h.handler(self._event(), None)
        assert r["statusCode"] == 200

    def test_get_by_id_returns_200(self):
        r = self.h.handler(self._event(path_params={"doc_id": "abc"}), None)
        assert r["statusCode"] == 200
        assert json.loads(r["body"])["doc_id"] == "abc"

    def test_missing_doc_returns_404(self):
        self.h.table = types.SimpleNamespace(
            scan=lambda **kw: {"Items": [], "Count": 0},
            get_item=lambda **kw: {},
        )
        r = self.h.handler(self._event(path_params={"doc_id": "nope"}), None)
        assert r["statusCode"] == 404

    def test_post_returns_405(self):
        r = self.h.handler(self._event(method="POST"), None)
        assert r["statusCode"] == 405
