import asyncio
import inspect
import logging
from time import perf_counter
from contextvars import ContextVar
from functools import wraps
from uuid import uuid4
from capture_store import utc_now

current_capture = ContextVar("psychis_capture", default=None)
current_tool = ContextVar("psychis_tool", default=None)

class Capture:
    def __init__(self, store, interaction_id):
        self.store = store
        self.interaction_id = interaction_id
        self.healthy = True
        self.model_request_id = None
        self.trajectory_id = None
        self.research_complete = None

    def event(self, kind, payload, request_id=None):
        record = {
            "schema_version": 1, "event_id": str(uuid4()),
            "interaction_id": self.interaction_id,
            "request_id": request_id or self.interaction_id,
            "kind": kind, "occurred_at": utc_now(), "payload": payload,
        }
        try:
            return self.store.append(record, "server")
        except Exception:
            self.healthy = False
            raise

    async def aevent(self, kind, payload, request_id=None):
        return await asyncio.to_thread(self.event, kind, payload, request_id)

async def captured_completion(client, capture_meta=None, **kwargs):
    capture = current_capture.get()
    if capture is None:
        return await client.chat.completions.create(**kwargs)
    request_id = str(uuid4())
    await capture.aevent("model.request", {"provider": str(client.base_url), "capture_meta": capture_meta or {"stage": "node_synthesis"}, **kwargs}, request_id)
    started = perf_counter()
    try:
        response = await client.chat.completions.create(**kwargs)
    except Exception as error:
        body = getattr(error, "body", None)
        await capture.aevent("model.error", {"error_type": type(error).__name__, "status_code": getattr(error, "status_code", None), "body": body if isinstance(body, (dict, list, str)) else None, "duration_ms": round((perf_counter() - started) * 1000), "capture_meta": capture_meta}, request_id)
        raise
    raw = response.model_dump(mode="json")
    await capture.aevent("model.response", {"response": raw, "duration_ms": round((perf_counter() - started) * 1000), "capture_meta": capture_meta}, request_id)
    capture.model_request_id = request_id
    return response

def captured_tool(name):
    def decorate(function):
        signature = inspect.signature(function)
        def arguments(args, kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            return dict(bound.arguments)
        def finish(capture, request_id, result):
            if capture is not None:
                success = result is not None and not (isinstance(result, dict) and result.get("success") is False)
                capture.event("tool.result", {"name": name, "actor": "orchestrator", "success": success, "result": result}, request_id)
            return result
        def fail(capture, request_id, error):
            if capture is not None:
                capture.event("tool.error", {"name": name, "actor": "orchestrator", "error_type": type(error).__name__}, request_id)
        if inspect.iscoroutinefunction(function):
            @wraps(function)
            async def async_wrapper(*args, **kwargs):
                capture, request_id = current_capture.get(), str(uuid4())
                if capture is not None:
                    await capture.aevent("tool.request", {"name": name, "actor": "orchestrator", "arguments": arguments(args, kwargs)}, request_id)
                token = current_tool.set((name, request_id))
                try:
                    result = await function(*args, **kwargs)
                except Exception as error:
                    if capture is not None:
                        await capture.aevent("tool.error", {"name": name, "actor": "orchestrator", "error_type": type(error).__name__}, request_id)
                    raise
                finally:
                    current_tool.reset(token)
                if capture is not None:
                    await capture.aevent("tool.result", {"name": name, "actor": "orchestrator", "success": result is not None and not (isinstance(result, dict) and result.get("success") is False), "result": result}, request_id)
                return result
            return async_wrapper
        @wraps(function)
        def sync_wrapper(*args, **kwargs):
            capture, request_id = current_capture.get(), str(uuid4())
            if capture is not None:
                capture.event("tool.request", {"name": name, "actor": "orchestrator", "arguments": arguments(args, kwargs)}, request_id)
            token = current_tool.set((name, request_id))
            try:
                result = function(*args, **kwargs)
            except Exception as error:
                fail(capture, request_id, error)
                raise
            finally:
                current_tool.reset(token)
            return finish(capture, request_id, result)
        return sync_wrapper
    return decorate


def record_tool_error(source, code):
    capture, tool = current_capture.get(), current_tool.get()
    if capture is not None and tool is not None:
        capture.event("tool.error", {"name": tool[0], "source": source, "code": str(code)}, tool[1])


def configure_capture(app, store):
    from fastapi import HTTPException
    from fastapi.routing import APIRoute
    from uuid import UUID

    paths = {"/api/spark", "/api/probe", "/api/cluster/analyze", "/api/cluster/synthesize"}

    class CaptureRoute(APIRoute):
        def get_route_handler(self):
            original = super().get_route_handler()

            async def handler(request):
                if request.url.path not in paths:
                    return await original(request)
                if store is None:
                    response = await original(request)
                    response.headers["X-Capture-Complete"] = "false"
                    return response
                try:
                    body = await request.json()
                except (ValueError, UnicodeError):
                    return await original(request)
                if not isinstance(body, dict):
                    return await original(request)
                identifier = body.get("interaction_id") or str(uuid4())
                try:
                    if str(UUID(identifier)) != identifier:
                        raise ValueError("Noncanonical UUID")
                except (ValueError, TypeError, AttributeError):
                    raise HTTPException(status_code=422, detail="Invalid interaction_id")
                capture = Capture(store, identifier)
                token = current_capture.set(capture)
                try:
                    await capture.aevent("interaction.request", {"endpoint": request.url.path, "request": body})
                    response = await original(request)
                    response.headers["X-Capture-Interaction-Id"] = identifier
                    response.headers["X-Capture-Complete"] = str(capture.healthy and capture.research_complete is not False).lower()
                    response.headers["X-Capture-Model-Request-Id"] = capture.model_request_id or ""
                    response.headers["X-Capture-Trajectory-Id"] = capture.trajectory_id or ""
                    return response
                except Exception as error:
                    try:
                        await capture.aevent("interaction.failed", {"error_type": type(error).__name__, "path": request.url.path})
                    except Exception:
                        logging.error("Capture persistence unavailable")
                    raise
                finally:
                    current_capture.reset(token)

            return handler

    app.router.route_class = CaptureRoute
