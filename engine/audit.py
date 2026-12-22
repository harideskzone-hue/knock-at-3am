"""Hash chain for the audit log: pure functions over rows (the database lives in server/)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass

GENESIS = "0" * 64


@dataclass(frozen=True, slots=True)
class AuditRow:
    id: int
    ts: int
    actor: str
    action: str
    target: str
    detail: str
    prev_hash: str
    hash: str


@dataclass(frozen=True, slots=True)
class ChainBreak:
    position: int  # 0-based index in the rows given
    row_id: int | None
    reason: str


def compute_hash(
    prev_hash: str, id: int, ts: int, actor: str, action: str, target: str, detail: str
) -> str:
    """SHA-256 over the previous hash and every field of the row."""
    payload = json.dumps(
        [prev_hash, id, ts, actor, action, target, detail],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def next_row(
    previous: AuditRow | None, *, ts: int, actor: str, action: str, target: str, detail: str
) -> AuditRow:
    prev_hash = previous.hash if previous else GENESIS
    new_id = previous.id + 1 if previous else 1
    digest = compute_hash(prev_hash, new_id, ts, actor, action, target, detail)
    return AuditRow(new_id, ts, actor, action, target, detail, prev_hash, digest)


def find_break(rows: Sequence[AuditRow], expected_head: str | None = None) -> ChainBreak | None:
    """First problem in the chain, or None.

    A chain cannot show that rows were cut off its end unless the latest hash was saved
    elsewhere: pass it as `expected_head` to catch that too.
    """
    prev_hash = GENESIS
    for i, row in enumerate(rows):
        if row.id != i + 1:
            return ChainBreak(i, row.id, f"expected id {i + 1}: a row was removed or reordered")
        if row.prev_hash != prev_hash:
            return ChainBreak(i, row.id, "prev_hash does not match the row before it")
        good = compute_hash(
            row.prev_hash, row.id, row.ts, row.actor, row.action, row.target, row.detail
        )
        if row.hash != good:
            return ChainBreak(i, row.id, "row content does not match its hash")
        prev_hash = row.hash
    if expected_head is not None and prev_hash != expected_head:
        return ChainBreak(len(rows), None, "latest hash differs from the saved one: rows missing")
    return None
