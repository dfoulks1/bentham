#!/usr/bin/env python3
"""Build the website (docs/) from the package's own documentation. Needs uv.

    tools/site.py                    stage the pages and build the site into docs/
    tools/site.py -d /tmp/out        build somewhere else (what `tools/qa.py -s` does to compare with docs/)
    tools/site.py --stage            only stage the pages into .site-src/ (to look at them, or run `mkdocs serve`)

The pages are not written for the site. They are the text `bentham --docs` prints and the dashboard's /help shows:
the hand-written bundle in src/bentham/docs plus the generated Python, JavaScript and configuration reference
(see src/bentham/docs.py). The site's own files live in site/: the theme, the CSS, the home page, CNAME.
The marks (the bust on the home page, the seal in the navbar and as the favicon, the seated figure on the 404 page)
are drawn from tools/bentham-bust.py, bentham-seal.py and bentham-seated.py on every build.
Publishing: the built docs/ is committed and served by GitHub Pages from main /docs (CNAME holds bentham.voltpop.com).
"""
import argparse
import contextlib
import importlib.util
import io
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / ".site-src"
sys.path.insert(0, str(ROOT / "src"))


def _load(name: str):
    """Import one of the branding generators (their file names have hyphens, so they cannot be imported by name)."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _svg(fn, box: str, **kw) -> str:
    """Run one generator into a temp file and return it as inline SVG: cropped to `box`, sized by CSS, coloured by `currentColor`."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d, "x.svg")
        with contextlib.redirect_stdout(io.StringIO()):  # the generators announce each file they write
            fn(filename=str(out), **kw)
        svg = out.read_text()
    svg = re.sub(r'\swidth="[^"]*"\sheight="[^"]*"', "", svg, count=1)
    return svg.replace('viewBox="0 0 240 240"', f'viewBox="{box}" role="img" aria-hidden="true" focusable="false"', 1)


def brand() -> dict[str, str]:
    """Draw the marks from tools/bentham-{bust,seal,seated}.py. Returns {name: inline svg}.

    The seal is drawn twice: with a heavier stroke for the navbar (it is shown at about 34 px), and in a fixed
    dark green, as the favicon, because a favicon has no page colour to inherit.
    """
    bust, seal, seated = _load("bentham-bust"), _load("bentham-seal"), _load("bentham-seated")
    marks = {
        "bust": _svg(bust.generate_bentham_bust, "26 28 180 184", stroke_width=2.6),
        "logo": _svg(seal.generate_bentham_panopticon, "20 20 200 200", stroke_width=6.5),
        "seated": _svg(seated.generate_bentham_seated, "56 16 130 204", stroke_width=2.6),
    }
    marks["favicon"] = _svg(seal.generate_bentham_panopticon, "20 20 200 200", stroke_width=9, stroke_color="#1e4d36").replace(" role=\"img\" aria-hidden=\"true\" focusable=\"false\"", "")
    return marks


def stage() -> list[str]:
    """Rebuild .site-src/ from scratch and return the page slugs written."""
    from bentham import docs  # imported late so --help works without the package on the path

    shutil.rmtree(STAGE, ignore_errors=True)
    shutil.copytree(ROOT / "site" / "static", STAGE)
    marks = brand()
    for name in ("logo", "seated"):  # the theme includes these into the navbar and the 404 page
        (ROOT / "site" / "theme" / "partials" / f"{name}.svg").write_text(marks[name] + "\n")
    (STAGE / "img").mkdir(exist_ok=True)
    (STAGE / "img" / "favicon.svg").write_text(marks["favicon"] + "\n")
    (STAGE / "index.md").write_text((ROOT / "site" / "index.md").read_text().replace("<!--BUST-->", marks["bust"]))
    slugs = docs.sections()
    for slug in slugs:
        (STAGE / f"{slug}.md").write_text(docs.build(slug).strip() + "\n")
    return slugs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the website from the package's own documentation.", epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-d", "--out", default=str(ROOT / "docs"), help="where to build (default docs/)")
    ap.add_argument("--stage", action="store_true", help="only stage the pages into .site-src/")
    a = ap.parse_args(argv)
    slugs = stage()
    if a.stage:
        print(f"staged {len(slugs)} pages in {STAGE}")
        return 0
    cmd = ["uvx", "--with", "pymdown-extensions", "mkdocs", "build", "--strict", "-q", "-d", a.out]
    rc = subprocess.run(cmd, cwd=ROOT, check=False).returncode
    if rc == 0:
        print(f"built {len(slugs)} pages + home into {a.out}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
