"""Config, request guard, preferences, service control and the documentation cache."""
import os
import subprocess
import sys

import pytest

from bentham import config, docs
from bentham.app import create_app
from bentham.store import Store

H = {"X-Bentham": "1"}


# ---------------------------------------------------------------- config
def test_precedence_flag_env_file_default(tmp_path, monkeypatch):
    monkeypatch.delenv("BENTHAM_HOME")
    cf = tmp_path / "c.toml"
    cf.write_text('[server]\nport = 9100\n[storage]\ndb = "/from/file.db"\n')
    monkeypatch.setenv("BENTHAM_CONFIG", str(cf))
    r = config.resolve()
    assert r["server.port"] == (9100, "file") and r["storage.db"] == ("/from/file.db", "file")
    assert r["storage.spool"][1] == "derived"
    monkeypatch.setenv("BENTHAM_PORT", "9200")
    assert config.resolve()["server.port"] == (9200, "env")
    monkeypatch.setenv("BENTHAM_FLAGS", "BENTHAM_PORT")  # what cli.apply_flags records for --port
    assert config.resolve()["server.port"] == (9200, "flag")
    monkeypatch.delenv("BENTHAM_PORT")
    cf.unlink()
    assert config.resolve()["server.port"] == (7777, "default")


@pytest.mark.parametrize("body,msg", [('[server]\nprot = 1\n', "unknown option"), ('[server]\nport = "x"\n', "must be int"), ("[[[", ".")])
def test_bad_config_is_an_error(tmp_path, monkeypatch, body, msg):
    cf = tmp_path / "c.toml"
    cf.write_text(body)
    monkeypatch.setenv("BENTHAM_CONFIG", str(cf))
    with pytest.raises(ValueError, match=msg):
        config.resolve()


def test_setup_template_is_valid_toml_that_round_trips(tmp_path, monkeypatch):
    monkeypatch.setenv("BENTHAM_DB", str(tmp_path / "chosen.db"))
    t = config.template()
    assert "chosen.db" in t and "# port = 7777" in t  # chosen value written; default left commented
    cf = tmp_path / "saved.toml"
    cf.write_text(t)
    monkeypatch.delenv("BENTHAM_DB")
    monkeypatch.setenv("BENTHAM_CONFIG", str(cf))
    assert config.resolve()["storage.db"] == (str(tmp_path / "chosen.db"), "file")  # a saved template reproduces the config


def test_cli_db_flag_and_setup(tmp_path):
    env = {**os.environ, "BENTHAM_HOME": str(tmp_path / "h")}
    out = subprocess.run([sys.executable, "-m", "bentham", "--db", str(tmp_path / "x.db"), "setup"], capture_output=True, text=True, env=env, check=True).stdout
    assert f'db = "{tmp_path / "x.db"}"' in out and "now: flag" in out
    out = subprocess.run([sys.executable, "-m", "bentham", "setup", "--db", str(tmp_path / "y.db")], capture_output=True, text=True, env=env, check=True).stdout
    assert "y.db" in out  # the flag also works after the command
    bad = tmp_path / "bad.toml"
    bad.write_text("[server]\nnope = 1\n")
    r = subprocess.run([sys.executable, "-m", "bentham", "--config", str(bad), "setup"], capture_output=True, text=True, env=env)
    assert r.returncode != 0 and "unknown option" in r.stderr and "Traceback" not in r.stderr


# ---------------------------------------------------------------- app
@pytest.fixture
async def client(tmp_path):
    app = create_app(await Store(tmp_path / "a.db").open(), run_collectors=False)
    async with app.test_app():
        yield app, app.test_client()


async def test_guard_blocks_foreign_host_and_cross_site_writes(client):
    app, c = client
    assert (await c.get("/api/prefs", headers={"Host": "evil.example"})).status_code == 403  # DNS rebinding
    assert (await c.put("/api/prefs", json={"theme": "dark"})).status_code == 403  # no X-Bentham header
    assert (await c.put("/api/prefs", json={"theme": "dark"}, headers={**H, "Origin": "http://evil.example"})).status_code == 403
    assert (await c.put("/api/prefs", json={"theme": "dark"}, headers={**H, "Origin": "http://localhost"})).status_code == 200
    assert (await c.post("/v1/logs", json={"x": 1})).status_code == 200  # OTLP needs no header
    assert (await c.get("/api/service", headers={"Host": "127.0.0.1:7777"})).status_code == 200


async def test_prefs_validate_and_persist(client):
    app, c = client
    assert (await (await c.get("/api/prefs")).get_json())["theme"] == "system"
    assert (await c.put("/api/prefs", json={"theme": "neon"}, headers=H)).status_code == 400
    assert (await (await c.put("/api/prefs", json={"theme": "light"}, headers=H)).get_json())["theme"] == "light"
    assert await app.store.get_pref("theme") == "light"


async def test_service_stop_and_restart_flags(client):
    app, c = client
    info = await (await c.get("/api/service")).get_json()
    assert info["pid"] == os.getpid() and info["version"]
    assert (await c.post("/api/service", json={"action": "explode"}, headers=H)).status_code == 400
    assert not app.stop_event.is_set()
    assert (await c.post("/api/service", json={"action": "restart"}, headers=H)).status_code == 200
    assert app.restart is True
    await __import__("asyncio").wait_for(app.stop_event.wait(), 2)  # the loop is told to end


# ---------------------------------------------------------------- docs
def test_docs_sections_and_sources():
    s = docs.sections()
    assert {"overview", "configuration", "configuration-reference", "python", "javascript"} <= set(s)
    py, js = docs.build("python"), docs.build("javascript")
    assert "create_app" in py and "`GET /api/service`" in py or "POST" in py  # docstrings and routes
    assert "api(path" in js and "LayoutItem" in js  # JSDoc
    assert "BENTHAM_DB" in docs.build("configuration-reference")
    for name in ("BENTHAM_DB", "--db", "bentham setup"):
        assert name in docs.build()  # the config story reaches the printed docs
    with pytest.raises(KeyError):
        docs.build("nope")


def test_docs_are_cached_and_rebuild_on_change(tmp_path, monkeypatch):
    import shutil
    bundle = tmp_path / "docs"  # a private copy: QA runs this on several Pythons at once, and they must not touch one shared file
    shutil.copytree(docs.BUNDLE, bundle, ignore=shutil.ignore_patterns(".env", ".bower"))
    monkeypatch.setattr(docs, "BUNDLE", bundle)
    monkeypatch.setattr(docs, "_cache", {**docs._cache, "sig": None, "checked": 0.0, "parts": {}, "html": {}, "pages": {}})
    a = docs.build()
    assert docs.build() is a and docs.page("overview") is docs.page("overview")  # same object: no rebuild, no re-render
    tag = docs.etag()
    page = bundle / "overview.md"
    old = page.stat().st_mtime_ns
    os.utime(page, ns=(old + 10**9, old + 10**9))
    docs._cache["checked"] = 0  # skip the 1 s throttle
    assert docs.etag() != tag
    docs._cache["checked"] = 0
    assert docs.build() is not a  # rebuilt after the change


async def test_help_routes_and_etag(client):
    app, c = client
    r = await c.get("/help", follow_redirects=False)
    assert r.status_code in (301, 302, 307, 308) and "/help/" in r.headers["Location"]
    r = await c.get("/help/overview")
    assert r.status_code == 200 and "<nav class=helptoc>" in (await r.get_data(as_text=True))
    tag = r.headers["ETag"]
    assert (await c.get("/help/overview", headers={"If-None-Match": tag})).status_code == 304
    assert (await c.get("/help/nope")).status_code == 404
    md = await c.get("/api/docs?section=configuration")
    assert md.status_code == 200 and "BENTHAM_CONFIG" in (await md.get_data(as_text=True))
    assert "<h1" in (await (await c.get("/api/docs?format=html&section=cli")).get_data(as_text=True))


def test_docs_cli_prints_the_same_text():
    env = {**os.environ}
    listing = subprocess.run([sys.executable, "-m", "bentham", "--docs", "list"], capture_output=True, text=True, env=env, check=True).stdout.split()
    assert "python" in listing and "javascript" in listing
    out = subprocess.run([sys.executable, "-m", "bentham", "--docs", "configuration"], capture_output=True, text=True, env=env, check=True).stdout
    assert out.strip() == docs.build("configuration").strip()


def test_every_public_python_name_has_a_docstring():
    import ast
    from pathlib import Path
    missing = []

    def walk(f, body, q=""):
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not n.name.startswith("_") and not ast.get_docstring(n) and not q.count("."):  # top level and methods
                    missing.append(f.name + ":" + q + n.name)
                if isinstance(n, ast.ClassDef):
                    walk(f, n.body, q + n.name + ".")

    for f in Path(docs.__file__).parent.rglob("*.py"):
        walk(f, ast.parse(f.read_text()).body)
    assert not missing, missing


def test_site_nav_lists_every_page():
    import re
    from pathlib import Path
    nav = set(re.findall(r":\s+(\S+)\.md\s*$", (Path(docs.__file__).parents[2] / "mkdocs.yml").read_text(), re.M)) - {"index"}
    assert nav == set(docs.sections()), nav ^ set(docs.sections())  # a page missing from mkdocs.yml is on the site's disk but in no menu


def test_sphinx_roles_become_plain_code():
    assert docs.fmt_doc("See :func:`bentham.cli.main` and :data:`~x.OPTIONS`.") .strip() == "See `bentham.cli.main` and `x.OPTIONS`."


def _bentham(tmp_path, *args, port=None, **env):
    e = {**os.environ, "BENTHAM_HOME": str(tmp_path / "h"), "HOME": str(tmp_path), **env}
    e.pop("BENTHAM_DB", None)
    if port:
        e["BENTHAM_PORT"] = str(port)
    return subprocess.run([sys.executable, "-m", "bentham", "--settings", str(tmp_path / "s.json"), *args], capture_output=True, text=True, env=e, timeout=60, check=False)


def test_start_on_a_busy_port_fails_plainly_and_leaves_nothing_running(tmp_path):
    import socket
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        r = _bentham(tmp_path, "start", port=port)
    assert r.returncode != 0 and "not available" in r.stderr and f"--port {port + 1}" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr
    assert "stopped" in _bentham(tmp_path, "status", port=port).stdout  # no half-started server, no stale pid file


def test_start_stop_and_enable_twice(tmp_path):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    try:
        up = _bentham(tmp_path, "up", port=port)
        assert up.returncode == 0 and "started pid" in up.stdout, up.stdout + up.stderr
        assert "no event yet" in _bentham(tmp_path, "status", port=port).stdout  # tells a new user what to do next
        chk = _bentham(tmp_path, "check", port=port)
        assert chk.returncode == 0 and "event reached the database" in chk.stdout, chk.stdout + chk.stderr
        assert "no event yet" in _bentham(tmp_path, "status", port=port).stdout  # a test event is not Claude Code reporting
        again = _bentham(tmp_path, "up", port=port)
        assert "already enabled" in again.stdout and "backup" not in again.stdout and "already running" in again.stdout
        assert len(list(tmp_path.glob("s.json.bak*"))) == 0  # nothing changed, so nothing to back up (and the first enable had no file to save)
    finally:
        _bentham(tmp_path, "down", port=port)
    assert "stopped" in _bentham(tmp_path, "status", port=port).stdout


def test_check_says_what_to_do_when_the_chain_is_broken(tmp_path):
    r = _bentham(tmp_path, "check", port=47001)  # nothing enabled, nothing running
    assert r.returncode != 0 and "FAIL" in r.stdout and "bentham enable" in r.stderr, r.stdout + r.stderr


def test_page_links_work_in_help_and_on_the_site():
    html, _ = docs.render_html("See [security](security.md#x) and [web](https://x.example/a.md).")
    assert 'href="/help/security#x"' in html and 'href="https://x.example/a.md"' in html  # only bare page names are rewritten
    for slug in docs.sections():  # every page link in the pages themselves points at a real page
        import re
        for target in re.findall(r"\]\(([a-z][a-z0-9-]*)\.md", docs.build(slug)):
            assert target in docs.sections(), (slug, target)
