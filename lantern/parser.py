"""Turns a line of player input into a Command, and noun phrases into things.

The parser only handles syntax. It knows verbs (built-in plus the adventure's
own) and directions, but not what is in the room. Deciding which object a noun
phrase means needs the player's surroundings, so the engine calls
match_things() with the objects in scope.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Protocol, TypeVar

from .vocab import (
    BUILTIN_VERBS, DIRECTION_ALIASES, DIRECTIONS, PREPOSITIONS, STOPWORDS, normalize,
)


class ParseError(Exception):
    """Input that can't be understood. The message is shown to the player."""


@dataclass(frozen=True)
class Command:
    verb: str                  # canonical verb, e.g. "take"
    noun: str = ""             # noun phrase, normalized, articles removed
    prep: str = ""             # "with", "into", ...
    noun2: str = ""            # second noun phrase
    text: str = ""             # what the player typed, for "again"


# Verbs whose words after the verb aren't object names.
_FREE_TEXT_VERBS = frozenset({"save", "restore"})


class Parser:
    def __init__(self, extra_verbs: dict[str, tuple[str, ...]] | None = None):
        self.phrases: dict[tuple[str, ...], str] = {}
        for verb, phrases in BUILTIN_VERBS.items():
            for phrase in phrases:
                self.phrases[tuple(phrase.split())] = verb
        for verb, phrases in (extra_verbs or {}).items():
            for phrase in phrases:
                self.phrases[tuple(normalize(phrase).split())] = verb
        # Two-word verbs whose second word can come last: "pick the key up".
        self.split_phrases = {p: v for p, v in self.phrases.items() if len(p) == 2}
        # Words that start a command whose rest is a name, not more commands.
        self.free_text_words = {p[0] for p, v in self.phrases.items()
                                if v in _FREE_TEXT_VERBS and len(p) == 1}

    def split(self, text: str) -> list[str]:
        """Split a line into commands at ".", ";" and "then":
        'take lantern. go north then look' -> three commands.

        SAVE and RESTORE take the rest of the line as their name, so
        "save my.game" stays one command. A separator straight after the
        verb still ends it: "save. north" saves to the default slot, then moves.
        """
        pieces: list[str] = []
        rest = text
        while rest.strip():
            rest = rest.lstrip()
            lead = _LEADING_SEPARATOR.match(rest)
            if lead:
                rest = rest[lead.end():]
                continue
            word = re.match(r"[A-Za-z]+", rest)
            if word and word.group().lower() in self.free_text_words \
                    and not _ENDS_VERB.match(rest[word.end():].lstrip()):
                pieces.append(rest.strip())
                break
            sep = _SEPARATOR.search(rest)
            if sep is None:
                pieces.append(rest.strip())
                break
            pieces.append(rest[:sep.start()].strip())
            rest = rest[sep.end():]
        return [p for p in pieces if p]

    def is_verb(self, word: str) -> bool:
        return (word,) in self.phrases or any(p[0] == word for p in self.phrases)

    def parse(self, text: str) -> Command:
        raw = text.strip()
        if raw == "?":
            return Command("help", text=raw)
        words = normalize(raw).split()
        if not words:
            raise ParseError("I beg your pardon?")

        # A bare direction: "n", "north", "up".
        if len(words) == 1 and _direction(words[0]):
            return Command("go", noun=_direction(words[0]), text=raw)

        verb, rest = self._split_verb(words)
        if verb is None:
            raise ParseError(f'I don\'t know the word "{words[0]}".')

        if verb in _FREE_TEXT_VERBS:
            return Command(verb, noun=" ".join(rest), text=raw)

        if verb == "go":
            rest = [w for w in rest if w not in STOPWORDS and w != "to"]
            return Command("go", noun=" ".join(rest), text=raw)

        noun_words, prep, noun2_words = _split_prep(rest)
        return Command(
            verb,
            noun=_clean(noun_words),
            prep=prep,
            noun2=_clean(noun2_words),
            text=raw,
        )

    def _split_verb(self, words: list[str]) -> tuple[str | None, list[str]]:
        # Longest match first: "look at" before "look".
        if len(words) >= 2 and tuple(words[:2]) in self.phrases:
            return self.phrases[tuple(words[:2])], words[2:]
        # Split two-word verb: "pick the key up", "turn the lantern off".
        if len(words) >= 3:
            for (first, second), verb in self.split_phrases.items():
                if words[0] == first and words[-1] == second:
                    return verb, words[1:-1]
        if (words[0],) in self.phrases:
            return self.phrases[(words[0],)], words[1:]
        return None, words


_SEPARATOR = re.compile(r"\.|;|\bthen\b", re.IGNORECASE)
_LEADING_SEPARATOR = re.compile(r"(?:[.;]|then\b)\s*", re.IGNORECASE)
# Straight after SAVE/RESTORE, a dot only ends the command if a space or the
# end of the line follows it, so "save ../x" and "save .x" keep their names.
_ENDS_VERB = re.compile(r"(?:;|\.(?=\s|$)|then\b)", re.IGNORECASE)


def _direction(word: str) -> str | None:
    if word in DIRECTIONS:
        return word
    return DIRECTION_ALIASES.get(word)


def direction_of(phrase: str) -> str | None:
    """First direction word in a phrase: 'up the stairs' -> 'up'."""
    for word in phrase.split():
        d = _direction(word)
        if d:
            return d
    return None


def _split_prep(words: list[str]) -> tuple[list[str], str, list[str]]:
    for i, word in enumerate(words):
        if word in PREPOSITIONS and i > 0:
            return words[:i], word, words[i + 1:]
        if word in PREPOSITIONS and i == 0 and len(words) > 1:
            # "light with matches": no first noun at all
            return [], word, words[1:]
    return words, "", []


def _clean(words: list[str]) -> str:
    return " ".join(w for w in words if w not in STOPWORDS)


# --------------------------------------------------------------------------
# Matching noun phrases to things
# --------------------------------------------------------------------------

class Nameable(Protocol):
    name: str
    nouns: frozenset[str]
    adjectives: frozenset[str]


T = TypeVar("T", bound=Nameable)


def match_things(phrase: str, things: Iterable[T]) -> list[T]:
    """Every thing the phrase could mean.

    Each word must be one of the thing's nouns or adjectives, and at least one
    must be a noun: "brass key" and "key" match the brass key, "brass" alone
    doesn't. When several things match, one whose full name is exactly the
    phrase wins.
    """
    words = [w for w in phrase.split() if w not in STOPWORDS]
    if not words:
        return []
    hits = [
        t for t in things
        if all(w in t.nouns or w in t.adjectives for w in words)
        and any(w in t.nouns for w in words)
    ]
    if len(hits) > 1:
        exact = [t for t in hits if _name_words(t.name) == words]
        if len(exact) == 1:
            return exact
    return hits


def _name_words(name: str) -> list[str]:
    return [w for w in normalize(name).split() if w not in STOPWORDS]
