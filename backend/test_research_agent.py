import asyncio
import copy
import json
import unittest
from types import SimpleNamespace
from uuid import uuid4

from capture_runtime import Capture, captured_completion, current_capture
from export_capture import candidates
from research_agent import MAX_STEPS, ResearchSession, public_url, run_research
from test_capture import MemoryStore, event, fake_response


class ResearchTests(unittest.TestCase):
    def transcript(self, plan):
        store = MemoryStore()
        capture = Capture(store, str(uuid4()))
        seen = []
        search_calls, read_calls = [], []

        class Completion:
            async def create(self, **kwargs):
                seen.append(copy.deepcopy(kwargs))
                return plan(len(seen) - 1, kwargs)

        async def search(**kwargs):
            search_calls.append(kwargs)
            return {"results": [{"url": "https://example.org/source", "title": "Primary source", "content": "e" * 5000}], "images": []}

        async def read(**kwargs):
            read_calls.append(kwargs)
            return {"results": [{"url": kwargs["url"], "raw_content": "p" * 18000}]}

        async def run():
            client = SimpleNamespace(base_url="https://fixture.invalid", chat=SimpleNamespace(completions=Completion()))
            async def complete(arguments, metadata):
                return await captured_completion(client, capture_meta=metadata, model="fixture", **arguments)
            token = current_capture.set(capture)
            try:
                response, evidence = await run_research([{"role": "system", "content": "Return a node"}, {"role": "user", "content": "Find sources"}], complete, search, read, "Find sources")
            finally:
                current_capture.reset(token)
            return response, evidence

        response, evidence = asyncio.run(run())
        return store, capture, seen, search_calls, read_calls, response, evidence

    @staticmethod
    def tool(name, arguments, identifier):
        return fake_response({"role": "assistant", "content": None, "tool_calls": [{"id": identifier, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}]}, "tool_calls")

    def test_model_selected_search_read_and_exact_exportable_transcript(self):
        def plan(step, kwargs):
            if step == 0:
                return self.tool("search_web", {"query": "primary source", "max_results": 2}, "s")
            if step == 1:
                return self.tool("read_page", {"url": "https://example.org/source"}, "r")
            return fake_response({"role": "assistant", "content": '{"title":"Evidence node","connections":[]}'})

        store, capture, seen, search, read, response, evidence = self.transcript(plan)
        self.assertEqual(len(search), 1)
        self.assertEqual(len(read), 1)
        self.assertEqual([message["role"] for message in seen[-1]["messages"]], ["system", "user", "assistant", "tool", "assistant", "tool"])
        results = [record for record in store.events.values() if record["kind"] == "tool.result"]
        self.assertEqual(len(results[0]["payload"]["raw_result"]["results"][0]["content"]), 5000)
        self.assertEqual(len(json.loads(results[0]["payload"]["model_message"]["content"])["results"][0]["content"]), 1000)
        page = json.loads(results[1]["payload"]["model_message"]["content"])["pages"][0]
        self.assertEqual(len(page["content"]), 4000)
        self.assertTrue(page["content_truncated"])
        self.assertEqual(len(results[1]["payload"]["raw_result"]["results"][0]["raw_content"]), 18000)

        records = list(store.events.values())
        start = {**event(interaction_id=capture.interaction_id, payload={"query": "Find sources", "task": "spark", "is_audit": False, "workspace_id": "w", "graph_before": {"nodes": [], "edges": []}}), "origin": "client"}
        graph = {**event("graph.applied", capture.interaction_id, payload={"workspace_id": "w", "validation_passed": True, "capture_writes_complete": True, "coverage_complete": True, "trajectory_id": capture.trajectory_id, "graph_after": {"nodes": [{"id": "n"}], "edges": []}, "created_node_ids": ["n"], "created_edge_ids": []}), "origin": "client"}
        summary = {**event("synthesis.result", capture.interaction_id, payload={"validation_passed": True, "model_request_id": capture.model_request_id}), "origin": "server"}
        review = {**event("quality.reviewed", capture.interaction_id, payload={"accepted": True, "model_request_id": capture.model_request_id, "graph_event_id": graph["event_id"]}), "origin": "reviewer"}
        received = {**event("interaction.request", capture.interaction_id, payload={"endpoint": "/api/spark", "request": {"query": "Find sources", "workspace_id": "w", "context_nodes": [], "context_edges": []}}), "origin": "server"}
        complete = [start, received, *records, summary, graph, review]
        pair = candidates(complete)
        self.assertIsNotNone(pair)
        self.assertEqual(pair[0]["task"], "research_agent")
        self.assertEqual(pair[0]["messages"][:-1], seen[-1]["messages"])
        self.assertEqual(len(pair[0]["tools"]), 2)
        self.assertIsNone(candidates([record for record in complete if record is not results[0]]))
        tampered = copy.deepcopy(complete)
        changed = next(record for record in tampered if record["event_id"] == results[0]["event_id"])
        changed["payload"]["model_message"]["content"] = "invented content"
        self.assertIsNone(candidates(tampered))
        wrong_input = copy.deepcopy(complete)
        next(record for record in wrong_input if record["kind"] == "interaction.request")["payload"]["request"]["query"] = "Another user's request"
        self.assertIsNone(candidates(wrong_input))

    def test_no_search_is_a_real_negative_example(self):
        result = self.transcript(lambda step, kwargs: fake_response({"role": "assistant", "content": '{"title":"Known concept"}'}))
        self.assertEqual(len(result[2]), 1)
        self.assertEqual(result[3], [])
        self.assertEqual(result[4], [])
        completed = next(record for record in result[0].events.values() if record["kind"] == "research.completed")
        self.assertEqual(completed["payload"]["tool_call_ids"], [])

    def test_truncated_response_is_retried_without_training_the_partial_answer(self):
        def plan(step, kwargs):
            if step == 0:
                return fake_response({"role": "assistant", "content": '{"title":'}, "length")
            self.assertEqual(kwargs["tool_choice"], "none")
            self.assertEqual(kwargs["max_tokens"], 3000)
            self.assertEqual([message["role"] for message in kwargs["messages"]], ["system", "user"])
            return fake_response({"role": "assistant", "content": '{"title":"Complete node"}'})
        result = self.transcript(plan)
        self.assertEqual(len(result[2]), 2)
        self.assertTrue(result[1].research_complete)

    def test_unobserved_page_is_rejected_and_error_is_returned_to_model(self):
        def plan(step, kwargs):
            if step == 0:
                return self.tool("read_page", {"url": "https://example.org/not-observed"}, "bad")
            self.assertEqual(json.loads(kwargs["messages"][-1]["content"])["error"], "url_not_observed")
            return fake_response({"role": "assistant", "content": '{"title":"No invented page"}'})
        result = self.transcript(plan)
        self.assertEqual(result[4], [])
        self.assertTrue(result[1].research_complete)

    def test_tool_budget_and_duplicate_call_ids_fail_explicitly(self):
        with self.assertRaises(ValueError):
            self.transcript(lambda step, kwargs: self.tool("search_web", {"query": "q"}, "repeated"))
        with self.assertRaises(ValueError):
            self.transcript(lambda step, kwargs: self.tool("search_web", {"query": str(step)}, "call_" + str(step)))

    def test_url_guard_blocks_local_and_credentials(self):
        for url in ("http://127.0.0.1", "http://[::1]", "http://localhost/x", "http://metadata.internal", "file:///etc/passwd", "https://user:password@example.org"):
            with self.assertRaises(ValueError):
                public_url(url)
        self.assertEqual(public_url("https://example.org/path#fragment"), "https://example.org/path")


if __name__ == "__main__":
    unittest.main()
