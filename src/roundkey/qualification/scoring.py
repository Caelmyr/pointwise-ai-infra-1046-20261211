from collections.abc import Callable, Iterable, Mapping

from ..catalog.contracts import Candidate
from ..telemetry.contracts import Reading
from .contracts import Assessment


PRIMARY = "base"
ReportRows = tuple[Assessment, ...]


def match_primary(readings: Iterable[Reading]) -> dict[tuple[str, str], Reading]:
    return {(row.item, row.vector): row for row in readings if row.round_name == PRIMARY}


def decision(candidate: Candidate, floor: int, signal: int | None, source: str) -> Assessment:
    status = "no_signal" if signal is None else "admit" if signal >= floor else "exclude"
    return Assessment(candidate.item, candidate.vector, status, signal, source)


def exact_assess(candidates: Iterable[Candidate], floor: int) -> tuple[Assessment, ...]:
    return tuple(decision(row, floor, row.native, "native") for row in candidates)


def nominal_assess(
    candidates: Iterable[Candidate], readings: Mapping[tuple[str, str], Reading],
    floor: int, estimate: Callable[[str, int], int],
) -> tuple[Assessment, ...]:
    result = []
    for candidate in candidates:
        primary = readings.get((candidate.item, candidate.vector))
        if primary is None:
            result.append(decision(candidate, floor, None, "missing"))
        else:
            result.append(decision(candidate, floor, estimate(primary.round_name, primary.code), PRIMARY))
    return tuple(result)


def item_changes(before: ReportRows, after: ReportRows) -> list[dict]:
    previous = {row.item: row for row in before}
    current = {row.item: row for row in after}
    changes = []
    for item in sorted(previous.keys() | current.keys()):
        left, right = previous.get(item), current.get(item)
        if left == right:
            continue
        changes.append({"item": item, "from": left.record() if left else None,
                        "to": right.record() if right else None})
    return changes


def transitions(left: ReportRows, right: ReportRows) -> dict[str, int]:
    states = {}
    current = {row.item: row.status for row in right}
    for previous in left:
        state = previous.status + "->" + current.pop(previous.item, "absent")
        states[state] = states.get(state, 0) + 1
    for status in current.values():
        state = "absent->" + status
        states[state] = states.get(state, 0) + 1
    return dict(sorted(states.items()))
