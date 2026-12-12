"""Shared file-following helpers for the transcript and Kiro collectors."""
import asyncio
import json
import os
from pathlib import Path


def _ok(b: bytes) -> bool:
    try:
        json.loads(b)
        return True
    except ValueError:
        return False


def newest_jsonl(*dirs: Path, depth: int = 2):
    """Newest *.jsonl under each dir: depth 1 = directly inside, 2 = one level down."""
    best, bm = None, -1.0
    for d in dirs:
        try:
            for p in Path(d).glob("*.jsonl" if depth == 1 else "*/*.jsonl"):
                m = p.stat().st_mtime
                if m > bm:
                    best, bm = p, m
        except OSError:
            pass
    return best


async def tail_newest(find, on_lines, interval: float = 1.0):
    """Follow the newest file `find()` returns, live only (start at its end).
    `on_lines(lines, path)` gets parsed complete lines; `on_lines(None, path)` signals a new file."""
    file, off, buf = None, 0, b""
    while True:
        await asyncio.sleep(interval)
        f = await asyncio.to_thread(find)
        if not f:
            file = None
            continue
        try:
            size = os.stat(f).st_size
        except OSError:
            continue
        if f != file:
            file, off, buf = f, size, b""
            await on_lines(None, f)
            continue
        if size <= off:
            continue
        with open(f, "rb") as fh:
            fh.seek(off)
            data = fh.read(size - off)
        off = size
        parts = (buf + data).split(b"\n")
        buf = parts.pop()
        await on_lines([json.loads(p) for p in parts if _ok(p)], f)
