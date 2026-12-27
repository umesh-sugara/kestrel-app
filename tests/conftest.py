"""Shared by all tests: none writes into the real `saved/` folder, only a "live" one reaches the network."""

import json
import shutil
import socket
from functools import partial

import httpx2
import openai
import pytest

from kestrel import ai, config, store
from kestrel.schema import Step


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    if request.node.get_closest_marker("live"):
        return
    real_connect = socket.socket.connect

    def connect(self, address):
        # Windows opens a connection to itself for every event loop, so this computer stays allowed.
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError(f"A test tried to reach the network: {address[0]}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)


@pytest.fixture(autouse=True)
def saved(tmp_path, monkeypatch):
    """A new database for each test."""
    monkeypatch.setattr(store, "SAVED", tmp_path / "saved")
    return tmp_path / "saved"


@pytest.fixture
def committed_scan(saved):
    """The scan in git, which the public app shows. A real model has made it."""
    saved.mkdir()
    shutil.copy(store.ROOT / "saved" / "kestrel.db", saved)
    return store.latest_scan()


@pytest.fixture
def copied_data(tmp_path, monkeypatch):
    """A copy of the source files that a test may break."""
    shutil.copytree(store.DATA, tmp_path / "data")
    monkeypatch.setattr(store, "DATA", tmp_path / "data")
    return tmp_path / "data"


@pytest.fixture(autouse=True)
def no_keys(request, tmp_path, monkeypatch):
    """The real keys stay out of every test that no person has started."""
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setattr(ai, "ENV_FILE", tmp_path / ".env")
    for provider in config.PROVIDERS:
        monkeypatch.delenv(provider.key_name, raising=False)


@pytest.fixture(autouse=True)
def one_client_after_the_other(request, monkeypatch):
    """Else the number of failed calls before a service is left out changes from run to run."""
    if not request.node.get_closest_marker("live"):
        monkeypatch.setattr(config, "SCAN_CLIENTS_AT_ONCE", 1)


EMPTY_ANSWERS = {
    Step.SIGNAL: {"signals": []},
    Step.INVESTIGATOR: {"causes": []},
    Step.WRITER: {"points": []},
    Step.CHECKER: lambda data: {
        "verdicts": [{"number": item["number"], "supported": True, "reason": "ok"} for item in data["items"]]
    },
}


class FakeAI:
    """Stands in for the three services, behind the real `openai` package.

    `answer(provider, request)` returns the text of the answer, a whole message as a dict, an HTTP status,
    a complete response, or an error to raise.
    """

    def __init__(self):
        self.requests = []
        self.answer = lambda provider, request: 500

    def play(self, **answers):
        """Fixed answers per provider, one after the other. The last one repeats."""
        queues = {name: list(queue) for name, queue in answers.items()}

        def answer(provider, request):
            queue = queues[provider.split()[0].lower()]
            return queue.pop(0) if len(queue) > 1 else queue[0]

        self.answer = answer

    def by_step(self, **answers):
        """One answer per AI step: something for JSON, or a function that gets the data of the request."""

        def answer(_, request):
            step = self.step_of(request)
            given = answers.get(step, EMPTY_ANSWERS[step])
            if callable(given):
                given = given(json.loads(request["messages"][1]["content"]))
            return json.dumps(given) if isinstance(given, dict) else given

        self.answer = answer

    @staticmethod
    def step_of(request):
        prompt = request["messages"][0]["content"]
        return next(
            step for step in Step if (ai.PROMPTS / f"{step}.txt").read_text("utf-8").strip() in prompt
        )

    def sent(self, step):
        """Everything that went out for one step, as one text."""
        requests = [request["messages"][1:] for _, request in self.requests if self.step_of(request) == step]
        return json.dumps(requests, ensure_ascii=False)

    @property
    def asked(self):
        return [provider for provider, _ in self.requests]

    def respond(self, request):
        provider = next(p.name for p in config.PROVIDERS if str(request.url).startswith(p.base_url))
        body = json.loads(request.content)
        self.requests.append((provider, body))
        answer = self.answer(provider, body)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx2.Response):
            return answer
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"error": {"message": "Mr Reddy was here"}})
        message = answer if isinstance(answer, dict) else {"content": answer}
        choice = {"index": 0, "finish_reason": "stop", "message": {"role": "assistant"} | message}
        usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
        return httpx2.Response(200, json={"id": "1", "choices": [choice], "usage": usage})


@pytest.fixture
def fake_ai(monkeypatch):
    """All three providers switched on, with a key, and answered by a FakeAI."""
    fake = FakeAI()
    line = openai.DefaultHttpx2Client(transport=httpx2.MockTransport(fake.respond))
    monkeypatch.setattr(ai, "OpenAI", partial(openai.OpenAI, http_client=line))
    providers = [provider.model_copy(update={"enabled": True}) for provider in config.PROVIDERS]
    monkeypatch.setattr(config, "PROVIDERS", providers)
    for provider in providers:
        monkeypatch.setenv(provider.key_name, "test-key")
    return fake
