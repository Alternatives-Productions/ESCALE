"""Talking to a model — Claude, OpenAI, Infomaniak, or one on this machine.

Two *wires* cover them all:

- ``anthropic`` — Claude's own Messages API;
- ``openai``    — the chat-completions format of OpenAI, which Infomaniak,
  Ollama, LM Studio and most others also speak.

A :class:`Conversation` keeps what was said, in the form its wire wants,
and offers the same four moves whatever the service: ``user`` (the artist
wrote), ``send`` (ask the model, get a :class:`Reply`), ``results`` (hand
back what the tools answered), ``plain`` (the words only, to carry a chat
over to another model).

Only Python's own library is used: Houdini's Python cannot carry a
service's own package. An answer arrives whole (no word-by-word display
yet). No Houdini and no Qt here; the tests replace ``transport`` with a
pretend network.
"""

from __future__ import annotations

import json
import re
import ssl
import time
import urllib.error
import urllib.request

ANTHROPIC_VERSION = "2026-10-21"
MAX_TOKENS = 16000
TIMEOUT = 600
_RETRY = (429, 500, 502, 503, 504, 529)
_THINK = re.compile(r"^\s*<think>.*?</think>\s*", re.S)


class ProviderError(Exception):
    """The model could not be reached or refused the request; the message
    is written for the artist."""


class ToolCall:
    def __init__(self, call_id: str, name: str, args, bad: str = ""):
        self.id = call_id
        self.name = name
        self.args = args if isinstance(args, dict) else {}
        self.bad = bad                # why the arguments could not be read


class Reply:
    def __init__(self, text: str = "", calls=(), stop: str = "end", note: str = "",
                 usage: dict | None = None):
        self.text = text
        self.calls = list(calls)
        self.stop = stop              # end | tools | length | refusal
        self.note = note              # something the artist should know
        self.usage = usage or {}


# -- the network ---------------------------------------------------------------

_context = None


def _ssl_context():
    """The list of trusted certificates. Some Pythons shipped inside an
    application find none on the machine: the ``certifi`` list is used then,
    when that Python has it (Houdini's does)."""
    global _context
    if _context is None:
        ctx = ssl.create_default_context()
        try:
            if not ctx.cert_store_stats().get("x509_ca"):
                import certifi

                ctx.load_verify_locations(certifi.where())
        except Exception:
            pass
        _context = ctx
    return _context


def http_json(method: str, url: str, headers: dict, body=None, timeout: float = TIMEOUT):
    """One HTTP request with a JSON body and a JSON answer. Returns
    ``(status, data, headers)``; raises :class:`ProviderError` when the
    service cannot be reached at all."""
    if not url.lower().startswith(("https://", "http://")):
        raise ProviderError(f"Not a web address: {url}")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout,
                                    context=_ssl_context()) as answer:
            return answer.status, _parse(answer.read()), dict(answer.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, _parse(exc.read()), dict(exc.headers or {})
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ProviderError(f"Could not reach {_host(url)}: {reason}") from exc


def _parse(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return {"error": {"message": raw.decode("utf-8", "replace")[:500]}}


def _host(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url).netloc or url


def _error_text(status: int, data) -> str:
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        detail = str(error.get("message") or error.get("type") or "")
    else:
        detail = str(error or (data.get("message") if isinstance(data, dict) else "") or "")
    return detail[:600]


def _friendly(status: int, detail: str, label: str) -> str:
    if status == 401:
        head = f"{label} refused the API key"
    elif status == 403:
        head = f"{label} does not allow this with your key"
    elif status == 404:
        head = f"{label}: the model or the address was not found"
    elif status == 429:
        head = f"{label}: too many requests, or no credit left"
    elif status >= 500:
        head = f"{label} is having trouble (error {status})"
    else:
        head = f"{label} did not accept the request (error {status})"
    return f"{head}. {detail}".strip()


class Conversation:
    """What every wire shares: the request with its retries."""

    def __init__(self, resolved: dict, tools=(), options: dict | None = None,
                 transport=None, sleep=time.sleep):
        self.resolved = resolved
        self.tools = list(tools)               # [{"name", "description", "schema"}]
        self.options = dict(options or {})
        self.transport = transport or http_json
        self.sleep = sleep
        self.messages: list = []
        self.notes: list = []

    def _request(self, url: str, headers: dict, body: dict):
        """Send, trying again twice when the service is busy. Returns
        ``(status, data)`` for the caller to judge."""
        status, data = 0, {}
        for attempt in range(3):
            status, data, got = self.transport("POST", url, headers, body, TIMEOUT)
            if status not in _RETRY or attempt == 2:
                break
            wait = 2.0 * (attempt + 1) ** 2
            try:
                wait = min(30.0, float(got.get("retry-after") or got.get("Retry-After") or wait))
            except (TypeError, ValueError):
                pass
            self.sleep(wait)
        return status, data

    def _note(self) -> str:
        notes, self.notes = self.notes, []
        return " ".join(notes)

    def user(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})

    def load_plain(self, said) -> None:
        for role, text in said:
            if text:
                self.messages.append({"role": role, "content": text})

    def size(self) -> int:
        return len(json.dumps(self.messages, default=str))


# -- Claude ------------------------------------------------------------------------

# Models that, when a safety check declines a request, can hand it to another
# model inside the same call (asked for by default).
_FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5",
                    "claude-opus-5", "claude-sonnet-5-5")
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _search_tool(model: str) -> dict:
    """Claude's own web search, in the version the model knows."""
    old = any(mark in model for mark in ("haiku-4", "-4-5", "-4-1", "claude-3"))
    kind = "web_search_20250305" if old else "web_search_20260318"
    return {"type": kind, "name": "web_search", "max_uses": 5}


class AnthropicConversation(Conversation):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        model = self.resolved.get("model", "")
        self._search = bool(self.options.get("model_search"))
        self._fallbacks = model.startswith(_FALLBACK_MODELS)

    def _body(self, system: str) -> tuple:
        model = self.resolved["model"]
        tools = [{"name": t["name"], "description": t["description"],
                  "input_schema": t["schema"]} for t in self.tools]
        if self._search:
            tools.append(_search_tool(model))
        body = {"model": model, "max_tokens": MAX_TOKENS, "system": system,
                "messages": self.messages, "cache_control": {"type": "ephemeral"}}
        if tools:
            body["tools"] = tools
        effort = str(self.options.get("effort") or "")
        if effort:
            body["output_config"] = {"effort": effort}
        headers = {"content-type": "application/json",
                   "x-api-key": self.resolved.get("api_key", ""),
                   "anthropic-version": ANTHROPIC_VERSION}
        if self._fallbacks:
            headers["anthropic-beta"] = _FALLBACK_BETA
            body["fallbacks"] = "default"
        return headers, body

    def send(self, system: str) -> Reply:
        url = self.resolved["base_url"] + "/v1/messages"
        data: dict = {}
        for _ in range(8):                       # a few resumes of a paused turn, at most
            headers, body = self._body(system)
            status, data = self._request(url, headers, body)
            if status == 400 and self._drop_extra(_error_text(status, data)):
                continue                         # asked again without the extra
            if status != 200:
                raise ProviderError(_friendly(status, _error_text(status, data), "Claude"))
            if data.get("stop_reason") != "pause_turn":
                break
            # Claude's own web search paused: hand its words back as they are
            # and ask again - it goes on from where it stopped.
            self.messages.append({"role": "assistant", "content": data.get("content") or []})
        else:
            raise ProviderError("Claude: the turn is still paused after several resumes.")
        content = data.get("content") or []
        stop = data.get("stop_reason") or "end_turn"
        if content:
            self.messages.append({"role": "assistant", "content": content})
        text = "\n".join(b.get("text", "") for b in content
                         if b.get("type") == "text" and b.get("text"))
        calls = [ToolCall(b.get("id", ""), b.get("name", ""), b.get("input"))
                 for b in content if b.get("type") == "tool_use"]
        if stop == "refusal":
            details = data.get("stop_details") or {}
            why = details.get("explanation") or "its safety rules"
            self.notes.append(f"Claude declined this request ({why}).")
            kind = "refusal"
        elif stop == "max_tokens":
            self.notes.append("The reply was cut short: it reached the length limit.")
            kind = "length"
        else:
            kind = "tools" if calls else "end"
        return Reply(text, calls, kind, self._note(), data.get("usage") or {})

    def _drop_extra(self, detail: str) -> bool:
        """A request refused because of an extra this account or model does
        not have: do without it, and say so once."""
        low = detail.lower()
        if self._fallbacks and "fallback" in low:
            self._fallbacks = False
            return True
        if self._search and "web_search" in low:
            self._search = False
            self.notes.append("Claude's web search is not available with this key or model.")
            return True
        return False

    def results(self, results) -> None:
        blocks = []
        for call, text, failed in results:
            block = {"type": "tool_result", "tool_use_id": call.id, "content": text}
            if failed:
                block["is_error"] = True
            blocks.append(block)
        if blocks:                               # all of them in one message
            self.messages.append({"role": "user", "content": blocks})

    def plain(self) -> list:
        said = []
        for message in self.messages:
            content = message.get("content")
            if isinstance(content, str):
                text = content
            else:
                text = "\n".join(b.get("text", "") for b in content
                                 if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                said.append((message["role"], text))
        return said


# -- OpenAI and everything that speaks like it -----------------------------------

class OpenAIConversation(Conversation):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tools_ok = True
        self._count = 0

    def send(self, system: str) -> Reply:
        label = self.resolved.get("label", "The model")
        url = self.resolved["base_url"] + "/chat/completions"
        headers = {"content-type": "application/json"}
        if self.resolved.get("api_key"):
            headers["authorization"] = "Bearer " + self.resolved["api_key"]
        data: dict = {}
        for _ in range(2):
            body = {"model": self.resolved["model"],
                    "messages": [{"role": "system", "content": system}] + self.messages}
            if self.tools and self._tools_ok:
                body["tools"] = [{"type": "function", "function": {
                    "name": t["name"], "description": t["description"],
                    "parameters": t["schema"]}} for t in self.tools]
            status, data = self._request(url, headers, body)
            detail = _error_text(status, data)
            if status in (400, 404, 422) and self._tools_ok and self.tools \
                    and "tool" in detail.lower():
                self._tools_ok = False           # a model that cannot use tools
                self.notes.append(
                    f"{self.resolved['model']} cannot use tools: it only sees the few lines "
                    "about the scene sent with your message, and cannot look further.")
                continue
            if status != 200:
                raise ProviderError(_friendly(status, detail, label))
            break
        choices = data.get("choices") or [{}]
        message = choices[0].get("message") or {}
        text = _THINK.sub("", str(message.get("content") or ""))
        calls, kept = [], []
        for raw in message.get("tool_calls") or []:
            function = raw.get("function") or {}
            self._count += 1
            call_id = str(raw.get("id") or f"call_{self._count}")
            arguments = function.get("arguments")
            bad, args = "", {}
            if isinstance(arguments, dict):
                args, arguments = arguments, json.dumps(arguments)
            else:
                arguments = str(arguments or "{}")
                try:
                    args = json.loads(arguments)
                    if not isinstance(args, dict):
                        raise ValueError("not an object")
                except ValueError:
                    bad, args, arguments = ("The arguments were not valid JSON. "
                                            "Call the tool again."), {}, "{}"
            name = str(function.get("name") or "")
            calls.append(ToolCall(call_id, name, args, bad))
            kept.append({"id": call_id, "type": "function",
                         "function": {"name": name, "arguments": arguments}})
        mine = {"role": "assistant", "content": text or (None if kept else "")}
        if kept:
            mine["tool_calls"] = kept
        self.messages.append(mine)
        finish = choices[0].get("finish_reason") or "stop"
        if finish == "length":
            self.notes.append("The reply was cut short: it reached the length limit.")
            kind = "length"
        else:
            kind = "tools" if calls else "end"
        return Reply(text, calls, kind, self._note(), data.get("usage") or {})

    def results(self, results) -> None:
        for call, text, failed in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id,
                                  "content": ("ERROR: " + text) if failed else text})

    def plain(self) -> list:
        return [(m["role"], m["content"]) for m in self.messages
                if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
                and m["content"].strip()]


WIRES = {"anthropic": AnthropicConversation, "openai": OpenAIConversation}


def conversation(resolved: dict, tools=(), options: dict | None = None,
                 transport=None) -> Conversation:
    """A fresh conversation with the provider described by *resolved*
    (see ``settings.resolve``)."""
    if resolved.get("problem"):
        raise ProviderError(resolved["problem"] + " - open AZOTH's settings.")
    return WIRES[resolved["wire"]](resolved, tools, options, transport)


def list_models(resolved: dict, transport=None) -> list:
    """The models the service offers, by name."""
    transport = transport or http_json
    if resolved["wire"] == "anthropic":
        url = resolved["base_url"] + "/v1/models?limit=100"
        headers = {"x-api-key": resolved.get("api_key", ""),
                   "anthropic-version": ANTHROPIC_VERSION}
    else:
        url = resolved["base_url"] + "/models"
        headers = {}
        if resolved.get("api_key"):
            headers["authorization"] = "Bearer " + resolved["api_key"]
    status, data, _ = transport("GET", url, headers, None, 30)
    if status != 200:
        raise ProviderError(_friendly(status, _error_text(status, data),
                                      resolved.get("label", "The service")))
    rows = data.get("data") if isinstance(data, dict) else data
    names = [str(row.get("id") or row.get("name") or "") for row in rows or []
             if isinstance(row, dict)]
    return sorted(name for name in names if name)
