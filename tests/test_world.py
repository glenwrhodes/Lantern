import pytest

from lantern.world import AdventureError, load_world, prose, world_from_dict

from .conftest import mini_data


def problems(data) -> list[str]:
    with pytest.raises(AdventureError) as info:
        world_from_dict(data)
    return info.value.problems


def test_shipped_adventure_loads(story):
    assert story.id == "keepers-light"
    assert story.start == "beach"
    assert len(story.rooms) == 7
    assert story.rooms["cellar"].dark
    assert story.doors["tower_door"].locked
    assert "fill" in story.verbs and "pour" in story.verbs["fill"]


def test_vocabulary_from_name_aliases_and_adjectives(story):
    key = story.items["brass_key"]
    assert key.nouns == {"key"}
    assert {"brass", "spare"} <= key.adjectives
    matches = story.items["matches"]
    assert "matches" in matches.nouns and "box" in matches.adjectives


def test_articles(mini_world):
    assert mini_world.items["iron_key"].a == "an iron key"
    assert mini_world.items["jar"].a == "a jar"


def test_prose_reflows_lines_and_keeps_paragraphs():
    assert prose("one\ntwo\n\n  three  \n four\n") == "one two\n\nthree four"


def test_intro_is_reflowed(mini_world):
    assert mini_world.intro == "Welcome to the test.\n\nSecond paragraph."


def test_scenery_in_several_rooms(mini_world):
    sign = mini_world.items["sign"]
    assert sign.fixed_in_place and sign.location == ("hall", "yard") and not sign.portable


def test_unknown_exit_target_with_suggestion():
    data = mini_data()
    data["rooms"]["hall"]["exits"]["down"] = "celar"
    [msg] = problems(data)
    assert 'rooms.hall.exits.down refers to unknown room "celar"' in msg
    assert 'did you mean "cellar"' in msg


def test_typo_in_key_name():
    data = mini_data()
    data["rooms"]["yard"]["descripton"] = data["rooms"]["yard"].pop("description")
    found = problems(data)
    assert any('unknown key "descripton" (did you mean "description"?)' in p for p in found)
    assert any('rooms.yard: missing "description"' in p for p in found)


def test_bad_direction():
    data = mini_data()
    data["rooms"]["yard"]["exits"]["nroth"] = "hall"
    [msg] = problems(data)
    assert '"nroth" is not a direction (did you mean "north"?)' in msg


def test_wrong_type():
    data = mini_data()
    data["rooms"]["cellar"]["dark"] = "yes"
    assert problems(data) == ["rooms.cellar.dark must be true/false"]


def test_every_problem_is_reported_at_once():
    data = mini_data()
    data["adventure"]["start"] = "nowhere-room"
    data["items"]["jar"]["location"] = "attic"
    data["doors"]["gate"]["key"] = "skeleton_key"
    data["triggers"][0]["verb"] = "dance"
    assert len(problems(data)) == 4


def test_door_not_on_any_exit():
    data = mini_data()
    data["doors"]["hatch"] = {"name": "hatch", "description": "A hatch."}
    assert "doors.hatch is not on any exit" in problems(data)


def test_door_cannot_be_locked_and_open():
    data = mini_data()
    data["doors"]["gate"]["open"] = True
    assert "doors.gate can't start both locked and open" in problems(data)


def test_exit_needs_to_or_blocked():
    data = mini_data()
    data["rooms"]["hall"]["exits"]["east"] = {"door": "gate"}
    assert any('needs exactly one of "to" or "blocked"' in p for p in problems(data))


def test_portable_item_cannot_be_in_several_rooms():
    data = mini_data()
    data["items"]["jar"]["location"] = ["hall", "yard"]
    assert any("location can only be a list" in p for p in problems(data))


def test_lit_needs_light_source():
    data = mini_data()
    data["items"]["jar"]["lit"] = True
    assert any("light_source = true" in p for p in problems(data))


def test_trigger_with_no_effect():
    data = mini_data()
    data["triggers"].append({"verb": "open", "item": "jar"})
    assert any("has no effect" in p for p in problems(data))


def test_trigger_unknown_verb_and_item():
    data = mini_data()
    data["triggers"].append({"verb": "sing", "item": "piano", "say": "La."})
    found = problems(data)
    assert any('"sing" isn\'t a verb triggers can use' in p for p in found)
    assert any('unknown item or door "piano"' in p for p in found)


def test_trigger_move_checks_targets():
    data = mini_data()
    data["triggers"].append({"verb": "open", "item": "jar", "move": [{"item": "sign", "to": "attic"}]})
    found = problems(data)
    assert any("fixed in several rooms" in p for p in found)
    assert any('unknown room "attic"' in p for p in found)


def test_trigger_bad_end():
    data = mini_data()
    data["triggers"][0]["end"] = "draw"
    assert any('end must be "win" or "lose"' in p for p in problems(data))


def test_cannot_redefine_builtin_verb():
    data = mini_data()
    data["verbs"]["take"] = ["nab"]
    assert any('"take" is a built-in verb' in p for p in problems(data))


def test_custom_synonym_cannot_shadow_builtin():
    data = mini_data()
    data["verbs"]["polish"] = ["get"]
    assert any('"get" already means the built-in verb "take"' in p for p in problems(data))


def test_item_and_door_ids_must_differ():
    data = mini_data()
    data["items"]["gate"] = {"name": "gatepost", "description": "x", "location": "hall"}
    assert any('"gate" is used as both' in p for p in problems(data))


def test_invalid_toml(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("[adventure\nid = 1", encoding="utf-8")
    with pytest.raises(AdventureError, match="not valid TOML"):
        load_world(bad)


def test_missing_file(tmp_path):
    with pytest.raises(AdventureError, match="can't read file"):
        load_world(tmp_path / "nope.toml")


def test_error_message_lists_problems():
    data = mini_data()
    data["rooms"]["hall"]["exits"]["down"] = "celar"
    with pytest.raises(AdventureError) as info:
        world_from_dict(data, source="mini.toml")
    assert str(info.value).startswith("mini.toml has 1 problem(s):\n  - rooms.hall")
