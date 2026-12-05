"""Words the engine knows on its own, before any adventure is loaded.

Both the adventure loader and the parser read from here, so the two can never
disagree about what a direction or a built-in verb is.
"""

from __future__ import annotations

import re

DIRECTIONS: tuple[str, ...] = (
    "north", "south", "east", "west",
    "northeast", "northwest", "southeast", "southwest",
    "up", "down", "in", "out",
)

DIRECTION_ALIASES: dict[str, str] = {
    "n": "north", "s": "south", "e": "east", "w": "west",
    "ne": "northeast", "nw": "northwest", "se": "southeast", "sw": "southwest",
    "u": "up", "d": "down", "inside": "in", "outside": "out",
}

# Canonical verb -> every phrase that means it (one or two words each).
BUILTIN_VERBS: dict[str, tuple[str, ...]] = {
    "look": ("look", "l"),
    "examine": ("examine", "x", "inspect", "check", "describe", "search",
                "look at", "look in", "look inside", "look under"),
    "take": ("take", "get", "grab", "carry", "pick up"),
    "drop": ("drop", "discard", "put down"),
    "inventory": ("inventory", "inv", "i"),
    "go": ("go", "walk", "run", "head", "climb"),
    "open": ("open",),
    "close": ("close", "shut"),
    "unlock": ("unlock",),
    "lock": ("lock",),
    "read": ("read",),
    "light": ("light", "ignite", "kindle", "turn on", "switch on"),
    "extinguish": ("extinguish", "douse", "snuff", "unlight",
                   "put out", "blow out", "turn off", "switch off"),
    "wait": ("wait", "z"),
    "help": ("help", "hint", "hints", "commands"),
    "save": ("save",),
    "restore": ("restore", "load"),
    "restart": ("restart",),
    "quit": ("quit", "q"),
    "again": ("again", "g"),
}

# Verbs that act on the game rather than the story. They don't cost a turn
# and adventure triggers can't hook them.
META_VERBS = frozenset({"help", "save", "restore", "restart", "quit", "again"})

# Built-in verbs an adventure's triggers may intercept.
TRIGGER_VERBS = frozenset({
    "examine", "take", "drop", "open", "close", "unlock", "lock",
    "read", "light", "extinguish", "wait",
})

# Dropped from noun phrases wherever they appear.
STOPWORDS = frozenset({"the", "a", "an", "some", "my", "one", "of"})

# Split a command into its object and its second object: "unlock door WITH key".
PREPOSITIONS = ("with", "using", "into", "in", "inside", "onto", "on", "to", "from", "at")

# Words that refer back to the last thing the player mentioned.
PRONOUNS = frozenset({"it", "them", "that", "this"})


def normalize(text: str) -> str:
    """Lowercase, drop apostrophes, turn other punctuation into spaces."""
    text = text.lower().replace("'", "").replace("’", "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())
