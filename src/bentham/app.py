"""The bentham web server: a Quart application over the SQLite store.

One event loop runs everything: the HTTP routes below, the file-spool drain, the
collectors (processes, sockets, transcripts, LLM proxies) and the coverage check.
Every source of events calls :meth:`bentham.store.Store.add`, so a row reaches the
database, the live SSE stream and the alert rules by the same path.

Route groups
    ``/``, ``/<file>``     the dashboard (only ``.html``, ``.js`` and ``.css`` are served)
    ``/events``            Server-Sent Events: the last 500 events, then live ones
    ``/event/<n>``         one event by id
    ``/export``            events as ``jsonl``, ``json`` or ``csv``
    ``/v1/*``              OTLP/HTTP+JSON receiver (Claude Code telemetry)
    ``/api/search``        search with the :mod:`bentham.search` syntax
    ``/api/timeseries``, ``/api/tokens``, ``/api/facets``   data for charts
    ``/api/layout``        widget order, size and collapsed state
    ``/api/prefs``         UI preferences (theme)
    ``/api/service``       status, stop and restart of this server
    ``/api/docs``, ``/help``   the documentation, as Markdown and as a page

Security model
    The server binds to 127.0.0.1 only. Two checks run before every request
    (see :func:`create_app`): the ``Host`` header must name a loopback address
    (blocks DNS rebinding), and every state-changing request must carry the
    ``X-Bentham: 1`` header and, if it has an ``Origin``, a same-origin one
    (blocks cross-site requests that would otherwise let any web page stop or
    reconfigure the monitor). OTLP posts under ``/v1/`` are exempt from the
    header rule because Claude Code cannot send it.
"""
import asyncio
import csv
import io
import json
import os
import time
from pathlib import Path

from quart import Quart, Response, jsonify, redirect, request, send_from_directory

from . import __version__, collectors, docs, rules, search
from .config import db_path
from .store import Store

STATIC = Path(__file__).parent / "static"
ALLOWED = {".html", ".js", ".css"}
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
THEMES = ("dark", "light", "system")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hostname(host: str) -> str:
    """Strip the port from a ``Host`` header value.

    Args:
        host: The raw header, e.g. ``127.0.0.1:7777``, ``localhost`` or ``[::1]:7777``.

    Returns:
        The host part only, with IPv6 brackets kept (``[::1]``).
    """
    if host.startswith("["):
        return host[: host.find("]") + 1]
    return host.split(":")[0]


class Bentham(Quart):
    """The application, with the shared state the routes and the CLI use (declared here so type checkers know it)."""

    store: Store
    stop_event: asyncio.Event
    restart: bool
    started: float


def create_app(store: Store | None = None, run_collectors: bool = True) -> Bentham:
    """Build the Quart application.

    The returned app carries three extra attributes used by the command line:
    ``app.store`` (the :class:`~bentham.store.Store`), ``app.stop_event`` (an
    :class:`asyncio.Event` the server loop waits on) and ``app.restart`` (set
    by ``POST /api/service`` with ``{"action": "restart"}`` so the caller
    re-executes the process after the loop ends).

    Args:
        store: An existing store (tests pass a temporary one). If omitted a
            store is created at :func:`bentham.paths.db_path` and opened when
            the server starts.
        run_collectors: Start the background collectors and the coverage check
            when serving. Tests turn this off.

    Returns:
        The configured application. Serve it with Hypercorn, or drive it with
        ``app.test_client()``.
    """
    app = Bentham(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 5_000_000  # OTLP bodies
    app.store = store or Store()
    app.stop_event = asyncio.Event()
    app.restart = False
    app.started = time.time()
    tasks: list[asyncio.Task] = []

    @app.before_serving
    async def start():
        """Open the database, drain anything the hooks queued while we were down, start the background tasks."""
        s: Store = app.store
        if not s.conn:
            await s.open()
        await s.drain_spool()
        tasks.append(asyncio.create_task(asyncio.to_thread(docs.warm)))  # build and cache the documentation off the loop
        tasks.append(asyncio.create_task(_spool_loop(s)))
        if run_collectors:
            tasks.append(asyncio.create_task(collectors.run_all(s.add)))
            tasks.append(asyncio.create_task(s.coverage.run(s.add)))

    @app.after_serving
    async def stop():
        """Cancel the background tasks and close the database."""
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await app.store.close()

    @app.before_request
    async def guard():
        """Reject non-loopback ``Host`` headers and cross-site state-changing requests (see the module docstring)."""
        if _hostname(request.host) not in LOCAL_HOSTS:
            return Response("bad Host header", status=403)
        if request.method in SAFE_METHODS or request.path.startswith("/v1/"):
            return None
        origin = request.headers.get("Origin")
        if origin and origin != f"{request.scheme}://{request.host}":
            return Response("cross-origin request refused", status=403)
        if request.headers.get("X-Bentham") != "1":
            return Response("missing X-Bentham: 1 header", status=403)
        return None

    # ---- live stream (SSE): last 500 events, then new ones as they are stored
    @app.route("/events")
    async def events():
        """Stream events as Server-Sent Events: a 500-event backlog, then each new event; ``?once`` returns only the backlog."""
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
                while not app.stop_event.is_set():
                    # wait for an event, the server stopping, or 15 s (then send a keepalive, which also notices a dropped client)
                    getter, stopper = asyncio.ensure_future(q.get()), asyncio.ensure_future(app.stop_event.wait())
                    done, pending = await asyncio.wait({getter, stopper}, timeout=15, return_when=asyncio.FIRST_COMPLETED)
                    for t in pending:
                        t.cancel()
                    if getter in done:
                        yield f"data: {getter.result()}\n\n"
                    elif not done:
                        yield ": keepalive\n\n"
            finally:
                s.subs.discard(q)

        return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.route("/event/<int:n>")
    async def one(n):
        """Return one event as JSON, or 404."""
        ev = await app.store.get(n)
        return jsonify(ev) if ev else Response("no such event", status=404)

    @app.route("/export")
    async def export():
        """Download events as ``jsonl`` (default), ``json`` or ``csv``.

        Query parameters: ``format``, ``src``, ``q`` (search syntax), ``from`` and
        ``to`` (event ids), ``tool_use_id``.
        """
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

    @app.route("/v1/<path:p>", methods=["POST"])
    async def otlp(p):
        """Receive OTLP/HTTP+JSON telemetry and store each body as one ``otlp`` event."""
        raw = await request.get_data()
        try:
            await app.store.add({"src": "otlp", "path": "/v1/" + p, "body": json.loads(raw)})
        except ValueError:
            await app.store.add({"src": "otlp", "path": "/v1/" + p, "error": "not json"})
        return jsonify({})

    # ---- search and charts
    @app.route("/api/search")
    async def api_search():
        """Search events. ``q`` uses :mod:`bentham.search` syntax; also ``since``, ``until``, ``limit`` (max 1000), ``offset``."""
        a = request.args
        p = search.parse(a.get("q"))
        if a.get("since") and not p["since"]:
            p["since"] = search.parse_time(a["since"])
        if a.get("until") and p["until"] == 2**62:
            p["until"] = search.parse_time(a["until"])
        limit = max(1, min(int(a.get("limit") or 100), 1000))
        return jsonify({"rows": await app.store.search(p, limit, int(a.get("offset") or 0)), "total": await app.store.count()})

    def window():
        """Read the ``since``/``until``/``bucket`` query parameters shared by the chart endpoints (default: last hour, 60 buckets)."""
        a = request.args
        now = int(time.time() * 1000)
        since = search.parse_time(a.get("since") or "1h", now)
        until = search.parse_time(a["until"], now) if a.get("until") else now
        bucket = int(a["bucket"]) if a.get("bucket") else max(1000, (until - since) // 60)
        return since, until, bucket

    @app.route("/api/timeseries")
    async def api_ts():
        """Event counts per time bucket and source; optional ``src`` and ``agent`` filters."""
        since, until, bucket = window()
        return jsonify({"since": since, "until": until, "bucket": bucket, "rows": await app.store.timeseries(since, until, bucket, request.args.get("src"), request.args.get("agent"))})

    @app.route("/api/tokens")
    async def api_tokens():
        """Input and output tokens per time bucket and model, from transcript usage events."""
        since, until, bucket = window()
        return jsonify({"since": since, "until": until, "bucket": bucket, "rows": await app.store.token_series(since, until, bucket)})

    @app.route("/api/facets")
    async def api_facets():
        """Top values and counts for src, tool, agent, rule and severity in the time window."""
        since, until, _ = window()
        return jsonify(await app.store.facets(since, until))

    # ---- widget layout and preferences, stored in the database
    @app.route("/api/layout", methods=["GET", "PUT", "DELETE"])
    async def api_layout():
        """Read, replace or reset the widget layout.

        ``PUT`` takes a JSON list of ``{widget, w, h, pos, collapsed}``: ``w`` is the grid
        columns spanned (1 to 12), ``h`` the body height in pixels (60 to 4000), ``pos`` the
        order. Out-of-range values are clamped. ``DELETE`` clears every saved widget.
        """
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

    @app.route("/api/prefs", methods=["GET", "PUT"])
    async def api_prefs():
        """Read or update UI preferences. The only preference is ``theme``: ``dark``, ``light`` or ``system``."""
        if request.method == "PUT":
            body = await request.get_json(silent=True) or {}
            if body.get("theme") not in THEMES:
                return Response(f"theme must be one of {', '.join(THEMES)}", status=400)
            await app.store.set_pref("theme", body["theme"])
        return jsonify({"theme": await app.store.get_pref("theme") or "system"})

    # ---- the service itself
    @app.route("/api/service", methods=["GET", "POST"])
    async def api_service():
        """Report on, stop or restart this server.

        ``GET`` returns pid, version, uptime, database path and size, and event count.
        ``POST`` with ``{"action": "stop"}`` or ``{"action": "restart"}`` answers first,
        then ends the server loop 0.3 s later. A restart re-executes the same command
        (same pid, same port), so the pid file stays valid. A stop is final: start it
        again from a terminal with ``bentham start``.
        """
        if request.method == "POST":
            action = ((await request.get_json(silent=True)) or {}).get("action")
            if action not in ("stop", "restart"):
                return Response("action must be stop or restart", status=400)
            app.restart = action == "restart"
            asyncio.get_running_loop().call_later(0.3, app.stop_event.set)
            return jsonify({"ok": True, "action": action})
        db = db_path()
        return jsonify({"pid": os.getpid(), "version": __version__, "uptime_s": int(time.time() - app.started), "db": str(db), "db_bytes": db.stat().st_size if db.exists() else 0, "events": await app.store.count()})

    # ---- documentation: one source, two renderings (terminal and browser), cached (see bentham.docs)
    def cached(body: str, mimetype: str, section: str | None):
        """Answer with ``body``, an ``ETag`` and ``Cache-Control: no-cache``; a matching ``If-None-Match`` gets an empty ``304``."""
        tag = docs.etag(section)
        if request.headers.get("If-None-Match") == tag:
            return Response(status=304, headers={"ETag": tag})
        return Response(body, mimetype=mimetype, headers={"ETag": tag, "Cache-Control": "no-cache"})

    @app.route("/api/docs")
    async def api_docs():
        """Return the documentation as Markdown (default) or an HTML fragment (``?format=html``); ``?section=`` picks one section (see :func:`bentham.docs.sections`). Cached; sends an ``ETag``."""
        section = request.args.get("section")
        try:
            if request.args.get("format") == "html":
                return cached((await asyncio.to_thread(docs.html, section))[0], "text/html", section)
            return cached(await asyncio.to_thread(docs.build, section), "text/markdown; charset=utf-8", section)
        except KeyError:
            return Response(f"no such section; choose from: {', '.join(docs.sections())}", status=404)

    @app.route("/help")
    async def help_index():
        """Redirect to the first documentation section."""
        return redirect(f"/help/{docs.sections()[0]}")

    @app.route("/help/<section>")
    async def help_page(section):
        """One documentation section as a styled page with a sidebar of all sections. One section per page keeps pages small; cached with an ``ETag``."""
        try:
            return cached(await asyncio.to_thread(docs.page, section), "text/html", section)
        except KeyError:
            return Response("no such section", status=404)

    # ---- static files: only the front end, only .html/.js/.css
    # ---- rules: the built-in catalog and the user's own
    @app.route("/api/rules", methods=["GET", "POST"])
    async def api_rules():
        """List the rules, or create a custom one.

        GET returns ``{builtin, custom, hits, days}``: the built-in catalog (see :func:`bentham.rules.catalog`),
        the custom rules, and how often each alert rule fired in the last 7 days (``hits[rule] = {count, last}``).
        POST takes a rule (see :func:`bentham.rules.clean_rule`) and returns it with its ``id`` (201), or 400 with
        ``{"error"}`` when it is invalid or its name is taken.
        """
        if request.method == "GET":
            since = int(time.time() * 1000) - 7 * 86_400_000
            return jsonify({"builtin": rules.catalog(), "custom": await app.store.rules_list(), "hits": await app.store.rule_hits(since), "days": 7})
        try:
            return jsonify(await app.store.rule_add(await request.get_json(silent=True) or {})), 201
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.route("/api/rules/<int:rid>", methods=["PUT", "DELETE"])
    async def api_rule(rid):
        """Replace (PUT) or delete (DELETE) one custom rule. 404 if the id is unknown, 400 if the new fields are invalid."""
        if request.method == "DELETE":
            return (jsonify({}), 200) if await app.store.rule_delete(rid) else (jsonify({"error": "no such rule"}), 404)
        try:
            r = await app.store.rule_update(rid, await request.get_json(silent=True) or {})
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return (jsonify(r), 200) if r else (jsonify({"error": "no such rule"}), 404)

    @app.route("/api/rules/try", methods=["POST"])
    async def api_rule_try():
        """Try a rule without saving it. Body: ``{"rule": {...}, "sample": {"tool", "command", "file_path"}}`` (sample optional).
        Returns the sample verdict and how many of the last 5000 tool calls the rule would have matched, with examples."""
        b = await request.get_json(silent=True) or {}
        try:
            return jsonify(await app.store.rule_try(b.get("rule") or {}, b.get("sample")))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    # ---- pages
    @app.route("/explore")
    async def explore():
        """The search and charts page."""
        return await send_from_directory(STATIC, "explore.html")

    @app.route("/rules")
    async def rules_page():
        """The security rules page."""
        return await send_from_directory(STATIC, "rules.html")

    @app.route("/panels.json")
    async def panels():
        """List the panel modules the dashboard should load (files in ``static/panels`` not starting with ``_``)."""
        return jsonify(sorted(p.name for p in (STATIC / "panels").glob("*.js") if not p.name.startswith("_")))

    @app.route("/")
    async def index():
        """The dashboard."""
        return await send_from_directory(STATIC, "index.html")

    @app.route("/<path:rel>")
    async def static(rel):
        """Serve a front-end file. Anything but ``.html``, ``.js`` or ``.css`` is a 404, so the database can never be fetched."""
        if Path(rel).suffix not in ALLOWED:
            return Response(status=404)
        return await send_from_directory(STATIC, rel)

    return app


async def _spool_loop(s: Store):
    """Drain the hook spool into the database every 250 ms, forever; a failure is printed and retried."""
    while True:
        await asyncio.sleep(0.25)
        try:
            await s.drain_spool()
        except Exception as e:  # keep draining; surface the failure as an event
            await asyncio.sleep(2)
            print("spool drain failed:", e, flush=True)
