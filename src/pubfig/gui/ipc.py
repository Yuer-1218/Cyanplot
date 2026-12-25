"""Single-instance local IPC & live-verified active session tracker for safe Agent handoff."""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..host_bridge import PUBFIG_HOME, list_gui_requests, read_recent_gui_events

SERVER_INFO_FILE = PUBFIG_HOME / "server.json"
ACTIVE_SESSION_FILE = PUBFIG_HOME / "active_session.json"


def is_pid_alive(pid: int) -> bool:
    """Cross-platform check whether a process ID is genuinely still running."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def ping_running_instance(expected_pid: Optional[int] = None, timeout: float = 0.4) -> bool:
    """Verify the running PubFig Studio IPC server actually answers PING."""
    if not SERVER_INFO_FILE.exists():
        return False
    try:
        info = json.loads(SERVER_INFO_FILE.read_text(encoding="utf-8"))
        srv_pid = int(info.get("pid", 0))
        if expected_pid is not None and srv_pid != expected_pid:
            return False
        if not is_pid_alive(srv_pid):
            return False
        port = int(info["port"])
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(b'{"action":"ping"}\n')
            resp = sock.recv(256).decode("utf-8", errors="replace").strip()
            return resp == "PONG"
    except Exception:
        return False


def clear_active_session(owner_pid: Optional[int] = None) -> None:
    """Remove active_session.json on GUI exit (only if owned by `owner_pid` or stale)."""
    try:
        if ACTIVE_SESSION_FILE.exists():
            if owner_pid is not None:
                data = json.loads(ACTIVE_SESSION_FILE.read_text(encoding="utf-8"))
                rec_pid = data.get("pid")
                if rec_pid is not None and rec_pid != owner_pid and is_pid_alive(int(rec_pid)):
                    return
            ACTIVE_SESSION_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def clear_stale_runtime_files() -> None:
    """Clean up leftover server.json / active_session.json belonging to exited/killed processes."""
    for fp in (ACTIVE_SESSION_FILE, SERVER_INFO_FILE):
        try:
            if fp.exists():
                data = json.loads(fp.read_text(encoding="utf-8"))
                pid = int(data.get("pid", 0))
                if not is_pid_alive(pid):
                    fp.unlink(missing_ok=True)
        except Exception:
            try:
                fp.unlink(missing_ok=True)
            except Exception:
                pass


def write_active_session(
    active_path: Optional[str],
    open_files: List[str],
    ipc_port: Optional[int] = None,
    host_info: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist which figure tab and Host Agent are currently focused in a LIVE PubFig Studio process."""
    PUBFIG_HOME.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Any] = {
        "active_file": active_path,
        "open_files": open_files,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "pid": os.getpid(),
    }
    if ipc_port is not None:
        payload["ipc_port"] = ipc_port
    if host_info is not None:
        payload["host"] = host_info
    try:
        ACTIVE_SESSION_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def read_active_session(require_live: bool = True) -> Dict[str, Any]:
    """Read active Studio session; when require_live=True, refuses stale sessions from exited processes."""
    empty = {"studio_running": False, "active_file": None, "open_files": [], "host": None}
    if not ACTIVE_SESSION_FILE.exists():
        return empty
    try:
        data = json.loads(ACTIVE_SESSION_FILE.read_text(encoding="utf-8"))
    except Exception:
        return empty

    pid = int(data.get("pid", 0))
    alive = is_pid_alive(pid)
    # If an IPC port was recorded or server.json exists, also require the Studio IPC server to be live
    if alive and SERVER_INFO_FILE.exists():
        alive = ping_running_instance(expected_pid=pid)
    elif alive and data.get("ipc_port"):
        # Studio recorded an IPC port when started; if server.json is gone, Studio already shut down!
        alive = False

    if require_live and not alive:
        clear_stale_runtime_files()
        return empty

    data["studio_running"] = alive
    if alive:
        data["recent_gui_events"] = read_recent_gui_events(limit=8)
        data["pending_gui_requests"] = list_gui_requests(status="pending")
    return data


def try_send_open_request(
    targets: List[str],
    timeout: float = 0.8,
    host_info: Optional[Dict[str, Any]] = None,
) -> bool:
    """If PubFig Studio is already running, send file paths + caller host identity to its existing window."""
    if not SERVER_INFO_FILE.exists():
        return False
    try:
        info = json.loads(SERVER_INFO_FILE.read_text(encoding="utf-8"))
        pid = int(info.get("pid", 0))
        if not is_pid_alive(pid):
            clear_stale_runtime_files()
            return False
        port = int(info["port"])
        payload: Dict[str, Any] = {"action": "open", "targets": targets}
        if host_info is not None:
            payload["host"] = host_info
        msg = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(msg + b"\n")
            resp = sock.recv(1024).decode("utf-8", errors="replace").strip()
            return resp == "OK"
    except Exception:
        return False


class LocalIPCServer:
    """Tiny loopback TCP listener embedded in the GUI process so `pubfig open` never spawns duplicate windows."""

    def __init__(
        self,
        on_open_targets: Callable[[List[str]], None],
        on_host_connected: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self._on_open_targets = on_open_targets
        self._on_host_connected = on_host_connected
        self._stop = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self.port: int = 0

    def start(self) -> int:
        PUBFIG_HOME.mkdir(parents=True, exist_ok=True)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(5)
        sock.settimeout(0.35)
        self.port = sock.getsockname()[1]
        self._sock = sock

        SERVER_INFO_FILE.write_text(
            json.dumps({"port": self.port, "pid": os.getpid(), "started_at": time.time()}),
            encoding="utf-8",
        )
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()
        return self.port

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    data = b""
                    while not data.endswith(b"\n"):
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    payload = json.loads(data.decode("utf-8"))
                    act = payload.get("action")
                    if act == "ping":
                        conn.sendall(b"PONG\n")
                    elif act == "open":
                        host_d = payload.get("host")
                        if isinstance(host_d, dict) and self._on_host_connected is not None:
                            self._on_host_connected(host_d)
                        self._on_open_targets(list(payload.get("targets", [])))
                        conn.sendall(b"OK\n")
                except Exception:
                    try:
                        conn.sendall(b"ERR\n")
                    except Exception:
                        pass

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
        try:
            if SERVER_INFO_FILE.exists():
                info = json.loads(SERVER_INFO_FILE.read_text(encoding="utf-8"))
                if info.get("pid") == os.getpid():
                    SERVER_INFO_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        clear_active_session(owner_pid=os.getpid())
