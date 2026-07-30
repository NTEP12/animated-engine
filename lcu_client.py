"""
lcu_client.py

Minimal client for the League Client Update (LCU) local API.

The League client exposes a REST API on 127.0.0.1 on a port that changes
every launch, protected by a per-launch password. There is no public
documentation from Riot; the port/password can be recovered two ways:

  1. Inspecting the command line of the running LeagueClientUx process
     (works regardless of install location — this is the primary method).
  2. Reading the `lockfile` dropped in the client's install directory
     (used as a fallback, checking common default install paths).

Both are read-only / local-only. No Riot credentials are ever transmitted
anywhere except to 127.0.0.1.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
from dataclasses import dataclass
from typing import Optional

import requests
import urllib3

# The LCU uses a self-signed cert, so verification has to be disabled.
# Suppress the resulting warning spam.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROCESS_NAME = "LeagueClientUx"

DEFAULT_LOCKFILE_PATHS = [
    r"C:\Riot Games\League of Legends\lockfile",
    r"C:\Program Files\Riot Games\League of Legends\lockfile",
    r"C:\Program Files (x86)\Riot Games\League of Legends\lockfile",
    "/Applications/League of Legends.app/Contents/LoL/lockfile",
]

APP_PORT_RE = re.compile(r"--app-port=(\d+)")
AUTH_TOKEN_RE = re.compile(r"--remoting-auth-token=([\w-]+)")


@dataclass
class LcuCredentials:
    port: str
    token: str
    protocol: str = "https"

    @property
    def base_url(self) -> str:
        return f"{self.protocol}://127.0.0.1:{self.port}"


def _find_via_process_inspection() -> Optional[LcuCredentials]:
    """Read --app-port and --remoting-auth-token off the running client
    process. Works no matter where League is installed."""
    system = platform.system()
    try:
        if system == "Windows":
            cmd = [
                "powershell", "-NoProfile", "-Command",
                f"(Get-CimInstance Win32_Process -Filter \"Name='{PROCESS_NAME}.exe'\" "
                f"| Select-Object -ExpandProperty CommandLine)",
            ]
            output = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=5).decode(
                "utf-8", errors="ignore"
            )
        elif system == "Darwin":
            output = subprocess.check_output(
                ["ps", "-A", "-o", "command="], stderr=subprocess.DEVNULL, timeout=5
            ).decode("utf-8", errors="ignore")
            lines = [line for line in output.splitlines() if PROCESS_NAME in line]
            output = "\n".join(lines)
        else:
            # LCU only ships for Windows/macOS. Nothing to do on Linux
            # unless the user is running it under something like Wine/Lutris,
            # in which case lockfile discovery below may still work.
            return None
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        return None

    port_match = APP_PORT_RE.search(output)
    token_match = AUTH_TOKEN_RE.search(output)
    if port_match and token_match:
        return LcuCredentials(port=port_match.group(1), token=token_match.group(1))
    return None


def _find_via_lockfile() -> Optional[LcuCredentials]:
    """Fall back to scanning default install locations for the lockfile.
    Format is: name:pid:port:password:protocol
    """
    candidates = list(DEFAULT_LOCKFILE_PATHS)
    env_override = os.environ.get("LCU_LOCKFILE_PATH")
    if env_override:
        candidates.insert(0, env_override)

    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                contents = f.read().strip()
            _name, _pid, port, password, protocol = contents.split(":")
            return LcuCredentials(port=port, token=password, protocol=protocol)
        except (OSError, ValueError):
            continue
    return None


def discover_credentials() -> Optional[LcuCredentials]:
    """Try process inspection first (most robust), then lockfile scanning."""
    return _find_via_process_inspection() or _find_via_lockfile()


class LcuClient:
    """Thin wrapper around requests for talking to the LCU API."""

    def __init__(self):
        self._creds: Optional[LcuCredentials] = None
        self._session = requests.Session()
        self._session.verify = False

    @property
    def connected(self) -> bool:
        return self._creds is not None

    def connect(self) -> bool:
        """Attempt to (re)discover the running client. Returns True if
        credentials were found. Does not itself guarantee the client will
        respond — call a lightweight endpoint after to confirm."""
        creds = discover_credentials()
        if creds is None:
            self._creds = None
            return False
        self._creds = creds
        self._session.auth = ("riot", creds.token)
        return True

    def get(self, path: str, params: Optional[dict] = None, timeout: float = 4.0):
        """GET a path from the LCU API. Returns parsed JSON, or raises
        requests.RequestException on failure (including if not connected)."""
        if not self._creds:
            raise requests.ConnectionError("Not connected to LCU")
        url = f"{self._creds.base_url}{path}"
        resp = self._session.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return None

    def put(self, path: str, json_body: Optional[dict] = None, timeout: float = 4.0):
        """PUT a JSON body to the LCU API. Returns parsed JSON (or None)."""
        if not self._creds:
            raise requests.ConnectionError("Not connected to LCU")
        url = f"{self._creds.base_url}{path}"
        resp = self._session.put(url, json=json_body, timeout=timeout)
        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return None

    def post(self, path: str, json_body: Optional[dict] = None, timeout: float = 4.0):
        """POST a JSON body to the LCU API. Returns parsed JSON (or None)."""
        if not self._creds:
            raise requests.ConnectionError("Not connected to LCU")
        url = f"{self._creds.base_url}{path}"
        resp = self._session.post(url, json=json_body, timeout=timeout)
        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return None

    def get_binary(self, path: str, timeout: float = 6.0):
        """GET raw bytes (e.g. an image asset) from the LCU API. Returns
        (content_bytes, content_type)."""
        if not self._creds:
            raise requests.ConnectionError("Not connected to LCU")
        url = f"{self._creds.base_url}{path}"
        resp = self._session.get(url, timeout=timeout)
        resp.raise_for_status()
        return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

    def drop(self):

        """Forget current credentials, e.g. after a request failure,
        so the next loop iteration tries to reconnect from scratch."""
        self._creds = None
