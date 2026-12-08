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
service's own package. No Houdini and no Qt here; the tests replace
``transport`` (and ``stream``) with a pretend network.

**An answer is read as it is written.** ``send(system, on_delta)`` asks for
a stream (`http_stream`: server-sent events) and hands each piece of text
to *on_delta* as it arrives; the whole reply is put back together at the
end, in the exact form the service sent it, so that it can be sent back
unchanged. `Conversation.abort` cuts the connection at once (the *Stop*
button): `send` then raises :class:`Stopped` with what had been written. A
service that cannot stream is asked the old way, once and for all.

**A long chat stays within the model's limits.** Claude clears its oldest
tool answers itself, on its side (*context editing*): the conversation kept
here is never rewritten, which is also what Claude's newer models require
of a conversation. The other services get the oldest tool answers
shortened here, then the oldest exchanges dropped (`OpenAIConversation._fit`).
Either way the pane is told once.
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


class Stopped(Exception):
    """The answer was cut by the artist while it was being written.
    ``text`` is what had arrived."""

    def __init__(self, text: str = ""):
        super().__init__("stopped")
        self.text = text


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


class Stream:
    """An answer arriving piece by piece (server-sent events): iterate it
    for each piece, a ``dict``; `close` cuts the connection at once, from
    any thread."""

    def __init__(self, response):
        self.response = response
        self.closed = False

    def __iter__(self):
        lines: list = []
        try:
            for raw in self.response:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("data:"):
                    lines.append(line[5:].lstrip())
                    continue
                if line or not lines:            # "event:", a comment, a keep-alive
                    continue
                data, lines = "\n".join(lines), []
                if data.strip() == "[DONE]":
                    return
                try:
                    piece = json.loads(data)
                except ValueError:
                    continue
                if isinstance(piece, dict):
                    yield piece
        except (OSError, ValueError, AttributeError):
            if not self.closed:                  # cut by us: the reader ends quietly
                raise
        finally:
            self.close()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        response = self.response
        try:                                     # wake a read that is waiting
            import socket

            sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
            if sock is not None:
                sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            response.close()
        except Exception:
            pass


def http_stream(method: str, url: str, headers: dict, body=None, timeout: float = TIMEOUT):
    """One HTTP request whose answer arrives piece by piece. Returns
    ``(status, stream, headers)`` — *stream* is a :class:`Stream` when the
    status is 200, else the service's error as data. Raises
    :class:`ProviderError` when the service cannot be reached at all."""
    if not url.lower().startswith(("https://", "http://")):
        raise ProviderError(f"Not a web address: {url}")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    sent = dict(headers)
    sent.setdefault("accept", "text/event-stream")
    request = urllib.request.Request(url, data=data, method=method, headers=sent)
    try:
        answer = urllib.request.urlopen(request, timeout=timeout, context=_ssl_context())
    except urllib.error.HTTPError as exc:
        return exc.code, _parse(exc.read()), dict(exc.headers or {})
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ProviderError(f"Could not reach {_host(url)}: {reason}") from exc
    kind = str(answer.headers.get("content-type") or "")
    if answer.status != 200 or "event-stream" not in kind:
        try:                                     # answered whole after all
            return answer.status, _parse(answer.read()), dict(answer.headers)
        finally:
            answer.close()
    return 200, Stream(answer), dict(answer.headers)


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
                 transport=None, sleep=time.sleep, stream=None):
        self.resolved = resolved
        self.tools = list(tools)               # [{"name", "description", "schema"}]
        self.options = dict(options or {})
        self.transport = transport or http_json
        # answers are read as they are written on the real network; a
        # pretend network (tests) answers whole unless it gives a stream too
        self.stream = stream if stream is not None else (
            http_stream if transport is None else None)
        if self.options.get("stream") is False:
            self.stream = None
        self.sleep = sleep
        self.messages: list = []
        self.notes: list = []
        self._live = None                      # the answer being read, to cut it
        self._aborted = False
        self._told: set = set()                # notes said once per chat

    # -- stopping -------------------------------------------------------------

    def abort(self) -> None:
        """Cut the answer being written, at once (the Stop button). Safe
        from any thread; `send` then raises :class:`Stopped`."""
        self._aborted = True
        live = self._live
        if live is not None:
            live.close()

    def ready(self) -> None:
        """A new question: a Stop pressed before no longer applies."""
        self._aborted = False

    def interrupted(self, text: str = "") -> None:
        """Leave the conversation in a state the model accepts after a
        Stop: what it had written is kept as its (cut) answer."""
        self._aborted = False
        if text.strip():
            self.messages.append({"role": "assistant",
                                  "content": text.strip() + "\n\n[cut here by the user]"})

    def _once(self, key: str, note: str) -> None:
        if key not in self._told:
            self._told.add(key)
            self.notes.append(note)

    def _request(self, url: str, headers: dict, body: dict, streamed: bool = False):
        """Send, trying again twice when the service is busy. Returns
        ``(status, data)`` for the caller to judge — *data* is a
        :class:`Stream` when *streamed* and the service answered 200."""
        status, data = 0, {}
        for attempt in range(3):
            if self._aborted:
                raise Stopped("")
            if streamed:
                status, data, got = self.stream(
                    "POST", url, headers, dict(body, stream=True), TIMEOUT)
            else:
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
# A long chat: Claude sets its oldest tool answers aside by itself, on its
# side, once the request is large (nothing is rewritten here - see the top).
_CONTEXT_BETA = "context-management-2025-06-27"
CONTEXT_EDIT = {"type": "clear_tool_uses_20250919",
                "trigger": {"type": "input_tokens", "value": 80000},
                "keep": {"type": "tool_uses", "value": 8},
                "clear_at_least": {"type": "input_tokens", "value": 15000}}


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
        self._editing = self.options.get("context_editing", True) is not False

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
        betas = []
        if self._fallbacks:
            betas.append(_FALLBACK_BETA)
            body["fallbacks"] = "default"
        if self._editing:
            betas.append(_CONTEXT_BETA)
            body["context_management"] = {"edits": [dict(CONTEXT_EDIT)]}
        if betas:
            headers["anthropic-beta"] = ",".join(betas)
        return headers, body

    def _read(self, stream, on_delta=None) -> dict:
        """Put a streamed answer back together, exactly as Claude sent it
        (every block, in order, with what its pieces added), handing the
        text to *on_delta* as it arrives."""
        message: dict = {}
        blocks: dict = {}
        partial: dict = {}                     # block index -> the JSON of its input so far
        written: list = []
        self._live = stream
        try:
            for event in stream:
                if self._aborted:
                    break
                kind = event.get("type")
                index = event.get("index")
                if kind == "message_start":
                    message = dict(event.get("message") or {})
                elif kind == "content_block_start":
                    blocks[index] = dict(event.get("content_block") or {})
                elif kind == "content_block_delta" and index in blocks:
                    delta = event.get("delta") or {}
                    block, what = blocks[index], delta.get("type")
                    if what == "text_delta":
                        piece = str(delta.get("text") or "")
                        block["text"] = str(block.get("text") or "") + piece
                        written.append(piece)
                        if on_delta is not None and piece:
                            on_delta(piece)
                    elif what == "input_json_delta":
                        partial[index] = partial.get(index, "") + str(
                            delta.get("partial_json") or "")
                    elif what == "thinking_delta":
                        block["thinking"] = str(block.get("thinking") or "") + str(
                            delta.get("thinking") or "")
                    elif what == "signature_delta":
                        block["signature"] = delta.get("signature", "")
                    elif what == "citations_delta":
                        block.setdefault("citations", []).append(delta.get("citation"))
                elif kind == "content_block_stop" and index in partial:
                    raw = partial.pop(index)
                    try:
                        value = json.loads(raw) if raw.strip() else {}
                        if not isinstance(value, dict):
                            raise ValueError("not an object")
                        blocks[index]["input"] = value
                    except ValueError:
                        blocks[index]["input"] = {}
                        self._bad.add(str(blocks[index].get("id", "")))
                elif kind == "message_delta":
                    message.update(event.get("delta") or {})
                    if event.get("usage"):
                        message["usage"] = {**(message.get("usage") or {}), **event["usage"]}
                    if event.get("context_management"):
                        message["context_management"] = event["context_management"]
                elif kind == "error":
                    error = event.get("error") or {}
                    raise ProviderError(_friendly(
                        529 if error.get("type") == "overloaded_error" else 500,
                        str(error.get("message") or error.get("type") or "")[:600], "Claude"))
                elif kind == "message_stop":
                    break
        finally:
            self._live = None
            stream.close()
        if self._aborted:
            raise Stopped("".join(written))
        if not message.get("stop_reason"):       # the connection dropped before the end
            raise ProviderError("Claude: the answer was cut before its end (connection "
                                "lost). Ask again.")
        message["content"] = [blocks[i] for i in sorted(blocks)]
        return message

    def send(self, system: str, on_delta=None) -> Reply:
        url = self.resolved["base_url"] + "/v1/messages"
        data: dict = {}
        self._bad: set = set()                   # tool calls whose arguments arrived broken
        for _ in range(8):                       # a few resumes of a paused turn, at most
            headers, body = self._body(system)
            streamed = self.stream is not None
            status, data = self._request(url, headers, body, streamed)
            if status == 200 and isinstance(data, Stream):
                data = self._read(data, on_delta)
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
        calls = [ToolCall(b.get("id", ""), b.get("name", ""), b.get("input"),
                          "The arguments were not valid JSON. Call the tool again."
                          if str(b.get("id", "")) in self._bad else "")
                 for b in content if b.get("type") == "tool_use"]
        edits = (data.get("context_management") or {}).get("applied_edits") or []
        if any(e.get("cleared_tool_uses") for e in edits if isinstance(e, dict)):
            self._once("trimmed", "This chat is long: Claude set its oldest tool answers "
                                  "aside to stay light. Ask again for anything it needs "
                                  "to read once more.")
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
        if self._editing and ("context_management" in low or "context-management" in low
                              or "clear_tool_uses" in low):
            self._editing = False                # this key or model does not have it
            return True
        if self.stream is not None and "stream" in low and "not" in low:
            self.stream = None                   # a service that cannot stream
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

# How much of a chat is sent to a service that does not trim it itself, in
# characters of the conversation (about four to a token): what a hosted
# model takes comfortably, and what a model on the artist's machine does.
ROOM = 400_000
ROOM_LOCAL = 48_000
KEEP_TOOL_ANSWERS = 6                # the newest tool answers are never shortened
SET_ASIDE = "[An older tool answer, set aside to keep this chat within the model's limits.]"
DROPPED = "[The beginning of this chat was dropped to stay within the model's limits.]"
_TOO_LONG = ("context length", "context_length", "maximum context", "too many tokens",
             "too long", "context window", "reduce the length")


def _visible(text: str) -> str:
    """What of a reply being written is shown: a leading ``<think>…</think>``
    (models that think aloud) is left out, and nothing shows while it is open."""
    start = text.lstrip()
    if start.startswith("<think>"):
        return text.split("</think>", 1)[1].lstrip() if "</think>" in text else ""
    if start and "<think>".startswith(start):
        return ""                              # may still turn into the tag
    return text


class OpenAIConversation(Conversation):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tools_ok = True
        self._count = 0
        room = self.options.get("context_chars")
        self.room = int(room) if room else (
            ROOM_LOCAL if self.resolved.get("local") else ROOM)

    # -- a long chat ----------------------------------------------------------

    def _fit(self) -> bool:
        """Keep the conversation within `room`: shorten the oldest tool
        answers first (they are the bulk), then drop the oldest exchanges
        whole. The last exchanges are never touched. True when it trimmed."""
        if self.size() <= self.room:
            return False
        tool_at = [i for i, m in enumerate(self.messages) if m.get("role") == "tool"]
        for index in tool_at[:-KEEP_TOOL_ANSWERS] if len(tool_at) > KEEP_TOOL_ANSWERS else []:
            if self.size() <= self.room * 0.8:
                break
            if self.messages[index].get("content") != SET_ASIDE:
                self.messages[index] = dict(self.messages[index], content=SET_ASIDE)
        if self.size() > self.room:
            # whole exchanges, from the oldest: cut at a message of the user's,
            # so that a tool call is never parted from its answer
            starts = [i for i, m in enumerate(self.messages) if m.get("role") == "user"
                      and m.get("content") != DROPPED]
            for cut in starts[1:-1] or []:
                kept = self.messages[cut:]
                if len(json.dumps(kept, default=str)) <= self.room * 0.8:
                    break
            else:
                cut = starts[-1] if len(starts) > 1 else 0
            if cut:
                self.messages = [{"role": "user", "content": DROPPED}] + self.messages[cut:]
        self._once("trimmed", "This chat is long: its oldest steps were set aside to stay "
                              "within the model's limits. Ask again for anything it needs "
                              "to read once more.")
        return True

    def _read(self, stream, on_delta=None) -> dict:
        """Put a streamed answer back together as the service would have
        sent it whole: ``{"choices": [{"message": …, "finish_reason": …}]}``."""
        text: list = []
        calls: dict = {}
        finish, usage = "", {}
        shown = 0                              # how much of the text was handed over
        self._live = stream
        try:
            for chunk in stream:
                if self._aborted:
                    break
                if chunk.get("error"):
                    raise ProviderError(_friendly(
                        500, _error_text(500, chunk), self.resolved.get("label", "The model")))
                if chunk.get("usage"):
                    usage = chunk["usage"]
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = delta.get("content")
                    if isinstance(piece, str) and piece:
                        text.append(piece)
                        visible = _visible("".join(text))
                        if on_delta is not None and len(visible) > shown:
                            on_delta(visible[shown:])
                            shown = len(visible)
                    for raw in delta.get("tool_calls") or []:
                        slot = calls.setdefault(raw.get("index", len(calls)), {
                            "id": "", "type": "function",
                            "function": {"name": "", "arguments": ""}})
                        if raw.get("id"):
                            slot["id"] = raw["id"]
                        function = raw.get("function") or {}
                        if function.get("name"):
                            slot["function"]["name"] += function["name"]
                        if isinstance(function.get("arguments"), str):
                            slot["function"]["arguments"] += function["arguments"]
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
        finally:
            self._live = None
            stream.close()
        if self._aborted:
            raise Stopped(_THINK.sub("", "".join(text)))
        message = {"role": "assistant", "content": "".join(text)}
        if calls:
            message["tool_calls"] = [calls[i] for i in sorted(calls)]
        return {"choices": [{"message": message, "finish_reason": finish or "stop"}],
                "usage": usage}

    def send(self, system: str, on_delta=None) -> Reply:
        label = self.resolved.get("label", "The model")
        url = self.resolved["base_url"] + "/chat/completions"
        headers = {"content-type": "application/json"}
        if self.resolved.get("api_key"):
            headers["authorization"] = "Bearer " + self.resolved["api_key"]
        data: dict = {}
        self._fit()
        for _ in range(5):
            body = {"model": self.resolved["model"],
                    "messages": [{"role": "system", "content": system}] + self.messages}
            if self.tools and self._tools_ok:
                body["tools"] = [{"type": "function", "function": {
                    "name": t["name"], "description": t["description"],
                    "parameters": t["schema"]}} for t in self.tools]
            status, data = self._request(url, headers, body, self.stream is not None)
            if status == 200 and isinstance(data, Stream):
                data = self._read(data, on_delta)
            detail = _error_text(status, data)
            low = detail.lower()
            if status in (400, 413, 422) and any(mark in low for mark in _TOO_LONG) \
                    and self.room > 4000:
                # the service says how much it takes by refusing: halve and trim
                self.room = max(4000, min(self.room, self.size()) // 2)
                self._fit()
                continue
            if status in (400, 404, 422) and self._tools_ok and self.tools \
                    and "tool" in low:
                self._tools_ok = False           # a model that cannot use tools
                self.notes.append(
                    f"{self.resolved['model']} cannot use tools: it only sees the few lines "
                    "about the scene sent with your message, and cannot look further.")
                continue
            if status in (400, 404, 422) and self.stream is not None and "stream" in low:
                self.stream = None               # a service that cannot stream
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
                 transport=None, stream=None) -> Conversation:
    """A fresh conversation with the provider described by *resolved*
    (see ``settings.resolve``)."""
    if resolved.get("problem"):
        raise ProviderError(resolved["problem"] + " - open AZOTH's settings.")
    return WIRES[resolved["wire"]](resolved, tools, options, transport, stream=stream)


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
