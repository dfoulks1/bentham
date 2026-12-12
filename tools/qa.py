#!/usr/bin/env python3
"""QA: every check this repository asks for before a release. Run it from anywhere; it needs uv.

    tools/qa.py                      every check, all in parallel
    tools/qa.py -rm                  only ruff and mypy (a flag per check, in short or long form; none given means all)
    tools/qa.py -l                   lint: ruff and mypy
    tools/qa.py -t -P 3.12           the tests on one Python
    tools/qa.py -q                   quick: lint, version, lock, js and the tests on 3.12 only
    tools/qa.py -rf                  ruff with --fix (the only thing that writes to the tree)
    tools/qa.py -v                   show every check's output, not only a failure's
    tools/qa.py -L                   every check and its short flag

Nothing here writes to the working tree except --fix. Scratch work (builds, virtualenvs) goes to a temp folder or to .venv-qa/.
The checks that touch the network are the ones that fetch tools (uv, uvx) and, for Pythons you lack, a Python download.
It never publishes and never touches your ~/.claude or your real Bentham home.
"""
import argparse
import concurrent.futures as cf
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALL_PYTHONS = ["3.10", "3.11", "3.12", "3.13", "3.14"]
CHECKS = {  # name: what it asks
    "version": "pyproject.toml, bentham.__version__, uv.lock and the CHANGELOG agree",
    "lock": "uv.lock matches pyproject.toml",
    "wheel": "the wheel and sdist hold the SQL, the dashboard files, the docs bundle and the hook, and hold no secrets, tests or scratch",
    "js": "every dashboard script parses (node --check), and the pages reference only files that exist",
    "site": "docs/ is the committed build of the documentation (tools/site.py), with no mkdocs warnings",
    "docs": "the documentation bundle lints clean and every section builds and is not empty",
    "ruff": "ruff check",
    "mypy": "mypy over src/bentham",
    "tests": "pytest on each Python",
}
SHORT = {"version": "n", "lock": "k", "wheel": "w", "js": "j", "site": "s", "docs": "d", "ruff": "r", "mypy": "m", "tests": "t"}
UV = threading.Lock()  # uv runs racing on its shared cache leave half-installed environments: one uv at a time
ENVS = ROOT / ".venv-qa"  # one virtualenv per Python, kept between runs; the tests run from it with no uv, so they run in parallel
STUBS = ["mypy", "types-Markdown"]


def run(cmd, timeout=600, **kw):
    """(returncode, merged output). Never raises on a failing or hanging command."""
    try:
        p = subprocess.run(cmd, cwd=kw.pop("cwd", ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False, timeout=timeout, **kw)
    except subprocess.TimeoutExpired as e:
        return 124, f"timed out after {timeout}s: {' '.join(map(str, cmd))}\n{(e.stdout or '')[-400:]}"
    return p.returncode, p.stdout


def uv(cmd, **kw):
    """run() for a command that starts uv: one at a time."""
    with UV:
        return run(cmd, **kw)


def env_python(v: str, extra=(), project=True) -> str:
    """The interpreter of this repository's QA environment for Python v: the project (editable) with its test extra, plus `extra`.
    Made and updated under the uv lock; fast when nothing changed."""
    path = ENVS / f"py{v}{'' if project else '-tools'}"
    py = str(path / "bin" / "python")
    steps = [["uv", "venv", "-q", "--allow-existing", "--python", v, str(path)]]
    steps.append(["uv", "pip", "install", "-q", "--python", py, *(["-e", ".[test]"] if project else []), *extra])
    with UV:
        for cmd in steps:
            rc, out = run(cmd)
            if rc:
                raise RuntimeError(f"could not make the Python {v} environment: {out.strip()[-400:]}")
    return py


def project_version() -> str:
    m = re.search(r'^version = "(.*)"', (ROOT / "pyproject.toml").read_text(), re.MULTILINE)
    return m.group(1) if m else "?"


# ---------------------------------------------------------------- checks
def check_version(_a):
    v, bad = project_version(), []
    m = re.search(r'^__version__ = "(.*?)"', (ROOT / "src/bentham/__init__.py").read_text(), re.MULTILINE)
    if not m or m.group(1) != v:
        bad.append(f"__version__ in src/bentham/__init__.py is {m and m.group(1)}, pyproject.toml says {v}")
    m = re.search(r'name = "bentham"\nversion = "(.*?)"', (ROOT / "uv.lock").read_text())
    if not m or m.group(1) != v:
        bad.append(f"uv.lock says {m and m.group(1)} | fix: uv lock")
    if not re.search(rf"^## {re.escape(v)}\b", (ROOT / "CHANGELOG.md").read_text(), re.MULTILINE):
        bad.append(f"CHANGELOG.md has no '## {v}' section")
    if not (ROOT / "LICENSE").exists():
        bad.append("LICENSE is missing")
    return (not bad), "\n".join(bad) or v


def check_lock(_a):
    rc, out = uv(["uv", "lock", "--check"])
    return rc == 0, out


REQUIRED = ["bentham/sql/schema.sql", "bentham/sql/queries.sql", "bentham/static/index.html", "bentham/static/explore.html", "bentham/static/rules.html", "bentham/static/inspect.html",
            "bentham/static/style.css", "bentham/static/app.js", "bentham/static/theme.js", "bentham/static/icons.js", "bentham/hook/hook.py", "bentham/redact.py", "bentham/paths.py", "bentham/collectors/strace.sh", "bentham/docs/index.md", "bentham/docs/overview.md", "bentham/docs/configuration.md"]
FORBIDDEN = re.compile(r"(^|/)(\.env|\.bower|\.venv|\.venv-qa|__pycache__|tests|tools|\.git)(/|$)|\.(db|db-wal|db-shm|pyc|jsonl)$|(^|/)\.env\.")


def build_into(d: str):
    return uv(["uv", "build", "-q", "--out-dir", d])


def check_wheel(_a):
    with tempfile.TemporaryDirectory() as d:
        rc, out = build_into(d)
        if rc:
            return False, "does not build\n" + out
        whl, sdist = next(Path(d).glob("*.whl")), next(Path(d).glob("*.tar.gz"))
        names = zipfile.ZipFile(whl).namelist()
        with tarfile.open(sdist) as t:
            snames = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
        z = zipfile.ZipFile(whl)
        entry = "".join(z.read(n).decode() for n in names if n.endswith("entry_points.txt"))
        meta = "".join(z.read(n).decode() for n in names if n.endswith("METADATA"))
    bad = [f"the wheel lacks {r}" for r in REQUIRED if r not in names]
    bad += [f"the wheel holds {n}" for n in names if FORBIDDEN.search(n)]
    bad += [f"the sdist holds {n}" for n in snames if re.search(r"(^|/)(\.env|\.bower|\.venv|\.venv-qa)(/|$)|\.(db|db-wal|db-shm|jsonl)$", n)]
    if "bentham = bentham.cli:main" not in entry:
        bad.append("the wheel has no `bentham` entry point")
    if "LICENSE" not in "".join(names) and "License-File" not in meta:
        bad.append("the wheel carries no license file")
    if not any(n.startswith("LICENSE") for n in snames):
        bad.append("the sdist carries no LICENSE")
    return (not bad), "\n".join(bad) or f"{whl.name}: {len(names)} files; {sdist.name}: {len(snames)} files"


def check_js(_a):
    node = shutil.which("node")
    if not node:
        return False, "node is not installed (only QA uses it; Bentham itself does not run on it)"
    static, bad = ROOT / "src/bentham/static", []
    with tempfile.TemporaryDirectory() as d:
        for f in sorted(static.rglob("*.js")):
            copy = Path(d, f.relative_to(static).as_posix().replace("/", "__")).with_suffix(".mjs")  # node checks .mjs as an ES module, so import/export parse
            copy.write_text(f.read_text())
            rc, out = run([node, "--check", str(copy)])
            if rc:
                bad.append(f"{f.relative_to(ROOT)}: {out.strip().splitlines()[-1] if out.strip() else 'failed'}")
    for page in static.glob("*.html"):
        for ref in re.findall(r'(?:src|href)="(/[^"#?]+)"', page.read_text()):
            if ref.startswith(("/api/", "/help", "/events", "/export", "/event/")) or ref in ("/", "/explore", "/rules"):
                continue
            if not (static / ref.lstrip("/")).exists():
                bad.append(f"{page.name} references {ref}, which does not exist")
    return (not bad), "\n".join(bad) or f"{len(list(static.rglob('*.js')))} scripts parse"


def same_tree(a: Path, b: Path) -> list:
    """What differs between two folders, leaving out the sitemap (it carries a date)."""
    d = filecmp.dircmp(a, b, ignore=[*filecmp.DEFAULT_IGNORES, "sitemap.xml", "sitemap.xml.gz"])
    out = [f"only in built: {x}" for x in d.left_only] + [f"only in docs/: {x}" for x in d.right_only]
    out += [f"differs: {x}" for x in filecmp.cmpfiles(a, b, d.common_files, shallow=False)[1]]
    for sub in d.common_dirs:
        out += [f"{sub}/{x}" for x in same_tree(a / sub, b / sub)]
    return out


def check_site(_a):
    with tempfile.TemporaryDirectory() as d:
        rc, out = uv([sys.executable, "tools/site.py", "-d", d])
        if rc:
            return False, out
        diff = same_tree(Path(d), ROOT / "docs")
    return (not diff), ("docs/ is stale | fix: tools/site.py, then commit docs/\n" + "\n".join(diff[:20])) if diff else "docs/ is the build of the documentation"


def check_docs(_a):
    bundle = ROOT / "src/bentham/docs"
    rc, out = uv(["uvx", "bowerbird-mcp", "lint", "-O", "json"], cwd=bundle)
    try:
        report = json.loads(out)
    except ValueError:
        return False, f"bowerbird lint gave no JSON (exit {rc}):\n{out[-400:]}"
    if not report.get("ok") or report.get("total"):
        return False, "the docs bundle has lint findings | fix: cd src/bentham/docs && uvx bowerbird-mcp lint; uvx bowerbird-mcp fix --apply\n" + out[-800:]
    py = env_python("3.12")
    code = ("from bentham import docs; s = docs.sections(); empty = [k for k in s if len(docs.build(k).strip()) < 40]; "
            "import sys; print(len(s), 'sections'); sys.exit('empty sections: %s' % empty if empty else 0)")
    rc, out = run([py, "-c", code])
    return rc == 0, out


def check_ruff(a):
    rc, out = uv(["uvx", "ruff", "check", ".", *(["--fix"] if a.fix else [])])
    return rc == 0, out


def check_mypy(_a):
    rc, out = run([env_python("3.12", STUBS), "-m", "mypy", "src/bentham"])
    return rc == 0, out


def check_tests(_a, v):
    rc, out = run([env_python(v), "-m", "pytest", "-q", "-p", "no:cacheprovider"], timeout=900)
    return rc == 0, out


# ---------------------------------------------------------------- driver
def main(argv=None):
    ap = argparse.ArgumentParser(description="Every check this repository asks for before a release.", epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, what in CHECKS.items():
        ap.add_argument(f"-{SHORT[name]}", f"--{name}", dest="picked", action="append_const", const=name, help=what)
    ap.add_argument("-l", "--lint", dest="picked", action="append_const", const="lint", help="ruff and mypy")
    ap.add_argument("-q", "--quick", action="store_true", help="lint, version, lock, js, and the tests on Python 3.12 only")
    ap.add_argument("-f", "--fix", action="store_true", help="ruff --fix (writes to the tree)")
    ap.add_argument("-P", "--pythons", nargs="+", metavar="X.Y", help=f"Pythons for the tests (default {' '.join(ALL_PYTHONS)}; the PYTHONS variable works too)")
    ap.add_argument("-J", "--jobs", type=int, default=os.cpu_count() or 4, help="checks at once (default: the number of CPUs)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show every check's output, not only a failure's")
    ap.add_argument("-L", "--list", action="store_true", help="list the checks and stop")
    a = ap.parse_args(argv)
    if a.list:
        print("\n".join(f"  -{SHORT[n]} --{n:<8} {w}" for n, w in CHECKS.items()))
        return 0
    pythons = a.pythons or os.environ.get("PYTHONS", "").split() or (["3.12"] if a.quick else ALL_PYTHONS)
    picked = {x for p in (a.picked or []) for x in (("ruff", "mypy") if p == "lint" else (p,))}
    if a.quick and not picked:
        picked = {"ruff", "mypy", "version", "lock", "js", "tests"}
    picked = picked or set(CHECKS)

    t0, done = time.time(), []  # [(name, ok, seconds, output)]
    fns = {"version": check_version, "lock": check_lock, "wheel": check_wheel, "js": check_js, "site": check_site, "docs": check_docs, "ruff": check_ruff, "mypy": check_mypy}
    with cf.ThreadPoolExecutor(max_workers=max(a.jobs, 1)) as pool:
        futs = []

        def submit(name, fn, *args):
            def timed():
                t = time.time()
                try:
                    ok, out = fn(*args)
                except Exception as e:  # noqa: BLE001 a crash in a check is a failure of that check, not of the run
                    ok, out = False, f"{type(e).__name__}: {e}"
                done.append((name, ok, time.time() - t, out))
                print(f"{'ok  ' if ok else 'FAIL'} {name:<14} {time.time() - t:5.1f}s" + (f"  {out.strip().splitlines()[-1][:90]}" if ok and out.strip() else ""), flush=True)
            futs.append(pool.submit(timed))

        print(f"QA {project_version()}: {', '.join(sorted(picked))}" + (f" (tests on {' '.join(pythons)})" if "tests" in picked else ""), flush=True)
        try:
            for n, fn in fns.items():
                if n in picked:
                    submit(n, fn, a)
            if "tests" in picked:
                for v in pythons:
                    submit(f"tests py{v}", check_tests, a, v)
            cf.wait(futs)
        except KeyboardInterrupt:
            pool.shutdown(wait=False, cancel_futures=True)
            print("\ninterrupted", file=sys.stderr)
            return 130
    bad = [r for r in done if not r[1]]
    for name, ok, _t, out in sorted(done):
        if (not ok or a.verbose) and out.strip():
            print(f"\n== {name}{'' if ok else ' FAILED'}\n{out.rstrip() if a.verbose else chr(10).join(out.rstrip().splitlines()[-40:])}")
    if bad:
        print(f"\nQA FAILED ({len(bad)} of {len(done)}): {', '.join(r[0] for r in sorted(bad))}  [{time.time() - t0:.0f}s]", file=sys.stderr)
        return 1
    print(f"\nQA ok ({project_version()}, {len(done)} checks, {time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
