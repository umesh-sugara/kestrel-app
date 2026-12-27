"""The door to the AI providers: who is asked, what may be sent, and when to stop. No real provider here."""

import json

import httpx2
import pytest

from kestrel import ai, config, privacy
from kestrel.schema import CallResult, ProviderState, Record, Step, StepState

GOOD = '{"text": "Orders fell"}'


class Answer(Record):
    text: str


@pytest.fixture
def assistant(fake_ai):
    return ai.Assistant("deccan", ai.Providers())


def ask(assistant, step=Step.WRITER, data="A note", tools=None):
    return assistant.ask(step, data, Answer, tools)


def results(assistant):
    return [(call.provider, call.result) for call in assistant.calls]


def switch(monkeypatch, name, /, **changes):
    changed = [p.model_copy(update=changes) if p.name == name else p for p in config.PROVIDERS]
    monkeypatch.setattr(config, "PROVIDERS", changed)


def test_the_first_provider_answers_and_the_call_is_recorded_without_its_text(assistant, fake_ai):
    fake_ai.play(ollama=[GOOD])
    assert ask(assistant).text == "Orders fell"
    assert fake_ai.asked == ["Ollama Cloud"]
    assert assistant.steps[Step.WRITER] is StepState.RAN
    call = assistant.calls[0]
    assert (call.account_id, call.step, call.result) == ("deccan", Step.WRITER, CallResult.OK)
    assert (call.tokens_in, call.tokens_out) == (100, 20)
    assert call.model == config.PROVIDERS[0].model
    assert "note" not in call.model_dump_json() and "fell" not in call.model_dump_json()


@pytest.mark.parametrize(
    ("failure", "result"),
    [
        (httpx2.ReadTimeout("slow"), CallResult.TIMEOUT),
        (httpx2.ConnectError("down"), CallResult.NO_CONNECTION),
        (429, CallResult.RATE_LIMIT),
        (503, CallResult.SERVER_ERROR),
        (401, CallResult.REJECTED),
        (402, CallResult.REJECTED),
        (httpx2.Response(200, text="<html>login</html>"), CallResult.SERVER_ERROR),
        (httpx2.Response(200, json={"error": {"message": "no credit"}}), CallResult.SERVER_ERROR),
        (
            httpx2.Response(200, content=b"{half", headers={"content-type": "application/json"}),
            CallResult.SERVER_ERROR,
        ),
    ],
)
def test_the_next_provider_starts_the_step_again(assistant, fake_ai, failure, result):
    fake_ai.play(ollama=[failure], openrouter=[GOOD])
    assert ask(assistant).text == "Orders fell"
    assert results(assistant) == [("Ollama Cloud", result), ("OpenRouter", CallResult.OK)]
    first, second = (request["messages"] for _, request in fake_ai.requests)
    assert first == second


@pytest.mark.parametrize("broken", ["{half", "Sure!", '{"text": "x", "score": 90}', "[]", ""])
def test_a_broken_answer_is_repaired_once_and_then_the_next_provider_starts_new(assistant, fake_ai, broken):
    fake_ai.play(ollama=[broken], openrouter=[GOOD])
    assert ask(assistant).text == "Orders fell"
    assert results(assistant) == [
        ("Ollama Cloud", CallResult.BAD_ANSWER),
        ("Ollama Cloud", CallResult.BAD_ANSWER),
        ("OpenRouter", CallResult.OK),
    ]
    first, repair, second = (request["messages"] for _, request in fake_ai.requests)
    assert repair[:2] == first == second
    assert len(repair) == 4


def test_a_repaired_answer_counts(assistant, fake_ai):
    fake_ai.play(ollama=['{"wrong": 1}', GOOD])
    assert ask(assistant).text == "Orders fell"
    assert fake_ai.asked == ["Ollama Cloud"] * 2


@pytest.mark.parametrize("wrapped", [f"```json\n{GOOD}\n```", f"<think>{{hm}}</think>\n{GOOD}"])
def test_text_around_the_answer_does_not_matter(assistant, fake_ai, wrapped):
    fake_ai.play(ollama=[wrapped])
    assert ask(assistant).text == "Orders fell"
    assert len(assistant.calls) == 1


def test_no_answer_when_every_provider_fails(assistant, fake_ai):
    with pytest.raises(ai.NotAnswered):
        ask(assistant)
    assert fake_ai.asked == ["Ollama Cloud", "OpenRouter", "Gemini"]
    assert assistant.steps[Step.WRITER] is StepState.FAILED
    assert assistant.steps[Step.CHECKER] is StepState.SKIPPED


def test_a_provider_that_failed_two_steps_in_a_row_is_left_out_for_the_rest_of_the_scan(fake_ai):
    providers = ai.Providers()
    fake_ai.play(ollama=[500], openrouter=[GOOD])
    for account_id in ("deccan", "thar", "konark"):
        ask(ai.Assistant(account_id, providers))
    assert fake_ai.asked == ["Ollama Cloud", "OpenRouter"] * 2 + ["OpenRouter"]


def test_after_an_outage_the_step_says_that_ai_failed_and_not_that_none_was_ready(fake_ai):
    providers = ai.Providers()
    for account_id in ("deccan", "thar", "konark"):
        last = ai.Assistant(account_id, providers)
        with pytest.raises(ai.NotAnswered):
            ask(last)
    assert providers.available() == [] and last.calls == []
    assert last.steps[Step.WRITER] is StepState.FAILED


def test_an_answer_that_is_a_list_counts_as_a_failure_and_the_next_provider_is_asked(assistant, fake_ai):
    fake_ai.play(ollama=[{"content": [{"type": "text", "text": GOOD}]}], openrouter=[GOOD])
    assert ask(assistant).text == "Orders fell"
    assert [provider for provider, _ in results(assistant)] == ["Ollama Cloud", "OpenRouter"]
    assert results(assistant)[0][1] is not CallResult.OK


def test_one_good_step_forgets_the_failures_before_it(fake_ai):
    providers = ai.Providers()
    fake_ai.play(ollama=[500, GOOD, 500, GOOD], openrouter=[GOOD])
    for _ in range(4):
        ask(ai.Assistant("deccan", providers))
    assert fake_ai.asked.count("Ollama Cloud") == 4


def test_a_provider_without_key_or_switched_off_is_never_called(fake_ai, monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY")
    switch(monkeypatch, "OpenRouter", enabled=False)
    fake_ai.play(gemini=[GOOD])
    ask(ai.Assistant("deccan", ai.Providers()))
    assert fake_ai.asked == ["Gemini"]


def test_each_provider_says_what_keeps_it_from_being_asked(fake_ai, monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY")
    switch(monkeypatch, "OpenRouter", options={})
    switch(monkeypatch, "Gemini", enabled=False)
    providers = ai.Providers()
    assert [providers.state(provider) for provider in config.PROVIDERS] == [
        ProviderState.NO_KEY,
        ProviderState.NOT_PRIVATE,
        ProviderState.SWITCHED_OFF,
    ]
    assert providers.available() == []


def test_when_no_provider_is_ready_the_step_does_not_say_that_ai_failed(fake_ai, monkeypatch):
    for provider in config.PROVIDERS:
        monkeypatch.delenv(provider.key_name)
    nobody = ai.Assistant("deccan", ai.Providers())
    with pytest.raises(ai.NotAnswered):
        ask(nobody)
    assert nobody.steps[Step.WRITER] is StepState.NOT_READY
    assert nobody.calls == []


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"provider": {"zdr": True}},
        {"provider": {"data_collection": "allow", "zdr": True}},
        {"provider": {"data_collection": "deny", "zdr": False}},
    ],
)
def test_openrouter_is_never_called_without_its_privacy_options(fake_ai, monkeypatch, options):
    switch(monkeypatch, "OpenRouter", options=options, name="Renamed")
    fake_ai.play(ollama=[500], gemini=[GOOD])
    ask(ai.Assistant("deccan", ai.Providers()))
    assert fake_ai.asked == ["Ollama Cloud", "Gemini"]


def test_openrouter_gets_its_privacy_options_with_every_call(assistant, fake_ai):
    fake_ai.play(ollama=[500], openrouter=["broken", GOOD])
    ask(assistant)
    sent = [request["provider"] for provider, request in fake_ai.requests if provider == "OpenRouter"]
    assert len(sent) == 2
    assert all(options["data_collection"] == "deny" and options["zdr"] is True for options in sent)


def test_keys_are_read_from_the_env_file(fake_ai, monkeypatch, tmp_path):
    for provider in config.PROVIDERS:
        monkeypatch.delenv(provider.key_name)
    (tmp_path / ".env").write_text("OLLAMA_API_KEY=\nGEMINI_API_KEY=abc\n", encoding="utf-8")
    fake_ai.play(gemini=[GOOD])
    ask(ai.Assistant("deccan", ai.Providers()))
    assert fake_ai.asked == ["Gemini"]


def test_a_client_stops_at_its_call_limit_and_the_next_client_goes_on(fake_ai, monkeypatch):
    monkeypatch.setattr(config, "AI_CALLS_PER_CLIENT", 3)
    providers = ai.Providers()
    fake_ai.play(ollama=[GOOD, "broken", "broken", GOOD])
    first = ai.Assistant("deccan", providers)
    ask(first)
    with pytest.raises(ai.NotAnswered):
        ask(first, Step.CHECKER)
    assert len(first.calls) == 3
    assert first.steps[Step.CHECKER] is StepState.LIMIT
    ask(ai.Assistant("thar", providers))
    assert len(fake_ai.requests) == 4


@pytest.mark.parametrize(
    "data", ["Call +91 90000 00000", [{"note": "a.b@example.com"}], {"x": "90000\n00000"}]
)
def test_text_with_a_phone_number_or_email_address_is_never_sent(assistant, fake_ai, data):
    with pytest.raises(ai.NotAnswered):
        ask(assistant, data=data)
    with pytest.raises(ai.NotAnswered):
        ask(assistant, tools={"read_notes": data})
    assert fake_ai.requests == []
    assert assistant.steps[Step.WRITER] is StepState.BLOCKED


@pytest.mark.parametrize("invented", ['{"wrong": "90000 00000"}', '{"text": "Call 90000 00000"}'])
def test_an_answer_with_an_invented_phone_number_goes_to_the_next_provider(assistant, fake_ai, invented):
    fake_ai.play(ollama=[invented], openrouter=[GOOD])
    assert ask(assistant).text == "Orders fell"
    assert results(assistant) == [("Ollama Cloud", "bad_answer"), ("OpenRouter", "ok")]
    assert "90000" not in str(fake_ai.requests)
    assert assistant.steps[Step.WRITER] is StepState.RAN


def test_dates_and_amounts_are_not_taken_for_phone_numbers(assistant, fake_ai):
    fake_ai.play(ollama=[GOOD])
    assert not privacy.has_contact("2026-10-14")
    ask(assistant, data=[{"on": "2026-10-14", "until": "2026-11-30"}, [48.5, 45.25, 44.0, 26.75]])
    assert len(fake_ai.requests) == 1


def tool_call(*names):
    calls = [
        {"id": f"call_{i}", "type": "function", "function": {"name": name, "arguments": "{}"}}
        for i, name in enumerate(names)
    ]
    return {"content": None, "tool_calls": calls}


def test_the_model_reads_with_tools_before_it_answers(assistant, fake_ai):
    fake_ai.play(ollama=[tool_call("read_cases", "read_secrets"), GOOD])
    assert ask(assistant, tools={"read_cases": [{"id": "case_1"}]}).text == "Orders fell"
    offered = [tool["function"]["name"] for tool in fake_ai.requests[0][1]["tools"]]
    assert offered == ["read_cases"]
    read = [m["content"] for m in fake_ai.requests[1][1]["messages"] if m["role"] == "tool"]
    assert json.loads(read[0]) == [{"id": "case_1"}]
    assert "case_1" not in read[1]


def test_the_model_cannot_use_tools_forever(assistant, fake_ai):
    fake_ai.play(ollama=[tool_call("read_cases")], openrouter=[GOOD])
    ask(assistant, tools={"read_cases": []})
    # The six allowed ones, one that is refused, and one repair.
    assert fake_ai.asked.count("Ollama Cloud") == config.AI_TOOL_CALLS + 2


def test_tokens_used_for_thinking_are_counted_because_they_are_paid(assistant, fake_ai):
    choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": GOOD}}
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 170}
    for sent in (usage, usage | {"total_tokens": None}):
        fake_ai.play(ollama=[httpx2.Response(200, json={"id": "1", "choices": [choice], "usage": sent})])
        ask(assistant)
    assert [(call.tokens_in, call.tokens_out) for call in assistant.calls] == [(100, 70), (100, 20)]


def test_another_model_does_the_checking(assistant, fake_ai):
    fake_ai.play(ollama=[GOOD])
    ask(assistant, Step.WRITER)
    ask(assistant, Step.CHECKER)
    used = [request["model"] for _, request in fake_ai.requests]
    assert used == [config.PROVIDERS[0].model, config.PROVIDERS[0].checker_model]


def test_the_version_of_a_prompt_changes_with_its_text(assistant, fake_ai, monkeypatch, tmp_path):
    fake_ai.play(ollama=[GOOD])
    ask(assistant)
    for file in ai.PROMPTS.iterdir():
        (tmp_path / file.name).write_text(file.read_text(encoding="utf-8") + "More.", encoding="utf-8")
    monkeypatch.setattr(ai, "PROMPTS", tmp_path)
    ask(assistant)
    assert assistant.calls[0].prompt_version != assistant.calls[1].prompt_version
