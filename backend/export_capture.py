import argparse
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path
from uuid import uuid4
from capture_store import CaptureStore, encode, utc_now

def message_fields(message):
    return {key: message[key] for key in ("role", "content", "tool_calls", "tool_call_id") if message.get(key) is not None}

def complete_events(events):
    for request in events:
        outcome = {"model.request": {"model.response", "model.error"}, "tool.request": {"tool.result", "tool.error"}}.get(request["kind"])
        if outcome and not any(event["request_id"] == request["request_id"] and event["origin"] == request["origin"] and event["kind"] in outcome for event in events):
            return False
    return True

def verified_research(events, request, messages, applied):
    metadata = request["payload"].get("capture_meta") or {}
    trajectory = metadata.get("trajectory_id")
    if request["origin"] != "server" or not trajectory or applied.get("trajectory_id", trajectory) != trajectory:
        return False
    received = [event for event in events if event["kind"] == "interaction.request" and event["origin"] == "server"]
    starts = [event for event in events if event["kind"] == "interaction.started" and event["origin"] == "client"]
    if len(received) != 1 or len(starts) != 1:
        return False
    body, start = received[0]["payload"]["request"], starts[0]["payload"]
    if (body.get("original_query") or body.get("query") or body.get("topic")) != start.get("query") or body.get("workspace_id") != start.get("workspace_id"):
        return False
    nodes = {node["id"]: node for node in start["graph_before"]["nodes"]}
    for node in body.get("context_nodes", []):
        if node.get("id") not in nodes:
            return False
        original = nodes[node["id"]].get("data", nodes[node["id"]])
        if any(node.get(key) != original.get(key) for key in ("title", "category", "description")):
            return False
    edges = {edge["id"]: edge for edge in start["graph_before"]["edges"]}
    for edge in body.get("context_edges", []):
        original = edges.get(edge.get("id"))
        if original is None or any(edge.get(key) != original.get(key) for key in ("source", "target", "label", "description", "relationshipType")):
            return False
    completed = [event for event in events if event["kind"] == "research.completed" and event["origin"] == "server" and event["payload"].get("trajectory_id") == trajectory and event["payload"].get("final_request_id") == request["request_id"]]
    if len(completed) != 1:
        return False
    summaries = [event for event in events if event["kind"] == "synthesis.result" and event["origin"] == "server" and event["payload"].get("model_request_id") == request["request_id"]]
    if len(summaries) != 1 or summaries[0]["payload"].get("validation_passed") is not True:
        return False
    names = {tool["function"]["name"] for tool in request["payload"].get("tools", [])}
    pending, seen = {}, set()
    for index, message in enumerate(messages):
        if message["role"] == "assistant":
            if pending:
                return False
            calls = message.get("tool_calls") or []
            matching = []
            for response in events:
                if response["kind"] != "model.response" or response["origin"] != "server":
                    continue
                body = response["payload"].get("response") or {}
                if not body.get("choices") or message_fields(body["choices"][0]["message"]) != message_fields(message):
                    continue
                inputs = [event for event in events if event["kind"] == "model.request" and event["origin"] == "server" and event["request_id"] == response["request_id"]]
                if len(inputs) == 1 and inputs[0]["payload"].get("messages") == messages[:index] and (inputs[0]["payload"].get("capture_meta") or {}).get("trajectory_id") == trajectory:
                    matching.append(response["request_id"])
            if len(matching) != 1 or not calls:
                return False
            for call in calls:
                identifier = call.get("id")
                if not identifier or identifier in seen or call["function"]["name"] not in names:
                    return False
                seen.add(identifier)
                pending[identifier] = call, matching[0]
        elif message["role"] == "tool":
            entry = pending.pop(message.get("tool_call_id"), None)
            if entry is None:
                return False
            call, parent = entry
            selected = [event for event in events if event["kind"] == "tool.result" and event["origin"] == "server" and event["payload"].get("actor") == "assistant" and event["payload"].get("trajectory_id") == trajectory and event["payload"].get("tool_call_id") == call["id"] and event["payload"].get("model_request_id") == parent and event["payload"].get("model_message") == message]
            if len(selected) != 1:
                return False
            executions = [event for event in events if event["kind"] == "tool.request" and event["origin"] == "server" and event["request_id"] == selected[0]["request_id"]]
            if len(executions) != 1 or executions[0]["payload"].get("raw_arguments") != call["function"]["arguments"] or executions[0]["payload"].get("name") != call["function"]["name"]:
                return False
        elif pending:
            return False
    return not pending and seen == set(completed[0]["payload"].get("tool_call_ids", []))

def split_for(workspace_id):
    bucket = int(hashlib.sha256(workspace_id.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "test" if bucket < 10 else "validation" if bucket < 20 else "train"

def _candidates(events):
    if not complete_events(events):
        return None
    starts = [event for event in events if event["kind"] == "interaction.started" and event["origin"] == "client"]
    reviews = [event for event in events if event["kind"] == "quality.reviewed" and event["origin"] == "reviewer"]
    if len(starts) != 1 or not reviews:
        return None
    start = starts[0]["payload"]
    review = reviews[-1]["payload"]
    if review.get("accepted") is not True or start.get("is_audit") is not False or start.get("task") != "spark":
        return None
    if any(event["kind"] in {"interaction.failed", "interaction.cancelled"} for event in events):
        return None
    graph = next((event for event in events if event["event_id"] == review.get("graph_event_id") and event["kind"] == "graph.applied" and event["origin"] == "client"), None)
    if graph is None:
        return None
    applied = graph["payload"]
    if not all(applied.get(flag) is True for flag in ("validation_passed", "capture_writes_complete", "coverage_complete")):
        return None
    request_id = review.get("model_request_id")
    requests = [event for event in events if event["request_id"] == request_id and event["kind"] == "model.request"]
    responses = [event for event in events if event["request_id"] == request_id and event["kind"] == "model.response"]
    if len(requests) != 1 or len(responses) != 1 or requests[0]["origin"] != responses[0]["origin"]:
        return None
    model_input = requests[0]["payload"]
    raw = responses[0]["payload"].get("response")
    messages = model_input.get("messages")
    if not isinstance(messages, list) or not messages or any(not isinstance(message, dict) or "role" not in message for message in messages):
        return None
    if not isinstance(raw, dict) or not raw.get("choices"):
        return None
    assistant = raw["choices"][0].get("message")
    if not isinstance(assistant, dict) or assistant.get("role") != "assistant" or assistant.get("refusal"):
        return None
    target = {key: assistant[key] for key in ("role", "content", "tool_calls") if assistant.get(key) is not None}
    if not target.get("content") and not target.get("tool_calls"):
        return None
    if target.get("tool_calls") or raw["choices"][0].get("finish_reason") in ("length", "content_filter"):
        return None
    protocol = (model_input.get("capture_meta") or {}).get("protocol")
    is_agent = protocol == "psychis-research-v1"
    if is_agent and not verified_research(events, requests[0], messages, applied):
        return None
    if not is_agent and any(message.get("role") == "tool" or message.get("tool_calls") for message in messages):
        return None
    workspace_id = start.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id or applied.get("workspace_id") != workspace_id:
        return None
    before = start.get("graph_before")
    after = applied.get("graph_after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        return None
    node_ids = set(applied.get("created_node_ids", []))
    edge_ids = set(applied.get("created_edge_ids", []))
    created_nodes = [node for node in after.get("nodes", []) if node.get("id") in node_ids]
    created_edges = [edge for edge in after.get("edges", []) if edge.get("id") in edge_ids]
    if not node_ids or len(created_nodes) != len(node_ids) or len(created_edges) != len(edge_ids):
        return None
    all_ids = {node["id"] for node in before.get("nodes", [])} | node_ids
    if any(edge.get("source") not in all_ids or edge.get("target") not in all_ids for edge in created_edges):
        return None
    metadata = {"interaction_id": events[0]["interaction_id"], "workspace_id": workspace_id, "task": "research_agent" if is_agent else "node_synthesis", "protocol": protocol or "legacy", "model_request_id": request_id}
    sft = {**metadata, "messages": [*messages, target]}
    if model_input.get("tools"):
        sft["tools"] = model_input["tools"]
    tool_results = [{"request_id": event["request_id"], **event["payload"]} for event in events if event["kind"] == "tool.result"]
    graph_pair = {**metadata, "input": {"query": start.get("query"), "graph_before": before, "tool_results": tool_results}, "output": {"added_nodes": created_nodes, "added_edges": created_edges}}
    return sft, graph_pair

def candidates(events):
    try:
        return _candidates(events)
    except (TypeError, ValueError, KeyError, AttributeError, IndexError):
        return None

def export(store, directory):
    groups = defaultdict(list)
    for event in store.rows():
        groups[event["interaction_id"]].append(event)
    output = Path(directory)
    output.mkdir(parents=True, exist_ok=False)
    seen = set()
    counts = {"train": 0, "validation": 0, "test": 0, "excluded": 0}
    for events in groups.values():
        pair = candidates(events)
        if pair is None:
            counts["excluded"] += 1
            continue
        sft, graph_pair = pair
        fingerprint = hashlib.sha256(encode({"messages": sft["messages"], "tools": sft.get("tools")}).encode("utf-8")).hexdigest()
        if fingerprint in seen:
            counts["excluded"] += 1
            continue
        seen.add(fingerprint)
        split = split_for(sft["workspace_id"])
        for task, record in (("sft", sft), ("graph", graph_pair)):
            with (output / f"{task}.{split}.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(encode(record) + "\n")
        counts[split] += 1
    (output / "manifest.json").write_text(encode(counts) + "\n", encoding="utf-8")
    return counts

def main():
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    export_command = commands.add_parser("export")
    export_command.add_argument("--output", required=True)
    review_command = commands.add_parser("review")
    for flag in ("interaction-id", "model-request-id", "graph-event-id"):
        review_command.add_argument("--" + flag, required=True)
    review_command.add_argument("--accept", action="store_true")
    inspect_command = commands.add_parser("inspect")
    inspect_command.add_argument("--interaction-id", required=True)
    args = parser.parse_args()
    store = CaptureStore(os.environ.get("DATABASE_URL", ""))
    if args.command == "export":
        print(encode(export(store, args.output)))
    elif args.command == "inspect":
        for event in store.rows():
            if event["interaction_id"] == args.interaction_id:
                print(encode(event))
    else:
        events = [event for event in store.rows() if event["interaction_id"] == args.interaction_id]
        if not any(event["event_id"] == args.graph_event_id and event["kind"] == "graph.applied" for event in events) or not any(event["request_id"] == args.model_request_id and event["kind"] == "model.response" for event in events):
            parser.error("Referenced model response or applied graph not found")
        event = {"schema_version": 1, "event_id": str(uuid4()), "interaction_id": args.interaction_id, "request_id": args.model_request_id, "kind": "quality.reviewed", "occurred_at": utc_now(), "payload": {"accepted": args.accept, "model_request_id": args.model_request_id, "graph_event_id": args.graph_event_id}}
        print(encode(store.append(event, "reviewer")))

if __name__ == "__main__":
    main()
