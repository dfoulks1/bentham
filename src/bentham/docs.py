"""Build the documentation from its three sources, once, for every reader.

Sources
    1. The hand-written pages: Markdown files in ``bentham/docs/`` (an OKF bundle
       managed with bowerbird-mcp). Order is set by :data:`ORDER`.
    2. The Python reference: module, class and function docstrings, read with
       :mod:`ast` (nothing is imported, so documenting ``hook/hook.py`` cannot run it).
       Docstrings use Google style (``Args:``, ``Returns:``, ``Raises:``,
       ``Attributes:``, ``Example:``).
    3. The JavaScript reference: JSDoc blocks (``/** ... */``) in ``static/**/*.js``.
       Supported tags: ``@param``, ``@returns``, ``@type``, ``@typedef``,
       ``@property``, ``@example``, ``@see``.
    4. The configuration table, generated from :data:`bentham.config.OPTIONS`.

:func:`build` joins them into one Markdown string. The terminal (``bentham --docs``)
prints that string; the web UI turns the very same string into HTML with
:func:`render_page`. There is no second copy to keep in step.

Caching
    Building is the expensive part (parsing every module and rendering Markdown), so the
    result is kept in memory: the sections, the rendered HTML of each, and a content
    ``ETag``. :func:`warm` builds it all at server start. After that every call is a
    dictionary lookup. The cache re-checks the source files' modification times at most
    once a second and rebuilds only if one changed, so edits show up without a restart
    and an unchanged install never rebuilds. The web UI serves one section per page and
    answers ``If-None-Match`` with ``304``, so neither the server nor the browser
    handles the whole document at once.

Section names (see :func:`sections`) are the page file names without ``.md``, plus
``configuration-reference``, ``python`` and ``javascript``.
"""
import ast
import hashlib
import re
import threading
import time
from pathlib import Path

from . import config

PKG = Path(__file__).parent
BUNDLE = PKG / "docs"
STATIC = PKG / "static"
SKIP = {"index", "log", "BOWERBIRD"}  # bundle housekeeping, not documentation
ORDER = ["overview", "quickstart", "configuration", "cli", "web-ui", "events-and-search", "http-api", "security", "extending", "troubleshooting", "status"]
PY_MODULES = ["config", "cli", "app", "store", "search", "rules", "redact", "agents", "paths", "docs", "hook/hook", "collectors/__init__", "collectors/_tail", "collectors/procs", "collectors/net", "collectors/transcript", "collectors/kiro", "collectors/proxy"]
FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)


# ---------------------------------------------------------------- hand-written pages
def _pages() -> dict[str, str]:
    """Read the bundle's pages (frontmatter removed), keyed by slug, in :data:`ORDER` then alphabetical order."""
    found = {p.stem: FRONTMATTER.sub("", p.read_text()).strip() for p in sorted(BUNDLE.glob("*.md")) if p.stem not in SKIP}
    return {k: found[k] for k in sorted(found, key=lambda k: (ORDER.index(k) if k in ORDER else len(ORDER), k))}


# ---------------------------------------------------------------- docstring -> Markdown
_ENTRY = re.compile(r"^(\*{0,2}\w+)(?: \(([^)]*)\))?:\s*(.*)$")


def fmt_doc(doc: str | None) -> str:
    """Convert a Google-style docstring to Markdown.

    ``Args:``, ``Attributes:`` and ``Raises:`` entries become bullet lists, ``Returns:`` and
    ``Yields:`` become a bold lead-in, and ``Example:`` blocks become fenced code. Any other
    text is passed through unchanged, so plain Markdown in a docstring still works.

    Args:
        doc: The docstring after :func:`inspect.cleandoc`-style dedenting, or ``None``.

    Returns:
        Markdown text; the empty string for ``None``.
    """
    if not doc:
        return ""
    doc = re.sub(r":(?:func|class|data|mod|meth|attr|exc|obj):`~?([^`]+)`", r"`\1`", doc)  # Sphinx roles read as plain code
    out: list[str] = []
    mode, buf = None, []

    def flush():
        nonlocal mode, buf
        if mode in ("Args", "Arguments", "Attributes", "Raises"):
            items: list[str] = []
            base = None
            for ln in buf:
                if not ln.strip():
                    continue
                indent = len(ln) - len(ln.lstrip())
                base = indent if base is None else base
                m = _ENTRY.match(ln.strip())
                if m and indent <= base:
                    items.append(f"- `{m.group(1)}`" + (f" ({m.group(2)})" if m.group(2) else "") + (f": {m.group(3)}" if m.group(3) else ""))
                elif items:
                    items[-1] += " " + ln.strip()  # a wrapped description line
            out.append(f"**{mode}:**\n\n" + "\n".join(items) + "\n")
        elif mode in ("Returns", "Yields"):
            out.append(f"**{mode}:** " + " ".join(x.strip() for x in buf if x.strip()) + "\n")
        elif mode in ("Example", "Examples"):
            out.append("```\n" + "\n".join(x[4:] if x.startswith("    ") else x for x in buf).strip("\n") + "\n```\n")
        elif mode in ("Note", "Notes"):
            out.append("> " + " ".join(x.strip() for x in buf if x.strip()) + "\n")
        mode, buf = None, []

    for ln in doc.splitlines():
        m = re.match(r"^(Args|Arguments|Attributes|Raises|Returns|Yields|Example|Examples|Note|Notes):\s*(.*)$", ln)
        if m:
            flush()
            mode = m.group(1)
            buf = [m.group(2)] if m.group(2) else []
            continue
        if mode and ln and not ln.startswith(" ") and not re.match(r"^\s*$", ln):
            flush()  # a flush-left line ends the section
        if mode:
            buf.append(ln)
        else:
            out.append(ln)
    flush()
    return "\n".join(out).strip() + "\n"


# ---------------------------------------------------------------- Python reference
def _sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    a = node.args
    parts = []
    pos = a.posonlyargs + a.args
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    for arg, d in zip(pos, defaults, strict=True):
        s = arg.arg + (f": {ast.unparse(arg.annotation)}" if arg.annotation else "")
        parts.append(s + (f" = {ast.unparse(d)}" if d is not None else ""))
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    for arg, d in zip(a.kwonlyargs, a.kw_defaults, strict=True):
        s = arg.arg + (f": {ast.unparse(arg.annotation)}" if arg.annotation else "")
        parts.append(s + (f" = {ast.unparse(d)}" if d is not None else ""))
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    parts = [p for p in parts if not p.startswith(("self", "cls"))]
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"({', '.join(parts)}){ret}"


def _routes(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    out = []
    for d in node.decorator_list:
        if isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "route" and d.args and isinstance(d.args[0], ast.Constant):
            methods = next((ast.literal_eval(k.value) for k in d.keywords if k.arg == "methods"), ["GET"])
            out.append(f"`{'/'.join(methods)} {str(d.args[0].value)}`")
    return out


def _walk(body, qual, in_class, level, out):
    """Collect headings for the documented, non-private classes and functions in ``body`` (recursing into them)."""
    for n in body:
        if not isinstance(n, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        doc = ast.get_docstring(n)
        if n.name.startswith("_") or not doc:
            continue
        name = n.name if not qual else (f"{qual}.{n.name}" if in_class else f"{qual} › {n.name}")
        is_cls = isinstance(n, ast.ClassDef)
        kind = "class " if is_cls else ("async " if isinstance(n, ast.AsyncFunctionDef) else "")
        routes = [] if is_cls else _routes(n)
        out.append(f"{'#' * level} `{kind}{name}{'' if is_cls else _sig(n)}`\n\n" + (f"Route: {', '.join(routes)}\n\n" if routes else "") + fmt_doc(doc))
        _walk(n.body, name, is_cls, min(level + 1, 6), out)


def python_reference() -> str:
    """Render the docstrings of every module in :data:`PY_MODULES` as a Markdown reference.

    Returns:
        Markdown starting with ``# Python reference``. One ``##`` heading per module,
        then classes and functions with signatures, routes and their formatted docstrings.
        Names starting with ``_`` and anything without a docstring are left out.
    """
    out = ["# Python reference\n\nGenerated from the docstrings in `src/bentham`. Names starting with `_` are internal and not listed.\n"]
    for m in PY_MODULES:
        path = PKG / f"{m}.py"
        if not path.exists():
            continue
        tree = ast.parse(path.read_text())
        name = "bentham." + m.replace("/", ".").replace(".__init__", "") if not m.startswith("hook/") else "hook/hook.py (standalone script)"
        out.append(f"## `{name}`\n\n" + fmt_doc(ast.get_docstring(tree)))
        _walk(tree.body, "", False, 3, out)
    return "\n".join(out)


# ---------------------------------------------------------------- JavaScript reference
_JSDOC = re.compile(r"/\*\*(.*?)\*/", re.S)
_DECL = [
    re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*(\([^)]*\))"),
    re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(\([^)]*\))\s*=>"),
    re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(\w+)\s*=>"),
    re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\b()"),
    re.compile(r"^(?:async\s+)?(\w+)\s*(\([^)]*\))\s*\{"),
    re.compile(r"^(export default)\s*[{\[]()"),
]


def _jsdoc_md(block: str) -> str:
    """Convert the body of one JSDoc block to Markdown (see the module docstring for the tags handled)."""
    lines = [re.sub(r"^\s*\* ?", "", ln) for ln in block.strip("\n").splitlines()]
    text, params, ret, props, ex, mode = [], [], "", [], [], None
    for ln in lines:
        if ln.startswith("@param") or ln.startswith("@property") or ln.startswith("@prop "):
            m = re.match(r"@(?:param|property|prop)\s+(?:\{([^}]*)\}\s*)?(\[?[\w.]+\]?)\s*-?\s*(.*)", ln)
            if m:
                (params if ln.startswith("@param") else props).append(f"- `{m.group(2)}`" + (f" (`{m.group(1)}`)" if m.group(1) else "") + (f": {m.group(3)}" if m.group(3) else ""))
            mode = None
        elif ln.startswith("@return"):
            m = re.match(r"@returns?\s+(?:\{([^}]*)\}\s*)?(.*)", ln)
            ret = (f"`{m.group(1)}` " if m.group(1) else "") + m.group(2)
            mode = None
        elif ln.startswith("@example"):
            mode = "ex"
        elif ln.startswith("@typedef"):
            mode = None  # the name is the heading
        elif ln.startswith("@type"):
            tm = re.match(r"@type\s+\{([^}]*)\}", ln)
            text.append("Type: `" + (tm.group(1) if tm else "?") + "`")
            mode = None
        elif ln.startswith("@see"):
            text.append("See " + ln[4:].strip())
            mode = None
        elif mode == "ex":
            ex.append(ln)
        elif params and ln.strip() and not ln.startswith("@"):
            params[-1] += " " + ln.strip()  # continuation of the previous tag
        else:
            text.append(ln)
    out = "\n".join(text).strip()
    if params:
        out += "\n\n**Parameters:**\n\n" + "\n".join(params)
    if props:
        out += "\n\n**Properties:**\n\n" + "\n".join(props)
    if ret:
        out += f"\n\n**Returns:** {ret}"
    if ex:
        out += "\n\n```js\n" + "\n".join(ex).strip() + "\n```"
    return out.strip() + "\n"


def javascript_reference() -> str:
    """Render the JSDoc blocks of ``static/**/*.js`` as a Markdown reference (the JavaScript twin of :func:`python_reference`).

    A block is a ``/** ... */`` comment directly above a declaration. The heading is the
    declared name and parameter list, found from the declaration line (function, arrow
    function, const, or object method). A block that opens a file (``@file``) documents the file.

    Returns:
        Markdown starting with ``# JavaScript reference``, one ``##`` heading per file.
    """
    out = ["# JavaScript reference\n\nGenerated from the JSDoc comments in `src/bentham/static`. The same text is printed by `bentham --docs javascript` and shown on the Help page.\n"]
    files = sorted(STATIC.rglob("*.js"), key=lambda p: (p.name != "app.js", str(p)))
    for f in files:
        src = f.read_text()
        entries = []
        for m in _JSDOC.finditer(src):
            body = m.group(1)
            nxt = next((ln.strip() for ln in src[m.end():].split("\n")[1:] if ln.strip() and not ln.strip().startswith("/**")), "")  # the declaration below the block
            if "@file" in body:
                entries.insert(0, ("", _jsdoc_md(body.replace("@file", "").strip())))
                continue
            td = re.search(r"@typedef\s+(?:\{[^}]*\}\s*)?(\w+)", body)
            if td:
                entries.append((f"{td.group(1)} (type)", _jsdoc_md(body)))
                continue
            for rx in _DECL:
                d = rx.match(nxt)
                if d:
                    entries.append((f"{d.group(1)}{d.group(2) or ''}", _jsdoc_md(body)))
                    break
            else:
                entries.append((nxt[:70], _jsdoc_md(body)))
        if not entries:
            continue
        rel = f.relative_to(STATIC)
        out.append(f"## `{rel}`\n")
        for head, md in entries:
            out.append((f"### `{head}`\n\n" if head else "") + md)
    return "\n".join(out)


# ---------------------------------------------------------------- the whole document, cached
_lock = threading.Lock()
_cache: dict = {"sig": None, "checked": 0.0, "parts": {}, "md_all": "", "html": {}, "pages": {}, "etag": ""}
RECHECK_S = 1.0


def _signature() -> tuple:
    """Modification times of every file the documentation is built from."""
    files = [*BUNDLE.glob("*.md"), *PKG.glob("*.py"), *(PKG / "collectors").glob("*.py"), *(PKG / "hook").glob("*.py"), *STATIC.rglob("*.js")]
    sig = []
    for f in sorted(files):
        try:
            sig.append((str(f), f.stat().st_mtime_ns))
        except OSError:
            pass
    return tuple(sig)


def _build_parts() -> dict[str, str]:
    """Build every section from the sources (uncached; see :func:`_state` for the cached path)."""
    parts = _pages()
    parts["configuration-reference"] = "# Configuration reference\n\nGenerated from `bentham.config.OPTIONS`; `bentham setup` prints the values in effect.\n\n" + config.reference_md()
    parts["python"] = python_reference()
    parts["javascript"] = javascript_reference()
    return parts


def _state() -> dict:
    """Return the cache, rebuilding it first if a source file changed.

    The file check is throttled to once per :data:`RECHECK_S`. On a change, the sections are
    rebuilt and the rendered-HTML caches are cleared (they refill on first use).
    """
    now = time.monotonic()
    c = _cache
    if c["parts"] and now - c["checked"] < RECHECK_S:
        return c
    with _lock:
        c["checked"] = time.monotonic()
        sig = _signature()
        if sig != c["sig"] or not c["parts"]:
            c["parts"] = _build_parts()
            c["sig"], c["html"], c["pages"] = sig, {}, {}
            c["etag"] = '"' + hashlib.sha1(repr(sig).encode()).hexdigest()[:16] + '"'
            toc = "\n".join(f"- `{k}`: " + (re.match(r"#\s+(.*)", v) or [0, k])[1] for k, v in c["parts"].items())
            c["md_all"] = f"# bentham documentation\n\nSections (print one with `bentham --docs SECTION`):\n\n{toc}\n\n" + "\n\n".join(c["parts"].values()) + "\n"
    return c


def warm() -> int:
    """Build and cache everything: sections, rendered HTML and full pages. Called at server start.

    Returns:
        The number of sections cached.
    """
    c = _state()
    for k in c["parts"]:
        page(k)
    return len(c["parts"])


def sections() -> list[str]:
    """The section slugs accepted by :func:`build` and ``bentham --docs``, in reading order."""
    return list(_state()["parts"])


def build(section: str | None = None) -> str:
    """Return the documentation as Markdown (cached).

    Args:
        section: A slug from :func:`sections` for just that part, or ``None`` for everything.

    Returns:
        Markdown. The full document starts with a contents list of every section.

    Raises:
        KeyError: ``section`` is not a known slug.
    """
    c = _state()
    return c["parts"][section] + "\n" if section else c["md_all"]


def etag(section: str | None = None) -> str:
    """A quoted ``ETag`` that changes exactly when the documentation's sources change; used for ``304`` replies."""
    return _state()["etag"]


# ---------------------------------------------------------------- HTML
def render_html(md: str) -> tuple[str, list[dict]]:
    """Render Markdown to an HTML fragment (uncached; use :func:`html` for a section).

    Args:
        md: Markdown, normally from :func:`build`.

    Returns:
        ``(html, toc)`` where ``toc`` is the heading tree from the ``toc`` extension
        (dicts with ``level``, ``id``, ``name``, ``children``).
    """
    import markdown

    m = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"], extension_configs={"toc": {"toc_depth": "1-3"}})
    out = m.convert(md)
    out = re.sub(r'href="([a-z][a-z0-9-]*)\.md(#[^"]*)?"', r'href="/help/\1\2"', out)  # a page link in the Markdown ("security.md") is a Help URL here
    return out, m.toc_tokens  # type: ignore[attr-defined]  # added by the toc extension


def html(section: str | None = None) -> tuple[str, list[dict]]:
    """Cached HTML fragment and heading tree for a section (or the whole document)."""
    c = _state()
    key = section or ""
    if key not in c["html"]:
        c["html"][key] = render_html(build(section))
    return c["html"][key]


def page(section: str) -> str:
    """The cached full HTML page for one section: header, theme control, a sidebar of every section, and that section's headings.

    Raises:
        KeyError: ``section`` is not a known slug.
    """
    c = _state()
    if section not in c["pages"]:
        body, toc = html(section)
        titles = {k: (re.match(r"#\s+(.*)", v) or [0, k])[1] for k, v in c["parts"].items()}
        nav = "".join(f'<li{" class=cur" if k == section else ""}><a href="/help/{k}">{t}</a>' + ("<ul>" + "".join(f'<li><a href="#{h["id"]}">{h["name"]}</a></li>' for t0 in toc for h in t0["children"][:40] if h["level"] == 2) + "</ul>" if k == section else "") + "</li>" for k, t in titles.items())
        c["pages"][section] = f"""<!doctype html>
<html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Bentham: {titles[section]}</title>
<link rel=stylesheet href="/style.css">
<script src="/theme.js"></script>
<script src="/icons.js"></script>
<header><h1><span class=dot></span><a href="/" style="color:inherit;text-decoration:none">Bentham</a></h1><span id=state>help</span>
  <div class=controls><a href="/" title="Back to the dashboard" aria-label="Dashboard"><button class=ib data-icon=back tabindex=-1></button></a>
  <div id=theme class=seg role=radiogroup aria-label="Theme"><button class=ib data-theme=system data-icon=system title="Theme: follow the system" aria-label="System theme"></button><button class=ib data-theme=dark data-icon=moon title="Theme: dark" aria-label="Dark theme"></button><button class=ib data-theme=light data-icon=sun title="Theme: bright" aria-label="Bright theme"></button></div></div></header>
<div class=helpwrap><nav class=helptoc><ul>{nav}</ul></nav><main class=doc>{body}</main></div>
<script>BenthamTheme.bind(document.getElementById('theme'));BenthamIcons.hydrate();</script>
</html>"""
    return c["pages"][section]
