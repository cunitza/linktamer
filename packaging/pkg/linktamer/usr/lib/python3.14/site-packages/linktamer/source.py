"""Best-effort определение приложения, открывшего ссылку (цепочка /proc)."""
from __future__ import annotations

import os
from pathlib import Path

SKIP = {
    "linktamer", "xdg-open", "gio", "gdbus", "kde-open", "kde-open5", "exo-open",
    "sh", "bash", "zsh", "fish", "dash", "env", "systemd", "dbus-daemon",
    "dbus-broker", "flatpak", "bwrap", "open", "sensible-browser",
    "x-www-browser", "www-browser", "gio-launch-desktop",
}


def _proc_info(pid: int) -> tuple[str, int, str]:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        lp, rp = stat.index("("), stat.rindex(")")
        comm = stat[lp + 1:rp]
        ppid = int(stat[rp + 2:].split()[1])
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace").strip()
        return comm, ppid, cmd
    except (OSError, ValueError, IndexError):
        return "", 0, ""


def get_source(max_depth: int = 10) -> str:
    pid = os.getppid()
    for _ in range(max_depth):
        if pid <= 1:
            break
        comm, ppid, cmd = _proc_info(pid)
        if not comm:
            break
        low = comm.lower()
        if (low not in SKIP and not low.startswith("python")
                and not low.startswith("xdg-desktop-portal")):
            return f"{comm} {cmd}".strip()
        pid = ppid
    return ""
