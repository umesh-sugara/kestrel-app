"""The only door to an AI provider: who is asked, what may be sent, and a record of every call."""

import json
import os
import time
import zlib
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

import openai
from dotenv import dotenv_values
from openai import OpenAI
from pydantic import ValidationError

from kestrel import config, privacy
from kestrel.schema import AICall, CallResult, Provider, ProviderState, Record, Step, StepState

PROMPTS = Path(__file__).parent / "prompts"
ENV_FILE = Path(__file__).parent.parent / ".env"


class NotAnswered(Exception):
    """This step has no usable answer. `Assistant.steps` says why."""


class Providers:
    """Who can be asked during one scan, in the order of config.py. Several clients share it at once."""

    def __init__(self):
        self._keys = {**dotenv_values(ENV_FILE), **os.environ}
        self._failed_steps = Counter()
        self._connections: dict[str, OpenAI] = {}
        self._lock = Lock()

    def state(self, provider: Provider) -> ProviderState:
        """Only a provider that is ready is ever asked."""
        if not self._keys.get(provider.key_name):
            return ProviderState.NO_KEY
        if not _has_required_options(provider):
            return ProviderState.NOT_PRIVATE
        return ProviderState.READY if provider.enabled else ProviderState.SWITCHED_OFF

    def ready(self) -> list[Provider]:
        return [provider for provider in config.PROVIDERS if self.state(provider) is ProviderState.READY]

    def available(self) -> list[Provider]:
        """Without those that failed too often in this scan."""
        return [
            provider
            for provider in self.ready()
            if self._failed_steps[provider.name] < config.AI_FAILED_STEPS
        ]

    def note(self, provider: Provider, worked: bool) -> None:
        with self._lock:
            self._failed_steps[provider.name] = 0 if worked else self._failed_steps[provider.name] + 1

    def connection(self, provider: Provider) -> OpenAI:
        if provider.name not in self._connections:
            self._connections[provider.name] = OpenAI(
                base_url=provider.base_url,
                api_key=self._keys[provider.key_name],
                timeout=config.AI_TIMEOUT_SECONDS,
                max_retries=0,  # the next provider is our retry, and every call must be counted
            )
        return self._connections[provider.name]


@dataclass(frozen=True)
class _Task:
    step: Step
    data: object
    answer_type: type[Record]
    tools: Mapping[str, object]
    prompt: str


@dataclass(frozen=True)
class _Reply:
    message: openai.types.chat.ChatCompletionMessage
    answer: Record | None  # None when it did not fit
    problem: str

    @property
    def written(self) -> list:
        """Everything that the model wrote itself."""
        asked = [tool_call.function.arguments for tool_call in self.message.tool_calls or []]
        return [self.answer.model_dump() if self.answer else self.message.content, asked]


class Assistant:
    """AI for one client in one scan. It counts its calls and remembers how each step went."""

    dropped = 0  # statements that did not pass the checks in agents.py and scan.py

    def __init__(self, account_id: str, providers: Providers):
        self.account_id = account_id
        self._providers = providers
        self.calls: list[AICall] = []
        self.steps = dict.fromkeys(Step, StepState.SKIPPED)

    def ask[Answer: Record](
        self,
        step: Step,
        data: object,
        answer_type: type[Answer],
        tools: Mapping[str, object] | None = None,
    ) -> Answer:
        """`tools` are the records that the model may read if it wants to, by the name of the tool."""
        task = _Task(step, data, answer_type, tools or {}, _prompt(step, answer_type))
        self.steps[step] = StepState.FAILED if self._providers.ready() else StepState.NOT_READY
        for provider in self._providers.available():
            answer = self._ask_one(provider, task)
            self._providers.note(provider, worked=answer is not None)
            if answer is not None:
                self.steps[step] = StepState.RAN
                return answer
        raise NotAnswered

    def _ask_one(self, provider: Provider, task: _Task) -> Record | None:
        """The whole step with one provider. None when it failed, so that the next one starts from the top."""
        messages = [
            {"role": "system", "content": task.prompt},
            {"role": "user", "content": _as_json(task.data)},
        ]
        reads_left, may_repair = config.AI_TOOL_CALLS if task.tools else 0, True
        while reply := self._call(provider, task, messages):
            wanted = reply.message.tool_calls or []
            if reply.answer:
                return reply.answer
            if wanted and reads_left > 0:
                messages.append(reply.message.model_dump(exclude_none=True))
                for number, tool_call in enumerate(wanted):
                    text = _read(task.tools, tool_call) if number < reads_left else "No more reading. Answer."
                    messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": text})
                reads_left -= len(wanted)
            elif may_repair:
                may_repair = False
                messages += [
                    {"role": "assistant", "content": reply.message.content or "(nothing)"},
                    {
                        "role": "user",
                        "content": f"That does not fit. {reply.problem} Send only the JSON object.",
                    },
                ]
            else:
                return None
        return None

    def _call(self, provider: Provider, task: _Task, messages: list[dict]) -> _Reply | None:
        """One request. The two checks in front run before every one, also before a repair."""
        if _has_contact([task.data, task.tools]):
            self._stop(task.step, StepState.BLOCKED)
        if len(self.calls) >= config.AI_CALLS_PER_CLIENT:
            self._stop(task.step, StepState.LIMIT)
        model = provider.checker_model if task.step is Step.CHECKER else provider.model
        started_at, clock = datetime.now(UTC), time.monotonic()
        reply = usage = None
        try:
            completion = self._providers.connection(provider).chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=config.AI_MAX_ANSWER_TOKENS,
                extra_body=provider.options,
                **_shape_of_answer(task.tools),
            )
            reply, usage = _reply(completion, task), completion.usage
            is_fine = reply.answer or (task.tools and reply.message.tool_calls)
            result = CallResult.OK if is_fine else CallResult.BAD_ANSWER
            if _has_contact(reply.written):  # it got none from us, so it made one up. Never sent on
                reply, result = None, CallResult.BAD_ANSWER
        except (openai.OpenAIError, ValueError) as error:  # ValueError: the reply was no JSON at all
            result = _why(error)
        self.calls.append(
            AICall(
                account_id=self.account_id,
                step=task.step,
                provider=provider.name,
                model=model,
                prompt_version=f"{zlib.crc32(task.prompt.encode()):08x}",
                started_at=started_at,
                seconds=round(time.monotonic() - clock, 1),
                tokens_in=usage.prompt_tokens if usage else 0,
                tokens_out=_tokens_out(usage) if usage else 0,
                result=result,
            )
        )
        return reply

    def _stop(self, step: Step, state: StepState) -> None:
        self.steps[step] = state
        raise NotAnswered


class Prepared(Assistant):
    """Gives answers that are already there and calls nobody: those of a saved scan, or of an example."""

    def __init__(self, account_id: str, answers: Mapping[Step, Record]):
        super().__init__(account_id, Providers())
        self._answers = answers

    def ask[Answer: Record](
        self,
        step: Step,
        data: object,
        answer_type: type[Answer],
        tools: Mapping[str, object] | None = None,
    ) -> Answer:
        if _has_contact([data, tools or {}]):
            self._stop(step, StepState.BLOCKED)
        if step not in self._answers:
            self._stop(step, StepState.NOT_READY)
        self.steps[step] = StepState.RAN
        return self._answers[step]


def _has_required_options(provider: Provider) -> bool:
    given = provider.options.get("provider", {})
    return all(
        needed.items() <= given.items()
        for address, needed in config.REQUIRED_OPTIONS.items()
        if provider.base_url.startswith(address)
    )


def _prompt(step: Step, answer_type: type[Record]) -> str:
    """The same for every provider. The shape stands in the text, because not every provider enforces it."""
    parts = [(PROMPTS / f"{name}.txt").read_text(encoding="utf-8").strip() for name in ("every_step", step)]
    return "\n\n".join([*parts, "The JSON schema of your answer:", _as_json(answer_type.model_json_schema())])


def _shape_of_answer(tools: Mapping[str, object]) -> dict:
    """Not every provider accepts tools together with the JSON mode."""
    if not tools:
        return {"response_format": {"type": "json_object"}}
    nothing = {"type": "object", "properties": {}}
    return {
        "tools": [
            {
                "type": "function",
                "function": {"name": name, "description": name.replace("_", " "), "parameters": nothing},
            }
            for name in tools
        ]
    }


def _reply(completion: openai.types.chat.ChatCompletion, task: _Task) -> _Reply:
    choices = getattr(completion, "choices", None)  # OpenRouter may say 200 with only an error inside
    if not choices or not choices[0].message:
        raise ValueError("no answer inside")
    message = choices[0].message
    if not isinstance(message.content, str | None):
        raise ValueError("the answer is no text")
    text = (message.content or "").rpartition("</think>")[2]
    text = text[text.find("{") : text.rfind("}") + 1]
    try:
        return _Reply(message, task.answer_type.model_validate_json(text), "")
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}." for e in error.errors()[:5]]
        return _Reply(message, None, " ".join(problems))


def _tokens_out(usage: openai.types.CompletionUsage) -> int:
    """With what the model used for thinking. It is paid too, and Gemini has it only in the total."""
    return max(usage.completion_tokens, (usage.total_tokens or 0) - usage.prompt_tokens)


def _read(tools: Mapping[str, object], tool_call: openai.types.chat.ChatCompletionMessageToolCall) -> str:
    name = tool_call.function.name
    return _as_json(tools[name]) if name in tools else "There is no such tool."


def _why(error: Exception) -> CallResult:
    if isinstance(error, openai.APITimeoutError):
        return CallResult.TIMEOUT
    if isinstance(error, openai.APIConnectionError):
        return CallResult.NO_CONNECTION
    status = getattr(error, "status_code", 500)
    if status == 429:
        return CallResult.RATE_LIMIT
    return CallResult.REJECTED if status < 500 else CallResult.SERVER_ERROR


def _has_contact(value: object) -> bool:
    return any(privacy.has_contact(text) for text in _texts(value))


def _texts(value: object) -> Iterator[str]:
    """Every text inside, one by one, so that the numbers of two fields are not read as one."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        yield from _texts(list(value.values()))
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _texts(item)


def _as_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)
