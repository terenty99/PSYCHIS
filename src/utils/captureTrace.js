import { newCaptureId } from "./captureClient.js";

export function createCaptureTrace(client, interactionId) {
  let complete = true;
  let coverageComplete = true;
  let latestModelRequestId = null;
  let selectedModelRequestId = null;
  let trajectoryId = null;
  async function emit(kind, payload, requestId = interactionId) {
    const event = await client.emit(interactionId, kind, payload, requestId);
    if (!event) complete = false;
    return event;
  }
  async function tool(name, argumentsValue, execute) {
    const requestId = newCaptureId();
    await emit("tool.request", { name, actor: "orchestrator", arguments: argumentsValue }, requestId);
    let result;
    try { result = await execute(); }
    catch (error) {
      await emit("tool.error", { name, actor: "orchestrator", error_type: error.name }, requestId);
      throw error;
    }
    await emit("tool.result", { name, actor: "orchestrator", success: result != null && result.success !== false, result }, requestId);
    return result;
  }
  async function fetchModel(url, options) {
    const requestId = newCaptureId();
    const request = JSON.parse(options.body);
    latestModelRequestId = requestId;
    await emit("model.request", { provider: "groq", capture_meta: { stage: "direct_synthesis" }, ...request }, requestId);
    let response;
    try { response = await fetch(url, options); }
    catch (error) {
      await emit("model.error", { error_type: error.name }, requestId);
      throw error;
    }
    try {
      const text = await response.clone().text();
      let raw;
      try { raw = JSON.parse(text); } catch { raw = text; }
      await emit(response.ok ? "model.response" : "model.error", { status_code: response.status, response: raw }, requestId);
    } catch { complete = false; }
    return response;
  }
  function acceptBackend(response) {
    if (response.headers.get("X-Capture-Complete") !== "true" || response.headers.get("X-Capture-Interaction-Id") !== interactionId) coverageComplete = false;
    selectedModelRequestId = response.headers.get("X-Capture-Model-Request-Id") || null;
    trajectoryId = response.headers.get("X-Capture-Trajectory-Id") || null;
  }
  return {
    interactionId, emit, tool, fetchModel, acceptBackend,
    selectModel: () => { selectedModelRequestId = latestModelRequestId; trajectoryId = null; },
    clearModel: () => { selectedModelRequestId = null; trajectoryId = null; },
    modelRequestId: () => selectedModelRequestId,
    trajectoryId: () => trajectoryId,
    markIncomplete: () => { coverageComplete = false; },
    writesComplete: () => complete,
    isComplete: () => complete && coverageComplete,
  };
}
