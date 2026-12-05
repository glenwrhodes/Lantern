"""The static world: rooms, items, doors and triggers, loaded from a TOML file.

Nothing here changes during play. Everything that does change lives in
GameState (state.py). The loader checks the whole file and reports every
problem it finds at once, with the path to each one, so an author can fix a
broken adventure in one pass instead of finding errors mid-game.
"""

from __future__ import annotations

import difflib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .vocab import BUILTIN_VERBS, DIRECTIONS, STOPWORDS, TRIGGER_VERBS, normalize

PLAYER = "player"      # item location: carried
NOWHERE = "nowhere"    # item location: not in the game (yet, or any more)
HERE = "here"          # trigger move target: the player's current room

END_KINDS = ("win", "lose")


class AdventureError(Exception):
    """The adventure file is unreadable or inconsistent. Lists every problem."""

    def __init__(self, problems: list[str], source: str = "adventure"):
        self.problems = problems
        self.source = source
        lines = [f"{source} has {len(problems)} problem(s):"]
        lines += [f"  - {p}" for p in problems]
        super().__init__("\n".join(lines))


@dataclass(frozen=True, kw_only=True)
class Exit:
    direction: str
    to: str | None = None          # destination room; None for a blocked exit
    door: str | None = None        # door that must be open to pass
    blocked: str | None = None     # message for an exit that goes nowhere


@dataclass(frozen=True, kw_only=True)
class Room:
    id: str
    name: str
    description: str
    dark: bool
    exits: dict[str, Exit]


@dataclass(frozen=True, kw_only=True)
class Item:
    id: str
    name: str
    description: str
    nouns: frozenset[str]
    adjectives: frozenset[str]
    article: str
    location: str | tuple[str, ...]   # tuple only for fixed scenery seen in several rooms
    portable: bool
    scenery: bool                     # fixed and left out of room listings
    here: str | None                  # room text shown until the player first moves it
    text: str | None                  # what READ shows
    light_source: bool
    lit: bool
    lit_with: str | None              # item needed to light it
    take_message: str | None
    light_message: str | None

    @property
    def fixed_in_place(self) -> bool:
        return isinstance(self.location, tuple)

    @property
    def the(self) -> str:
        return f"the {self.name}"

    @property
    def a(self) -> str:
        return f"{self.article} {self.name}".strip()


@dataclass(frozen=True, kw_only=True)
class Door:
    id: str
    name: str
    description: str
    nouns: frozenset[str]
    adjectives: frozenset[str]
    locked: bool
    open: bool
    key: str | None

    @property
    def the(self) -> str:
        return f"the {self.name}"


Thing = Item | Door


@dataclass(frozen=True, kw_only=True)
class Trigger:
    """A puzzle rule: when the player does VERB (to ITEM, WITH another item)
    and every condition holds, run the effects instead of the normal verb."""

    index: int
    verb: str
    item: str | None
    with_: str | None
    in_room: str | None
    has: tuple[str, ...]
    flag: tuple[str, ...]
    not_flag: tuple[str, ...]
    say: str | None
    set_flag: tuple[str, ...]
    clear_flag: tuple[str, ...]
    move: tuple[tuple[str, str], ...]
    unlock: tuple[str, ...]
    open: tuple[str, ...]
    end: str | None


@dataclass(frozen=True, kw_only=True)
class World:
    id: str
    title: str
    version: int
    author: str
    start: str
    intro: str
    win_banner: str
    lose_banner: str
    rooms: dict[str, Room]
    items: dict[str, Item]
    doors: dict[str, Door]
    verbs: dict[str, tuple[str, ...]]   # adventure-defined verbs and their synonyms
    triggers: tuple[Trigger, ...]

    def thing(self, thing_id: str) -> Thing:
        return self.items[thing_id] if thing_id in self.items else self.doors[thing_id]

    def doors_in(self, room_id: str) -> list[Door]:
        """Doors on any exit of this room, in exit order, without repeats."""
        seen: dict[str, Door] = {}
        for ex in self.rooms[room_id].exits.values():
            if ex.door and ex.door not in seen:
                seen[ex.door] = self.doors[ex.door]
        return list(seen.values())


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def load_world(path: str | Path) -> World:
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise AdventureError([f"can't read file: {exc.strerror or exc}"], str(path)) from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise AdventureError([f"not valid TOML: {exc}"], str(path)) from exc
    return world_from_dict(data, source=str(path))


def world_from_dict(data: dict[str, Any], source: str = "adventure") -> World:
    return _Loader(source).load(data)


# Field kinds understood by the checker.
STR, BOOL, INT, TABLE, STRLIST, STR_OR_LIST, LIST = (
    "text", "true/false", "a whole number", "a table",
    "a list of text", "text or a list of text", "a list",
)


def _is_kind(value: Any, kind: str) -> bool:
    if kind == STR:
        return isinstance(value, str)
    if kind == BOOL:
        return isinstance(value, bool)
    if kind == INT:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == TABLE:
        return isinstance(value, dict)
    if kind == STRLIST:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if kind == STR_OR_LIST:
        return isinstance(value, str) or _is_kind(value, STRLIST)
    if kind == LIST:
        return isinstance(value, list)
    raise ValueError(kind)


def _as_tuple(value: str | list[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def prose(text: str | None) -> str | None:
    """Reflow authored text: single line breaks become spaces, blank lines
    stay as paragraph breaks. The UI wraps to the window width itself."""
    if text is None:
        return None
    paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip())]
    return "\n\n".join(p for p in paragraphs if p)


def _default_article(name: str) -> str:
    return "an" if name[:1].lower() in "aeiou" else "a"


def _vocabulary(name: str, aliases: list[str], adjectives: list[str]) -> tuple[frozenset, frozenset]:
    """Nouns are the last word of the name and of each alias; every other word
    in them, plus the listed adjectives, can qualify a noun."""
    nouns: set[str] = set()
    adjs: set[str] = set()
    for phrase in [name, *aliases]:
        words = [w for w in normalize(phrase).split() if w not in STOPWORDS]
        if words:
            nouns.add(words[-1])
            adjs.update(words[:-1])
    for adj in adjectives:
        adjs.update(normalize(adj).split())
    return frozenset(nouns), frozenset(adjs - nouns)


class _Loader:
    def __init__(self, source: str):
        self.source = source
        self.problems: list[str] = []

    # -- helpers -----------------------------------------------------------

    def problem(self, msg: str) -> None:
        self.problems.append(msg)

    def fields(self, data: Any, path: str, spec: dict[str, tuple[str, bool, Any]]) -> dict[str, Any] | None:
        """Check a table against spec {key: (kind, required, default)}."""
        if not isinstance(data, dict):
            self.problem(f"{path} must be a table")
            return None
        for key in data:
            if key not in spec:
                hint = difflib.get_close_matches(key, list(spec), n=1)
                extra = f' (did you mean "{hint[0]}"?)' if hint else ""
                self.problem(f'{path}: unknown key "{key}"{extra}')
        out: dict[str, Any] = {}
        for key, (kind, required, default) in spec.items():
            if key not in data:
                if required:
                    self.problem(f'{path}: missing "{key}"')
                out[key] = default
            elif not _is_kind(data[key], kind):
                self.problem(f"{path}.{key} must be {kind}")
                out[key] = default
            else:
                out[key] = data[key]
        return out

    def ref(self, value: str | None, table: dict, kind: str, path: str) -> None:
        if value is not None and value not in table:
            hint = difflib.get_close_matches(value, list(table), n=1)
            extra = f' (did you mean "{hint[0]}"?)' if hint else ""
            self.problem(f'{path} refers to unknown {kind} "{value}"{extra}')

    # -- sections ----------------------------------------------------------

    def load(self, data: dict[str, Any]) -> World:
        top = self.fields(data, "file", {
            "adventure": (TABLE, True, {}),
            "rooms": (TABLE, True, {}),
            "items": (TABLE, False, {}),
            "doors": (TABLE, False, {}),
            "verbs": (TABLE, False, {}),
            "triggers": (LIST, False, []),
        }) or {}

        meta = self.fields(top["adventure"], "adventure", {
            "id": (STR, True, "adventure"),
            "title": (STR, True, "Untitled"),
            "version": (INT, True, 1),
            "author": (STR, False, ""),
            "start": (STR, True, ""),
            "intro": (STR, False, ""),
            "win_banner": (STR, False, "YOU HAVE WON"),
            "lose_banner": (STR, False, "YOU HAVE LOST"),
        }) or {}

        verbs = self.load_verbs(top["verbs"])
        rooms_raw = top["rooms"]
        doors = self.load_doors(top["doors"])
        rooms = self.load_rooms(rooms_raw, doors)
        items = self.load_items(top["items"], rooms)
        triggers = self.load_triggers(top["triggers"], rooms, items, doors, verbs)

        if not rooms_raw:
            self.problem("rooms: the adventure needs at least one room")
        self.ref(meta.get("start") or None, rooms, "room", "adventure.start")
        for door_id in doors:
            if not any(ex.door == door_id for r in rooms.values() for ex in r.exits.values()):
                self.problem(f'doors.{door_id} is not on any exit')
        for thing_id in set(items) & set(doors):
            self.problem(f'"{thing_id}" is used as both an item id and a door id')
        for door in doors.values():
            self.ref(door.key, items, "item", f"doors.{door.id}.key")

        if self.problems:
            raise AdventureError(self.problems, self.source)

        return World(
            id=meta["id"], title=meta["title"], version=meta["version"],
            author=meta["author"], start=meta["start"], intro=prose(meta["intro"]),
            win_banner=meta["win_banner"], lose_banner=meta["lose_banner"],
            rooms=rooms, items=items, doors=doors, verbs=verbs, triggers=triggers,
        )

    def load_verbs(self, raw: dict) -> dict[str, tuple[str, ...]]:
        builtin_words = {phrase: verb for verb, phrases in BUILTIN_VERBS.items() for phrase in phrases}
        verbs: dict[str, tuple[str, ...]] = {}
        seen: dict[str, str] = {}
        for name, synonyms in raw.items():
            path = f"verbs.{name}"
            if not _is_kind(synonyms, STRLIST):
                self.problem(f"{path} must be a list of text")
                continue
            if name in BUILTIN_VERBS:
                self.problem(f'{path}: "{name}" is a built-in verb and can\'t be redefined')
                continue
            phrases = []
            for phrase in [name, *synonyms]:
                p = normalize(phrase)
                if not p or len(p.split()) > 2:
                    self.problem(f'{path}: "{phrase}" must be one or two words')
                elif p in builtin_words:
                    self.problem(f'{path}: "{p}" already means the built-in verb "{builtin_words[p]}"')
                elif p in seen and seen[p] != name:
                    self.problem(f'{path}: "{p}" is already a synonym of "{seen[p]}"')
                elif p not in phrases:
                    phrases.append(p)
                    seen[p] = name
            verbs[name] = tuple(phrases)
        return verbs

    def load_doors(self, raw: dict) -> dict[str, Door]:
        doors: dict[str, Door] = {}
        for door_id, d in raw.items():
            path = f"doors.{door_id}"
            f = self.fields(d, path, {
                "name": (STR, True, door_id),
                "description": (STR, True, ""),
                "aliases": (STRLIST, False, []),
                "adjectives": (STRLIST, False, []),
                "locked": (BOOL, False, False),
                "open": (BOOL, False, False),
                "key": (STR, False, None),
            })
            if f is None:
                continue
            if f["locked"] and f["open"]:
                self.problem(f"{path} can't start both locked and open")
            nouns, adjs = _vocabulary(f["name"], f["aliases"], f["adjectives"])
            doors[door_id] = Door(
                id=door_id, name=f["name"], description=prose(f["description"]),
                nouns=nouns, adjectives=adjs, locked=f["locked"], open=f["open"], key=f["key"],
            )
        return doors

    def load_rooms(self, raw: dict, doors: dict[str, Door]) -> dict[str, Room]:
        rooms: dict[str, Room] = {}
        exit_specs: list[tuple[str, Exit]] = []
        for room_id, r in raw.items():
            path = f"rooms.{room_id}"
            f = self.fields(r, path, {
                "name": (STR, True, room_id),
                "description": (STR, True, ""),
                "dark": (BOOL, False, False),
                "exits": (TABLE, False, {}),
            })
            if f is None:
                continue
            exits: dict[str, Exit] = {}
            for direction, target in f["exits"].items():
                epath = f"{path}.exits.{direction}"
                if direction not in DIRECTIONS:
                    hint = difflib.get_close_matches(direction, DIRECTIONS, n=1)
                    extra = f' (did you mean "{hint[0]}"?)' if hint else ""
                    self.problem(f'{epath}: "{direction}" is not a direction{extra}')
                    continue
                if isinstance(target, str):
                    ex = Exit(direction=direction, to=target)
                else:
                    e = self.fields(target, epath, {
                        "to": (STR, False, None),
                        "door": (STR, False, None),
                        "blocked": (STR, False, None),
                    })
                    if e is None:
                        continue
                    if (e["to"] is None) == (e["blocked"] is None):
                        self.problem(f'{epath} needs exactly one of "to" or "blocked"')
                        continue
                    if e["door"] and not e["to"]:
                        self.problem(f'{epath}: a blocked exit can\'t have a door')
                        continue
                    ex = Exit(direction=direction, to=e["to"], door=e["door"], blocked=prose(e["blocked"]))
                exits[direction] = ex
                exit_specs.append((epath, ex))
            rooms[room_id] = Room(
                id=room_id, name=f["name"], description=prose(f["description"]),
                dark=f["dark"], exits=exits,
            )
        for epath, ex in exit_specs:
            self.ref(ex.to, rooms, "room", epath)
            self.ref(ex.door, doors, "door", f"{epath}.door")
        return rooms

    def load_items(self, raw: dict, rooms: dict[str, Room]) -> dict[str, Item]:
        items: dict[str, Item] = {}
        pending_lit_with: list[tuple[str, str]] = []
        for item_id, it in raw.items():
            path = f"items.{item_id}"
            f = self.fields(it, path, {
                "name": (STR, True, item_id),
                "description": (STR, True, ""),
                "aliases": (STRLIST, False, []),
                "adjectives": (STRLIST, False, []),
                "article": (STR, False, None),
                "location": (STR_OR_LIST, False, NOWHERE),
                "portable": (BOOL, False, True),
                "scenery": (BOOL, False, False),
                "here": (STR, False, None),
                "text": (STR, False, None),
                "light_source": (BOOL, False, False),
                "lit": (BOOL, False, False),
                "lit_with": (STR, False, None),
                "take_message": (STR, False, None),
                "light_message": (STR, False, None),
            })
            if f is None:
                continue
            portable = f["portable"] and not f["scenery"]
            location: str | tuple[str, ...] = f["location"]
            if isinstance(location, list):
                if portable:
                    self.problem(f"{path}.location can only be a list for scenery or items with portable = false")
                if not location:
                    self.problem(f"{path}.location list is empty")
                for i, room_id in enumerate(location):
                    self.ref(room_id, rooms, "room", f"{path}.location[{i}]")
                location = tuple(location)
            elif location not in (PLAYER, NOWHERE):
                self.ref(location, rooms, "room", f"{path}.location")
            if location == PLAYER and not portable:
                self.problem(f"{path} is carried at the start but isn't portable")
            if (f["lit"] or f["lit_with"]) and not f["light_source"]:
                self.problem(f"{path}: lit and lit_with need light_source = true")
            if f["lit_with"]:
                pending_lit_with.append((f"{path}.lit_with", f["lit_with"]))
            nouns, adjs = _vocabulary(f["name"], f["aliases"], f["adjectives"])
            article = f["article"] if f["article"] is not None else _default_article(f["name"])
            items[item_id] = Item(
                id=item_id, name=f["name"], description=prose(f["description"]),
                nouns=nouns, adjectives=adjs, article=article, location=location,
                portable=portable, scenery=f["scenery"], here=prose(f["here"]), text=prose(f["text"]),
                light_source=f["light_source"], lit=f["lit"], lit_with=f["lit_with"],
                take_message=prose(f["take_message"]), light_message=prose(f["light_message"]),
            )
        for path, target in pending_lit_with:
            self.ref(target, items, "item", path)
        return items

    def load_triggers(self, raw: list, rooms, items, doors, verbs) -> tuple[Trigger, ...]:
        triggers: list[Trigger] = []
        allowed_verbs = set(TRIGGER_VERBS) | set(verbs)
        for i, t in enumerate(raw):
            path = f"triggers[{i}]"
            f = self.fields(t, path, {
                "verb": (STR, True, ""),
                "item": (STR, False, None),
                "with": (STR, False, None),
                "in_room": (STR, False, None),
                "has": (STR_OR_LIST, False, None),
                "flag": (STR_OR_LIST, False, None),
                "not_flag": (STR_OR_LIST, False, None),
                "say": (STR, False, None),
                "set_flag": (STR_OR_LIST, False, None),
                "clear_flag": (STR_OR_LIST, False, None),
                "move": (LIST, False, []),
                "unlock": (STR_OR_LIST, False, None),
                "open": (STR_OR_LIST, False, None),
                "end": (STR, False, None),
            })
            if f is None:
                continue
            if f["verb"] and f["verb"] not in allowed_verbs:
                self.problem(f'{path}.verb: "{f["verb"]}" isn\'t a verb triggers can use '
                             f'(built-in: {", ".join(sorted(TRIGGER_VERBS))}; or add it under [verbs])')
            things = {**items, **doors}
            self.ref(f["item"], things, "item or door", f"{path}.item")
            self.ref(f["with"], items, "item", f"{path}.with")
            if f["with"] and not f["item"]:
                self.problem(f'{path}: "with" needs "item" too')
            self.ref(f["in_room"], rooms, "room", f"{path}.in_room")
            for name in _as_tuple(f["has"]):
                self.ref(name, items, "item", f"{path}.has")
            for name in _as_tuple(f["unlock"]) + _as_tuple(f["open"]):
                self.ref(name, doors, "door", f"{path}.unlock/open")
            moves: list[tuple[str, str]] = []
            for j, m in enumerate(f["move"]):
                mpath = f"{path}.move[{j}]"
                mv = self.fields(m, mpath, {"item": (STR, True, ""), "to": (STR, True, "")})
                if mv is None:
                    continue
                self.ref(mv["item"] or None, items, "item", f"{mpath}.item")
                if mv["item"] in items and items[mv["item"]].fixed_in_place:
                    self.problem(f"{mpath}: {mv['item']} is fixed in several rooms and can't be moved")
                if mv["to"] not in (PLAYER, NOWHERE, HERE):
                    self.ref(mv["to"], rooms, "room", f"{mpath}.to")
                moves.append((mv["item"], mv["to"]))
            if f["end"] is not None and f["end"] not in END_KINDS:
                self.problem(f'{path}.end must be "win" or "lose"')
            effects = (f["say"], f["set_flag"], f["clear_flag"], moves, f["unlock"], f["open"], f["end"])
            if not any(effects):
                self.problem(f"{path} has no effect (say, set_flag, clear_flag, move, unlock, open or end)")
            triggers.append(Trigger(
                index=i, verb=f["verb"], item=f["item"], with_=f["with"], in_room=f["in_room"],
                has=_as_tuple(f["has"]), flag=_as_tuple(f["flag"]), not_flag=_as_tuple(f["not_flag"]),
                say=prose(f["say"]),
                set_flag=_as_tuple(f["set_flag"]), clear_flag=_as_tuple(f["clear_flag"]),
                move=tuple(moves), unlock=_as_tuple(f["unlock"]), open=_as_tuple(f["open"]), end=f["end"],
            ))
        return tuple(triggers)
