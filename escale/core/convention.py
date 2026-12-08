"""The naming convention of a project — the one place its names come from.

THE PROTOCOL's names are the default. A project may change some of them;
what it changes is stored under ``convention`` in ``project_config.yaml``
(only what differs from THE PROTOCOL is written, so the file stays small):

==========  ==========================================================
``names``   names typed by people: ``camel`` (camelCase) or ``free``
``asset``   the asset name pattern — ``$PROJECT_ABBR_$CATEGORY_$NAME[_$VARIANT]``
``shot``    the shot name: the two prefixes, the digits, the separator,
            the numbering step — ``sq0010_sh0020``
``scene``   what a scene file is called before its version —
            ``$ENTITY_$DEPT_$TASK`` (``_v01.001.ext`` always closes it)
``export``  the name ESCALE gives a file it exports itself —
            ``$ENTITY_$PRODUCT`` (``_v003.ext`` always closes it)
``version`` the digits a version is written on: major and minor
            (``v01.001``, work files and publishes alike), and the
            counter of renders and media (``v0003``)
``render``  the name of a render's files —
            ``[$PROJECT_ABBR_]$ENTITY_$IDENTIFIER_$VERSION[_$TYPE]``
            (the frame and the extension always close it)
==========  ==========================================================

The asset categories are the project's own list (``asset_categories`` and
``asset_category_folders``, the same two keys the folder layout uses).

Everything that builds or reads one of these names asks the project's
:class:`Convention` (``project.convention``): the entities, scene versions,
the texture reader, the Houdini writer, DERIVE. So a change here changes
what ESCALE writes **and** what it recognizes.

Three rules keep a change safe:

- **a name ESCALE writes must be a name ESCALE can read**: a pattern is
  accepted only if sample names built with it are read back to the same
  parts (:func:`check`);
- **names are chosen once**: the asset and shot patterns can change only
  while the project has no asset / no shot (:func:`locks`) — ESCALE never
  renames what exists;
- **nothing already saved is lost**: scene files written under an earlier
  pattern are still read (the earlier patterns are kept in
  ``convention_history``).

With nothing changed, every function here hands over to ``naming.py``: the
default behaviour is THE PROTOCOL's, to the letter.

**The studio's default.** A studio decides its names once: the convention
of a project can be made *the studio default* (:func:`save_studio_default`),
and every new project then starts with it (:func:`new_project_config`) —
which is the right moment, since the asset and shot patterns lock with the
first asset. The default is kept in one small YAML file that a studio puts
on a share and points every computer at (``$ESCALE_STUDIO_CONVENTION``, or
the user preference ``studio_convention_file``); with no file set, it is
kept in the user's own settings, for this computer only. No Qt here.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from pathlib import Path

import yaml

from escale.core import naming
from escale.core.exceptions import NamingError

log = logging.getLogger(__name__)

CONFIG_KEY = "convention"
HISTORY_KEY = "convention_history"
CATEGORIES_KEY = "asset_categories"
CATEGORY_FOLDERS_KEY = "asset_category_folders"

DEFAULTS: dict = {
    "names": {"case": "camel"},
    "asset": {"template": "$PROJECT_ABBR_$CATEGORY_$NAME[_$VARIANT]"},
    "shot": {"sequence_prefix": "sq", "shot_prefix": "sh", "padding": 4,
             "separator": "_", "step": 10},
    "scene": {"template": "$ENTITY_$DEPT_$TASK"},
    "export": {"template": "$ENTITY_$PRODUCT"},
    "version": {"major_digits": naming.MAJOR_PAD, "minor_digits": naming.MINOR_PAD,
                "counter_digits": 4},
    "render": {"template": "[$PROJECT_ABBR_]$ENTITY_$IDENTIFIER_$VERSION[_$TYPE]"},
}
RULES = ("names", "asset", "shot", "scene", "version", "export", "render")   # reading order
# what a version's digits may be. The minor has more digits than the major:
# it is what tells a scene version (``_v01.004``) from a publish's file
# number followed by a frame (``_v003.1001``).
MAJOR_DIGITS = (1, 2, 3)
MINOR_DIGITS = (2, 3, 4)
COUNTER_DIGITS = (3, 4, 5, 6)
CASES = ("camel", "free")
SEPARATORS = ("_", "-")

# the words a pattern may use, per rule, and how each reads in a name
ASSET_TOKENS = ("PROJECT_ABBR", "CATEGORY", "NAME", "VARIANT")
SCENE_TOKENS = ("ENTITY", "DEPT", "TASK")
EXPORT_TOKENS = ("ENTITY", "PRODUCT", "PROJECT_ABBR")
RENDER_TOKENS = ("PROJECT_ABBR", "ENTITY", "IDENTIFIER", "VERSION", "TYPE")
TOKEN_WORDS = {"PROJECT_ABBR": "XXX", "CATEGORY": "category", "NAME": "assetName",
               "VARIANT": "LODGeo", "ENTITY": "entityName", "DEPT": "department",
               "TASK": "task", "PRODUCT": "productType", "IDENTIFIER": "identifier",
               "VERSION": "v####", "TYPE": "type"}
TOKEN_MEANING = {
    "PROJECT_ABBR": "the project's abbreviation",
    "CATEGORY": "the asset's category code",
    "NAME": "the asset's own name",
    "VARIANT": "LOD and geometry variant, when the asset has one",
    "ENTITY": "the full name of the asset or shot",
    "DEPT": "the department, in lowercase",
    "TASK": "the task, in lowercase",
    "PRODUCT": "the product type",
    "IDENTIFIER": "the render layer or media identifier",
    "VERSION": "the render's version, a counter",
    "TYPE": "the pass (rgba, depth…), when there is one",
}

_LITERAL_RE = re.compile(r"^[A-Za-z0-9_\-]*$")
_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9]{1,7}$")
_PREFIX_RE = re.compile(r"^[A-Za-z]{0,8}$")
_NAME_PATTERNS = {"camel": r"[a-z][a-zA-Z0-9]*", "free": r"[A-Za-z0-9]+"}


class ConventionError(NamingError):
    """A convention that cannot be used as written; the message says why."""


# -- patterns ------------------------------------------------------------------------

def tokenize(template: str, known) -> list:
    """Cut a pattern into parts: ``("lit", "_")``, ``("tok", "NAME")`` and
    ``("opt", [parts])`` for a ``[bracketed]`` piece, left out when the word
    inside it has no value. The longest known word wins (``$PROJECT_ABBR``
    is not ``$PROJECT`` followed by ``_ABBR``)."""
    words = sorted(known, key=len, reverse=True)

    def scan(text: str, inside: bool) -> list:
        parts, lit, i = [], "", 0
        while i < len(text):
            ch = text[i]
            if ch == "$":
                word = next((w for w in words if text.startswith(w, i + 1)), None)
                if word is None:
                    rest = re.match(r"[A-Za-z_]*", text[i + 1:]).group(0)
                    raise ConventionError(
                        f"${rest or '?'} is not a word this pattern knows. "
                        f"It knows: {', '.join('$' + w for w in known)}")
                if lit:
                    parts.append(("lit", lit))
                    lit = ""
                parts.append(("tok", word))
                i += 1 + len(word)
            elif ch == "[":
                if inside:
                    raise ConventionError("Brackets cannot sit inside brackets")
                end = text.find("]", i)
                if end < 0:
                    raise ConventionError("A [ is never closed")
                if lit:
                    parts.append(("lit", lit))
                    lit = ""
                parts.append(("opt", scan(text[i + 1:end], True)))
                i = end + 1
            elif ch == "]":
                raise ConventionError("A ] has no [ before it")
            else:
                lit += ch
                i += 1
        if lit:
            parts.append(("lit", lit))
        return parts

    parts = scan(str(template or ""), False)
    for kind, value in _flat(parts):
        if kind == "lit" and not _LITERAL_RE.match(value):
            bad = sorted({c for c in value if not _LITERAL_RE.match(c)})
            raise ConventionError(
                "Only letters, digits, _ and - can be written between the words "
                f"(found: {' '.join(repr(c) for c in bad)})")
    return parts


def _flat(parts) -> list:
    out = []
    for kind, value in parts:
        if kind == "opt":
            out.extend(_flat(value))
        else:
            out.append((kind, value))
    return out


def tokens_of(parts) -> list:
    return [value for kind, value in _flat(parts) if kind == "tok"]


def render(parts, values: dict) -> str:
    """The name a pattern gives for *values*."""
    out = []
    for kind, value in parts:
        if kind == "lit":
            out.append(value)
        elif kind == "tok":
            out.append(str(values.get(value, "") or ""))
        elif all(values.get(word) for word in tokens_of(value)):
            out.append(render(value, values))
    return "".join(out)


def regex_of(parts, patterns: dict) -> str:
    out = []
    for kind, value in parts:
        if kind == "lit":
            out.append(re.escape(value))
        elif kind == "tok":
            out.append(f"(?P<{value}>{patterns[value]})")
        else:
            out.append(f"(?:{regex_of(value, patterns)})?")
    return "".join(out)


def human(template: str, known=tuple(TOKEN_WORDS)) -> str:
    """A pattern as people write it: ``XXX_category_assetName[_LODGeo]``."""
    def words(parts) -> str:
        out = []
        for kind, value in parts:
            if kind == "lit":
                out.append(value)
            elif kind == "tok":
                out.append(TOKEN_WORDS.get(value, value))
            else:
                out.append("[" + words(value) + "]")
        return "".join(out)

    try:
        return words(tokenize(template, known))
    except ConventionError:
        return str(template)


def _merge(base: dict, extra) -> dict:
    """THE PROTOCOL's values with a project's own over them. A value left
    out or empty keeps the default — except the two shot prefixes, which
    may be empty on purpose (shots named ``0010_0020``)."""
    out = copy.deepcopy(base)
    if not isinstance(extra, dict):
        return out
    for rule, values in extra.items():
        if rule not in out or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key not in out[rule] or value is None:
                continue
            if value == "" and key not in ("sequence_prefix", "shot_prefix"):
                continue
            out[rule][key] = value
    return out


def diff(data: dict) -> dict:
    """What *data* changes from THE PROTOCOL — what gets written to disk."""
    out: dict = {}
    for rule, values in DEFAULTS.items():
        changed = {key: data.get(rule, {}).get(key, value) for key, value in values.items()
                   if data.get(rule, {}).get(key, value) != value}
        if changed:
            out[rule] = changed
    return out


# -- the convention ---------------------------------------------------------------------

class Convention:
    """The names of one project: how to build them, how to read them."""

    def __init__(self, data: dict | None = None, categories=None,
                 abbreviation: str = "XXX", history: dict | None = None):
        self.data = _merge(DEFAULTS, data)
        self.categories = [str(c) for c in (categories or naming.ASSET_CATEGORIES)]
        self.abbreviation = str(abbreviation or "XXX")
        self.history = history if isinstance(history, dict) else {}
        self._cache: dict = {}

    # -- what was changed ----------------------------------------------------------

    def changed(self, rule: str) -> bool:
        if rule == "asset" and self.categories != list(naming.ASSET_CATEGORIES):
            return True
        return self.data[rule] != DEFAULTS[rule]

    @property
    def is_protocol(self) -> bool:
        """True when every name is THE PROTOCOL's own."""
        return not any(self.changed(rule) for rule in RULES)

    @property
    def case(self) -> str:
        case = self.data["names"]["case"]
        return case if case in CASES else "camel"

    # -- names typed by people ------------------------------------------------------

    def valid_name(self, name: str, what: str = "Name") -> tuple:
        """Is *name* written the way this project writes names?"""
        name = str(name or "")
        if self.case == "camel":
            if naming.validate_camel_case(name):
                return True, ""
            return False, (f"{what} '{name}' must be camelCase "
                           "(start lowercase, no spaces/special chars)")
        if re.fullmatch(_NAME_PATTERNS["free"], name):
            return True, ""
        return False, f"{what} '{name}' must be letters and digits only"

    # -- assets -------------------------------------------------------------------

    @property
    def asset_template(self) -> str:
        return self.data["asset"]["template"]

    def _asset_parts(self) -> list:
        if "asset" not in self._cache:
            self._cache["asset"] = tokenize(self.asset_template, ASSET_TOKENS)
        return self._cache["asset"]

    def _asset_patterns(self) -> dict:
        codes = sorted(self.categories, key=len, reverse=True) or ["x"]
        return {"PROJECT_ABBR": r"[A-Z]{3,}",
                "CATEGORY": "|".join(re.escape(c) for c in codes),
                "NAME": _NAME_PATTERNS[self.case],
                "VARIANT": r"[0-4][A-Z]"}

    def asset_pattern(self) -> str:
        """The regular expression an asset name of this project matches."""
        return regex_of(self._asset_parts(), self._asset_patterns())

    def asset_name(self, category: str, name: str, variant=None,
                   abbreviation: str | None = None) -> str:
        """Build an asset name — ``ADP_char_spaceMarine`` in THE PROTOCOL."""
        abbr = naming._validate_abbreviation(abbreviation or self.abbreviation)
        if not self.changed("asset") and not self.changed("names"):
            base = naming.build_asset_name(abbr, category, name)
            return f"{base}_{_variant_text(variant)}" if variant else base
        if category not in self.categories:
            raise NamingError(f"Invalid asset category '{category}'. "
                              f"Must be one of: {self.categories}")
        ok, why = self.valid_name(name, "Asset name")
        if not ok:
            raise NamingError(why)
        return render(self._asset_parts(), {
            "PROJECT_ABBR": abbr, "CATEGORY": category, "NAME": name,
            "VARIANT": _variant_text(variant) if variant else ""})

    def parse_asset(self, name: str) -> dict:
        """Read an asset name back into ``abbreviation``, ``category``,
        ``name`` and ``variant`` (``{"lod", "geo"}`` or ``None``)."""
        if not self.changed("asset") and not self.changed("names"):
            return naming.parse_asset_name(name)
        match = re.fullmatch(self.asset_pattern(), str(name or ""))
        if not match:
            raise NamingError(
                f"Cannot parse asset name '{name}': expected {human(self.asset_template)}")
        found = match.groupdict()
        variant = found.get("VARIANT")
        return {"abbreviation": found.get("PROJECT_ABBR") or "",
                "category": found.get("CATEGORY") or "",
                "name": found.get("NAME") or "",
                "variant": {"lod": int(variant[0]), "geo": variant[1]} if variant else None}

    def is_asset_name(self, name: str) -> bool:
        try:
            self.parse_asset(name)
            return True
        except NamingError:
            return False

    # -- shots --------------------------------------------------------------------

    @property
    def shot(self) -> dict:
        return self.data["shot"]

    @property
    def step(self) -> int:
        try:
            return max(1, int(self.shot["step"]))
        except (TypeError, ValueError):
            return 10

    def _number(self, prefix: str, value, what: str) -> str:
        pad = int(self.shot["padding"])
        if isinstance(value, int) and not isinstance(value, bool):
            digits = str(value)
        else:
            text = str(value).strip()
            digits = text[len(prefix):] if prefix and text.startswith(prefix) else text
        if not digits.isdigit():
            raise NamingError(f"Invalid {what} '{value}'")
        return f"{prefix}{int(digits):0{pad}d}"

    def normalize_sequence(self, value) -> str:
        """``10``, ``"10"`` or ``"sq0010"`` → ``sq0010``."""
        return self._number(self.shot["sequence_prefix"], value, "sequence")

    def normalize_shot(self, value) -> str:
        """``20``, ``"20"`` or ``"sh0020"`` → ``sh0020``."""
        return self._number(self.shot["shot_prefix"], value, "shot")

    def join_shot(self, sequence: str, shot: str) -> str:
        return f"{sequence}{self.shot['separator']}{shot}"

    def shot_name(self, sequence_num: int, shot_num: int) -> str:
        if int(sequence_num) <= 0 or int(shot_num) <= 0:
            raise NamingError("Sequence and shot numbers must be positive")
        return self.join_shot(self.normalize_sequence(int(sequence_num)),
                              self.normalize_shot(int(shot_num)))

    def _shot_regex(self) -> str:
        s = self.shot
        pad = int(s["padding"])
        return (rf"{re.escape(s['sequence_prefix'])}(?P<SEQ>\d{{{pad}}})"
                rf"{re.escape(s['separator'])}"
                rf"{re.escape(s['shot_prefix'])}(?P<SHOT>\d{{{pad}}})")

    def parse_shot(self, name: str) -> dict:
        match = re.fullmatch(self._shot_regex(), str(name or ""))
        if not match:
            raise NamingError(
                f"Cannot parse shot name '{name}': expected {self.shot_words()}")
        return {"sequence": int(match.group("SEQ")), "shot": int(match.group("SHOT"))}

    def is_sequence_name(self, name: str) -> bool:
        s = self.shot
        return bool(re.fullmatch(
            rf"{re.escape(s['sequence_prefix'])}\d{{{int(s['padding'])}}}", str(name or "")))

    def shot_words(self) -> str:
        """The shot pattern as people write it: ``sq####_sh####``."""
        s = self.shot
        hashes = "#" * int(s["padding"])
        return f"{s['sequence_prefix']}{hashes}{s['separator']}{s['shot_prefix']}{hashes}"

    # -- versions ---------------------------------------------------------------------

    @property
    def digits(self) -> tuple:
        """``(major, minor)`` — the digits a version is written on."""
        rule = self.data["version"]
        try:
            return int(rule["major_digits"]), int(rule["minor_digits"])
        except (TypeError, ValueError):
            return naming.MAJOR_PAD, naming.MINOR_PAD

    @property
    def counter_digits(self) -> int:
        try:
            return int(self.data["version"]["counter_digits"])
        except (TypeError, ValueError):
            return 4

    def version(self, version) -> naming.Version:
        """*version* as this project writes it: the same two numbers, whose
        ``text`` is on the project's digits (THE PROTOCOL's: unchanged)."""
        version = naming.Version(version) if isinstance(version, (tuple, list)) \
            else naming.Version.parse(version)
        if self.digits == (naming.MAJOR_PAD, naming.MINOR_PAD):
            return naming.Version(version[0], version[1])
        return naming.PaddedVersion(version[0], version[1], self.digits)

    def version_text(self, major: int, minor: int) -> str:
        """``v01.001`` in THE PROTOCOL."""
        return self.version(naming.Version(major, minor)).text

    def counter_text(self, number: int) -> str:
        """A render or media version: ``v0003`` in THE PROTOCOL."""
        return f"v{int(number):0{self.counter_digits}d}"

    def version_words(self) -> str:
        major, minor = self.digits
        return "v" + "M" * major + "." + "m" * minor

    # -- scene files ----------------------------------------------------------------

    @property
    def scene_template(self) -> str:
        return self.data["scene"]["template"]

    def scene_filename(self, entity_name: str, department: str, task: str, version,
                       extension: str) -> str:
        """Build a scene file name — in THE PROTOCOL,
        ``ADP_char_spaceMarine_modeling_main_v02.001.hip``."""
        if not self.changed("scene") and not self.changed("version"):
            return naming.build_scene_filename(entity_name, department, task, version,
                                               extension)
        version = self.version(version)
        if version.major <= 0 and version.minor <= 0:
            raise NamingError("Version must be positive")
        stem = render(tokenize(self.scene_template, SCENE_TOKENS), {
            "ENTITY": entity_name, "DEPT": str(department).lower(),
            "TASK": str(task).lower()})
        return f"{stem}_{version.text}.{str(extension).lstrip('.')}"

    def scene_templates(self) -> list:
        """The pattern in use, then every earlier one of this project, then
        THE PROTOCOL's: a scene file is read with the first that fits."""
        earlier = self.history.get("scene")
        found = [self.scene_template]
        for template in list(earlier if isinstance(earlier, list) else []) \
                + [DEFAULTS["scene"]["template"]]:
            if isinstance(template, str) and template and template not in found:
                found.append(template)
        return found

    def parse_scene(self, filename: str, entity_name: str | None = None) -> dict:
        """Read a scene file name back: ``entity_name``, ``department``,
        ``task``, ``version``, ``extension``. With *entity_name*, the reading
        that names that asset or shot is preferred."""
        first, problem = None, None
        for template in self.scene_templates():
            try:
                parsed = _parse_scene(template, filename)
            except NamingError as exc:
                problem = problem or exc
                continue
            parsed["version"] = self.version(parsed["version"])
            if entity_name is None or parsed["entity_name"] == entity_name:
                return parsed
            first = first or parsed
        if first is not None:
            return first
        raise problem or NamingError(f"Cannot parse scene filename '{filename}'")

    def scene_words(self) -> str:
        return f"{human(self.scene_template, SCENE_TOKENS)}_{self.version_words()}.ext"

    # -- exports --------------------------------------------------------------------

    @property
    def export_template(self) -> str:
        return self.data["export"]["template"]

    def export_stem(self, entity_name: str, product: str) -> str:
        """The name (before ``_v003.ext``) of a file ESCALE exports itself."""
        if not self.changed("export"):
            return f"{entity_name}_{product}"
        return render(tokenize(self.export_template, EXPORT_TOKENS), {
            "ENTITY": entity_name, "PRODUCT": product, "PROJECT_ABBR": self.abbreviation})

    def export_words(self) -> str:
        return f"{human(self.export_template, EXPORT_TOKENS)}_v{'#' * self.digits[1]}.ext"

    # -- renders ----------------------------------------------------------------------

    @property
    def render_template(self) -> str:
        return self.data["render"]["template"]

    def render_name(self, entity_name: str, identifier: str, version: int,
                    render_type: str = "", frame: str = "", extension: str = "exr") -> str:
        """The name of a render's file — in THE PROTOCOL,
        ``ADP_sq0010_sh0010_beauty_v0003_rgba.1001.exr``. The project's
        abbreviation is not said twice: it is left out in front of an
        asset, whose name already starts with it. *frame* (a number, or the
        software's own token: ``$F4``, ``####``) and the extension always
        close the name."""
        doubled = str(entity_name).upper().startswith(self.abbreviation.upper())
        stem = render(tokenize(self.render_template, RENDER_TOKENS), {
            "PROJECT_ABBR": "" if doubled else self.abbreviation,
            "ENTITY": entity_name, "IDENTIFIER": identifier,
            "VERSION": self.counter_text(version), "TYPE": render_type})
        frame = f".{frame}" if str(frame or "") else ""
        return f"{stem}{frame}.{str(extension).lstrip('.')}"

    def render_words(self) -> str:
        words = human(self.render_template, RENDER_TOKENS).replace(
            "v####", "v" + "#" * self.counter_digits)
        return f"{words}.$F4.exr"

    # -- textures (they follow the asset name) --------------------------------------

    def parse_texture(self, filename: str, extra=()) -> dict:
        """Read a texture name: the asset's name, then
        ``_resolution_TYPE_colorSpace[.UDIM].ext`` — the tail is THE
        PROTOCOL's, the head is this project's asset pattern."""
        if not self.changed("asset") and not self.changed("names"):
            return naming.parse_texture_name(filename, extra)
        match = re.fullmatch(
            rf"(?P<ASSET>{_ungroup(self.asset_pattern())}){naming.TEXTURE_TAIL}",
            str(filename or ""))
        if not match:
            raise NamingError(f"Cannot parse texture name '{filename}'")
        if not naming.is_texture_type(match.group("type"), extra):
            raise NamingError(
                f"Unknown texture type '{match.group('type')}' in '{filename}'")
        asset = self.parse_asset(match.group("ASSET"))
        variant = asset["variant"]
        udim = match.group("udim")
        return {"abbreviation": asset["abbreviation"], "category": asset["category"],
                "asset_name": asset["name"],
                "variant": f"{variant['lod']}{variant['geo']}" if variant else "",
                "resolution": match.group("res"), "texture_type": match.group("type"),
                "color_space": match.group("cs"),
                "udim": int(udim) if udim else None,
                "extension": "." + match.group("ext")}

    # -- examples ---------------------------------------------------------------------

    def examples(self) -> dict:
        """One sample name per rule, built the way the project builds them."""
        category = self.categories[0] if self.categories else "char"
        name = "spaceMarine" if self.case == "camel" else "SpaceMarine"
        out = {}
        try:
            out["asset"] = self.asset_name(category, name)
            out["variant"] = self.asset_name(category, name, {"lod": 1, "geo": "B"})
        except NamingError:
            out["asset"] = out["variant"] = ""
        try:
            out["shot"] = self.shot_name(10, 20)
            out["sequence"] = self.normalize_sequence(10)
        except (NamingError, ValueError, TypeError):
            out["shot"] = out["sequence"] = ""
        entity = out["asset"] or "entity"
        try:
            out["scene"] = self.scene_filename(entity, "modeling", "main",
                                               naming.Version(2, 1), ".hip")
        except NamingError:
            out["scene"] = ""
        try:
            out["export"] = (f"{self.export_stem(entity, 'usdModeling')}_"
                             f"v{3:0{self.digits[1]}d}.usd")
        except NamingError:
            out["export"] = ""
        out["version"] = self.version_text(2, 1)
        out["first"] = self.version_text(1, 1)
        out["counter"] = self.counter_text(3)
        try:
            out["render"] = self.render_name(out["shot"] or "shot", "beauty", 3, "rgba",
                                             frame="1001")
        except NamingError:
            out["render"] = ""
        out["texture"] = f"{entity}_4K_DIFF_ACEScg.1001.tif"
        return out


def _variant_text(variant) -> str:
    """``{"lod": 1, "geo": "B"}`` → ``1B``."""
    if isinstance(variant, dict):
        return f"{variant.get('lod')}{variant.get('geo')}"
    return str(variant)


def _ungroup(pattern: str) -> str:
    """The same expression without its named groups (to nest it)."""
    return re.sub(r"\(\?P<[A-Z_]+>", "(?:", pattern)


def _parse_scene(template: str, filename: str) -> dict:
    """Read a scene file name with one pattern."""
    if template == DEFAULTS["scene"]["template"]:
        return naming.parse_scene_filename(filename)
    prefix, version, extension = naming.split_scene_version(filename)
    pattern = regex_of(tokenize(template, SCENE_TOKENS), {
        "ENTITY": r".+", "DEPT": r"[A-Za-z][A-Za-z0-9]*", "TASK": r"[A-Za-z0-9]+"})
    match = re.fullmatch(pattern, prefix)
    if not match:
        raise NamingError(f"Cannot parse scene filename '{filename}': "
                          f"expected {human(template, SCENE_TOKENS)}_v01.001.ext")
    found = match.groupdict()
    return {"entity_name": found.get("ENTITY") or "",
            "department": found.get("DEPT") or "",
            "task": found.get("TASK") or "",
            "version": version, "extension": extension}


def _asset_round_trip(conv, with_variant: bool) -> str:
    """Build a sample asset name in every category and read it back; the
    first one that does not come back the same is reported."""
    name = "spaceMarine" if conv.case == "camel" else "SpaceMarine9"
    for category in conv.categories:
        for variant in ((None, {"lod": 1, "geo": "B"}) if with_variant else (None,)):
            built = conv.asset_name(category, name, variant)
            try:
                back = conv.parse_asset(built)
            except NamingError:
                back = None
            if back is None or (back["category"], back["name"], back["variant"]) != (
                    category, name, variant):
                return (f"'{built}' could not be read back into its parts: they need "
                        "something between them")
    return ""


PROTOCOL = Convention()          # THE PROTOCOL itself, for anything without a project


# -- a project's convention ----------------------------------------------------------------

def _categories(config: dict) -> list:
    listed = config.get(CATEGORIES_KEY)
    if isinstance(listed, list) and listed:
        return [str(c) for c in listed]
    return list(naming.ASSET_CATEGORIES)


def for_project(project) -> Convention:
    """The convention of *project* (kept until its settings change)."""
    config = getattr(project, "config", None)
    if not isinstance(config, dict):
        return PROTOCOL
    abbreviation = getattr(project, "abbreviation", "") or "XXX"
    key = json.dumps([config.get(CONFIG_KEY), config.get(HISTORY_KEY),
                      config.get(CATEGORIES_KEY), abbreviation],
                     sort_keys=True, default=str)
    kept = getattr(project, "_convention", None)
    if kept is not None and kept[0] == key:
        return kept[1]
    made = Convention(config.get(CONFIG_KEY), _categories(config), abbreviation,
                      config.get(HISTORY_KEY))
    try:
        project._convention = (key, made)
    except AttributeError:
        pass
    return made


def of(thing) -> Convention:
    """The convention of a project, or of an entity's project — THE
    PROTOCOL when there is none (and for a project that follows Prism)."""
    project = getattr(thing, "project", thing)
    if project is None or getattr(project, "is_prism", False):
        return PROTOCOL
    found = getattr(project, "convention", None)
    return found if isinstance(found, Convention) else for_project(project)


# -- changing it ---------------------------------------------------------------------------

def check(data: dict, categories=None, abbreviation: str = "ADP") -> dict:
    """Would *data* work? Returns ``{rule: [what is wrong, in words]}`` —
    empty when everything is fine. Besides the writing rules of each
    pattern, sample names are built and read back: a pattern whose names
    ESCALE could not read again is refused."""
    problems: dict = {}

    def note(rule: str, text: str) -> None:
        problems.setdefault(rule, []).append(text)

    merged = _merge(DEFAULTS, data)
    if merged["names"]["case"] not in CASES:
        note("names", "Names are either camelCase or free")
    abbreviation = abbreviation if len(str(abbreviation)) >= 3 else "ADP"
    try:
        conv = Convention(merged, categories, abbreviation)
    except Exception as exc:                          # pragma: no cover - defensive
        return {"asset": [str(exc)]}

    # assets
    try:
        words = tokens_of(tokenize(conv.asset_template, ASSET_TOKENS))
        for word in ("CATEGORY", "NAME"):
            if word not in words:
                note("asset", f"${word} is needed: without it ESCALE cannot tell "
                              f"{TOKEN_MEANING[word]}")
        for word in set(words):
            if words.count(word) > 1:
                note("asset", f"${word} is written twice")
        loose = tokens_of([p for p in tokenize(conv.asset_template, ASSET_TOKENS)
                           if p[0] != "opt"])
        if "VARIANT" in loose:
            note("asset", "$VARIANT goes in [brackets]: most assets have none")
        if "asset" not in problems:
            wrong = _asset_round_trip(conv, "VARIANT" in words)
            if wrong:
                note("asset", wrong)
    except NamingError as exc:
        note("asset", str(exc))
    for code in conv.categories:
        if not _CATEGORY_RE.match(code):
            note("asset", f"Category code '{code}': lowercase letters and digits, "
                          "2 to 8, a letter first")
    if len(set(conv.categories)) != len(conv.categories):
        note("asset", "Two categories share one code")

    # shots
    s = conv.shot
    for key, title in (("sequence_prefix", "sequence prefix"), ("shot_prefix", "shot prefix")):
        if not _PREFIX_RE.match(str(s[key])):
            note("shot", f"The {title} is letters only, 8 at most")
    try:
        pad = int(s["padding"])
        if not 2 <= pad <= 6:
            note("shot", "Shots are numbered with 2 to 6 digits")
    except (TypeError, ValueError):
        note("shot", "The number of digits must be a number")
    if s["separator"] not in SEPARATORS:
        note("shot", "Between the sequence and the shot: _ or -")
    try:
        if not 1 <= int(s["step"]) <= 1000:
            note("shot", "The numbering step is between 1 and 1000")
    except (TypeError, ValueError):
        note("shot", "The numbering step must be a number")
    if "shot" not in problems:
        try:
            if conv.parse_shot(conv.shot_name(10, 20)) != {"sequence": 10, "shot": 20}:
                note("shot", "A shot name could not be read back")
        except NamingError as exc:
            note("shot", str(exc))

    # scene files
    try:
        words = tokens_of(tokenize(conv.scene_template, SCENE_TOKENS))
        if "ENTITY" not in words:
            note("scene", "$ENTITY is needed: it is how a file is known to belong "
                          "to its asset or shot")
        for word in set(words):
            if words.count(word) > 1:
                note("scene", f"${word} is written twice")
        if "scene" not in problems:
            for entity in ("ADP_char_spaceMarine", "sq0010_sh0020", "ADP-prop-gun-1B"):
                built = conv.scene_filename(entity, "Modeling", "main",
                                            naming.Version(2, 1), ".hip")
                back = _parse_scene(conv.scene_template, built)
                wanted = (entity, "modeling" if "DEPT" in words else "",
                          "main" if "TASK" in words else "")
                if (back["entity_name"], back["department"], back["task"]) != wanted \
                        or back["version"] != naming.Version(2, 1):
                    note("scene", f"'{built}' would not be read back correctly: the "
                                  "parts need something between them")
                    break
    except NamingError as exc:
        note("scene", str(exc))

    # versions
    rule = merged["version"]
    try:
        major, minor = int(rule["major_digits"]), int(rule["minor_digits"])
        counter = int(rule["counter_digits"])
        if major not in MAJOR_DIGITS:
            note("version", "The major is written on 1 to 3 digits")
        if minor not in MINOR_DIGITS:
            note("version", "The minor is written on 2 to 4 digits")
        if minor <= major:
            note("version", "The minor needs more digits than the major: it is how a "
                            "version is told from a file number followed by a frame")
        if counter not in COUNTER_DIGITS:
            note("version", "Renders and media are counted on 3 to 6 digits")
    except (TypeError, ValueError):
        note("version", "The numbers of digits must be numbers")

    # renders
    try:
        words = tokens_of(tokenize(conv.render_template, RENDER_TOKENS))
        for word in ("ENTITY", "IDENTIFIER", "VERSION"):
            if word not in words:
                note("render", f"${word} is needed: two renders must never share a name")
        for word in set(words):
            if words.count(word) > 1:
                note("render", f"${word} is written twice")
        loose = tokens_of([part for part in tokenize(conv.render_template, RENDER_TOKENS)
                           if part[0] != "opt"])
        if "TYPE" in loose:
            note("render", "$TYPE goes in [brackets]: a render without passes has none")
    except NamingError as exc:
        note("render", str(exc))

    # exports
    try:
        words = tokens_of(tokenize(conv.export_template, EXPORT_TOKENS))
        if not ({"ENTITY", "PRODUCT"} & set(words)):
            note("export", "Use $ENTITY or $PRODUCT, or every export would carry "
                           "the same name")
        if "[" in conv.export_template:
            note("export", "Brackets are not used here")
    except NamingError as exc:
        note("export", str(exc))
    return problems


def locks(project) -> dict:
    """Why a rule cannot change right now — ``{rule: reason}``. Names are
    chosen once: a pattern already carried by assets or shots stays."""
    if getattr(project, "is_prism", False):
        reason = "This project follows Prism's naming"
        return {rule: reason for rule in RULES}
    out: dict = {}
    try:
        assets = len(project.list_assets())
    except Exception:
        assets = 0
    try:
        shots = len(project.list_shots()) or len(project.list_sequences())
    except Exception:
        shots = 0
    if assets:
        carry = "asset already carries" if assets == 1 else "assets already carry"
        out["asset"] = (f"{assets} {carry} this pattern, and ESCALE never renames "
                        "what exists")
    if shots:
        out["shot"] = ("This project already has shots named this way, and ESCALE "
                       "never renames what exists")
    return out


def save(project, data: dict) -> dict:
    """Make *data* the project's convention and write it. Raises
    :class:`ConventionError` when it would not work (:func:`check`) or when
    it changes a locked rule (:func:`locks`). Returns what changed, by rule:
    ``{"scene": ("$ENTITY_$DEPT_$TASK", "$ENTITY-$TASK")}``."""
    current = for_project(project)
    merged = _merge(DEFAULTS, data)
    problems = check(merged, current.categories, project.abbreviation)
    if problems:
        raise ConventionError(next(iter(problems.values()))[0])
    locked = locks(project)
    changed = {rule: (current.data[rule], merged[rule]) for rule in DEFAULTS
               if current.data[rule] != merged[rule]}
    for rule in changed:
        if rule in locked:
            raise ConventionError(locked[rule])
    if "names" in changed and merged["names"]["case"] == "camel":
        # stricter names: only when what exists already follows them
        loose = [a.name for a in project.list_assets()
                 if not naming.validate_camel_case(a.name)]
        if loose:
            raise ConventionError(f"{len(loose)} asset name(s) are not camelCase "
                                  f"({loose[0]}…): they would no longer be read")
    if not changed:
        return {}
    config = project.config
    if "scene" in changed:                    # still read what was saved under the old one
        history = config.get(HISTORY_KEY)
        history = history if isinstance(history, dict) else {}
        earlier = [t for t in history.get("scene", []) if isinstance(t, str)]
        old = current.scene_template
        if old not in earlier and old != merged["scene"]["template"]:
            earlier.append(old)
        history["scene"] = [t for t in earlier if t != merged["scene"]["template"]]
        config[HISTORY_KEY] = history
    stored = diff(merged)
    if stored:
        config[CONFIG_KEY] = stored
    else:
        config.pop(CONFIG_KEY, None)
    project.save_config()
    return changed


def reset(project) -> dict:
    """Back to THE PROTOCOL's names (what is locked cannot be reset)."""
    return save(project, {})


# -- asset categories ------------------------------------------------------------------------

def add_category(project, code: str, folder: str = "") -> str:
    """Add an asset category to the project: its *code* is what names
    carry (``veh``), *folder* where its assets live (``vehicle``; the code
    itself when left empty). The folder is created."""
    from escale.core import layout as core_layout

    code = str(code or "").strip()
    folder = str(folder or "").strip() or code
    current = for_project(project)
    if not _CATEGORY_RE.match(code):
        raise ConventionError("A category code is lowercase letters and digits, "
                              "2 to 8, a letter first")
    if code in current.categories:
        raise ConventionError(f"The category '{code}' already exists")
    if not core_layout.valid_name(folder):
        raise ConventionError(f"'{folder}' is not a valid folder name")
    config = project.config
    folders = config.setdefault(CATEGORY_FOLDERS_KEY, {})
    if folder in folders.values():
        raise ConventionError(f"The folder '{folder}' already belongs to a category")
    trial = check(current.data, current.categories + [code], project.abbreviation)
    if trial.get("asset"):
        raise ConventionError(trial["asset"][0])
    config[CATEGORIES_KEY] = current.categories + [code]
    folders[code] = folder
    project.save_config()
    try:
        (project.assets_root / folder).mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return code


def remove_category(project, code: str) -> None:
    """Take an asset category out of the project — only one no asset uses.
    Its folder is removed when empty, kept otherwise."""
    current = for_project(project)
    if code not in current.categories:
        raise ConventionError(f"There is no category '{code}'")
    used = [a for a in project.list_assets() if a.category == code]
    if used:
        raise ConventionError(f"{len(used)} asset{'s' if len(used) != 1 else ''} "
                              f"are in '{code}': a category in use stays")
    if len(current.categories) == 1:
        raise ConventionError("A project keeps at least one category")
    config = project.config
    config[CATEGORIES_KEY] = [c for c in current.categories if c != code]
    folder = config.get(CATEGORY_FOLDERS_KEY, {}).pop(code, code)
    project.save_config()
    try:
        (project.assets_root / folder).rmdir()         # only when empty
    except OSError:
        pass


# -- the studio's default: what new projects start with ---------------------------------

STUDIO_ENV = "ESCALE_STUDIO_CONVENTION"      # the studio file, set for everybody
STUDIO_PREF = "studio_convention_file"       # the same, in a user's preferences
STUDIO_KEY = "studio_convention"             # user settings: the default of this computer
STUDIO_HEADER = ("# ESCALE - the studio's naming convention: the names new projects start "
                 "with.\n# Written by ESCALE (Settings > Project > Naming convention > "
                 "Make it the studio default).\n")


def snapshot(project) -> dict:
    """The names of *project*, in the form given to other projects: what it
    changed from THE PROTOCOL, its categories and their folders."""
    conv = for_project(project)
    folders = project.config.get(CATEGORY_FOLDERS_KEY, {}) or {}
    return {CONFIG_KEY: diff(conv.data),
            CATEGORIES_KEY: list(conv.categories),
            CATEGORY_FOLDERS_KEY: {code: str(folders.get(code, code))
                                   for code in conv.categories}}


def _clean(raw) -> dict:
    """A default as read from a file or the settings, checked: ``{}`` when
    there is none or when it would not work (a hand-edited file)."""
    if not isinstance(raw, dict):
        return {}
    data = raw.get(CONFIG_KEY) if isinstance(raw.get(CONFIG_KEY), dict) else {}
    categories = [str(c) for c in raw.get(CATEGORIES_KEY) or [] if str(c).strip()]
    folders = raw.get(CATEGORY_FOLDERS_KEY)
    folders = {str(k): str(v) for k, v in folders.items()} if isinstance(folders, dict) else {}
    if not data and not categories:
        return {}
    problems = check(data, categories or None)
    if problems:
        log.warning("the studio naming convention is ignored: %s",
                    next(iter(problems.values()))[0])
        return {}
    stored = diff(_merge(DEFAULTS, data))
    if not stored and (not categories or categories == list(naming.ASSET_CATEGORIES)):
        return {}                                  # THE PROTOCOL itself: nothing to apply
    out = {CONFIG_KEY: stored}
    if categories:
        out[CATEGORIES_KEY] = categories
        out[CATEGORY_FOLDERS_KEY] = {code: folders.get(code, code) for code in categories}
    return out


def studio_file(settings: dict | None = None, env=None) -> Path | None:
    """The studio's convention file, when one is set: the environment
    first (set once for every computer), then the user's preference."""
    env = os.environ if env is None else env
    named = str(env.get(STUDIO_ENV, "") or "").strip()
    if not named and settings is not None:
        named = str((settings.get("preferences") or {}).get(STUDIO_PREF, "") or "").strip()
    return Path(named).expanduser() if named else None


def _settings(settings):
    if settings is None:
        from escale.core import user_settings

        return user_settings.load()
    return settings


def studio_default(settings: dict | None = None, env=None) -> dict:
    """The studio's default convention — ``{}`` when there is none (new
    projects are then THE PROTOCOL's). Read from the studio file when one
    is set, else from the user's own settings."""
    settings = _settings(settings)
    path = studio_file(settings, env)
    if path is not None:
        try:
            return _clean(yaml.safe_load(path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return {}
        except (OSError, yaml.YAMLError) as exc:
            log.warning("the studio naming convention %s cannot be read: %s", path, exc)
            return {}
    return _clean(settings.get(STUDIO_KEY))


def studio_place(settings: dict | None = None, env=None) -> str:
    """Where the studio default is kept, in words."""
    path = studio_file(_settings(settings), env)
    return str(path) if path is not None else "this computer"


def save_studio_default(default: dict | None, settings: dict | None = None,
                        env=None) -> str:
    """Make *default* (a :func:`snapshot`) what new projects start with —
    ``None`` or THE PROTOCOL's own clears it. Written to the studio file
    when one is set (everybody who points at it follows), else to the
    user's settings. Returns where it was kept. Raises
    :class:`ConventionError` when the file cannot be written."""
    from escale.core import user_settings

    settings = _settings(settings)
    cleaned = _clean(default) if default else {}
    path = studio_file(settings, env)
    if path is not None:
        try:
            if cleaned:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".part")
                tmp.write_text(STUDIO_HEADER + yaml.safe_dump(
                    cleaned, sort_keys=False, allow_unicode=True), encoding="utf-8")
                os.replace(tmp, path)
            elif path.exists():
                path.unlink()
        except OSError as exc:
            raise ConventionError(f"The studio file could not be written: {exc}") from exc
        return str(path)
    if cleaned:
        settings[STUDIO_KEY] = cleaned
    else:
        settings.pop(STUDIO_KEY, None)
    user_settings.save(settings)
    return "this computer"


def is_studio_default(project, settings: dict | None = None, env=None) -> bool:
    """True when *project* is named exactly as new projects will be."""
    return _clean(snapshot(project)) == studio_default(settings, env)


def new_project_config(config: dict, default: dict | None = None,
                       settings: dict | None = None) -> bool:
    """Give a project that is being created the studio's names: write the
    default into its *config* (before the folders are made, so the
    category folders are the studio's). Returns whether there was one."""
    default = studio_default(settings) if default is None else _clean(default)
    if not default:
        return False
    if default.get(CONFIG_KEY):
        config[CONFIG_KEY] = copy.deepcopy(default[CONFIG_KEY])
    categories = default.get(CATEGORIES_KEY)
    if categories:
        wanted = default.get(CATEGORY_FOLDERS_KEY) or {}
        current = config.get(CATEGORY_FOLDERS_KEY)
        current = dict(current) if isinstance(current, dict) else {}
        config[CATEGORIES_KEY] = list(categories)
        # a folder the layout already names for a category stays; the others
        # come from the studio's default
        config[CATEGORY_FOLDERS_KEY] = {
            code: current.get(code) or wanted.get(code, code) for code in categories}
    return True
