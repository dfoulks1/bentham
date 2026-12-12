"""Process tree under every watched agent, polled from /proc (no root needed)."""
import asyncio
import os

from .. import agents
from ..redact import redact


def _read(p):
    try:
        with open(p, "rb") as f:
            return f.read().decode("utf8", "replace")
    except OSError:
        return None


def snapshot() -> dict:
    procs = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        stat = _read(f"/proc/{d}/stat")
        if not stat:
            continue
        close = stat.rfind(")")
        comm = stat[stat.index("(") + 1:close]
        ppid = int(stat[close + 2:].split(" ")[1])
        cmd = (_read(f"/proc/{d}/cmdline") or "").replace("\0", " ").strip() or f"[{comm}]"
        procs[int(d)] = {"pid": int(d), "ppid": ppid, "comm": comm, "cmd": cmd}
    children: dict[int, list] = {}
    for p in procs.values():
        children.setdefault(p["ppid"], []).append(p)
    under: dict = {}

    def walk(pid, root, agent):
        for c in children.get(pid, []):
            if c["pid"] not in under:
                under[c["pid"]] = {**c, "root": root, "agent": agent}
                walk(c["pid"], root, agent)

    watch = agents.enabled()
    for p in procs.values():
        argv0 = p["cmd"].split(" ")[0].split("/")[-1]
        hit = next((n for n, a in watch if any(p["comm"] == m or argv0 == m for m in a.get("match", []))), None)
        if hit:
            under.setdefault(p["pid"], {**p, "root": p["pid"], "agent": hit})
            walk(p["pid"], p["pid"], hit)
    return under


async def run(add, interval: float = 0.5):
    prev: dict = {}
    while True:
        await asyncio.sleep(interval)
        now = await asyncio.to_thread(snapshot)
        for pid, p in now.items():
            if pid not in prev:
                await add({"src": "proc", "kind": "start", "agent": p["agent"], "pid": pid, "ppid": p["ppid"], "claude": p["root"], "cmd": redact(p["cmd"])})
        for pid, p in prev.items():
            if pid not in now:
                await add({"src": "proc", "kind": "exit", "agent": p["agent"], "pid": pid, "cmd": redact(p["cmd"])})
        prev = now
