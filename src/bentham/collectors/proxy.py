"""Logging reverse proxy for LLM servers that speak HTTP: Ollama, LM Studio, any OpenAI-compatible API.
Point your client at the proxy port. It forwards unchanged and records ONLY metadata: model, endpoint, token counts, timing.
Prompts, replies and Authorization headers are never stored."""
import asyncio
import json
import re
import time

import httpx
from hypercorn.asyncio import serve
from hypercorn.config import Config
from quart import Quart, Response, request

from .. import agents

HOP = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding", "keep-alive", "upgrade"}


def usage_from(text: str):
    """Last JSON object in a body that carries token counts (Ollama NDJSON, OpenAI JSON or SSE)."""
    best = None
    for raw in text.split("\n"):
        line = re.sub(r"^data:\s*", "", raw).strip()
        if not line or line == "[DONE]" or line[0] != "{":
            continue
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("eval_count") is not None or j.get("prompt_eval_count") is not None:
            best = {"in": j.get("prompt_eval_count"), "out": j.get("eval_count")}
            if j.get("eval_duration"):
                best["tok_s"] = round(j["eval_count"] / (j["eval_duration"] / 1e9), 1)
            if j.get("load_duration"):
                best["load_ms"] = round(j["load_duration"] / 1e6)
        elif isinstance(j.get("usage"), dict) and (j["usage"].get("completion_tokens") is not None or j["usage"].get("prompt_tokens") is not None):
            best = {"in": j["usage"].get("prompt_tokens"), "out": j["usage"].get("completion_tokens")}
    return best


def make_app(agent: str, upstream: str, add) -> Quart:
    """Build the forwarding app for one proxied agent.

    Every request is forwarded to ``upstream`` unchanged (minus hop-by-hop headers) and the reply is
    streamed back. Only metadata is recorded, once the reply ends: method, endpoint, model, stream
    flag, status, duration, time to first byte, and token counts and speed when the reply carries them.
    Request and reply bodies and the ``Authorization`` header are never stored. An unreachable
    upstream gives the client a 502 and an ``llm`` ``error`` event.

    Args:
        agent: The agent name recorded on each event.
        upstream: Base URL of the real server.
        add: The coroutine that stores an event.

    Returns:
        A Quart app; serve it on the agent's proxy port.
    """
    app = Quart(f"proxy-{agent}")
    client = httpx.AsyncClient(base_url=upstream, timeout=None)

    @app.route("/<path:p>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    @app.route("/", defaults={"p": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    async def fwd(p):
        t0 = time.time()
        body = await request.get_data()
        model = stream = None
        try:
            j = json.loads(body)
            model, stream = j.get("model"), j.get("stream")
        except ValueError:
            pass
        headers = {k: v for k, v in request.headers if k.lower() not in HOP}
        endpoint = "/" + p
        try:
            up = await client.send(client.build_request(request.method, "/" + p, params=request.args, headers=headers, content=body), stream=True)
        except httpx.HTTPError as e:
            await add({"src": "llm", "agent": agent, "kind": "error", "endpoint": endpoint, "model": model, "error": type(e).__name__})
            return Response("bentham proxy: upstream unreachable", status=502)

        async def gen():
            first, tail = 0.0, ""
            try:
                async for chunk in up.aiter_raw():
                    first = first or time.time()
                    tail = (tail + chunk.decode("utf8", "replace"))[-65536:]
                    yield chunk
            finally:
                await up.aclose()
                u = usage_from(tail) or {}
                dur = round((time.time() - t0) * 1000)
                ev = {"src": "llm", "agent": agent, "kind": "request", "method": request.method, "endpoint": endpoint, "model": model, "stream": stream, "status": up.status_code, "dur_ms": dur, **u}
                if first:
                    ev["ttft_ms"] = round((first - t0) * 1000)
                if ev.get("tok_s") is None and u.get("out") and dur:
                    ev["tok_s"] = round(u["out"] / (dur / 1000), 1)
                await add(ev)

        return Response(gen(), status=up.status_code, headers={k: v for k, v in up.headers.items() if k.lower() not in HOP})

    return app


async def run(add, interval: float = 2.0):
    """Open and close listeners as agents.json changes: no restart needed."""
    live: dict[str, tuple[int, asyncio.Event, asyncio.Task]] = {}
    while True:
        for name, a in agents.load().items():
            want = a.get("enabled") and a.get("proxy")
            cur = live.get(name)
            if cur and (not want or cur[0] != a["proxy"]["listen"] or cur[2].done()):
                cur[1].set()
                live.pop(name)
                cur = None
            if want and not cur:
                cfg = Config()
                cfg.bind = [f"127.0.0.1:{a['proxy']['listen']}"]
                stop = asyncio.Event()
                app = make_app(name, a["proxy"]["upstream"], add)
                live[name] = (a["proxy"]["listen"], stop, asyncio.create_task(serve(app, cfg, shutdown_trigger=stop.wait)))
        await asyncio.sleep(interval)
