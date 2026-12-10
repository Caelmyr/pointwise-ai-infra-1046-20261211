from collections.abc import Callable, Iterable, Mapping, Sequence

from ..catalog.contracts import Candidate
from ..codebook.contracts import Round, SCORE_MAX, SCORE_MIN
from ..codebook.encoding import bounds
from ..telemetry.contracts import Reading
from .contracts import Assessment, Diagnosis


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


def band_status(low: int, high: int, floor: int) -> str:
    """Decide against an inclusive floor using the full possible-score band."""
    if low >= floor:
        return "admit"
    if high < floor:
        return "exclude"
    return "review"


def range_diagnose(
    candidates: Iterable[Candidate], readings: Sequence[Reading], floor: int,
    lookup: Callable[[str], Round],
) -> tuple[Diagnosis, ...]:
    """Diagnose each candidate from every registered reading of its live fingerprint.

    Only readings whose vector matches the current candidate fingerprint count;
    captures of stale fingerprints stay in the journal but cannot diagnose it.
    Each quantized code decodes to a native-score band; intersecting the bands
    keeps every score still consistent with the whole evidence set.
    """
    by_fingerprint: dict[tuple[str, str], list[Reading]] = {}
    for reading in readings:
        by_fingerprint.setdefault((reading.item, reading.vector), []).append(reading)
    result = []
    for candidate in candidates:
        evidence = sorted(by_fingerprint.get((candidate.item, candidate.vector), ()),
                          key=lambda row: row.round_name)
        if not evidence:
            result.append(Diagnosis(candidate.item, candidate.vector, "review",
                                    None, None, "missing", ()))
            continue
        low, high, contradictory = SCORE_MIN, SCORE_MAX, False
        for reading in evidence:
            band_low, band_high = bounds(lookup(reading.round_name), reading.code)
            if band_high < low or band_low > high:
                contradictory = True
            low, high = max(low, band_low), min(high, band_high)
        if contradictory:
            status, low, high = "review", None, None
        else:
            status = band_status(low, high, floor)
        source = "conflicting" if contradictory else ",".join(row.round_name for row in evidence)
        result.append(Diagnosis(candidate.item, candidate.vector, status, low, high, source,
                                tuple(row.record() for row in evidence)))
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
