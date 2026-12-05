from dataclasses import dataclass

import pytest

from lantern.parser import Command, ParseError, Parser, direction_of, match_things


@pytest.fixture
def p() -> Parser:
    return Parser({"polish": ("polish", "buff"), "fill": ("fill", "pour", "top up")})


@pytest.mark.parametrize("text, direction", [
    ("n", "north"), ("north", "north"), ("S", "south"), ("ne", "northeast"),
    ("u", "up"), ("down", "down"), ("in", "in"), ("outside", "out"),
])
def test_bare_directions(p, text, direction):
    assert p.parse(text) == Command("go", noun=direction, text=text)


@pytest.mark.parametrize("text", ["go north", "walk north", "go to the north", "head n"])
def test_go_phrases(p, text):
    cmd = p.parse(text)
    assert cmd.verb == "go" and direction_of(cmd.noun) == "north"


def test_climb_up_the_stairs(p):
    cmd = p.parse("climb up the stairs")
    assert cmd.verb == "go" and direction_of(cmd.noun) == "up"


@pytest.mark.parametrize("text, verb, noun", [
    ("take lamp", "take", "lamp"),
    ("get lamp", "take", "lamp"),
    ("grab the lamp", "take", "lamp"),
    ("pick up the lamp", "take", "lamp"),
    ("pick the lamp up", "take", "lamp"),
    ("put the lamp down", "drop", "lamp"),
    ("x lamp", "examine", "lamp"),
    ("look at the lamp", "examine", "lamp"),
    ("look in drawer", "examine", "drawer"),
    ("l", "look", ""),
    ("i", "inventory", ""),
    ("inv", "inventory", ""),
    ("turn on lantern", "light", "lantern"),
    ("turn the lantern off", "extinguish", "lantern"),
    ("blow out the lantern", "extinguish", "lantern"),
    ("z", "wait", ""),
    ("shut door", "close", "door"),
    ("g", "again", ""),
    ("q", "quit", ""),
    ("load", "restore", ""),
])
def test_verb_synonyms(p, text, verb, noun):
    cmd = p.parse(text)
    assert (cmd.verb, cmd.noun) == (verb, noun)


def test_adventure_verbs_and_synonyms(p):
    assert p.parse("buff the statue").verb == "polish"
    assert p.parse("top up the lamp").verb == "fill"


def test_articles_and_case_and_punctuation(p):
    cmd = p.parse("  TAKE the Brass Key!  ")
    assert (cmd.verb, cmd.noun) == ("take", "brass key")


def test_apostrophes_are_dropped(p):
    assert p.parse("read the keeper's logbook").noun == "keepers logbook"


def test_second_object(p):
    cmd = p.parse("unlock the door with the brass key")
    assert (cmd.verb, cmd.noun, cmd.prep, cmd.noun2) == ("unlock", "door", "with", "brass key")


def test_second_object_with_into(p):
    cmd = p.parse("pour oil into the lamp")
    assert (cmd.verb, cmd.noun, cmd.prep, cmd.noun2) == ("fill", "oil", "into", "lamp")


def test_question_mark_is_help(p):
    assert p.parse("?").verb == "help"


def test_save_names_are_kept_verbatim(p):
    assert p.parse("save before the tower").noun == "before the tower"


def test_unknown_word(p):
    with pytest.raises(ParseError, match='I don\'t know the word "dance"'):
        p.parse("dance wildly")


@pytest.mark.parametrize("text", ["", "   ", "!!!"])
def test_empty_input(p, text):
    with pytest.raises(ParseError, match="beg your pardon"):
        p.parse(text)


@pytest.mark.parametrize("line, pieces", [
    ("n. take key then s; look", ["n", "take key", "s", "look"]),
    ("n.e.e", ["n", "e", "e"]),
    ("north", ["north"]),
    ("  ", []),
    ("..;", []),
    ("THEN north THEN south", ["north", "south"]),
    ("look at the athenaeum", ["look at the athenaeum"]),   # "then" only as a word
])
def test_split(p, line, pieces):
    assert p.split(line) == pieces


@pytest.mark.parametrize("line, pieces", [
    # A dot inside a word stays part of a save or restore name...
    ("save my.game", ["save my.game"]),
    ("Restore My.Game", ["Restore My.Game"]),
    ("load my.game", ["load my.game"]),
    ("save ../../escape", ["save ../../escape"]),
    ("save v1.2.3", ["save v1.2.3"]),
    ("take jar. save my.game", ["take jar", "save my.game"]),
    # ...but a dot before a space or the end of the line ends the command.
    ("save my.game. s", ["save my.game", "s"]),
    ("save my.game.", ["save my.game"]),
    ("save my.game.  look. n", ["save my.game", "look", "n"]),
    ("restore my.game. look", ["restore my.game", "look"]),
    ("save. north", ["save", "north"]),
    # ";" and "then" end it too, as for every other command.
    ("save my.game; s", ["save my.game", "s"]),
    ("save; north", ["save", "north"]),
    ("save the game then quit", ["save the game", "quit"]),
    ("save then north", ["save", "north"]),
    # Words that only start with "save" are ordinary commands.
    ("saved. north", ["saved", "north"]),
])
def test_split_keeps_save_names_whole(p, line, pieces):
    assert p.split(line) == pieces


def test_is_verb(p):
    assert p.is_verb("take") and p.is_verb("pick") and p.is_verb("buff")
    assert not p.is_verb("brass")


# -- matching noun phrases -------------------------------------------------

@dataclass(frozen=True)
class T:
    name: str
    nouns: frozenset
    adjectives: frozenset


BRASS = T("brass key", frozenset({"key"}), frozenset({"brass"}))
IRON = T("iron key", frozenset({"key"}), frozenset({"iron"}))
LAMP = T("lamp", frozenset({"lamp"}), frozenset({"brass"}))


def test_match_by_noun_and_adjective():
    assert match_things("brass key", [BRASS, IRON, LAMP]) == [BRASS]
    assert match_things("iron key", [BRASS, IRON, LAMP]) == [IRON]


def test_match_needs_a_noun():
    assert match_things("brass", [BRASS, IRON]) == []


def test_match_ambiguous():
    assert match_things("key", [BRASS, IRON, LAMP]) == [BRASS, IRON]


def test_match_unknown_word_fails():
    assert match_things("golden key", [BRASS, IRON]) == []


def test_exact_name_breaks_ties():
    key = T("key", frozenset({"key"}), frozenset())
    assert match_things("key", [BRASS, key]) == [key]
