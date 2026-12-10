from dataclasses import dataclass

from ..codebook.contracts import bounded, label, score


@dataclass(frozen=True)
class Slot:
    tenant: str
    release: str
    floor: int
    blocks: int
    revision: int

    def __post_init__(self):
        label(self.tenant, "tenant")
        label(self.release, "release")
        score(self.floor)
        block_count(self.blocks)

    def record(self) -> dict:
        return {"tenant": self.tenant, "release": self.release, "floor": self.floor,
                "blocks": self.blocks, "revision": self.revision}


@dataclass(frozen=True)
class Pool:
    limit: int
    index_blocks: int
    reserved_blocks: int

    @property
    def available(self) -> int:
        return self.limit - self.index_blocks - self.reserved_blocks

    def record(self) -> dict:
        return {"limit": self.limit, "index_blocks": self.index_blocks,
                "reserved_blocks": self.reserved_blocks, "available": self.available}


def block_count(blocks: int) -> int:
    return bounded(blocks, 1, 65535, "blocks")
