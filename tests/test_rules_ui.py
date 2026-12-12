"""Custom alert rules (matching, storage, live alerting, HTTP API) and the search and rules pages."""
import pytest

from bentham import rules
from bentham.app import create_app
from bentham.store import Store

H = {"X-Bentham": "1"}


def R(**kw):
    return rules.clean_rule({"name": "r", "kind": "file", "pattern": "*.env", "match": "glob", **kw})


def call(tool, **inp):
    return {"tool": tool, "input": inp}


def test_file_rule_scope_and_glob():
    r = R()
    assert rules.evaluate(r, call("Edit", file_path="/a/prod.env")) == "/a/prod.env"
    assert rules.evaluate(r, call("Read", file_path="/a/prod.env")) is None  # edits only by default
    assert rules.evaluate(r, call("Edit", file_path="/a/prod.envx")) is None
    wide = R(scope="any")
    assert rules.evaluate(wide, call("Read", file_path="/a/prod.env"))
    assert rules.evaluate(wide, call("Bash", command="cat /a/prod.env | head")) == "/a/prod.env"
    assert rules.evaluate({**wide, "enabled": 0}, call("Edit", file_path="/a/prod.env")) is None


def test_command_rule_contains_and_regex():
    c = rules.clean_rule({"name": "c", "kind": "command", "pattern": "git push"})
    assert rules.evaluate(c, call("Bash", command="git push --force")) and not rules.evaluate(c, call("Bash", command="git pull"))
    assert not rules.evaluate(c, call("Edit", file_path="git push"))  # a command rule only reads commands
    x = rules.clean_rule({"name": "x", "kind": "command", "match": "regex", "pattern": r"rm\s+-rf\s+/(\s|$)"})
    assert rules.evaluate(x, call("Bash", command="rm -rf /")) and not rules.evaluate(x, call("Bash", command="rm -rf /tmp/x"))


@pytest.mark.parametrize("d,msg", [
    ({"name": "", "kind": "file", "pattern": "x"}, "name"),
    ({"name": "a", "kind": "web", "pattern": "x"}, "kind"),
    ({"name": "a", "kind": "file", "pattern": ""}, "pattern"),
    ({"name": "a", "kind": "command", "match": "glob", "pattern": "x"}, "match"),
    ({"name": "a", "kind": "command", "match": "regex", "pattern": "("}, "compile"),
    ({"name": "a", "kind": "file", "pattern": "x", "severity": "dire"}, "severity"),
])
def test_bad_rules_are_refused(d, msg):
    with pytest.raises(ValueError, match=msg):
        rules.clean_rule(d)


@pytest.fixture
async def client(tmp_path):
    app = create_app(await Store(tmp_path / "r.db").open(), run_collectors=False)
    async with app.test_app():
        yield app, app.test_client()


async def test_custom_rule_fires_live_once_and_can_be_switched_off(client):
    app, c = client
    r = await (await c.post("/api/rules", json={"name": "no env", "kind": "file", "match": "glob", "pattern": "*.env"}, headers=H)).get_json()
    ev = {"src": "hook", "kind": "PreToolUse", "tool": "Edit", "tool_use_id": "t1", "cwd": "/p", "input": {"file_path": "/p/prod.env"}}
    await app.store.add(dict(ev))
    await app.store.add({**ev, "src": "transcript", "kind": "tool_use"})  # same call seen by the transcript: still one alert
    hits = await app.store.rule_hits(0)
    assert hits["custom:no env"]["count"] == 1
    await c.put(f"/api/rules/{r['id']}", json={**r, "enabled": False}, headers=H)
    await app.store.add({**ev, "tool_use_id": "t2"})
    assert (await app.store.rule_hits(0))["custom:no env"]["count"] == 1  # off: nothing new


async def test_rules_api_crud_try_and_catalog(client):
    app, c = client
    assert (await c.post("/api/rules", json={"name": "a", "kind": "command", "pattern": "x"})).status_code == 403  # needs the header
    body = {"name": "a", "kind": "command", "pattern": "git push"}
    assert (await c.post("/api/rules", json=body, headers=H)).status_code == 201
    assert (await c.post("/api/rules", json=body, headers=H)).status_code == 400  # duplicate name
    assert (await c.post("/api/rules", json={**body, "name": "b", "kind": "nope"}, headers=H)).status_code == 400
    await app.store.add({"src": "hook", "kind": "PreToolUse", "tool": "Bash", "tool_use_id": "z", "cwd": "/p", "input": {"command": "git push origin main"}})
    t = await (await c.post("/api/rules/try", json={"rule": body, "sample": {"command": "git push -f"}}, headers=H)).get_json()
    assert t["sample"] is True and t["matches"] == 1 and t["examples"][0]["subject"].startswith("git push")
    data = await (await c.get("/api/rules")).get_json()
    assert len(data["custom"]) == 1 and {b["rule"] for b in data["builtin"]} >= {"sensitive-path", "risky-command", "self-tamper"}
    assert any(b["patterns"] for b in data["builtin"])
    rid = data["custom"][0]["id"]
    assert (await c.delete(f"/api/rules/{rid}", headers=H)).status_code == 200
    assert (await c.delete(f"/api/rules/{rid}", headers=H)).status_code == 404
    assert (await c.put("/api/rules/99", json=body, headers=H)).status_code == 404


async def test_rules_survive_restart(tmp_path):
    s = await Store(tmp_path / "p.db").open()
    await s.rule_add({"name": "keep", "kind": "command", "pattern": "x"})
    await s.close()
    s2 = await Store(tmp_path / "p.db").open()
    assert [r["name"] for r in s2.ctx["custom"]] == ["keep"]  # loaded on open, live without any call
    await s2.close()


async def test_pages_are_served(client):
    app, c = client
    for path, word in (("/explore", "Bentham: search"), ("/rules", "Bentham: rules"), ("/explore.js", "explore"), ("/rules.js", "rules")):
        r = await c.get(path)
        assert r.status_code == 200 and word in (await r.get_data(as_text=True)), path
    assert "Bentham</h1>" in (await (await c.get("/")).get_data(as_text=True))
