import json
import os
import subprocess
from pathlib import Path

import pytest

from bentham import redact, rules, search
from bentham.app import create_app



def test_safe_input_drops_bodies():
    assert redact.safe_input({"file_path": "/a", "content": "SECRET BODY"}) == {"file_path": "/a"}


def test_search_parse():
    p = search.parse("tool:Bash severity:high since:1h rm -rf", now_ms=10_000_000)
    assert (p["tool"], p["severity"], p["since"]) == ("Bash", "high", 10_000_000 - 3_600_000)
    assert p["q"] == '"rm"* "-rf"*' or p["q"] == '"rm"* "rf"*' or p["q"].startswith('"rm"*')
    assert search.parse("ok:true")["ok"] == 1 and search.parse('"unbalanced')["q"]


def test_rules_fire():
    ctx = rules.new_ctx()
    ev = {"src": "hook", "kind": "PreToolUse", "tool": "Bash", "tool_use_id": "x", "cwd": "/p", "input": {"command": "sudo rm -rf /tmp/x; cat ~/.ssh/id_rsa"}}
    names = {(h["rule"], h["severity"]) for h in rules.check(ev, ctx)}
    assert ("risky-command", "high") in names and ("sensitive-path", "medium") in names
    assert rules.check(ev, ctx) == []  # same tool_use_id is not alerted twice


async def test_store_add_search_alert(store):
    n = await store.add({"src": "hook", "kind": "PreToolUse", "tool": "Bash", "tool_use_id": "u1", "input": {"command": "git push origin main"}})
    await store.add({"src": "proc", "kind": "start", "pid": 7, "cmd": "sleep 5"})
    alerts = await store.search(search.parse("src:alert"))
    assert alerts and alerts[0]["ref"] == n and alerts[0]["rule"] == "risky-command"
    assert [r["n"] for r in await store.search(search.parse("push"))][-1] == n
    assert (await store.get(n))["input"]["command"] == "git push origin main"
    assert (await store.facets(0, 2**62))["src"]


async def test_layout_roundtrip_and_clamp(store):
    await store.save_layout([{"widget": "Tools", "w": 99, "h": 5, "collapsed": True}, {"widget": "Files", "w": 2, "h": 300}])
    got = {r["widget"]: r for r in await store.layout()}
    assert got["Tools"]["w"] == 12 and got["Tools"]["h"] == 60 and got["Tools"]["collapsed"] == 1 and got["Files"]["h"] == 300
    await store.reset_layout()
    assert await store.layout() == []


async def test_spool_drain_and_partial_line(store, tmp_path):
    sp = tmp_path / "spool.jsonl"
    sp.write_text(json.dumps({"src": "hook", "kind": "PostToolUse", "tool": "Read", "ok": False}) + "\n" + '{"src": "ho')
    assert await store.drain_spool(sp) == 1
    assert await store.drain_spool(sp) == 0  # partial line waits
    with open(sp, "a") as f:
        f.write('ok", "tool": "Edit"}\n')
    assert await store.drain_spool(sp) == 1
    assert {r["tool"] for r in await store.search(search.parse(""))} >= {"Read", "Edit"}


async def test_hook_to_database(store, tmp_path):
    """The real install path: enable copies the hook, a run appends to the spool, the server drains it."""
    from bentham import cli
    cli.install_hook()
    env = {**os.environ, "BENTHAM_SPOOL": str(tmp_path / "s.jsonl")}
    h = {"hook_event_name": "PreToolUse", "session_id": "s", "cwd": "/p", "tool_name": "Write", "tool_use_id": "t9", "tool_input": {"file_path": "/p/a", "content": "BODY", "note": "--token hunter2"}}
    subprocess.run(cli.hook_command(), shell=True, input=json.dumps(h), text=True, env=env, check=True)
    subprocess.run(cli.hook_command(), shell=True, input="not json", text=True, env=env, check=True)  # garbage in: still exit 0
    from bentham import config
    assert await store.drain_spool(config.spool_path()) == 1  # enable bakes BENTHAM_SPOOL into the command, so it wins over the process env
    ev = await store.get(1)
    assert ev["tool"] == "Write" and "content" not in ev["input"] and "hunter2" not in json.dumps(ev)


async def test_http_api(tmp_path):
    from bentham.store import Store
    app = create_app(await Store(tmp_path / "a.db").open(), run_collectors=False)
    c = app.test_client()
    async with app.app_context():
        await app.store.add({"src": "hook", "kind": "PreToolUse", "tool": "Bash", "tool_use_id": "z", "input": {"command": "ls"}})
    H = {"X-Bentham": "1"}
    r = await c.put("/api/layout", json=[{"widget": "Tools", "w": 2, "h": 400}], headers=H)
    assert r.status_code == 200 and (await r.get_json())[0]["h"] == 400
    assert (await c.put("/api/layout", json={"bad": 1}, headers=H)).status_code == 400
    assert (await (await c.get("/api/search?q=tool:Bash")).get_json())["rows"][0]["tool"] == "Bash"
    assert (await c.get("/event/1")).status_code == 200 and (await c.get("/event/99")).status_code == 404
    assert (await c.get("/export?format=csv")).status_code == 200
    assert (await c.get("/api/timeseries?since=1h")).status_code == 200
    assert (await c.post("/v1/logs", json={"x": 1})).status_code == 200
    assert (await c.get("/monitor.db")).status_code == 404 and (await c.get("/..%2fsecret.js")).status_code == 404
    assert (await c.get("/panels.json")).status_code == 200 and (await c.get("/")).status_code == 200
    await app.store.close()
