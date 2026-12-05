from lantern.engine import Game
from lantern.world import PLAYER

from .conftest import text


def run(game, *commands) -> str:
    out = []
    for c in commands:
        out.append(text(game.run(c)))
    return "\n".join(out)


# -- start and looking ----------------------------------------------------

def test_start_shows_intro_then_room(mini_world):
    lines = Game(mini_world).start()
    assert lines[0].text == "Welcome to the test."
    assert any(l.kind == "room" and l.text == "Hall" for l in lines)
    assert lines[-1].text.startswith("(Type HELP")


def test_room_listing(game):
    out = game.run("look")
    kinds = [(l.kind, l.text) for l in out]
    assert kinds[0] == ("room", "Hall")
    assert ("text", "A brass key glints on the floor.") in kinds
    # Scenery (the sign) is never listed; the statue is fixed but visible.
    assert ("text", "You can see an iron key, a torch, a statue and a jar here.") in kinds
    assert ("note", "Exits: north (closed), down.") in kinds


def test_here_text_only_until_item_is_first_taken(game):
    run(game, "take brass key", "drop it")
    out = run(game, "look")
    assert "glints" not in out
    assert "a brass key" in out


def test_examine_item_door_and_scenery(game):
    assert run(game, "x jar") == "A jar."
    assert run(game, "examine the gate") == "A gate. It is closed and locked."
    assert run(game, "look at sign") == "A sign."
    assert run(game, "x torch") == "A torch. It is not lit."


def test_read(game):
    assert run(game, "read sign") == "KEEP OUT"
    assert run(game, "read jar") == "There's nothing written on the jar."


# -- moving ----------------------------------------------------------------

def test_cannot_go_that_way(game):
    assert run(game, "east") == "You can't go that way."
    assert game.state.location == "hall"


def test_blocked_exit_message(game):
    assert run(game, "w") == "A wall."


def test_go_needs_a_direction(game):
    assert run(game, "go") == "Which way do you want to go?"
    assert "Try a direction" in run(game, "go banana")


def test_locked_door_blocks(game):
    assert run(game, "n") == "The wooden gate is locked."
    assert game.state.location == "hall"


def test_unlock_with_implied_key_then_auto_open(game):
    run(game, "take iron key")
    out = run(game, "unlock gate")
    assert out.startswith("(with the iron key)")
    assert not game.state.doors["gate"].locked
    out = game.run("north")
    assert out[0].text == "(first opening the wooden gate)"
    assert game.state.location == "yard"
    assert game.state.doors["gate"].open


def test_unlock_without_key(game):
    assert run(game, "unlock gate") == "You have nothing to unlock it with."


def test_unlock_with_wrong_key(game):
    run(game, "take brass key")
    assert run(game, "unlock gate with brass key") == "The brass key doesn't fit the lock."
    assert game.state.doors["gate"].locked


def test_unlock_with_key_not_held(game):
    assert run(game, "unlock gate with iron key") == "You aren't holding the iron key."


def test_open_close_lock(game):
    run(game, "take iron key", "unlock door with iron key")
    assert run(game, "open door") == "You open the wooden gate."
    assert run(game, "open door") == "It's already open."
    assert run(game, "lock door") == "You'll have to close it first."
    assert run(game, "close door") == "You close the wooden gate."
    assert "You lock the wooden gate." in run(game, "lock door")
    assert run(game, "open door") == "It's locked."


def test_doors_from_both_sides(game):
    run(game, "take iron key", "unlock gate", "n")
    assert "Exits: south." in run(game, "look")
    run(game, "close gate")
    assert "Exits: south (closed)." in run(game, "look")


def test_cannot_open_an_ordinary_item(game):
    assert run(game, "open torch") == "You can't open that."


# -- items -------------------------------------------------------------------

def test_take_drop_inventory(game):
    assert run(game, "take torch") == "Taken."
    assert run(game, "take torch") == "You already have that."
    assert run(game, "i") == "You are carrying:\n  a torch\n  a box of matches"
    assert run(game, "drop torch") == "Dropped."
    assert game.state.items["torch"] == "hall"
    assert run(game, "drop torch") == "You aren't carrying that."


def test_empty_handed(game):
    run(game, "drop matches")
    assert run(game, "inventory") == "You are empty-handed."


def test_fixed_items(game):
    assert run(game, "take statue") == "Far too heavy."
    assert run(game, "take sign") == "That's not something you can carry."
    assert run(game, "take gate") == "That's not something you can carry."


def test_take_all_and_drop_all(game):
    out = run(game, "take all")
    assert "Iron key: taken." in out and "Jar: taken." in out
    assert "Statue" not in out
    assert game.state.is_carried("jar")
    run(game, "drop all")
    assert game.state.carried() == []
    assert run(game, "drop all") == "You aren't carrying anything."


def test_cant_see_missing_thing(game):
    assert run(game, "take coin") == "You can't see any such thing."


# -- disambiguation and pronouns ---------------------------------------------

def test_which_do_you_mean_then_answer(game):
    assert run(game, "take key") == "Which do you mean, the iron key or the brass key?"
    assert run(game, "brass") == "Taken."
    assert game.state.is_carried("brass_key")
    assert not game.state.is_carried("iron_key")


def test_question_can_be_ignored_with_a_new_command(game):
    run(game, "take key")
    assert run(game, "take jar") == "Taken."
    assert not game.state.is_carried("brass_key")


def test_direction_after_question_is_a_move(game):
    run(game, "take key")
    assert "Darkness" in run(game, "d")
    assert game.state.location == "cellar"


def test_answer_can_use_filler_words(game):
    run(game, "take key")
    assert run(game, "the iron one") == "Taken."
    assert game.state.is_carried("iron_key")


def test_it_refers_to_last_thing(game):
    run(game, "x torch")
    assert run(game, "take it") == "Taken."
    assert game.state.is_carried("torch")


def test_it_with_nothing_mentioned(game):
    assert run(game, "take it") == 'I\'m not sure what "it" means here.'


# -- darkness and light --------------------------------------------------------

def test_dark_room_hides_everything(game):
    out = game.run("down")
    assert [l.text for l in out] == ["Darkness", "It is pitch dark. You can't see a thing."]
    assert run(game, "take coin") == "It's too dark to see anything like that."
    assert game.status() == ("Darkness", 1)


def test_carried_things_usable_in_dark(game):
    run(game, "take torch", "d")
    out = run(game, "light torch")
    assert "You light the torch." in out
    assert "Cellar" in out and "You can see a gold coin here." in out
    assert game.status()[0] == "Cellar"


def test_extinguish_makes_it_dark(game):
    run(game, "take torch", "light torch", "d")
    assert run(game, "put out torch") == "You put out the torch.\nIt is now pitch dark."
    assert run(game, "blow out torch") == "It isn't lit."


def test_light_needs_the_tool(game):
    run(game, "drop matches", "take torch")
    assert run(game, "light torch") == "You need to be holding the box of matches."
    run(game, "take matches", "d")  # matches left behind in the hall
    run(game, "drop matches")
    assert run(game, "light torch") == "You have nothing to light it with."


def test_light_with_wrong_tool(game):
    run(game, "take torch", "take jar")
    assert run(game, "light torch with jar") == "You can't light the torch with the jar."


def test_light_already_lit_and_unlightable(game):
    run(game, "light torch")
    assert run(game, "light torch") == "It's already lit."
    assert run(game, "light jar") == "You can't light that."
    assert "a torch (lit)" in run(game, "look")


# -- triggers ------------------------------------------------------------------

def test_trigger_moves_item_here(game):
    assert run(game, "open jar") == "A cloth falls out."
    assert game.state.items["cloth"] == "hall"
    assert "jar_open" in game.state.flags
    # Once the flag is set the trigger no longer matches; built-in takes over.
    assert run(game, "open jar") == "You can't open that."


def test_trigger_order_and_flags(game):
    assert run(game, "polish statue") == "You need a cloth."
    run(game, "open jar", "take cloth")
    assert run(game, "buff the statue") == "(with the cloth)\nThe statue gleams."
    assert run(game, "shine statue with cloth") == "Already shiny."
    assert run(game, "x statue") == "It shines."


def test_trigger_accepts_objects_either_way_round(game):
    run(game, "open jar", "take cloth")
    assert run(game, "polish cloth on statue") == "The statue gleams."


def test_custom_verb_without_trigger(game):
    assert run(game, "polish jar") == "You can't polish the jar."
    assert run(game, "polish") == "What do you want to polish?"


def test_trigger_without_item_and_room_condition(game):
    assert run(game, "wait") == "Time passes."
    run(game, "take iron key", "unlock gate", "n")
    assert run(game, "z") == "Birds sing."


def test_winning_trigger_ends_the_game(game):
    run(game, "take torch", "light torch", "d")
    out = game.run("take coin")
    assert out[0].text == "You pocket the coin. You win!"
    assert any(l.kind == "banner" for l in out)
    assert game.state.ended == "win"
    assert game.state.items["coin"] == PLAYER
    assert "The story is over" in run(game, "look")
    assert "Starting over." in run(game, "restart")
    assert game.state.ended is None and game.state.location == "hall"


# -- turns, again, chains --------------------------------------------------------

def test_turns_count_actions_not_mistakes_or_meta(game):
    run(game, "look", "take jar", "east")     # 3 real turns, even the failed move
    assert game.state.turns == 3
    run(game, "dance", "take unicorn", "help", "")
    assert game.state.turns == 3


def test_again_repeats_last_command(game):
    run(game, "take jar")
    assert run(game, "g") == "You already have that."


def test_again_with_nothing_to_repeat(game):
    assert run(game, "again") == "You haven't done anything to repeat yet."


def test_chained_commands(game):
    run(game, "take iron key. unlock gate then north")
    assert game.state.location == "yard"


def test_chain_stops_at_question(game):
    run(game, "take key. down")
    assert game.state.location == "hall"


def test_parse_errors_are_marked(game):
    [line] = game.run("frobnicate")
    assert line.kind == "error"


def test_help_lists_adventure_verbs(game):
    assert "This story also understands: POLISH." in run(game, "help")


def test_quit(game):
    assert run(game, "quit") == "Thanks for playing."
    assert game.quit_requested
