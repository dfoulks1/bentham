"""The server: Quart app, SQLite store, collectors. Everything async on one event loop."""
import asyncio
import csv
import io
import json
import time
from pathlib import Path

from quart import Quart, Response, jsonify, request, send_from_directory

from . import collectors, search
from .store import Store, hydrate

STATIC = Path(__file__).parent / "static"
ALLOWED = {".html", ".js", ".css"}


def create_app(store: Store | None = None, run_collectors: bool = True) -> Quart:
    app = Quart(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 5_000_000  # OTLP bodies
    app.store = store or Store()
    tasks: list[asyncio.Task] = []

    @app.before_serving
    async def start():
        s: Store = app.store
        if not s.conn:
            await s.open()
        await s.drain_spool()
        tasks.append(asyncio.create_task(_spool_loop(s)))
        if run_collectors:
            tasks.append(asyncio.create_task(collectors.run_all(s.add)))
            tasks.append(asyncio.create_task(s.coverage.run(s.add)))

    @app.after_serving
    async def stop():
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await app.store.close()

    # ---- live stream (SSE): last 500 events, then new ones as they are stored
    @app.route("/events")
    async def events():
        s: Store = app.store
        backlog = await s.recent(500)
        if "once" in request.args:  # for tests and scripts
            return Response("".join(f"data: {json.dumps(e)}\n\n" for e in backlog), mimetype="text/event-stream")
        q: asyncio.Queue = asyncio.Queue(maxsize=2000)
        s.subs.add(q)

        async def gen():
            try:
                for e in backlog:
                    yield f"data: {json.dumps(e)}\n\n"
                while True:
                    try:
                        yield f"data: {await asyncio.wait_for(q.get(), 15)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"  # also lets a dropped client be noticed
            finally:
                s.subs.discard(q)

        return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.route("/event/<int:n>")
    async def one(n):
        ev = await app.store.get(n)
        return jsonify(ev) if ev else Response("no such event", status=404)

    # ---- export, same URL and formats as before (jsonl, json, csv); q is now the search syntax
    @app.route("/export")
    async def export():
        a = request.args
        p = search.parse(a.get("q"))
        p["src"] = a.get("src") or p["src"]
        if a.get("tool_use_id"):
            p["tool_use_id"] = a["tool_use_id"]
        p["n_from"], p["n_to"] = int(a.get("from") or 0), int(a.get("to") or 2**62)
        rows = await app.store.export(p)
        fmt, stamp = a.get("format", "jsonl"), time.strftime("%Y%m%dT%H%M%S")
        cd = lambda ext: {"Content-Disposition": f'attachment; filename="bentham-{stamp}.{ext}"'}  # noqa: E731
        if fmt == "json":
            return Response(json.dumps(rows), mimetype="application/json", headers=cd("json"))
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.writer(buf, quoting=csv.QUOTE_ALL)
            w.writerow(["n", "time", "src", "kind", "tool", "pid", "detail"])
            for e in rows:
                d = (e.get("input") or {}).get("command") or (e.get("input") or {}).get("file_path") or e.get("cmd") or e.get("line") or ""
                w.writerow([e["_n"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["t"] / 1000)), e.get("src"), e.get("kind"), e.get("tool"), e.get("pid"), str(d)[:300]])
            return Response(buf.getvalue(), mimetype="text/csv", headers=cd("csv"))
        return Response("".join(json.dumps(e) + "\n" for e in rows), mimetype="application/x-ndjson", headers=cd("jsonl"))

    # ---- OTLP/HTTP+JSON receiver
    @app.route("/v1/<path:p>", methods=["POST"])
    async def otlp(p):
        raw = await request.get_data()
        try:
            await app.store.add({"src": "otlp", "path": "/v1/" + p, "body": json.loads(raw)})
        except ValueError:
            await app.store.add({"src": "otlp", "path": "/v1/" + p, "error": "not json"})
        return jsonify({})

    # ---- search and charts
    @app.route("/api/search")
    async def api_search():
        a = request.args
        p = search.parse(a.get("q"))
        if a.get("since") and not p["since"]:
            p["since"] = search.parse_time(a["since"])
        if a.get("until") and p["until"] == 2**62:
            p["until"] = search.parse_time(a["until"])
        limit = max(1, min(int(a.get("limit") or 100), 1000))
        return jsonify({"rows": await app.store.search(p, limit, int(a.get("offset") or 0)), "total": await app.store.count()})

    def window():
        a = request.args
        now = int(time.time() * 1000)
        since = search.parse_time(a.get("since") or "1h", now)
        until = search.parse_time(a["until"], now) if a.get("until") else now
        bucket = int(a["bucket"]) if a.get("bucket") else max(1000, (until - since) // 60)
        return since, until, bucket

    @app.route("/api/timeseries")
    async def api_ts():
        since, until, bucket = window()
        return jsonify({"since": since, "until": until, "bucket": bucket, "rows": await app.store.timeseries(since, until, bucket, request.args.get("src"), request.args.get("agent"))})

    @app.route("/api/tokens")
    async def api_tokens():
        since, until, bucket = window()
        return jsonify({"since": since, "until": until, "bucket": bucket, "rows": await app.store.token_series(since, until, bucket)})

    @app.route("/api/facets")
    async def api_facets():
        since, until, _ = window()
        return jsonify(await app.store.facets(since, until))

    # ---- widget layout, stored in the database (it used to live in the browser)
    @app.route("/api/layout", methods=["GET", "PUT", "DELETE"])
    async def api_layout():
        if request.method == "GET":
            return jsonify(await app.store.layout())
        if request.method == "DELETE":
            await app.store.reset_layout()
            return jsonify([])
        body = await request.get_json(silent=True)
        if not isinstance(body, list) or not all(isinstance(i, dict) and "widget" in i for i in body):
            return Response("expected a JSON list of {widget, w, h, pos, collapsed}", status=400)
        await app.store.save_layout(body)
        return jsonify(await app.store.layout())

    # ---- static files: only the front end, only .html/.js/.css
    @app.route("/panels.json")
    async def panels():
        return jsonify(sorted(p.name for p in (STATIC / "panels").glob("*.js") if not p.name.startswith("_")))

    @app.route("/")
    async def index():
        return await send_from_directory(STATIC, "index.html")

    @app.route("/<path:rel>")
    async def static(rel):
        if Path(rel).suffix not in ALLOWED:
            return Response(status=404)
        return await send_from_directory(STATIC, rel)

    return app


async def _spool_loop(s: Store):
    while True:
        await asyncio.sleep(0.25)
        try:
            await s.drain_spool()
        except Exception as e:  # keep draining; surface the failure as an event
            await asyncio.sleep(2)
            print("spool drain failed:", e, flush=True)
