"""Deep Host-Agent integration: automatic caller detection (Codex/Claude/Antigravity/DSH), GUI event timeline, and bidirectional bridge."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PUBFIG_HOME = Path(os.environ.get("CYANPLOT_HOME") or os.environ.get("PUBFIG_HOME") or (Path.home() / ".pubfig"))
GUI_EVENTS_FILE = PUBFIG_HOME / "gui_events.json"
BRIDGE_REQUESTS_FILE = PUBFIG_HOME / "bridge_requests.json"

AGENT_LABELS: Dict[str, str] = {
    "codex": "Codex CLI",
    "claude": "Claude Code",
    "antigravity": "Antigravity",
    "cursor": "Cursor",
    "dsh": "DSH",
    "terminal": "本地终端",
}


@dataclass
class HostContext:
    """Identifies the exact CLI/IDE Agent that invoked or focused PubFig Studio."""

    agent: str = "terminal"  # codex | claude | antigravity | cursor | dsh | terminal
    label: str = "本地终端"
    cwd: str = ""
    session_id: Optional[str] = None
    pid: int = 0
    detected_via: str = "default"
    connected_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "HostContext":
        if not isinstance(data, dict):
            return cls()
        agent = str(data.get("agent") or "terminal").lower()
        return cls(
            agent=agent,
            label=str(data.get("label") or AGENT_LABELS.get(agent, agent)),
            cwd=str(data.get("cwd") or ""),
            session_id=data.get("session_id"),
            pid=int(data.get("pid") or 0),
            detected_via=str(data.get("detected_via") or "ipc"),
            connected_at=str(data.get("connected_at") or datetime.now().isoformat(timespec="seconds")),
        )


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    try:
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                time.sleep(0.02 * (attempt + 1))
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _walk_parent_process_names_windows(max_depth: int = 8) -> List[str]:
    """Walk parent process chain on Windows via CreateToolhelp32Snapshot (pure stdlib, <3ms)."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        k32 = ctypes.windll.kernel32
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap in (0, -1, ctypes.c_void_p(-1).value):
            return []
        pid_map: Dict[int, tuple[int, str]] = {}
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if k32.Process32FirstW(snap, ctypes.byref(pe)):
                while True:
                    pid_map[int(pe.th32ProcessID)] = (int(pe.th32ParentProcessID), str(pe.szExeFile).lower())
                    if not k32.Process32NextW(snap, ctypes.byref(pe)):
                        break
        finally:
            k32.CloseHandle(snap)

        chain: List[str] = []
        cur = os.getpid()
        seen = set()
        for _ in range(max_depth):
            if cur in seen or cur not in pid_map:
                break
            seen.add(cur)
            ppid, name = pid_map[cur]
            chain.append(name)
            if ppid <= 0 or ppid == cur:
                break
            cur = ppid
        return chain[1:]  # exclude self
    except Exception:
        return []


def _walk_parent_process_names_linux(max_depth: int = 8) -> List[str]:
    """Walk parent process chain on Linux via /proc/<pid>/stat & /proc/<pid>/comm (pure stdlib, <2ms)."""
    if not sys.platform.startswith("linux"):
        return []
    chain: List[str] = []
    cur = os.getpid()
    seen = set()
    for _ in range(max_depth):
        if cur <= 1 or cur in seen:
            break
        seen.add(cur)
        try:
            stat_txt = Path(f"/proc/{cur}/stat").read_text(encoding="utf-8", errors="ignore")
            rparen = stat_txt.rfind(")")
            if rparen < 0:
                break
            fields = stat_txt[rparen + 2 :].split()
            ppid = int(fields[1]) if len(fields) > 1 else 0
            comm = Path(f"/proc/{cur}/comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
            chain.append(comm)
            if ppid <= 0 or ppid == cur:
                break
            cur = ppid
        except Exception:
            break
    return chain[1:]


def _walk_parent_process_names_macos(max_depth: int = 8) -> List[str]:
    """Walk parent process chain on macOS via `ps -o ppid=,comm= -p <pid>` (pure stdlib)."""
    if sys.platform != "darwin":
        return []
    chain: List[str] = []
    cur = os.getpid()
    seen = set()
    for _ in range(max_depth):
        if cur <= 1 or cur in seen:
            break
        seen.add(cur)
        try:
            r = subprocess.run(
                ["ps", "-o", "ppid=,comm=", "-p", str(cur)],
                capture_output=True,
                text=True,
                timeout=1.0,
                check=False,
            )
            parts = r.stdout.strip().split(None, 1)
            if len(parts) < 2:
                break
            ppid = int(parts[0])
            comm = Path(parts[1].strip()).name.lower()
            chain.append(comm)
            if ppid <= 0 or ppid == cur:
                break
            cur = ppid
        except Exception:
            break
    return chain[1:]


def _walk_parent_process_names(max_depth: int = 8) -> List[str]:
    """Cross-platform parent process chain inspection (Windows, Linux, macOS)."""
    if sys.platform == "win32":
        return _walk_parent_process_names_windows(max_depth=max_depth)
    if sys.platform.startswith("linux"):
        return _walk_parent_process_names_linux(max_depth=max_depth)
    if sys.platform == "darwin":
        return _walk_parent_process_names_macos(max_depth=max_depth)
    return []


def _normalize_agent_name(raw: str) -> str:
    low = (raw or "").strip().lower()
    if "codex" in low:
        return "codex"
    if "claude" in low or low == "cc":
        return "claude"
    if "antigravity" in low or low == "agy":
        return "antigravity"
    if "cursor" in low:
        return "cursor"
    if "dsh" in low:
        return "dsh"
    return "terminal"


def detect_caller_host(
    explicit_caller: Optional[str] = None,
    explicit_session_id: Optional[str] = None,
    explicit_cwd: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> HostContext:
    """Automatically detect which CLI/IDE Agent launched or called PubFig."""
    e = env if env is not None else dict(os.environ)
    cwd = explicit_cwd or os.getcwd()

    # 1. Explicit --caller flag or CYANPLOT_CALLER / PUBFIG_CALLER env override
    raw_explicit = explicit_caller or e.get("CYANPLOT_CALLER") or e.get("PUBFIG_CALLER")
    if raw_explicit:
        ag = _normalize_agent_name(raw_explicit)
        sid = (
            explicit_session_id
            or e.get("CYANPLOT_CALLER_SESSION")
            or e.get("PUBFIG_CALLER_SESSION")
            or e.get("CODEX_THREAD_ID")
            or e.get("CLAUDE_SESSION_ID")
            or e.get("ANTIGRAVITY_CONVERSATION_ID")
        )
        return HostContext(
            agent=ag,
            label=AGENT_LABELS.get(ag, raw_explicit),
            cwd=cwd,
            session_id=sid,
            pid=os.getppid(),
            detected_via="explicit",
        )

    # 2. Pre-packaged host metadata forwarded from CLI launcher into detached GUI process
    raw_host_json = e.get("CYANPLOT_HOST_JSON") or e.get("PUBFIG_HOST_JSON")
    if raw_host_json:
        try:
            return HostContext.from_dict(json.loads(raw_host_json))
        except Exception:
            pass

    # 3. Well-known Agent environment fingerprints
    if any(e.get(k) for k in ("CODEX_THREAD_ID", "CODEX_SANDBOX", "CODEX_CI", "CODEX_INTERNAL_ORIGINATOR_OVERRIDE")):
        return HostContext(
            agent="codex",
            label=AGENT_LABELS["codex"],
            cwd=cwd,
            session_id=explicit_session_id or e.get("CODEX_THREAD_ID"),
            pid=os.getppid(),
            detected_via="env:codex",
        )

    if any(e.get(k) for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_SESSION_ID")):
        return HostContext(
            agent="claude",
            label=AGENT_LABELS["claude"],
            cwd=cwd,
            session_id=explicit_session_id or e.get("CLAUDE_SESSION_ID"),
            pid=os.getppid(),
            detected_via="env:claude",
        )

    if e.get("ANTIGRAVITY_AGENT") or e.get("ANTIGRAVITY_CONVERSATION_ID"):
        return HostContext(
            agent="antigravity",
            label=AGENT_LABELS["antigravity"],
            cwd=cwd,
            session_id=explicit_session_id or e.get("ANTIGRAVITY_CONVERSATION_ID"),
            pid=os.getppid(),
            detected_via="env:antigravity",
        )

    if e.get("CURSOR_AGENT") or e.get("CURSOR_TRACE_ID"):
        return HostContext(
            agent="cursor",
            label=AGENT_LABELS["cursor"],
            cwd=cwd,
            session_id=explicit_session_id,
            pid=os.getppid(),
            detected_via="env:cursor",
        )

    # 4. Cross-platform parent process chain inspection (Windows / Linux / macOS)
    if env is None:
        for pname in _walk_parent_process_names():
            if "codex" in pname:
                return HostContext(
                    agent="codex",
                    label=AGENT_LABELS["codex"],
                    cwd=cwd,
                    session_id=explicit_session_id,
                    pid=os.getppid(),
                    detected_via=f"proc:{pname}",
                )
            if "claude" in pname:
                return HostContext(
                    agent="claude",
                    label=AGENT_LABELS["claude"],
                    cwd=cwd,
                    session_id=explicit_session_id,
                    pid=os.getppid(),
                    detected_via=f"proc:{pname}",
                )
            if "antigravity" in pname or "agy" in pname:
                return HostContext(
                    agent="antigravity",
                    label=AGENT_LABELS["antigravity"],
                    cwd=cwd,
                    session_id=explicit_session_id,
                    pid=os.getppid(),
                    detected_via=f"proc:{pname}",
                )
            if "cursor" in pname:
                return HostContext(
                    agent="cursor",
                    label=AGENT_LABELS["cursor"],
                    cwd=cwd,
                    session_id=explicit_session_id,
                    pid=os.getppid(),
                    detected_via=f"proc:{pname}",
                )

    return HostContext(
        agent="terminal",
        label=AGENT_LABELS["terminal"],
        cwd=cwd,
        session_id=explicit_session_id,
        pid=os.getppid(),
        detected_via="default",
    )


# ---------------------------------------------------------------------------
# Shared GUI Edit Event Timeline (read by Host Agents via pubfig status / MCP)
# ---------------------------------------------------------------------------

def record_gui_event(spec_path: Optional[str], summary: str, source: str = "gui") -> None:
    """Append a concise GUI edit event so the Host Agent always knows recent manual/AI changes."""
    events = read_recent_gui_events(limit=30)
    events.append(
        {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "spec_path": str(spec_path) if spec_path else None,
            "source": source,
            "summary": summary,
        }
    )
    _atomic_write_json(GUI_EVENTS_FILE, events[-25:])


def read_recent_gui_events(limit: int = 10) -> List[Dict[str, Any]]:
    if not GUI_EVENTS_FILE.exists():
        return []
    try:
        data = json.loads(GUI_EVENTS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data[-limit:]
    except Exception:
        pass
    return []


# ---------------------------------------------------------------------------
# Bidirectional Host Bridge Request Queue (GUI -> MCP/CLI Host Agent -> GUI)
# ---------------------------------------------------------------------------

def _load_bridge_requests() -> List[Dict[str, Any]]:
    if not BRIDGE_REQUESTS_FILE.exists():
        return []
    try:
        data = json.loads(BRIDGE_REQUESTS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def enqueue_gui_request(
    instruction: str,
    spec_path: Optional[str],
    host: HostContext,
    active_ax: int = 0,
    active_series: int = 0,
) -> Dict[str, Any]:
    """Queue a live user command from PubFig Studio for an interactive MCP/IDE Host Agent."""
    reqs = _load_bridge_requests()[-30:]
    req = {
        "id": uuid.uuid4().hex[:10],
        "status": "pending",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "target_host": host.agent,
        "host_session_id": host.session_id,
        "spec_path": str(spec_path) if spec_path else None,
        "active_ax": active_ax,
        "active_series": active_series,
        "instruction": instruction,
        "reply_summary": "",
    }
    reqs.append(req)
    _atomic_write_json(BRIDGE_REQUESTS_FILE, reqs)
    return req


def list_gui_requests(status: Optional[str] = "pending") -> List[Dict[str, Any]]:
    reqs = _load_bridge_requests()
    if status is None:
        return reqs
    return [r for r in reqs if r.get("status") == status]


def complete_gui_request(request_id: str, summary: str, status: str = "completed") -> Optional[Dict[str, Any]]:
    """Mark a queued GUI instruction as completed by the Host Agent."""
    reqs = _load_bridge_requests()
    matched: Optional[Dict[str, Any]] = None
    for r in reqs:
        if r.get("id") == request_id:
            r["status"] = status
            r["reply_summary"] = summary
            r["completed_at"] = datetime.now().isoformat(timespec="seconds")
            matched = r
            break
    if matched is not None:
        _atomic_write_json(BRIDGE_REQUESTS_FILE, reqs)
    return matched


def get_gui_request(request_id: str) -> Optional[Dict[str, Any]]:
    for r in _load_bridge_requests():
        if r.get("id") == request_id:
            return r
    return None
