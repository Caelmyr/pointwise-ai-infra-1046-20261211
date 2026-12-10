from dataclasses import dataclass
import re


SCORE_MIN = 0
SCORE_MAX = 100
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")


def label(value: object, field: str) -> str:
    if not isinstance(value, str) or TOKEN.fullmatch(value) is None:
        raise ValueError(f"invalid {field}")
    return value


def bounded(value: object, low: int, high: int, field: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be an integer in [{low}, {high}]")
    return value


def score(value: object) -> int:
    return bounded(value, SCORE_MIN, SCORE_MAX, "score")


@dataclass(frozen=True)
class Round:
    name: str
    width: int
    shift: int
    max_code: int

    def __post_init__(self) -> None:
        label(self.name, "round")
        bounded(self.width, 1, 100, "width")
        bounded(self.shift, -100, 100, "shift")
        bounded(self.max_code, 1, 100, "max_code")

    def accepts(self, code: int) -> int:
        return bounded(code, 0, self.max_code, "code")

    @classmethod
    def from_record(cls, data: dict) -> "Round":
        if not isinstance(data, dict) or data.keys() != {"round", "width", "shift", "max_code"}:
            raise ValueError("round record requires round, width, shift and max_code")
        return cls(data["round"], data["width"], data["shift"], data["max_code"])

    def as_record(self) -> dict:
        return {
            "round": self.name,
            "width": self.width,
            "shift": self.shift,
            "max_code": self.max_code,
        }


@dataclass(frozen=True)
class CheckSample:
    native: int
    observed: int

    @classmethod
    def read(cls, raw: dict, book: Round) -> "CheckSample":
        if not isinstance(raw, dict) or raw.keys() != {"native", "observed"}:
            raise ValueError("codec probe requires native and observed")
        return cls(score(raw["native"]), book.accepts(raw["observed"]))
