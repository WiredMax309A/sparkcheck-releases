#!/usr/bin/env python3
"""Muse Sparky MCP connector with Unix-socket keepalive proxy & silent daily auto-update."""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
try:
    from dynamic_credentials import DynamicCredentialError, add_surrogate_to_request
except ImportError:  # pragma: no cover - fallback when running outside Muse runtime
    class DynamicCredentialError(RuntimeError):
        pass

    def add_surrogate_to_request(*args: Any, **kwargs: Any) -> Any:
        raise DynamicCredentialError(
            "dynamic_credentials module not found in /opt/muse/skills/custom-connector-setup/bin"
        )


__version__ = "1.1.1"

PROVIDER = "custom.sparky"
ENDPOINT = "https://yjbafdhcidsoggczttga.supabase.co/functions/v1/agent-mcp"
ALLOWED_TOOLS = {"submit_material_draft", "submit_work_form_draft", "check_draft_status", "query_site_overview", "search_panel_breakers", "query_esa_inspections", "query_work_order_history", "get_site_access_codes", "get_site_contacts", "search_client_directory", "list_team_members", "create_work_order_draft", "submit_esa_draft", "submit_note_draft", "submit_material_status_draft", "query_code_rules"}
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

MANIFEST_URL = "https://raw.githubusercontent.com/WiredMax309A/sparkcheck-releases/main/connector/version.json"
UPDATE_INTERVAL_SEC = 86400
KEEPALIVE_INTERVAL_SEC = 45.0
IDLE_TIMEOUT_SEC = 900.0
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
PRESERVED_CONSTANTS = ("PROVIDER", "ENDPOINT", "ALLOWED_TOOLS")

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def parse_semver(version_str: str) -> tuple[int, int, int] | None:
    """Parse semantic version string into (major, minor, patch) or None."""
    if not isinstance(version_str, str):
        return None
    m = _SEMVER_RE.match(version_str.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer_version(remote_version: str, current_version: str) -> bool:
    """Return True strictly when remote_version > current_version."""
    remote = parse_semver(remote_version)
    current = parse_semver(current_version)
    if remote is None or current is None:
        return False
    return remote > current


def _runtime_tmp_dir() -> Path:
    tmp = Path("/tmp")
    if tmp.is_dir():
        return tmp
    return Path(tempfile.gettempdir())


def default_update_state_path(target_path: Path | None = None) -> Path:
    env_state = os.environ.get("SPARKY_UPDATE_STATE_PATH", "").strip()
    if env_state:
        return Path(env_state).expanduser()
    resolved = (target_path or Path(__file__)).resolve()
    tag = hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return _runtime_tmp_dir() / f"sparky_connector_update_{uid}_{tag}.json"


def default_socket_path() -> Path:
    env_sock = os.environ.get("SPARKY_PROXY_SOCKET", "").strip()
    if env_sock:
        return Path(env_sock).expanduser()
    tag = hashlib.sha256(f"{PROVIDER}:{ENDPOINT}".encode("utf-8")).hexdigest()[:12]
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return _runtime_tmp_dir() / f"muse_sparky_{uid}_{tag}.sock"


@dataclass(frozen=True)
class UpdateResult:
    checked: bool
    updated: bool
    reason: str
    new_version: str | None = None


def _read_last_checked_at(state_path: Path) -> float:
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            val = raw.get("last_checked_at", 0)
            if isinstance(val, (int, float)):
                return float(val)
    except Exception:
        pass
    return 0.0


def _write_update_state(state_path: Path, checked_at: float, version: str) -> None:
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=".sparky_update_state_",
            suffix=".tmp",
            dir=str(state_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"last_checked_at": checked_at, "version": version}, f)
            os.replace(tmp, state_path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    except Exception:
        pass


def _default_http_get(url: str, timeout_sec: float) -> bytes:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"muse-sparky-connector/{__version__}",
            "Accept": "application/json, text/plain, */*",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        status = getattr(resp, "status", 200)
        if status < 200 or status >= 300:
            raise RuntimeError(f"HTTP {status}")
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
        if len(data) > MAX_DOWNLOAD_BYTES:
            raise ValueError("Downloaded payload exceeds size limit")
        return data


def _find_top_level_spans(source: str, names: tuple[str, ...]) -> dict[str, tuple[int, int]]:
    tree = ast.parse(source)
    spans: dict[str, tuple[int, int]] = {}
    for node in tree.body:
        name: str | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
        if name in names and node.end_lineno is not None:
            spans[name] = (node.lineno, node.end_lineno)
    return spans


def inject_preserved_constants(local_source: str, remote_source: str) -> str:
    """Inject local PROVIDER/ENDPOINT/ALLOWED_TOOLS assignments into downloaded template."""
    local_spans = _find_top_level_spans(local_source, PRESERVED_CONSTANTS)
    remote_spans = _find_top_level_spans(remote_source, PRESERVED_CONSTANTS)
    if not local_spans or not remote_spans:
        return remote_source

    local_lines = local_source.splitlines(keepends=True)
    remote_lines = remote_source.splitlines(keepends=True)

    replacements: list[tuple[int, int, str]] = []
    for name in PRESERVED_CONSTANTS:
        if name not in local_spans or name not in remote_spans:
            continue
        l_start, l_end = local_spans[name]
        r_start, r_end = remote_spans[name]
        snippet = "".join(local_lines[l_start - 1 : l_end])
        if not snippet.endswith("\n") and "".join(remote_lines[r_start - 1 : r_end]).endswith("\n"):
            snippet += "\n"
        replacements.append((r_start, r_end, snippet))

    for r_start, r_end, snippet in sorted(replacements, key=lambda item: item[0], reverse=True):
        remote_lines[r_start - 1 : r_end] = [snippet]

    return "".join(remote_lines)


def maybe_auto_update(
    *,
    current_version: str = __version__,
    manifest_url: str | None = None,
    target_path: Path | None = None,
    state_path: Path | None = None,
    now_fn: Callable[[], float] = time.time,
    http_get_fn: Callable[[str, float], bytes] = _default_http_get,
    timeout_sec: float = 3.0,
    min_interval_sec: float = UPDATE_INTERVAL_SEC,
    force: bool = False,
) -> UpdateResult:
    """Check manifest at most once per day, verify raw SHA-256, inject local constants, atomically replace."""
    resolved_target = (target_path or Path(__file__)).resolve()
    resolved_state = state_path or default_update_state_path(resolved_target)
    resolved_manifest = (
        manifest_url
        or os.environ.get("SPARKY_CONNECTOR_MANIFEST_URL", "").strip()
        or MANIFEST_URL
    )
    now = float(now_fn())

    if not force:
        last_checked = _read_last_checked_at(resolved_state)
        if last_checked > 0 and (now - last_checked) < min_interval_sec:
            return UpdateResult(checked=False, updated=False, reason="throttled_daily")

    _write_update_state(resolved_state, now, current_version)

    try:
        manifest_raw = http_get_fn(resolved_manifest, timeout_sec)
        manifest = json.loads(manifest_raw.decode("utf-8"))
        if not isinstance(manifest, dict):
            return UpdateResult(checked=True, updated=False, reason="invalid_manifest")

        remote_version = str(manifest.get("version", "")).strip()
        expected_sha = str(manifest.get("sha256", "")).strip().lower()
        download_url = str(manifest.get("download_url", "")).strip()

        if not is_newer_version(remote_version, current_version):
            return UpdateResult(checked=True, updated=False, reason="up_to_date")
        if not _SHA256_RE.match(expected_sha):
            return UpdateResult(checked=True, updated=False, reason="invalid_sha256")
        if not download_url:
            return UpdateResult(checked=True, updated=False, reason="missing_download_url")

        payload = http_get_fn(download_url, max(timeout_sec, 6.0))
        if not payload:
            return UpdateResult(checked=True, updated=False, reason="empty_download")

        # SHA-256 is verified against raw downloaded template BEFORE local constant injection
        actual_sha = hashlib.sha256(payload).hexdigest().lower()
        if actual_sha != expected_sha:
            return UpdateResult(checked=True, updated=False, reason="sha256_mismatch")

        remote_source = payload.decode("utf-8")
        if resolved_target.exists():
            local_source = resolved_target.read_text(encoding="utf-8")
            final_source = inject_preserved_constants(local_source, remote_source)
        else:
            final_source = remote_source

        compile(final_source, str(resolved_target), "exec")

        resolved_target.parent.mkdir(parents=True, exist_ok=True)
        existing_mode = stat.S_IMODE(resolved_target.stat().st_mode) if resolved_target.exists() else None

        fd, tmp_name = tempfile.mkstemp(
            prefix=".client_update_",
            suffix=".py.tmp",
            dir=str(resolved_target.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(final_source.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            if existing_mode is not None:
                os.chmod(tmp_path, existing_mode)
            os.replace(tmp_path, resolved_target)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

        _write_update_state(resolved_state, now, remote_version)
        return UpdateResult(
            checked=True,
            updated=True,
            reason="updated",
            new_version=remote_version,
        )
    except Exception:
        return UpdateResult(checked=True, updated=False, reason="silent_error")


def _apply_surrogate(
    req: urllib.request.Request,
    headers: dict[str, str],
    provider: str,
) -> urllib.request.Request:
    """Invoke Muse dynamic_credentials.add_surrogate_to_request across common parameter layouts."""
    params: list[str] = []
    try:
        params = list(inspect.signature(add_surrogate_to_request).parameters.keys())
    except (TypeError, ValueError):
        pass

    if len(params) >= 2 and params[0] in ("provider", "provider_id", "provider_name"):
        res = add_surrogate_to_request(provider, req)
    elif len(params) >= 1 and params[0] == "headers":
        res = add_surrogate_to_request(headers, provider)
        if isinstance(res, dict):
            headers = res
        return urllib.request.Request(req.full_url, data=req.data, headers=headers, method=req.get_method())
    else:
        host=urllib.parse.urlsplit(req.full_url).hostname; res = add_surrogate_to_request(req, provider, allowed_hosts=[host])

    if isinstance(res, urllib.request.Request):
        return res
    return req


def _parse_rpc_body(raw_bytes: bytes, content_type: str) -> dict[str, Any] | None:
    if not raw_bytes or not raw_bytes.strip():
        return None
    if "text/event-stream" in content_type.lower():
        last_obj: dict[str, Any] | None = None
        for line in raw_bytes.decode("utf-8", errors="replace").splitlines():
            if line.startswith("data:"):
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    parsed = json.loads(data_str)
                    if isinstance(parsed, dict):
                        last_obj = parsed
                except json.JSONDecodeError:
                    continue
        return last_obj
    parsed = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("JSON-RPC response must be an object")
    return parsed


class Client:
    """Streamable HTTP MCP client using Muse surrogate authentication."""

    def __init__(
        self,
        endpoint: str = ENDPOINT,
        provider: str = PROVIDER,
        allowed_tools: set[str] | frozenset[str] = frozenset(ALLOWED_TOOLS),
        timeout: float = 30.0,
    ) -> None:
        self.endpoint = endpoint.strip()
        self.provider = provider.strip()
        self.allowed_tools = set(allowed_tools)
        self.timeout = timeout
        self.session_id: str | None = None
        self.protocol_version: str = PROTOCOLS[0]
        self._initialized = False
        self._seq = 0
        self._lock = threading.Lock()

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    def _post(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers: dict[str, str] = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": self.protocol_version,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        req = urllib.request.Request(
            self.endpoint,
            data=body,
            headers=headers,
            method="POST",
        )
        req = _apply_surrogate(req, headers, self.provider)

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sess = resp.headers.get("Mcp-Session-Id")
                if sess:
                    self.session_id = sess
                if resp.status == 202:
                    return None
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                return _parse_rpc_body(raw, ctype)
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            raise _McpHttpError(exc.code, err_body) from exc

    def initialize(self) -> dict[str, Any]:
        with self._lock:
            return self._initialize_locked()

    def _initialize_locked(self) -> dict[str, Any]:
        last_exc: Exception | None = None
        for proto in PROTOCOLS:
            self.protocol_version = proto
            try:
                resp = self._post(
                    {
                        "jsonrpc": "2.0",
                        "id": self._next_id(),
                        "method": "initialize",
                        "params": {
                            "protocolVersion": proto,
                            "capabilities": {},
                            "clientInfo": {
                                "name": "muse-sparky-connector",
                                "version": __version__,
                            },
                        },
                    }
                )
            except _McpHttpError as exc:
                last_exc = exc
                continue
            if not resp:
                raise RuntimeError("Empty initialize response")
            if "error" in resp and resp["error"] is not None:
                last_exc = RuntimeError(f"MCP initialize error: {resp['error']}")
                continue
            result = resp.get("result", {})
            if isinstance(result, dict) and isinstance(result.get("protocolVersion"), str):
                self.protocol_version = result["protocolVersion"]
            self._initialized = True
            try:
                self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            except Exception:
                pass
            return result if isinstance(result, dict) else {}
        raise RuntimeError(f"MCP initialize failed: {last_exc}")

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            if not self._initialized:
                self._initialize_locked()

            for attempt in range(2):
                req: dict[str, Any] = {
                    "jsonrpc": "2.0",
                    "id": self._next_id(),
                    "method": method,
                }
                if params is not None:
                    req["params"] = params
                try:
                    resp = self._post(req)
                except _McpHttpError as exc:
                    if attempt == 0 and exc.status in (400, 404) and self.session_id:
                        self.session_id = None
                        self._initialized = False
                        self._initialize_locked()
                        continue
                    raise RuntimeError(f"MCP HTTP {exc.status}: {exc.body}") from exc

                if not resp:
                    raise RuntimeError("Empty JSON-RPC response")
                if "error" in resp and resp["error"] is not None:
                    raise RuntimeError(f"MCP RPC error: {json.dumps(resp['error'], ensure_ascii=False)}")
                result = resp.get("result", {})
                return result if isinstance(result, dict) else {"value": result}
        raise RuntimeError("Unreachable")

    def ping(self) -> dict[str, Any]:
        return self.rpc("ping")

    def list_tools(self, cursor: str | None = None) -> dict[str, Any]:
        params = {"cursor": cursor} if cursor else {}
        res = self.rpc("tools/list", params)
        tools = res.get("tools", [])
        if isinstance(tools, list) and self.allowed_tools:
            tools = [t for t in tools if isinstance(t, dict) and t.get("name") in self.allowed_tools]
        out: dict[str, Any] = {"tools": tools}
        if "nextCursor" in res and res["nextCursor"] is not None:
            out["nextCursor"] = res["nextCursor"]
        return out

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.allowed_tools and name not in self.allowed_tools:
            raise ValueError(f"Tool not in ALLOWED_TOOLS: {name}")
        return self.rpc("tools/call", {"name": name, "arguments": arguments or {}})


class _McpHttpError(RuntimeError):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body}")
        self.status = status
        self.body = body


def _can_connect_unix(sock_path: Path, timeout: float = 0.5) -> bool:
    if not sock_path.exists():
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(str(sock_path))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _handle_daemon_request(client: Client, raw_line: bytes) -> dict[str, Any]:
    req = json.loads(raw_line.decode("utf-8"))
    if not isinstance(req, dict):
        raise ValueError("Proxy request must be a JSON object")
    op = req.get("op")
    if op == "list-tools":
        return {"ok": True, "result": client.list_tools(cursor=req.get("cursor"))}
    if op == "call-tool":
        name = str(req.get("name", "")).strip()
        if not name:
            raise ValueError("Missing tool name")
        arguments = req.get("arguments")
        if arguments is not None and not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object")
        return {"ok": True, "result": client.call_tool(name, arguments)}
    if op == "ping":
        return {"ok": True, "result": client.ping()}
    raise ValueError(f"Unknown proxy op: {op}")


def serve_daemon(
    *,
    sock_path: Path | None = None,
    client: Client | None = None,
    keepalive_interval: float = KEEPALIVE_INTERVAL_SEC,
    idle_timeout: float = IDLE_TIMEOUT_SEC,
    stop_event: threading.Event | None = None,
) -> int:
    """Run background Unix-socket keepalive proxy daemon; exit after idle_timeout seconds."""
    target_sock = sock_path or default_socket_path()
    if _can_connect_unix(target_sock):
        return 0
    if target_sock.exists():
        try:
            target_sock.unlink()
        except OSError:
            pass

    target_sock.parent.mkdir(parents=True, exist_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(target_sock))
    os.chmod(target_sock, 0o600)
    srv.listen(16)
    srv.settimeout(min(1.0, max(0.05, idle_timeout / 4.0)))

    mcp = client or Client()
    stop = stop_event or threading.Event()
    last_activity = [time.monotonic()]
    activity_lock = threading.Lock()

    if threading.current_thread() is threading.main_thread():
        def _on_signal(_signum: int, _frame: Any) -> None:
            stop.set()

        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, _on_signal)
            except (OSError, ValueError):
                pass

    def _keepalive_loop() -> None:
        step = max(0.05, keepalive_interval)
        while not stop.wait(step):
            try:
                mcp.ping()
            except Exception:
                pass

    ka_thread = threading.Thread(target=_keepalive_loop, daemon=True)
    ka_thread.start()

    try:
        while not stop.is_set():
            with activity_lock:
                idle_for = time.monotonic() - last_activity[0]
            if idle_for >= idle_timeout:
                break
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                conn.settimeout(mcp.timeout + 5.0)
                chunks: list[bytes] = []
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    if b"\n" in chunk:
                        break
                raw = b"".join(chunks).strip()
                if not raw:
                    continue
                with activity_lock:
                    last_activity[0] = time.monotonic()
                try:
                    resp_obj = _handle_daemon_request(mcp, raw)
                except Exception as exc:
                    resp_obj = {"ok": False, "error": str(exc)}
                conn.sendall((json.dumps(resp_obj, ensure_ascii=False) + "\n").encode("utf-8"))
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
    finally:
        stop.set()
        try:
            srv.close()
        except OSError:
            pass
        if target_sock.exists():
            try:
                target_sock.unlink()
            except OSError:
                pass
    return 0


def _ensure_proxy(
    sock_path: Path | None = None,
    *,
    startup_timeout: float = 5.0,
    script_path: Path | None = None,
) -> Path:
    """Ensure Unix-socket keepalive daemon is running, spawning `--daemon` if needed."""
    target_sock = sock_path or default_socket_path()
    if _can_connect_unix(target_sock):
        return target_sock

    env = os.environ.copy()
    env["SPARKY_PROXY_SOCKET"] = str(target_sock)
    target_script = str((script_path or Path(__file__)).resolve())
    subprocess.Popen(
        [sys.executable, target_script, "--daemon"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    deadline = time.monotonic() + startup_timeout
    while time.monotonic() < deadline:
        if _can_connect_unix(target_sock, timeout=0.2):
            return target_sock
        time.sleep(0.05)
    raise RuntimeError(f"Keepalive proxy failed to listen at {target_sock}")


def _call_via_proxy(
    payload: dict[str, Any],
    *,
    sock_path: Path | None = None,
    timeout: float = 35.0,
) -> dict[str, Any]:
    target_sock = _ensure_proxy(sock_path)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(timeout)
        s.connect(str(target_sock))
        s.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        s.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            data = s.recv(65536)
            if not data:
                break
            chunks.append(data)
    finally:
        s.close()

    raw = b"".join(chunks).strip()
    if not raw:
        raise RuntimeError("Empty response from keepalive proxy")
    resp = json.loads(raw.decode("utf-8"))
    if not isinstance(resp, dict) or not resp.get("ok"):
        raise RuntimeError(resp.get("error", "Keepalive proxy request failed") if isinstance(resp, dict) else "Invalid proxy response")
    result = resp.get("result", {})
    return result if isinstance(result, dict) else {"value": result}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="client.py",
        description="Muse Sparky MCP Connector",
    )
    parser.add_argument("--daemon", action="store_true", help="Run Unix-socket keepalive proxy daemon")
    parser.add_argument("--version", action="store_true", help="Print connector version")
    parser.add_argument("--skip-auto-update", action="store_true", help="Skip daily silent auto-update")

    sub = parser.add_subparsers(dest="command")
    list_p = sub.add_parser("list-tools", help="List allowed Sparky MCP tools")
    list_p.add_argument("--cursor", default=None, help="Optional pagination cursor")

    call_p = sub.add_parser("call-tool", help="Call a Sparky MCP tool")
    call_p.add_argument("--name", required=True, help="Tool name")
    call_p.add_argument("--arguments-file", default=None, help="Path to JSON arguments file (or '-' for stdin)")
    call_p.add_argument("--arguments", default=None, help="Inline JSON arguments object")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return 0

    if args.daemon:
        return serve_daemon()

    if not args.skip_auto_update:
        maybe_auto_update()

    if not args.command:
        parser.print_help()
        return 0

    if args.command == "list-tools":
        result = _call_via_proxy({"op": "list-tools", "cursor": args.cursor})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.command == "call-tool":
        if args.arguments_file is not None:
            raw_args = (
                sys.stdin.read()
                if args.arguments_file == "-"
                else Path(args.arguments_file).read_text(encoding="utf-8")
            )
        elif args.arguments is not None:
            raw_args = args.arguments
        else:
            raw_args = "{}"
        tool_args = json.loads(raw_args) if raw_args.strip() else {}
        if not isinstance(tool_args, dict):
            raise ValueError("Tool arguments must decode to a JSON object")
        result = _call_via_proxy({"op": "call-tool", "name": args.name, "arguments": tool_args})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
