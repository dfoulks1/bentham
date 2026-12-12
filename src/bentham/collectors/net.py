"""Outbound TCP connections of every process under a watched agent, from /proc/net/tcp{,6} and /proc/<pid>/fd."""
import asyncio
import os
import re
from pathlib import Path

from ..redact import redact
from .procs import snapshot


def hex4(h: str) -> str:
    """Decode a ``/proc/net/tcp`` IPv4 address (little-endian hex) to dotted form.

    Args:
        h: Eight hex digits, e.g. ``0100007F``.

    Returns:
        ``127.0.0.1`` for the example.
    """
    return ".".join(str(int(h[i:i + 2], 16)) for i in (6, 4, 2, 0))


def hex6(h: str) -> str:
    """Decode a ``/proc/net/tcp6`` address (four little-endian 32-bit words, hex) to colon form without zero-compression.

    Args:
        h: Thirty-two hex digits.

    Returns:
        Eight colon-separated groups with leading zeros removed.
    """
    words = [h[i:i + 8] for i in range(0, 32, 8)]
    raw = "".join("".join(w[i:i + 2] for i in (6, 4, 2, 0)) for w in words)
    groups = [raw[i:i + 4].lstrip("0") or "0" for i in range(0, 32, 4)]
    return ":".join(groups)


def is_local(ip: str) -> bool:
    """True for loopback, unspecified and link-local addresses, which are not reported.

    Args:
        ip: An address from :func:`hex4`, :func:`hex6` or an IPv4-mapped form.
    """
    return bool(re.match(r"^(127\.|0\.|::1$|::$|fe80)", ip)) or ip == "0.0.0.0" or ip in ("0:0:0:0:0:0:0:1", "0:0:0:0:0:0:0:0")


def table(file: str, v6: bool) -> list[dict]:
    """Read established TCP connections from a ``/proc/net/tcp*`` file.

    Args:
        file: ``/proc/net/tcp`` or ``/proc/net/tcp6``.
        v6: Whether the file is the IPv6 table.

    Returns:
        ``[{inode, ip, port}, ...]`` for the remote end of each ESTABLISHED socket. IPv4-mapped IPv6 addresses are converted to IPv4. Empty if the file cannot be read.
    """
    try:
        lines = Path(file).read_text().split("\n")[1:]
    except OSError:
        return []
    out = []
    for ln in lines:
        c = ln.split()
        if len(c) < 10 or c[3] != "01":  # ESTABLISHED
            continue
        ra, rp = c[2].split(":")
        ip = hex6(ra) if v6 else hex4(ra)
        ip = re.sub(r"^(0:0:0:0:)?0*:?ffff:", "", ip, flags=re.I) if v6 else ip  # IPv4-mapped IPv6 from dual-stack sockets
        if v6 and re.fullmatch(r"[0-9a-f]{1,4}:[0-9a-f]{1,4}", ip, re.I):  # ::ffff:7f00:1 -> 127.0.0.1
            a, b = (int(x, 16) for x in ip.split(":"))
            ip = f"{a >> 8}.{a & 255}.{b >> 8}.{b & 255}"
        out.append({"inode": c[9], "ip": ip, "port": int(rp, 16)})
    return out


def poll() -> dict:
    """One pass: connections owned by processes under a watched agent.

    Matches socket inodes in ``/proc/<pid>/fd`` to the tables from :func:`table`. Only your own
    processes' descriptors are readable, so only those appear.

    Returns:
        ``{"<pid>><ip>:<port>": {pid, remote, cmd, claude, agent}}``, loopback excluded.
    """
    procs = snapshot()
    inodes: dict[str, int] = {}
    for pid in procs:
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                m = re.match(r"^socket:\[(\d+)\]$", os.readlink(f"/proc/{pid}/fd/{fd}"))
                if m:
                    inodes[m.group(1)] = pid
        except OSError:
            pass
    now = {}
    for c in table("/proc/net/tcp", False) + table("/proc/net/tcp6", True):
        pid = inodes.get(c["inode"])
        if not pid or is_local(c["ip"]):
            continue
        p = procs[pid]
        now.setdefault(f"{pid}>{c['ip']}:{c['port']}", {"pid": pid, "remote": f"{c['ip']}:{c['port']}", "cmd": redact(p["cmd"]), "claude": p["root"], "agent": p["agent"]})
    return now


async def run(add, interval: float = 1.0):
    """Poll :func:`poll` and emit ``net`` ``connect`` and ``close`` events for the difference.

    Args:
        add: The coroutine that stores an event.
        interval: Seconds between polls.
    """
    prev: dict = {}
    while True:
        await asyncio.sleep(interval)
        now = await asyncio.to_thread(poll)
        for k, v in now.items():
            if k not in prev:
                await add({"src": "net", "kind": "connect", **v})
        for k, v in prev.items():
            if k not in now:
                await add({"src": "net", "kind": "close", **v})
        prev = now
