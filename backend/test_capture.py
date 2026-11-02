import asyncio
import copy
import importlib
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from capture_store import CaptureStore, EventConflict, encode, scrub, utc_now, validate_event
from capture_runtime import Capture, captured_completion, captured_tool, current_capture
from export_capture import candidates, split_for


def event(kind="interaction.started", interaction_id=None, request_id=None, payload=None):
    identifier = interaction_id or str(uuid4())
    return {"schema_version": 1, "event_id": str(uuid4()), "interaction_id": identifier, "request_id": request_id or identifier, "kind": kind, "occurred_at": utc_now(), "payload": payload or {}}


def fake_response(message, finish_reason="stop"):
    data = copy.deepcopy(message)
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(**data, model_dump=lambda **_kwargs: copy.deepcopy(data)), finish_reason=finish_reason)], model_dump=lambda **_kwargs: {"choices": [{"message": copy.deepcopy(data), "finish_reason": finish_reason}]})


class MemoryStore:
    def __init__(self):
        self.events = {}
        self.fail = False

    def append(self, item, origin):
        validate_event(item)
        if self.fail:
            raise OSError("fixture")
        record = {**copy.deepcopy(item), "origin": origin}
        previous = self.events.get(item["event_id"])
        if previous is not None and previous != record:
            raise EventConflict("fixture")
        self.events[item["event_id"]] = record
        return {"persisted": True, "event_id": item["event_id"], "duplicate": previous is not None}


class CaptureTests(unittest.TestCase):
    def test_envelope_and_secrets(self):
        sample = event()
        validate_event(sample)
        for changes in ({"schema_version": True}, {"event_id": "bad"}, {"occurred_at": None}, {"kind": []}):
            with self.assertRaises((ValueError, TypeError)):
                validate_event({**sample, **changes})
        self.assertEqual(scrub({"api_key": "key", "text": "contains key", "nested": [{"client_secret": "s"}]}, ("key",)), {"api_key": "[REDACTED]", "text": "contains [REDACTED]", "nested": [{"client_secret": "[REDACTED]"}]})

    def test_interleaved_requests_keep_their_context(self):
        class Completion:
            async def create(self, **kwargs):
                await asyncio.sleep(0)
                return SimpleNamespace(model_dump=lambda **_kwargs: {"choices": [{"message": {"role": "assistant", "content": kwargs["messages"][0]["content"]}}]})

        async def run_one():
            store = MemoryStore()
            identifier = str(uuid4())
            capture = Capture(store, identifier)
            token = current_capture.set(capture)
            try:
                client = SimpleNamespace(base_url="https://fixture.invalid", chat=SimpleNamespace(completions=Completion()))
                await captured_completion(client, model="fixture", messages=[{"role": "user", "content": identifier}])
            finally:
                current_capture.reset(token)
            records = list(store.events.values())
            self.assertEqual(len(records), 2)
            self.assertTrue(all(item["interaction_id"] == identifier for item in records))
            self.assertEqual(records[0]["request_id"], records[1]["request_id"])
            self.assertEqual(capture.model_request_id, records[0]["request_id"])

        async def run():
            await asyncio.gather(run_one(), run_one())

        asyncio.run(run())

    def test_tool_defaults_and_error_flag(self):
        store = MemoryStore()
        capture = Capture(store, str(uuid4()))
        token = current_capture.set(capture)
        try:
            @captured_tool("fixture")
            def search(query, count=5):
                return []

            self.assertEqual(search("q"), [])
        finally:
            current_capture.reset(token)
        records = list(store.events.values())
        self.assertEqual(records[0]["payload"]["arguments"]["count"], 5)
        self.assertTrue(records[1]["payload"]["success"])
        store.fail = True
        with self.assertRaises(OSError):
            capture.event("tool.error", {})
        self.assertFalse(capture.healthy)

    def test_export_requires_review_complete_coverage_and_non_audit_input(self):
        identifier, request_id = str(uuid4()), str(uuid4())
        start = event(payload={"query": "q", "workspace_id": "w", "task": "spark", "is_audit": False, "graph_before": {"nodes": [], "edges": []}}, interaction_id=identifier)
        request = event("model.request", identifier, request_id, {"messages": [{"role": "user", "content": "q"}]})
        response = event("model.response", identifier, request_id, {"response": {"choices": [{"message": {"role": "assistant", "content": "{}"}}]}})
        graph = event("graph.applied", identifier, payload={"workspace_id": "w", "validation_passed": True, "capture_writes_complete": True, "coverage_complete": True, "created_node_ids": ["n"], "created_edge_ids": [], "graph_after": {"nodes": [{"id": "n"}], "edges": []}})
        review = event("quality.reviewed", identifier, payload={"accepted": True, "model_request_id": request_id, "graph_event_id": graph["event_id"]})
        records = [{**item, "origin": origin} for item, origin in ((start, "client"), (request, "server"), (response, "server"), (graph, "client"), (review, "reviewer"))]
        self.assertIsNotNone(candidates(records))
        self.assertIsNone(candidates(records[:-1]))
        graph_payload = records[3]["payload"]
        graph_payload["coverage_complete"] = False
        self.assertIsNone(candidates(records))
        graph_payload["coverage_complete"] = True
        records[0]["payload"]["is_audit"] = True
        self.assertIsNone(candidates(records))
        self.assertEqual(split_for("w"), split_for("w"))


class HTTPTests(unittest.TestCase):
    def test_real_spark_handler_records_model_search_and_ingestion_failures(self):
        from fastapi.testclient import TestClient

        store = MemoryStore()
        with patch.dict(os.environ, {"CAPTURE_ENABLED": "true", "DATABASE_URL": "fixture", "GROQ_API_KEY": "", "OPENAI_API_KEY": "", "TAVILY_API_KEY": ""}), patch("capture_store.CaptureStore", return_value=store):
            server = importlib.import_module("server")

        @captured_tool("tavily.search")
        async def search(query, api_key="", max_results=5):
            return {"results": [{"title": "Fixture source", "url": "https://fixture.invalid", "content": "Fixture evidence"}], "images": []}

        class Completion:
            async def create(self, **kwargs):
                tools = [message for message in kwargs["messages"] if message["role"] == "tool"]
                if len(tools) < 2:
                    name = "search_web" if not tools else "read_page"
                    arguments = {"query": "fixture"} if not tools else {"url": "https://fixture.invalid/"}
                    return fake_response({"role": "assistant", "content": None, "tool_calls": [{"id": "call_" + str(len(tools)), "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}, "tool_calls")
                return fake_response({"role": "assistant", "content": json.dumps({"title": "Fixture", "description": "Fixture evidence", "branchNodes": [], "connections": []})})

        async def read(url, query=""):
            return {"results": [{"url": url, "raw_content": "Fixture evidence from full page"}]}

        fake_client = SimpleNamespace(base_url="https://fixture.invalid", chat=SimpleNamespace(completions=Completion()))
        identifier = str(uuid4())
        with patch.object(server, "client", fake_client), patch.object(server, "search_tavily_web", search), patch.object(server, "read_tavily_page", read), patch.object(server, "RESEARCH_AGENT_ENABLED", True), TestClient(server.app) as client:
            response = client.post("/api/spark", json={"query": "Explain fixture", "interaction_id": identifier})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["X-Capture-Interaction-Id"], identifier)
            self.assertEqual(response.headers["X-Capture-Complete"], "true")
            records = list(store.events.values())
            self.assertEqual(sum(record["kind"] == "model.request" for record in records), 3)
            self.assertTrue(any(record["kind"] == "research.completed" for record in records))
            self.assertTrue(any(record["kind"] == "synthesis.result" for record in records))
            self.assertTrue(response.headers["X-Capture-Trajectory-Id"])
            self.assertTrue(all(record["interaction_id"] == identifier for record in records))
            final_input = [record for record in records if record["kind"] == "model.request"][-1]
            self.assertTrue(any(message["role"] == "tool" and "Fixture evidence" in message["content"] for message in final_input["payload"]["messages"]))
            item = event()
            acknowledgement = client.post("/api/capture/events", json=item)
            self.assertTrue(acknowledgement.json()["persisted"])
            self.assertTrue(client.post("/api/capture/events", json=item).json()["duplicate"])
            self.assertEqual(client.post("/api/capture/events", json={**item, "payload": {"changed": True}}).status_code, 409)
            self.assertEqual(client.post("/api/capture/events", json=event("quality.reviewed")).status_code, 403)
            store.fail = True
            self.assertEqual(client.post("/api/capture/events", json=event()).status_code, 503)


@unittest.skipUnless(os.getenv("CAPTURE_TEST_DATABASE_URL"), "CAPTURE_TEST_DATABASE_URL not set")
class PostgreSQLTests(unittest.TestCase):
    def test_parallel_duplicate_conflict_and_restart_read(self):
        dsn = os.environ["CAPTURE_TEST_DATABASE_URL"]
        store = CaptureStore(dsn)
        store.migrate()
        item = event(payload={"is_audit": True})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: store.append(item, "client"), range(2)))
        self.assertEqual(sorted(result["duplicate"] for result in results), [False, True])
        with self.assertRaises(EventConflict):
            store.append({**item, "payload": {"changed": True}}, "client")
        self.assertEqual(sum(record["event_id"] == item["event_id"] for record in CaptureStore(dsn).rows()), 1)


if __name__ == "__main__":
    unittest.main()
