"""The nightly job: scores every client once and saves the result, so that pages only have to read it."""

import argparse
import sys
from collections.abc import Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime

from kestrel import access, agents, ai, config, evaluation, health, privacy, store
from kestrel.schema import (
    AccountData,
    AccountResult,
    Brief,
    CallResult,
    CheckerAnswer,
    Evaluation,
    InvestigatorAnswer,
    ProviderState,
    Record,
    ScanError,
    ScanReport,
    ScanRun,
    Signal,
    SignalAnswer,
    Statement,
    Step,
    StepState,
    Verdict,
)


class NotStarted(Exception):
    """A source file is wrong. The message names the place, and the last good scan stays."""


@dataclass(frozen=True)
class Stand:
    """What is known about a client after one step of the scan."""

    after: Step | None  # None at the start, when only the numbers are known, and at the end
    result: AccountResult
    causes: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class TryOut:
    """One client on its way through the scan while somebody looks on. It holds full texts: not for pages."""

    data: AccountData
    as_of: date
    assistant: ai.Assistant
    is_live: bool  # False: no AI service is ready, so the answers of AI are those of the saved scan


def run(as_of: date = config.DATA_AS_OF, save: bool = True) -> ScanRun:
    """If AI finished fewer steps than in the saved scan of the same day, the saved one stays."""
    if save:
        store.load_sources()
    else:
        store.read_files()  # only checks them
    started_at = datetime.now(UTC)
    providers = ai.Providers()
    assistants = [ai.Assistant(account_id, providers) for account_id in store.accounts()]
    with ThreadPoolExecutor(config.SCAN_CLIENTS_AT_ONCE) as pool:
        done = list(pool.map(lambda assistant: _client(assistant, as_of), assistants))
    scan = ScanRun(
        run_id=f"{as_of}-{started_at:%Y%m%d%H%M%S}",
        as_of=as_of,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        results=[result for result, _ in done if result],
        calls=[call for assistant in assistants for call in assistant.calls],
        errors=[error for _, error in done if error],
        saved=save,
    )
    if not save:
        return scan
    before = store.saved_scan(as_of)
    if before and scan.steps_finished < before.steps_finished:
        return scan.model_copy(update={"saved": False})
    store.save_scan(scan)
    return scan


def start(user_id: str) -> ScanReport:
    """The same job by a click of an admin. When no AI service is ready, it may be only a test run."""
    try:
        return access.report(run(save=will_save(user_id)))
    except store.DataError as error:
        raise NotStarted(str(error)) from None


def try_out(user_id: str, account_id: str) -> TryOut:
    """The same steps for one client that this user may see. Nothing is saved."""
    client = access.open_client(user_id, account_id)
    data, providers = store.account_data(account_id, client.as_of), ai.Providers()
    is_live = bool(providers.available())
    if is_live:
        assistant = ai.Assistant(account_id, providers)
    else:
        assistant = ai.Prepared(account_id, _saved_answers(client.result, data) if client.result else {})
    return TryOut(data, client.as_of, assistant, is_live)


def _saved_answers(result: AccountResult, data: AccountData) -> Mapping[Step, Record]:
    """What AI said in a saved scan, in the form in which it gave it, so that all checks run on it again."""
    if result.steps.get(Step.SIGNAL) is not StepState.RAN:
        return {}
    texts = {row.activity_id: row.body for row in data.activities}
    texts |= {row.case_id: row.subject for row in data.cases}
    signals = [
        {
            "kind": signal.kind,
            "source_id": signal.source_id,
            # Words that nobody may read were not saved. The whole text stands in and is hidden again.
            "quote": privacy.clean(texts.get(signal.source_id, ""))
            if signal.quote in (privacy.HIDDEN, privacy.NOT_SHOWN)
            else signal.quote,
            "has_personal_details": signal.has_personal_details,
        }
        for signal in result.signals
    ]
    answers = {Step.SIGNAL: SignalAnswer(signals=signals)}
    if result.brief:
        agreed = [
            Verdict(number=number, reason="Agreed in the saved scan", supported=True)
            for number in range(1, len(result.brief.points) + 2)
        ]
        answers |= {
            Step.INVESTIGATOR: InvestigatorAnswer(causes=()),  # they are not saved
            Step.WRITER: result.brief,
            Step.CHECKER: CheckerAnswer(verdicts=agreed),
        }
    return answers


def will_save(user_id: str) -> bool:
    access.check_admin(user_id)
    saved = store.latest_scan()
    was_read = saved is not None and any(call.result is CallResult.OK for call in saved.calls)
    return not was_read or bool(ai.Providers().available())


def provider_states(user_id: str) -> dict[str, ProviderState]:
    access.check_admin(user_id)
    providers = ai.Providers()
    return {provider.name: providers.state(provider) for provider in config.PROVIDERS}


def last_evaluation(user_id: str) -> Evaluation | None:
    """How right AI was in the scan that the pages show. For every user, because it names no client."""
    access.user(user_id)
    saved = store.latest_scan()
    if saved is None:
        return None
    data = {account_id: store.account_data(account_id, saved.as_of) for account_id in store.accounts()}
    return evaluation.evaluate(saved, data, store.users().values())


def _client(assistant: ai.Assistant, as_of: date) -> tuple[AccountResult | None, ScanError | None]:
    """Whatever goes wrong here, the score from numbers and the other clients stay."""
    result = None
    try:
        data = store.account_data(assistant.account_id, as_of)
        result = AccountResult(account_id=assistant.account_id, score=health.score(data, (), as_of))
        return _with_ai(assistant, data, as_of), None
    except Exception as error:
        return result, ScanError(account_id=assistant.account_id, kind=type(error).__name__)


def _with_ai(assistant: ai.Assistant, data: AccountData, as_of: date) -> AccountResult:
    *_, last = way(assistant, data, as_of)
    return last.result


def way(assistant: ai.Assistant, data: AccountData, as_of: date) -> Iterator[Stand]:
    """One client through the four AI steps and all checks, for the nightly scan and for a try-out alike.

    The first step without an answer ends the way, and what is there by then is kept.
    """

    def stand(
        brief: Brief | None = None, causes: Iterable[Statement] = (), after: Step | None = None
    ) -> Stand:
        result = AccountResult(
            account_id=data.account.account_id,
            score=score,
            signals=signals,
            brief=brief,
            steps=assistant.steps,
            dropped=assistant.dropped,
        )
        return Stand(after, result.model_copy(deep=True), tuple(causes))

    signals, brief, score = [], None, health.score(data, (), as_of)
    yield stand()
    try:
        signals = [_without_private_details(signal) for signal in agents.find_signals(assistant, data)]
        score = health.score(data, signals, as_of)
        yield stand(after=Step.SIGNAL)
        facts = agents.Facts(data, score, signals, as_of)
        causes = agents.find_causes(assistant, facts)
        yield stand(causes=causes, after=Step.INVESTIGATOR)
        draft = agents.write_brief(assistant, facts, causes)
        yield stand(draft, causes, Step.WRITER)
        checked = agents.check_brief(assistant, facts, draft)
        yield stand(checked, causes, Step.CHECKER)
        brief = _public_part(assistant, checked)
    except ai.NotAnswered:
        pass
    yield stand(brief)


def _public_part(assistant: ai.Assistant, brief: Brief) -> Brief | None:
    """Without private details. None when nothing is left."""
    points = [point for point in brief.points if not _is_private(point.text)]
    assistant.dropped += len(brief.points) - len(points)
    email = brief.email
    if email and _is_private(f"{email.subject}\n{email.body}"):
        email = None
    return Brief(points=points, email=email) if points else None


def _without_private_details(signal: Signal) -> Signal:
    """The signal still counts, but nobody reads the words. AI or our word list, one of them is enough."""
    if not (signal.has_personal_details or _is_private(signal.quote)):
        return signal
    return signal.model_copy(update={"quote": privacy.HIDDEN, "has_personal_details": True})


def _is_private(text: str) -> bool:
    return privacy.has_contact(text) or privacy.has_private_details(text)


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m kestrel.scan", description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check the files and score what was loaded last, but save nothing",
    )
    save = not parser.parse_args(arguments).dry_run
    scan = run(save=save)
    print(f"Scan for {scan.as_of}: {len(scan.results)} clients scored, {len(scan.errors)} failed.")
    print(f"AI: {len(scan.calls)} calls, {sum(result.brief is not None for result in scan.results)} briefs.")
    for error in scan.errors:
        print(f"  {error.account_id}: {error.kind}")
    if scan.saved:
        print("Saved.")
    elif save:
        print("Not saved: AI finished fewer steps than in the saved scan of the same day.")
    else:
        print("Dry run, nothing saved.")
    return 1 if scan.errors or scan.saved != save else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
