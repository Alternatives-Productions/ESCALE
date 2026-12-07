"""The MCP door — an outside application uses AZOTH's tools.

MCP (Model Context Protocol) is the common way an AI application — Claude
Code, Claude Desktop, another agent — is given tools. This file is a small
MCP server living inside Houdini: the outside application lists the tools
and calls them, and what it gets is the live scene.

How it stays safe:

- it listens on this machine only (``127.0.0.1``): nothing on the network
  can reach it;
- every request must carry the door's password (a *bearer token*, made once
  and kept in AZOTH's settings);
- a request coming from a web page is refused (the ``Origin`` check);
- it is closed until started from the panel;
- a tool that changes the scene goes through the same gate as in the
  panel: on "ask first" it waits for *Apply* in Houdini.

AZOTH's own memory and its web reader are not offered through the door.

Only Python's own library is used. The protocol is MCP's *streamable HTTP*
in its plainest form: one JSON request, one JSON answer.
"""

from __future__ import annotations

import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import NAME, VERSION

HOST = "127.0.0.1"
PORT = 8910
PATH = "/mcp"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
BODY_MAX = 2_000_000
INSTRUCTIONS = (
    "Tools reading a live Houdini session through AZOTH: node networks, parameters, "
    "errors, geometry, the selection, and Houdini's own manual. Tools that change the "
    "scene may wait for the artist to press Apply in Houdini.")


def _local_origin(origin: str) -> bool:
    host = (urlparse(origin).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


class Door:
    def __init__(self, registry, ctx, token: str, host: str = HOST, port: int = PORT):
        self.registry = registry
        self.ctx = ctx
        self.token = token
        self.host, self.port = host, port
        self._server = None
        self._thread = None

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}{PATH}"

    def command(self) -> str:
        """The line to paste in a terminal to give Claude Code this door."""
        return (f'claude mcp add --transport http azoth-houdini {self.url} '
                f'--header "Authorization: Bearer {self.token}"')

    def start(self) -> None:
        if self._server is not None:
            return
        door = self

        class Handler(_Handler):
            owner = door

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.port = self._server.server_address[1]       # the real one when 0 was asked
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True,
                                        name="azoth-mcp-door")
        self._thread.start()

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self._thread = None

    # -- the protocol ------------------------------------------------------------

    def handle(self, message):
        """One JSON-RPC message in, its answer out (``None`` for a
        notification, which expects none)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Not a JSON-RPC 2.0 message")
        ident = message.get("id")
        method = message.get("method")
        if method is None or "id" not in message:
            return None                                  # a notification, or a stray answer
        params = message.get("params") or {}
        if method == "initialize":
            asked = str(params.get("protocolVersion") or "")
            return _result(ident, {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "azoth-houdini", "title": f"{NAME} in Houdini",
                               "version": VERSION},
                "instructions": INSTRUCTIONS})
        if method == "ping":
            return _result(ident, {})
        if method == "tools/list":
            return _result(ident, {"tools": [
                {"name": tool.name, "description": tool.description,
                 "inputSchema": tool.schema,
                 "annotations": {"readOnlyHint": not tool.changes}}
                for tool in self.registry.tools(mcp_only=True)]})
        if method == "tools/call":
            name = str(params.get("name") or "")
            tool = self.registry.get(name)
            if tool is None or not tool.mcp:
                return _error(ident, -32602, f"Unknown tool: {name}")
            text, failed = self.registry.run(name, params.get("arguments") or {}, self.ctx)
            return _result(ident, {"content": [{"type": "text", "text": text}],
                                   "isError": bool(failed)})
        return _error(ident, -32601, f"Method not found: {method}")


def _result(ident, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


class _Handler(BaseHTTPRequestHandler):
    owner: Door = None                        # set by Door.start
    server_version = "azoth-mcp"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):        # silent: Houdini's console is the artist's
        pass

    def _send(self, status: int, payload=None, headers: dict | None = None) -> None:
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if origin and not _local_origin(origin):
            self._send(403, {"error": "this door only opens to this machine"})
            return False
        given = self.headers.get("Authorization") or ""
        expected = "Bearer " + self.owner.token
        if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
            self._send(401, {"error": "missing or wrong token"},
                       {"WWW-Authenticate": "Bearer"})
            return False
        return True

    def do_POST(self):                        # noqa: N802 - the library's name
        if urlparse(self.path).path != PATH:
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(min(length, BODY_MAX)) if length else b""
        if not self._allowed():
            return
        if length > BODY_MAX:
            self._send(413, {"error": "request too large"})
            return
        try:
            message = json.loads(raw.decode("utf-8"))
        except ValueError:
            self._send(400, _error(None, -32700, "Parse error"))
            return
        if isinstance(message, list):
            answers = [a for a in (self.owner.handle(m) for m in message) if a is not None]
            if answers:
                self._send(200, answers)
            else:
                self._send(202)
            return
        answer = self.owner.handle(message)
        if answer is None:
            self._send(202)
        else:
            self._send(200, answer)

    def do_GET(self):                         # noqa: N802
        # no stream is offered: the protocol asks for a plain refusal
        self._send(405, {"error": "POST only"}, {"Allow": "POST"})

    do_DELETE = do_GET                        # noqa: N815
