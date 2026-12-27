"""The nightly job: scores every client once and saves the result, so that pages only have to read it."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

from kestrel import access, agents, ai, config, evaluation, health, privacy, store
from kestrel.schema import (
    AccountData,
    AccountResult,
    Brief,
    CallResult,
    Evaluation,
    ProviderState,
    ScanError,
    ScanReport,
    ScanRun,
    Signal,
)


class NotStarted(Exception):
    """A source file is wrong. The message names the place, and the last good scan stays."""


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
    """The four steps in their order. The first one without an answer ends them, and what is there is kept."""
    signals, brief = [], None
    try:
        signals = [_without_private_details(signal) for signal in agents.find_signals(assistant, data)]
    except ai.NotAnswered:
        pass
    else:
        brief = _brief(assistant, data, signals, as_of)
    return AccountResult(
        account_id=data.account.account_id,
        score=health.score(data, signals, as_of),
        signals=signals,
        brief=brief,
        steps=assistant.steps,
        dropped=assistant.dropped,
    )


def _brief(assistant: ai.Assistant, data: AccountData, signals: list[Signal], as_of: date) -> Brief | None:
    """None when a step gave no answer, or when nothing passed the checks."""
    facts = agents.Facts(data, health.score(data, signals, as_of), signals, as_of)
    try:
        draft = agents.write_brief(assistant, facts, agents.find_causes(assistant, facts))
        brief = agents.check_brief(assistant, facts, draft)
    except ai.NotAnswered:
        return None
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
