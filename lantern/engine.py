"""The game engine: takes typed commands, changes the state, returns output.

Game.run() is the only entry point a front end needs. It returns a list of
Lines, each tagged with a kind ("room", "text", "note", ...) so the front end
can style them. Nothing here knows about Textual or the terminal.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path

from .parser import Command, ParseError, Parser, direction_of, match_things
from .save import (
    DEFAULT_SLOT, SaveError, default_save_dir, friendly_path, list_saves, load_game, save_game, slot_name,
)
from .state import GameState
from .vocab import DIRECTIONS, META_VERBS, PRONOUNS, STOPWORDS, normalize
from .world import HERE, NOWHERE, PLAYER, Door, Item, Thing, Trigger, World


@dataclass(frozen=True)
class Line:
    text: str
    kind: str = "text"   # room | text | note | error | banner


BLANK = Line("")

# Verbs that make no sense without an object.
_NEEDS_OBJECT = frozenset({
    "examine", "take", "drop", "open", "close", "unlock", "lock", "read", "light", "extinguish",
})


class Halt(Exception):
    """Stop handling a command and show these lines. The turn still counts."""

    def __init__(self, *lines: Line | str):
        self.lines = [ln if isinstance(ln, Line) else Line(ln) for ln in lines]


class NotUnderstood(Halt):
    """Like Halt, but the command never really happened: no turn is used."""


def paragraphs(text: str | None, kind: str = "text") -> list[Line]:
    """Authored text -> lines, with a blank line between paragraphs."""
    if not text:
        return []
    out: list[Line] = []
    for i, para in enumerate(text.split("\n\n")):
        if i:
            out.append(BLANK)
        out.append(Line(para, kind))
    return out


def join_list(words: list[str], conj: str = "and") -> str:
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + f" {conj} " + words[-1]


class Game:
    def __init__(self, world: World, state: GameState | None = None, save_dir: Path | None = None):
        self.world = world
        self.state = state or GameState.new(world)
        self.parser = Parser(world.verbs)
        self._save_dir = save_dir
        self.quit_requested = False
        self._last_thing: str | None = None      # what "it" means
        self._last_text: str | None = None       # what "again" repeats
        self._pending: tuple[Command, str] | None = None   # waiting for "which one?"

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def save_dir(self) -> Path:
        return self._save_dir or default_save_dir()

    def start(self) -> list[Line]:
        lines = paragraphs(self.world.intro)
        if lines:
            lines.append(BLANK)
        lines += self.describe_room()
        lines += [BLANK, Line("(Type HELP for a list of commands.)", "note")]
        return lines

    def status(self) -> tuple[str, int]:
        """(where the player is, turns taken) for a status bar."""
        room = self.world.rooms[self.state.location]
        return (room.name if self.room_is_lit() else "Darkness"), self.state.turns

    def run(self, text: str) -> list[Line]:
        """Handle one line of input, which may hold several commands."""
        if self._pending:
            answer = self._answer_to_question(text)
            self._pending = None
            if answer is not None:
                return self._execute(answer)

        pieces = self.parser.split(text) or [text]
        out: list[Line] = []
        for piece in pieces:
            if out:
                out.append(BLANK)
            out += self._run_one(piece)
            if self.quit_requested or self._pending or self.state.ended:
                break
        return out

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------

    def _run_one(self, text: str) -> list[Line]:
        try:
            cmd = self.parser.parse(text)
        except ParseError as exc:
            return [Line(str(exc), "error")]
        if cmd.verb == "again":
            if not self._last_text:
                return [Line("You haven't done anything to repeat yet.", "error")]
            cmd = self.parser.parse(self._last_text)
        else:
            self._last_text = text
        return self._execute(cmd)

    def _execute(self, cmd: Command) -> list[Line]:
        if self.state.ended and cmd.verb not in ("restart", "restore", "quit", "help"):
            return [Line("The story is over. Type RESTART to play again, RESTORE to load a save, or QUIT.", "note")]
        counts = cmd.verb not in META_VERBS
        if counts:
            self.state.turns += 1
        try:
            if cmd.verb in META_VERBS or cmd.verb in ("look", "go", "inventory"):
                return getattr(self, f"_do_{cmd.verb}")(cmd)
            return self._world_verb(cmd)
        except NotUnderstood as stop:
            if counts:
                self.state.turns -= 1
            return stop.lines
        except Halt as stop:
            return stop.lines

    def _world_verb(self, cmd: Command) -> list[Line]:
        """Verbs that act on things: resolve the nouns, give triggers first
        refusal, then fall back to the built-in behaviour."""
        if cmd.verb in ("take", "drop") and cmd.noun in ("all", "everything"):
            return self._take_all() if cmd.verb == "take" else self._drop_all()

        obj = self._resolve(cmd.noun, cmd, "noun") if cmd.noun else None
        obj2 = self._resolve(cmd.noun2, cmd, "noun2") if cmd.noun2 else None

        found = self._find_trigger(cmd.verb, obj, obj2)
        if found:
            trigger, implied = found
            lines = [Line(f"(with {self.world.items[implied].the})", "note")] if implied else []
            return lines + self._fire(trigger)

        if obj is None and cmd.verb in _NEEDS_OBJECT | set(self.world.verbs):
            raise NotUnderstood(f"What do you want to {cmd.verb}?")

        handler = getattr(self, f"_do_{cmd.verb}", None)
        if handler is None:   # an adventure verb with no trigger for this object
            raise Halt(f"You can't {cmd.verb} {obj.the}." if obj else "Nothing happens.")
        return handler(cmd, obj, obj2)

    # ------------------------------------------------------------------
    # Scope and nouns
    # ------------------------------------------------------------------

    def room_is_lit(self) -> bool:
        if not self.world.rooms[self.state.location].dark:
            return True
        nearby = self.state.carried() + self.state.items_in(self.state.location, self.world)
        return any(i in self.state.lit for i in nearby)

    def _scope(self) -> list[Thing]:
        """Everything the player can refer to right now."""
        things: list[Thing] = [self.world.items[i] for i in self.state.carried()]
        if self.room_is_lit():
            things += [self.world.items[i] for i in self.state.items_in(self.state.location, self.world)]
            things += self.world.doors_in(self.state.location)
        return things

    def _resolve(self, phrase: str, cmd: Command, slot: str) -> Thing:
        scope = self._scope()
        if phrase in PRONOUNS:
            if self._last_thing:
                for thing in scope:
                    if thing.id == self._last_thing:
                        return thing
            raise NotUnderstood(f'I\'m not sure what "{phrase}" means here.')

        hits = match_things(phrase, scope)
        if len(hits) == 1:
            self._last_thing = hits[0].id
            return hits[0]
        if len(hits) > 1:
            self._pending = (cmd, slot)
            raise NotUnderstood(f"Which do you mean, {join_list([h.the for h in hits], 'or')}?")
        if not self.room_is_lit():
            raise NotUnderstood("It's too dark to see anything like that.")
        raise NotUnderstood("You can't see any such thing.")

    def _answer_to_question(self, text: str) -> Command | None:
        """After "Which do you mean...?", treat a reply like "brass" as
        narrowing the noun. Anything that looks like a new command is one."""
        assert self._pending
        words = normalize(text).split()
        if not words or self.parser.is_verb(words[0]):
            return None
        if len(words) == 1 and direction_of(words[0]) is not None:
            return None
        cmd, slot = self._pending
        words = [w for w in words if w not in STOPWORDS]
        phrase = " ".join(words + getattr(cmd, slot).split())
        return dataclasses.replace(cmd, **{slot: phrase})

    # ------------------------------------------------------------------
    # Triggers
    # ------------------------------------------------------------------

    def _find_trigger(self, verb: str, obj: Thing | None, obj2: Thing | None) -> tuple[Trigger, str | None] | None:
        orders = [(obj, obj2)]
        # An adventure's own verbs have no fixed word order ("fill lamp with
        # oil", "pour oil into lamp"), so try the objects both ways round.
        if verb in self.world.verbs and obj2 is not None:
            orders.append((obj2, obj))
        for first, second in orders:
            for trigger in self.world.triggers:
                if trigger.verb != verb:
                    continue
                implied = None
                if trigger.item is None:
                    if first is not None:
                        continue
                elif first is None or first.id != trigger.item:
                    continue
                elif trigger.with_:
                    if second is None:
                        implied = trigger.with_
                    elif second.id != trigger.with_:
                        continue
                    if not self.state.is_carried(trigger.with_):
                        continue
                if self._conditions_hold(trigger):
                    return trigger, implied
        return None

    def _conditions_hold(self, t: Trigger) -> bool:
        s = self.state
        return (
            (t.in_room is None or t.in_room == s.location)
            and all(s.is_carried(i) for i in t.has)
            and all(f in s.flags for f in t.flag)
            and not any(f in s.flags for f in t.not_flag)
        )

    def _fire(self, t: Trigger) -> list[Line]:
        s = self.state
        lines = paragraphs(t.say)
        s.flags.update(t.set_flag)
        s.flags.difference_update(t.clear_flag)
        for item_id, dest in t.move:
            s.items[item_id] = s.location if dest == HERE else dest
            if item_id == self._last_thing and dest == NOWHERE:
                self._last_thing = None
        for door_id in t.unlock:
            s.doors[door_id].locked = False
        for door_id in t.open:
            s.doors[door_id].locked = False
            s.doors[door_id].open = True
        if t.end:
            lines += self._end(t.end)
        return lines

    def _end(self, kind: str) -> list[Line]:
        self.state.ended = kind
        banner = self.world.win_banner if kind == "win" else self.world.lose_banner
        turns = self.state.turns
        return [
            BLANK,
            Line(banner, "banner"),
            BLANK,
            Line(f"You finished in {turns} turn{'s' if turns != 1 else ''}.", "note"),
            Line("Type RESTART to play again, or QUIT.", "note"),
        ]

    # ------------------------------------------------------------------
    # Looking
    # ------------------------------------------------------------------

    def describe_room(self) -> list[Line]:
        room = self.world.rooms[self.state.location]
        if not self.room_is_lit():
            return [Line("Darkness", "room"), Line("It is pitch dark. You can't see a thing.")]

        lines = [Line(room.name, "room"), *paragraphs(room.description)]

        loose: list[str] = []
        for item_id in self.state.items_in(room.id, self.world):
            item = self.world.items[item_id]
            if item.scenery:
                continue
            if item.here and item_id not in self.state.moved:
                lines.append(Line(item.here))
            else:
                loose.append(self._a(item))
        if loose:
            lines.append(Line(f"You can see {join_list(loose)} here."))

        exits = self._exit_names()
        if exits:
            lines.append(Line(f"Exits: {', '.join(exits)}.", "note"))
        return lines

    def _exit_names(self) -> list[str]:
        room = self.world.rooms[self.state.location]
        listed: list[str] = []
        destinations = set()
        for direction in DIRECTIONS:
            ex = room.exits.get(direction)
            if ex is None or ex.to is None:
                continue
            # "in" and "out" usually duplicate a compass exit; only list them if not.
            if direction in ("in", "out") and ex.to in destinations:
                continue
            destinations.add(ex.to)
            closed = ex.door and not self.state.doors[ex.door].open
            listed.append(f"{direction} (closed)" if closed else direction)
        return listed

    def _a(self, item: Item) -> str:
        return item.a + (" (lit)" if item.id in self.state.lit else "")

    def _do_look(self, cmd: Command) -> list[Line]:
        if cmd.noun or cmd.noun2:
            return self._world_verb(dataclasses.replace(cmd, verb="examine", noun=cmd.noun or cmd.noun2, noun2=""))
        return self.describe_room()

    def _do_examine(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if isinstance(obj, Door):
            ds = self.state.doors[obj.id]
            how = "open" if ds.open else ("closed and locked" if ds.locked else "closed")
            return [Line(f"{obj.description} It is {how}.".strip())]
        text = obj.description or f"You see nothing special about {obj.the}."
        if obj.light_source:
            text += " It is lit." if obj.id in self.state.lit else " It is not lit."
        return paragraphs(text)

    def _do_read(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if isinstance(obj, Item) and obj.text:
            return paragraphs(obj.text)
        return [Line(f"There's nothing written on {obj.the}.")]

    def _do_inventory(self, cmd: Command) -> list[Line]:
        carried = self.state.carried()
        if not carried:
            return [Line("You are empty-handed.")]
        return [Line("You are carrying:")] + [Line(f"  {self._a(self.world.items[i])}") for i in carried]

    # ------------------------------------------------------------------
    # Moving
    # ------------------------------------------------------------------

    def _do_go(self, cmd: Command) -> list[Line]:
        if not cmd.noun:
            raise NotUnderstood("Which way do you want to go?")
        direction = direction_of(cmd.noun)
        if direction is None:
            raise NotUnderstood("Try a direction: NORTH, SOUTH, EAST, WEST, UP, DOWN, IN or OUT.")
        room = self.world.rooms[self.state.location]
        ex = room.exits.get(direction)
        if ex is None:
            raise Halt("You can't go that way.")
        if ex.blocked:
            raise Halt(ex.blocked)

        lines: list[Line] = []
        if ex.door:
            door = self.world.doors[ex.door]
            ds = self.state.doors[ex.door]
            if not ds.open:
                if ds.locked:
                    raise Halt(f"{door.the.capitalize()} is locked.")
                ds.open = True
                lines.append(Line(f"(first opening {door.the})", "note"))

        self.state.location = ex.to
        self.state.visited.add(ex.to)
        return lines + self.describe_room()

    # ------------------------------------------------------------------
    # Taking and dropping
    # ------------------------------------------------------------------

    def _do_take(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if isinstance(obj, Door):
            raise Halt("That's not something you can carry.")
        if self.state.is_carried(obj.id):
            raise Halt("You already have that.")
        if not obj.portable:
            raise Halt(obj.take_message or "That's not something you can carry.")
        self._pick_up(obj)
        return [Line("Taken.")]

    def _pick_up(self, item: Item) -> None:
        self.state.items[item.id] = PLAYER
        self.state.moved.add(item.id)

    def _take_all(self) -> list[Line]:
        if not self.room_is_lit():
            raise Halt("It's too dark to see what's here.")
        takeable = [
            self.world.items[i] for i in self.state.items_in(self.state.location, self.world)
            if self.world.items[i].portable
        ]
        if not takeable:
            raise Halt("There's nothing here to take.")
        for item in takeable:
            self._pick_up(item)
        return [Line(f"{item.name.capitalize()}: taken.") for item in takeable]

    def _do_drop(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if not (isinstance(obj, Item) and self.state.is_carried(obj.id)):
            raise Halt("You aren't carrying that.")
        self.state.items[obj.id] = self.state.location
        return [Line("Dropped.")]

    def _drop_all(self) -> list[Line]:
        carried = self.state.carried()
        if not carried:
            raise Halt("You aren't carrying anything.")
        for item_id in carried:
            self.state.items[item_id] = self.state.location
        return [Line(f"{self.world.items[i].name.capitalize()}: dropped.") for i in carried]

    # ------------------------------------------------------------------
    # Doors
    # ------------------------------------------------------------------

    def _door(self, obj: Thing, verb: str) -> Door:
        if not isinstance(obj, Door):
            raise Halt(f"You can't {verb} that.")
        return obj

    def _do_open(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        door = self._door(obj, "open")
        ds = self.state.doors[door.id]
        if ds.open:
            raise Halt("It's already open.")
        if ds.locked:
            raise Halt("It's locked.")
        ds.open = True
        return [Line(f"You open {door.the}.")]

    def _do_close(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        door = self._door(obj, "close")
        ds = self.state.doors[door.id]
        if not ds.open:
            raise Halt("It's already closed.")
        ds.open = False
        return [Line(f"You close {door.the}.")]

    def _key_for(self, door: Door, obj2: Thing | None, verb: str) -> list[Line]:
        """Check the player has the right key. Returns a note if it was implied."""
        if door.key is None:
            raise Halt(f"{door.the.capitalize()} has no keyhole.")
        if obj2 is not None:
            if not (isinstance(obj2, Item) and self.state.is_carried(obj2.id)):
                raise Halt(f"You aren't holding {obj2.the}.")
            if obj2.id != door.key:
                raise Halt(f"{obj2.the.capitalize()} doesn't fit the lock.")
            return []
        if not self.state.is_carried(door.key):
            raise Halt(f"You have nothing to {verb} it with.")
        return [Line(f"(with {self.world.items[door.key].the})", "note")]

    def _do_unlock(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        door = self._door(obj, "unlock")
        ds = self.state.doors[door.id]
        if not ds.locked:
            raise Halt("It isn't locked.")
        note = self._key_for(door, obj2, "unlock")
        ds.locked = False
        return note + [Line(f"The lock turns with a heavy clunk. {door.the.capitalize()} is unlocked.")]

    def _do_lock(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        door = self._door(obj, "lock")
        ds = self.state.doors[door.id]
        if ds.locked:
            raise Halt("It's already locked.")
        if ds.open:
            raise Halt("You'll have to close it first.")
        note = self._key_for(door, obj2, "lock")
        ds.locked = True
        return note + [Line(f"You lock {door.the}.")]

    # ------------------------------------------------------------------
    # Light
    # ------------------------------------------------------------------

    def _do_light(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if not (isinstance(obj, Item) and obj.light_source):
            raise Halt("You can't light that.")
        if obj.id in self.state.lit:
            raise Halt("It's already lit.")
        needed = obj.lit_with
        if obj2 is not None:
            if needed and obj2.id != needed:
                raise Halt(f"You can't light {obj.the} with {obj2.the}.")
            if not self.state.is_carried(obj2.id):
                raise Halt(f"You need to be holding {obj2.the}.")
        elif needed and not self.state.is_carried(needed):
            tool = self.world.items[needed]
            if any(t.id == needed for t in self._scope()):
                raise Halt(f"You need to be holding {tool.the}.")
            raise Halt("You have nothing to light it with.")

        was_dark = not self.room_is_lit()
        self.state.lit.add(obj.id)
        lines = paragraphs(obj.light_message or f"You light {obj.the}.")
        if was_dark and self.room_is_lit():
            lines += [BLANK, *self.describe_room()]
        return lines

    def _do_extinguish(self, cmd: Command, obj: Thing, obj2: Thing | None) -> list[Line]:
        if not (isinstance(obj, Item) and obj.light_source):
            raise Halt("You can't put that out.")
        if obj.id not in self.state.lit:
            raise Halt("It isn't lit.")
        self.state.lit.discard(obj.id)
        lines = [Line(f"You put out {obj.the}.")]
        if not self.room_is_lit():
            lines.append(Line("It is now pitch dark."))
        return lines

    def _do_wait(self, cmd: Command, obj: Thing | None, obj2: Thing | None) -> list[Line]:
        return [Line("Time passes.")]

    # ------------------------------------------------------------------
    # Meta: help, save, restore, restart, quit
    # ------------------------------------------------------------------

    def _do_help(self, cmd: Command) -> list[Line]:
        lines = [
            Line("Type short commands: a verb, then what you want to use it on."),
            BLANK,
            Line("  LOOK (L)            EXAMINE LANTERN (X LANTERN)"),
            Line("  TAKE KEY            DROP KEY           INVENTORY (I)"),
            Line("  OPEN DOOR           UNLOCK DOOR WITH KEY"),
            Line("  READ BOOK           LIGHT LANTERN      WAIT (Z)"),
            Line("  NORTH, SOUTH, EAST, WEST, UP, DOWN, IN, OUT (or N S E W U D)"),
            BLANK,
            Line("  SAVE [name]  RESTORE [name]  RESTART  AGAIN (G)  QUIT", "note"),
            Line('  Chain commands with "." or THEN.  "It" means the last thing you named.', "note"),
        ]
        if self.world.verbs:
            extra = ", ".join(v.upper() for v in self.world.verbs)
            lines += [BLANK, Line(f"This story also understands: {extra}.", "note")]
        return lines

    def _do_save(self, cmd: Command) -> list[Line]:
        slot = slot_name(cmd.noun or DEFAULT_SLOT)
        try:
            path = save_game(self.world, self.state, slot, self.save_dir)
        except SaveError as exc:
            return [Line(str(exc), "error")]
        # Only the folder, with ~ for the home folder: the full path would put
        # the player's account name on screen for anyone recording.
        return [Line(f'Saved as "{slot}".'), Line(f"Save folder: {friendly_path(path.parent)}", "note")]

    def _do_restore(self, cmd: Command) -> list[Line]:
        slot = slot_name(cmd.noun or DEFAULT_SLOT)
        saves = list_saves(self.world, self.save_dir)
        if not saves:
            return [Line("There are no saved games yet.", "error")]
        if slot not in saves:
            return [Line(f'There is no save called "{slot}". Saved games: {", ".join(saves)}.', "error")]
        try:
            self.state = load_game(self.world, slot, self.save_dir)
        except SaveError as exc:
            return [Line(str(exc), "error")]
        self._last_thing = None
        return [Line(f'Restored "{slot}".', "note"), BLANK, *self.describe_room()]

    def _do_restart(self, cmd: Command) -> list[Line]:
        self.state = GameState.new(self.world)
        self._last_thing = None
        self._last_text = None
        return [Line("Starting over.", "note"), BLANK, *self.describe_room()]

    def _do_quit(self, cmd: Command) -> list[Line]:
        self.quit_requested = True
        return [Line("Thanks for playing.", "note")]

