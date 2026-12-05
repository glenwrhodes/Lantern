"""Everything that changes during play, kept apart from the static World.

A GameState plus the World it came from is the whole game. Saving is just
writing this out; it never contains text from the adventure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .world import NOWHERE, PLAYER, World


class StateError(ValueError):
    """A serialized state doesn't fit the world it's being loaded into."""


@dataclass
class DoorState:
    locked: bool
    open: bool


@dataclass
class GameState:
    location: str
    items: dict[str, str]                 # movable item id -> room id, PLAYER or NOWHERE
    lit: set[str] = field(default_factory=set)
    doors: dict[str, DoorState] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)
    visited: set[str] = field(default_factory=set)
    moved: set[str] = field(default_factory=set)    # items the player has picked up at least once
    turns: int = 0
    ended: str | None = None              # "win" or "lose" once the story is over

    @classmethod
    def new(cls, world: World) -> GameState:
        return cls(
            location=world.start,
            items={i.id: i.location for i in world.items.values() if not i.fixed_in_place},
            lit={i.id for i in world.items.values() if i.lit},
            doors={d.id: DoorState(locked=d.locked, open=d.open) for d in world.doors.values()},
            visited={world.start},
        )

    # -- queries -----------------------------------------------------------

    def carried(self) -> list[str]:
        return [i for i, loc in self.items.items() if loc == PLAYER]

    def is_carried(self, item_id: str) -> bool:
        return self.items.get(item_id) == PLAYER

    def items_in(self, room_id: str, world: World) -> list[str]:
        """Item ids in a room, in the order the adventure file lists them."""
        out = []
        for item in world.items.values():
            if item.fixed_in_place:
                if room_id in item.location:
                    out.append(item.id)
            elif self.items[item.id] == room_id:
                out.append(item.id)
        return out

    # -- serialization -----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "location": self.location,
            "items": dict(self.items),
            "lit": sorted(self.lit),
            "doors": {d: {"locked": s.locked, "open": s.open} for d, s in self.doors.items()},
            "flags": sorted(self.flags),
            "visited": sorted(self.visited),
            "moved": sorted(self.moved),
            "turns": self.turns,
            "ended": self.ended,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], world: World) -> GameState:
        """Rebuild a state and check every reference against the world."""
        try:
            state = cls(
                location=str(data["location"]),
                items={str(k): str(v) for k, v in data["items"].items()},
                lit=set(data["lit"]),
                doors={str(k): DoorState(locked=bool(v["locked"]), open=bool(v["open"]))
                       for k, v in data["doors"].items()},
                flags=set(data["flags"]),
                visited=set(data["visited"]),
                moved=set(data["moved"]),
                turns=int(data["turns"]),
                ended=data["ended"],
            )
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise StateError(f"the saved state is malformed ({exc!r})") from exc

        if state.location not in world.rooms:
            raise StateError(f'unknown room "{state.location}"')
        movable = {i.id for i in world.items.values() if not i.fixed_in_place}
        if set(state.items) != movable:
            raise StateError("the saved items don't match this adventure's items")
        for item_id, loc in state.items.items():
            if loc not in world.rooms and loc not in (PLAYER, NOWHERE):
                raise StateError(f'item "{item_id}" is in unknown place "{loc}"')
        if set(state.doors) != set(world.doors):
            raise StateError("the saved doors don't match this adventure's doors")
        if not state.lit <= {i.id for i in world.items.values() if i.light_source}:
            raise StateError("the save lights something that can't be lit")
        if not state.visited <= set(world.rooms):
            raise StateError("the save lists unknown visited rooms")
        if state.ended not in (None, "win", "lose"):
            raise StateError(f'unknown ending "{state.ended}"')
        if state.turns < 0:
            raise StateError("negative turn count")
        return state
