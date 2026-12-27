"""Who may see which client. The only door to data for pages, the QBR and alerts."""

from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime

from kestrel import config, privacy, store
from kestrel.schema import (
    Account,
    ActionKind,
    AICall,
    AlertAction,
    CallResult,
    ClientView,
    LoggedText,
    ProviderUse,
    Role,
    ScanReport,
    ScanRun,
    Step,
    StepState,
    User,
)


class AccessDenied(Exception):
    """The same words for a client of someone else and for one that does not exist."""

    def __init__(self, what: str = "client"):
        super().__init__(f"This {what} is not available to you.")


class NoResult(Exception):
    def __init__(self):
        super().__init__("The last scan has no result for this client, so there is nothing to answer.")


def demo_users() -> list[User]:
    """For the mocked sign-in only. With Microsoft Entra ID nobody picks a name from a list."""
    return list(store.users().values())


def user(user_id: str) -> User:
    """Read again on every call, so that a changed role counts at once."""
    found = store.users().get(user_id)
    if found is None:
        raise AccessDenied
    return found


def list_clients(user_id: str) -> list[ClientView]:
    """The most urgent first."""
    viewer = user(user_id)
    own = [account for account in store.accounts().values() if _may_see(viewer, account)]
    scan = store.latest_scan()
    return sorted((_view(account, scan) for account in own), key=_urgency)


def open_client(user_id: str, account_id: str) -> ClientView:
    return _view(_checked(user(user_id), account_id), store.latest_scan())


def record_action(user_id: str, account_id: str, kind: ActionKind, note: str = "") -> None:
    """The only thing a user can save. The same click twice on one day counts once."""
    viewer = user(user_id)
    account, scan = _checked(viewer, account_id), store.latest_scan()
    client = _view(account, scan)
    if client.score is None:
        raise NoResult
    action = AlertAction(
        run_id=scan.run_id,
        account_id=account_id,
        band=client.score.band,
        user_id=user_id,
        user_name=viewer.name,
        kind=kind,
        at=datetime.now(config.OFFICE_TIME),
        note=privacy.shown(note.strip())[: config.NOTE_LENGTH],
    )
    if not (client.actions and _is_repeated(client.actions[0], action)):
        store.save_action(action)


def check_admin(user_id: str) -> None:
    if user(user_id).role is not Role.ADMIN:
        raise AccessDenied("page")


def last_report(user_id: str) -> ScanReport | None:
    check_admin(user_id)
    scan = store.latest_scan()
    return report(scan) if scan else None


def unreadable_scans(user_id: str) -> list[date]:
    """Newer than the scan that the pages show. Such a day means that people see old results."""
    check_admin(user_id)
    scan = store.latest_scan()
    return [day for day in store.scan_days() if scan is None or day > scan.as_of]


def report(scan: ScanRun) -> ScanReport:
    """Counts only. What is known about a client stays on the pages of that client."""
    steps = Counter(state for result in scan.results for state in result.steps.values())
    names = dict.fromkeys(call.provider for call in scan.calls)
    return ScanReport(
        saved=scan.saved,
        as_of=scan.as_of,
        finished_at=scan.finished_at,
        clients=len(scan.results),
        errors=scan.errors,
        unread=sum(result.steps.get(Step.SIGNAL) is not StepState.RAN for result in scan.results),
        briefs=sum(result.brief is not None for result in scan.results),
        dropped=sum(result.dropped for result in scan.results),
        stopped={
            state: count for state, count in steps.items() if state not in (StepState.RAN, StepState.SKIPPED)
        },
        providers={name: _use([call for call in scan.calls if call.provider == name]) for name in names},
    )


def _is_repeated(before: AlertAction, action: AlertAction) -> bool:
    same_day = before.at.astimezone(config.OFFICE_TIME).date() == action.at.date()
    return same_day and before.model_copy(update={"at": action.at}) == action


def _use(calls: Sequence[AICall]) -> ProviderUse:
    return ProviderUse(
        calls=len(calls),
        failed=Counter(call.result for call in calls if call.result is not CallResult.OK),
        tokens_in=sum(call.tokens_in for call in calls),
        tokens_out=sum(call.tokens_out for call in calls),
        seconds=sum(call.seconds for call in calls),
    )


def _checked(viewer: User, account_id: str) -> Account:
    account = store.accounts().get(account_id)
    if account is None or not _may_see(viewer, account):
        raise AccessDenied
    return account


def _may_see(viewer: User, account: Account) -> bool:
    """The place decides, not the owner. So a client stays visible when its owner changes or leaves."""
    match viewer.role:
        case Role.HEAD | Role.ADMIN:
            return True
        case Role.MANAGER:
            return account.region in viewer.areas
        case Role.REP:
            return account.territory in viewer.areas
        case _:  # a role that is added later sees nothing until it has a line here
            return False


def _urgency(client: ClientView) -> tuple:
    """Health first. Then the client that lost the most money, then the nearest renewal."""
    band, gap = (client.score.band, client.score.order_gap) if client.score else (None, None)
    return config.URGENCY.index(band), gap or 0, client.renewal_on


def _view(account: Account, scan: ScanRun | None) -> ClientView:
    """Opens the records of one client. Call it only after `_may_see`."""
    as_of = scan.as_of if scan else config.DATA_AS_OF
    data = store.account_data(account.account_id, as_of)
    owner = store.users().get(account.owner_id)
    results = {result.account_id: result for result in scan.results} if scan else {}
    return ClientView(
        origin=account.origin,
        account_id=account.account_id,
        name=account.name,
        territory=account.territory,
        owner=owner.name if owner else "Unknown",
        renewal_on=account.renewal_on,
        as_of=as_of,
        orders=data.orders,
        deliveries=data.deliveries,
        cases=[case.model_copy(update={"subject": privacy.shown(case.subject)}) for case in data.cases],
        open_deals=[deal.model_copy(update={"name": privacy.shown(deal.name)}) for deal in data.open_deals],
        logged=[LoggedText(**text.model_dump(exclude={"account_id", "body"})) for text in data.activities],
        texts=data.texts,
        result=results.get(account.account_id),
        actions=store.actions(account.account_id),
    )
