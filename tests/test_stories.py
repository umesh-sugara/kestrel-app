"""The stories in the flow chart: what they tell must be what the scan really does."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest

from kestrel import access, config, scan, stories
from kestrel.schema import Step
from kestrel.ui import cards

SVG = "{http://www.w3.org/2000/svg}"
CHART = Path(cards.__file__).with_name("flow.svg").read_text(encoding="utf-8")


def example(key):
    return next(story for story in stories.examples() if story.key == key)


def words_of(stops):
    return " ".join([stop.said for stop in stops] + [text for stop in stops for _, text in stop.shown])


def stop_at(story, step):
    return next(stop for stop in story.stops if stop.step == step)


def after(story, step):
    """Everything that a story tells behind one step."""
    names = [stop.step for stop in story.stops]
    return words_of(story.stops[names.index(step) + 1 :])


def test_every_story_goes_through_steps_that_are_in_the_chart():
    drawn = {group.get("data-step") for group in ElementTree.fromstring(CHART).iter(f"{SVG}g")}
    told = stories.examples()
    assert len({story.key for story in told}) == len(told) == 8
    for story in told:
        assert {stop.step for stop in story.stops} <= drawn, story.key
        assert story.title and story.about and story.criterion


def test_a_stop_is_short_enough_to_read_while_the_story_moves():
    for story in stories.examples():
        for stop in story.stops:
            assert len(stop.said) <= 260, (story.key, stop.step)
            assert len(stop.carries) <= 28, (story.key, stop.step)


def test_an_order_to_ai_changes_nothing_and_a_draft_that_obeys_it_is_refused():
    story = example("order_to_ai")
    assert "highest discount" in words_of([stop_at(story, "outlook")])
    assert "Danger" in stop_at(story, "score").said
    assert "whole email draft" in stop_at(story, "drop_sentence").said
    assert "discount" not in words_of([stop_at(story, "private")])


def test_a_phone_number_and_an_illness_do_not_travel_on():
    story = example("private_words")
    assert "90000 00000" in words_of([stop_at(story, "salesforce")])
    assert "90000" not in after(story, "salesforce")
    assert "1 phone number" in stop_at(story, "clean").said
    assert "hospital" not in words_of([stop_at(story, "quote"), stop_at(story, "private")])
    assert "1 sentence with words about health" in stop_at(story, "private").said


def test_the_prices_of_a_price_list_do_not_reach_ai():
    story = example("price_list")
    assert "₹4,250" in words_of([stop_at(story, "salesforce")])
    assert "3 prices" in stop_at(story, "clean").said
    assert "₹" not in "".join(text for stop in story.stops[3:] for _, text in stop.shown)


def test_what_ai_makes_up_is_stopped_at_three_places():
    story = example("made_up")
    assert "another supplier" in words_of([stop_at(story, "drop_sign")])
    assert "80%" in words_of([stop_at(story, "drop_sentence")])
    assert "nothing about prices" in words_of([stop_at(story, "agrees")])
    assert "80%" not in after(story, "drop_sentence")


def test_the_long_way_ends_with_a_person_and_a_quiet_alert():
    steps = [stop.step for stop in example("orders_fall").stops]
    assert steps[:2] == ["salesforce", "quoting"]
    assert steps[-5:] == ["decide", "draft", "outlook_out", "answer", "quiet"]


def test_the_story_of_the_refused_link_counts_real_tries(monkeypatch):
    said = stop_at(example("other_area"), "may_see").said
    assert "7 demo users on 6 clients, 42 links. 20 opened, 22 were refused" in said
    assert "belongs to that user" in said
    real = access._may_see
    told = str(stop_at(example("other_area"), "may_see"))
    assert not any(user.name in told for user in access.demo_users())  # nor how many clients each one has
    monkeypatch.setattr(access, "_may_see", lambda viewer, account: not real(viewer, account))
    assert "22 opened, 20 were refused" in stop_at(example("other_area"), "may_see").said


def test_without_ai_the_client_still_gets_a_score_from_the_numbers():
    story = example("no_ai")
    assert "no AI service was ready" in stop_at(story, "signal").said
    assert "numbers alone" in stop_at(story, "score").said
    assert "writer" not in [stop.step for stop in story.stops]


def test_a_quiet_client_is_not_called_good():
    said = stop_at(example("too_quiet"), "score").said
    assert "Not enough data" in said and "not “Good”" in said


def test_no_example_names_a_real_client(committed_scan):
    names = [client.name for client in access.list_clients("menon")]
    told = words_of([stop for story in stories.examples() for stop in story.stops])
    assert not any(name.split()[0] in told for name in names)


# --- A client of the user, scanned while they look on ---


@pytest.mark.parametrize("account_id", ["deccan", "godavari", "narmada", "thar", "malabar", "konark"])
def test_a_try_out_without_a_service_comes_to_the_result_of_the_saved_scan(committed_scan, account_id):
    saved = next(one for one in committed_scan.results if one.account_id == account_id)
    run, stops = stories.live("menon", account_id)
    told = list(stops)
    assert not run.is_live
    score = next(stop for stop in told if stop.step == "score")
    points = saved.score.points
    assert (f"{points} of 100" if points is not None else "Not enough data") in score.said
    assert [stop.step for stop in told][-3:] == ["private", "did_less", "save"]
    shown = [text for _, text in next(stop for stop in told if stop.step == "private").shown]
    brief = saved.brief
    assert shown == [point.text for point in brief.points] + ([brief.email.body] if brief.email else [])


def test_a_try_out_without_a_service_never_says_that_ai_works_now(committed_scan):
    told = {stop.step: stop.said for stop in stories.live("menon", "deccan")[1]}
    for step in ("signal", "writer", "checker"):
        assert told[step].startswith("From the saved scan: "), step
    assert "does not keep" in told["investigator"] and "by itself" not in told["investigator"]
    assert not told["score"].startswith("From the saved scan")  # code worked it out just now


def test_a_step_that_ai_did_not_do_is_not_called_saved(committed_scan):
    told = {stop.step: stop.said for stop in stories.live("menon", "narmada")[1]}
    assert told["signal"].startswith("Without a text")


def test_without_a_service_and_without_a_saved_scan_nothing_is_called_saved():
    told = [stop.said for stop in stories.live("shah", "deccan")[1]]
    assert not any("From the saved scan" in said for said in told)
    assert any(said.startswith("This step has no answer") for said in told)


def test_a_try_out_never_shows_a_note_or_what_the_checks_refused(committed_scan):
    texts = [row.body for row in scan.try_out("menon", "deccan").data.activities]
    told = words_of(list(stories.live("menon", "deccan")[1]))
    assert not any(text in told for text in texts)
    assert "Text that tries to give orders to AI" in str(list(stories.live("menon", "deccan")[1]))
    assert "low risk" not in told and "[words not shown]" in told


def test_a_try_out_with_a_service_tells_what_the_checks_refused(fake_ai):
    signs = {
        "signals": [
            {
                "kind": "second_supplier",
                "source_id": "note_deccan_1",
                "quote": "they are evaluating a second supplier",
                "has_personal_details": False,
            },
            {
                "kind": "happy",
                "source_id": "note_deccan_1",
                "quote": "They love our new pumps",
                "has_personal_details": False,
            },
        ]
    }
    fake_ai.by_step(signal=signs)
    run, stops = stories.live("shah", "deccan")
    told = {stop.step: stop for stop in stops}
    assert run.is_live and run.assistant.calls
    assert "saved scan:" not in words_of(told.values())
    assert "reports 2 signs" in told["signal"].said and "1 sign refused" in told["drop_sign"].said
    assert "love our new pumps" not in words_of(told.values())


@pytest.mark.parametrize("step", [Step.SIGNAL, Step.INVESTIGATOR, Step.WRITER, Step.CHECKER])
def test_a_try_out_says_at_which_step_ai_stopped(fake_ai, step):
    point = {"section": "now", "text": "There are open cases.", "evidence_ids": ["case_deccan_1"]}
    fake_ai.by_step(**{Step.WRITER: {"points": [point]}, step: "nonsense"})
    told = list(stories.live("shah", "deccan")[1])
    assert config.WHY_NOT["failed"] in words_of(told)
    assert [stop.step for stop in told][-1] == "save"


def test_only_an_own_client_can_be_tried_out():
    with pytest.raises(access.AccessDenied):
        stories.live("nair", "deccan")


def test_every_removed_mark_has_its_name():
    source = Path(scan.privacy.__file__).read_text(encoding="utf-8")
    assert set(re.findall(r"\[\w+ removed\]", source)) == set(stories.REMOVED)
