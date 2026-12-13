"""Network helper: prefer IPv4 when connecting.

Some cloud hosts (we saw it on Render's free tier) have IPv6 addresses that resolve but don't
route, so every HTTPS call first waits on IPv6 before trying IPv4. Putting IPv4 addresses first
avoids that wait. IPv6 stays available as a fallback. It's on automatically on Render (which sets
RENDER=true) or with PREFER_IPV4=1.
"""

from __future__ import annotations

import os
import socket

_original_getaddrinfo = socket.getaddrinfo
_installed = False


def _ipv4_first(*args, **kwargs):
    results = _original_getaddrinfo(*args, **kwargs)
    return sorted(results, key=lambda r: 0 if r[0] == socket.AF_INET else 1)


def prefer_ipv4() -> bool:
    """Install the IPv4-first lookup once. Returns True if it is active."""
    global _installed
    wanted = os.environ.get("PREFER_IPV4", "").strip() == "1" or os.environ.get("RENDER", "").lower() == "true"
    if wanted and not _installed:
        socket.getaddrinfo = _ipv4_first
        _installed = True
    return _installed
