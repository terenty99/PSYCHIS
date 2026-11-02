import test from "node:test";
import assert from "node:assert/strict";
import { snapshotGraph, graphDelta, validateGraph } from "../src/utils/captureGraph.js";
import { createCaptureTrace } from "../src/utils/captureTrace.js";

const node = (id) => ({ id, type: "spawned", data: { title: id }, position: { x: 0, y: 0 } });

test("capture preserves dangling links for validation and excludes generation previews", () => {
  const graph = snapshotGraph([node("a"), { ...node("p"), type: "generating_preview" }], [
    { id: "preview", source: "a", target: "p", data: { isConstructing: true } },
    { id: "broken", source: "a", target: "missing" },
  ]);
  assert.deepEqual(graph.nodes.map((item) => item.id), ["a"]);
  assert.deepEqual(graph.edges.map((item) => item.id), ["broken"]);
  assert.equal(validateGraph(graph), false);
});

test("capture records an honest no-edge delta and rejects duplicate IDs", () => {
  const before = snapshotGraph([node("a")], []);
  const after = snapshotGraph([node("a"), node("b")], []);
  assert.deepEqual(graphDelta(before, after).nodes.added.map((item) => item.id), ["b"]);
  assert.deepEqual(graphDelta(before, after).edges.added, []);
  assert.equal(validateGraph({ nodes: [node("a"), node("a")], edges: [] }), false);
});

test("failed local capture and missing backend acknowledgement cannot claim full coverage", async () => {
  const trace = createCaptureTrace({ emit: async () => null }, crypto.randomUUID());
  await trace.emit("interaction.started", {});
  assert.equal(trace.writesComplete(), false);
  assert.equal(trace.isComplete(), false);
  const trace2 = createCaptureTrace({ emit: async () => ({}) }, crypto.randomUUID());
  trace2.acceptBackend(new Response("{}"));
  assert.equal(trace2.writesComplete(), true);
  assert.equal(trace2.isComplete(), false);
});

test("model capture preserves wire messages, raw responses, and the selected attempt", async () => {
  const previous = globalThis.fetch;
  const events = [];
  const interactionId = crypto.randomUUID();
  const trace = createCaptureTrace({ emit: async (id, kind, payload, requestId) => {
    events.push({ id, kind, payload, requestId });
    return {};
  } }, interactionId);
  const response = { choices: [{ message: { role: "assistant", content: '{"title":"fixture"}' } }] };
  globalThis.fetch = async () => Response.json(response);
  try {
    const body = { model: "fixture", messages: [{ role: "system", content: "exact" }, { role: "user", content: "q" }] };
    const result = await trace.fetchModel("https://fixture.invalid", { body: JSON.stringify(body) });
    trace.selectModel();
    assert.deepEqual(await result.json(), response);
    assert.deepEqual(events[0].payload.messages, body.messages);
    assert.deepEqual(events[1].payload.response, response);
    assert.equal(events[0].requestId, events[1].requestId);
    assert.equal(trace.modelRequestId(), events[0].requestId);
    assert.ok(events.every((event) => event.id === interactionId));
  } finally {
    globalThis.fetch = previous;
  }
});

test("tool exceptions are recorded and propagated without a fabricated result", async () => {
  const events = [];
  const trace = createCaptureTrace({ emit: async (_id, kind) => { events.push(kind); return {}; } }, crypto.randomUUID());
  await assert.rejects(trace.tool("fixture", { query: "q" }, async () => { throw new Error("fixture"); }));
  assert.deepEqual(events, ["tool.request", "tool.error"]);
});

test("research trajectory stays linked to backend output and is cleared for a direct fallback", () => {
  const identifier = crypto.randomUUID();
  const trajectory = crypto.randomUUID();
  const request = crypto.randomUUID();
  const trace = createCaptureTrace({ emit: async () => ({}) }, identifier);
  trace.acceptBackend(new Response("{}", { headers: {
    "X-Capture-Complete": "true", "X-Capture-Interaction-Id": identifier,
    "X-Capture-Model-Request-Id": request, "X-Capture-Trajectory-Id": trajectory,
  } }));
  assert.equal(trace.trajectoryId(), trajectory);
  assert.equal(trace.modelRequestId(), request);
  assert.equal(trace.isComplete(), true);
  trace.clearModel();
  assert.equal(trace.trajectoryId(), null);
  assert.equal(trace.modelRequestId(), null);
});
