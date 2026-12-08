"""AZOTH's settings — one small file per user, outside any project.

Where it is:

- Linux / macOS: ``~/.config/escale/azoth/settings.json``
- Windows:       ``%APPDATA%/ESCALE/azoth/settings.json``
- ``$ESCALE_AZOTH_HOME`` names another folder (the tests use it).

The file holds the API keys, so it is written readable by its owner only,
and a key is never stored in a scene or in a project. A key can also come
from the environment (``ANTHROPIC_API_KEY``, ``OPENAI_API_KEY``…): the file
wins when both exist.

Plain JSON on purpose: Houdini's Python has no YAML.
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import sys
from pathlib import Path

FILENAME = "settings.json"
ENV_HOME = "ESCALE_AZOTH_HOME"

# The models AZOTH can talk to. ``wire`` is the language the service speaks:
# Anthropic's own, or the OpenAI one that nearly everybody else copied.
PRESETS = {
    "claude": {
        "label": "Claude", "wire": "anthropic",
        "base_url": "https://api.anthropic.com",
        "model": "claude-opus-5-5", "key_env": "ANTHROPIC_API_KEY", "needs_key": True,
        "models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5",
                   "claude-fable-5-2"],
    },
    "openai": {
        "label": "OpenAI", "wire": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "", "key_env": "OPENAI_API_KEY", "needs_key": True, "models": [],
    },
    "infomaniak": {
        "label": "Infomaniak", "wire": "openai",
        "base_url": "https://api.infomaniak.com/2/ai/{product_id}/openai/v1",
        "model": "", "key_env": "INFOMANIAK_API_KEY", "needs_key": True, "models": [],
        "product_env": "INFOMANIAK_PRODUCT_ID",
    },
    "local": {
        "label": "Local", "wire": "openai",
        "base_url": "http://localhost:11434/v1",
        "model": "", "key_env": "", "needs_key": False, "models": [],
    },
    "custom": {
        "label": "Custom", "wire": "openai",
        "base_url": "", "model": "", "key_env": "", "needs_key": False, "models": [],
    },
}
ORDER = ("claude", "openai", "infomaniak", "local", "custom")

# Documentation sites AZOTH may read a page from (their sub-sites included).
DEFAULT_SITES = ["sidefx.com", "openusd.org", "docs.python.org", "doc.qt.io",
                 # the three sources AZOTH's knowledge maps (soul/knowledge/sources)
                 "lucascheller.github.io", "tokeru.com"]

MODES = ("ask", "act")          # ask first | apply at once


def defaults() -> dict:
    return {
        "provider": "claude",
        "providers": {pid: {"base_url": "", "model": "", "api_key": "", "product_id": ""}
                      for pid in ORDER},
        "mode": "ask",
        "effort": "",                       # Claude only: "" = the model's own default
        # sites_offered: the default sites this user was already given (see load)
        "web": {"fetch": True, "sites": list(DEFAULT_SITES), "model_search": True,
                "sites_offered": list(DEFAULT_SITES)},
        "docs_dirs": [],                    # the user's own folders of notes
        # starter: a folder holding a private starting set ("" = the one shipped)
        "memory": {"memory_limit": 2200, "user_limit": 1375, "approve": True, "starter": ""},
        # the chats are kept on this machine, to take one up again; one left
        # alone for archive_days is packed into a zip
        "chats": {"keep": True, "archive_days": 14},
        "mcp": {"port": 8910, "token": ""},
        "max_rounds": 24,
    }


def config_dir() -> Path:
    """The folder that holds the settings file and the memory."""
    override = os.environ.get(ENV_HOME)
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "ESCALE" / "azoth"
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "escale" / "azoth"


def settings_path() -> Path:
    return config_dir() / FILENAME


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _offer_new_sites(out: dict, saved: dict) -> None:
    """A documentation site added by a newer AZOTH reaches someone who
    already has a settings file — **once**. Their file replaces the list of
    sites whole, so without this a new default would never arrive; and a
    site they took out must not come back at every start. ``sites_offered``
    remembers which defaults they were already given."""
    web = out.get("web")
    saved_web = saved.get("web") if isinstance(saved.get("web"), dict) else {}
    if not isinstance(web, dict) or "sites" not in saved_web:
        return                               # no list of their own: the defaults stand
    offered = saved_web.get("sites_offered")
    if not isinstance(offered, list):        # a file from before this was kept
        offered = ["sidefx.com", "openusd.org", "docs.python.org", "doc.qt.io"]
    sites = [str(s) for s in (web.get("sites") or [])]
    for site in DEFAULT_SITES:
        if site not in offered and site not in sites:
            sites.append(site)
    web["sites"] = sites
    web["sites_offered"] = list(DEFAULT_SITES)


def load() -> dict:
    """The settings, the defaults filling whatever the file does not say.
    A missing or unreadable file gives the defaults."""
    data: dict = {}
    try:
        read = json.loads(settings_path().read_text(encoding="utf-8"))
        if isinstance(read, dict):
            data = read
    except (OSError, ValueError):
        pass
    out = _merge(defaults(), data)
    _offer_new_sites(out, data)
    if out.get("mode") not in MODES:
        out["mode"] = "ask"
    if out.get("provider") not in PRESETS:
        out["provider"] = "claude"
    return out


def save(settings: dict) -> Path:
    """Write the settings, readable by their owner only. The file is written
    beside its place first, then swapped in, so a crash never leaves half
    a file."""
    web = settings.get("web")
    if isinstance(web, dict):
        # whoever saves has been shown every default site of this version:
        # written here, not left to each caller, or a site taken out in the
        # settings window would come back at the next start
        web["sites_offered"] = list(DEFAULT_SITES)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    return path


def mcp_token(settings: dict) -> str:
    """The password of the MCP door, made the first time it is asked for."""
    token = str(settings.get("mcp", {}).get("token") or "")
    if not token:
        token = secrets.token_urlsafe(32)
        settings.setdefault("mcp", {})["token"] = token
        try:
            save(settings)
        except OSError:
            pass
    return token


def resolve(settings: dict, provider: str | None = None, env=None) -> dict:
    """Everything needed to call one provider: its wire, address, model and
    key — the user's values where given, else the preset's, else the
    environment's. ``problem`` says in words what is still missing."""
    env = os.environ if env is None else env
    pid = provider or settings.get("provider") or "claude"
    preset = PRESETS.get(pid, PRESETS["custom"])
    mine = settings.get("providers", {}).get(pid, {}) or {}
    key = str(mine.get("api_key") or "") or \
        (env.get(preset["key_env"], "") if preset["key_env"] else "")
    base = str(mine.get("base_url") or "") or preset["base_url"]
    product = str(mine.get("product_id") or "") or \
        (env.get(preset.get("product_env", ""), "") if preset.get("product_env") else "")
    problem = ""
    if "{product_id}" in base:
        if product:
            base = base.replace("{product_id}", product.strip())
        else:
            problem = f"{preset['label']}: the product id is missing"
    model = str(mine.get("model") or "") or preset["model"]
    if not problem and not base:
        problem = f"{preset['label']}: no address given"
    if not problem and preset["needs_key"] and not key:
        problem = f"{preset['label']}: no API key"
    if not problem and not model:
        problem = f"{preset['label']}: no model chosen"
    return {"id": pid, "label": preset["label"], "wire": preset["wire"],
            "base_url": base.rstrip("/"), "model": model, "api_key": key,
            "models": list(preset["models"]), "problem": problem,
            "local": _is_local(base)}


def _is_local(url: str) -> bool:
    """True when the address is this very machine: nothing leaves it."""
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def fresh() -> dict:
    """A copy of the defaults (the tests and *Reset* use it)."""
    return copy.deepcopy(defaults())
