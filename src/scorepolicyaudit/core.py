# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Immutable contracts shared by input, computation and audit layers."""
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Mapping

VERSION = "1.0.0"
SCHEMA = "1"
RULES = ("Random", "Closest", "Highest", "Highest-below")
Number = float | Decimal


class AuditError(ValueError):
    """A violated contract. Messages never include row identifiers or scores."""


@dataclass(frozen=True, slots=True)
class Scores:
    ids: tuple[str, ...]
    values: tuple[Number, ...]
    groups: tuple[str, ...]
    meta: Mapping[str, str]
    manifest_hash: str


@dataclass(frozen=True, slots=True)
class Labels:
    values: Mapping[str, int]
    digest: str


@dataclass(frozen=True, slots=True)
class Policy:
    cutoff: Number
    reason: str
    sensitivity: str | None = None
    source: Scores | None = field(default=None, repr=False)
    source_labels_hash: str | None = None


@dataclass(frozen=True, slots=True)
class Allocation:
    rule: str
    rate: str
    k: int
    weights: tuple[float, ...] | None
    strict: int
    m: int
    d: int
    candidates: int


@dataclass(frozen=True, slots=True)
class Rows:
    scores: Scores
    policy: Policy
    decisions: tuple[int, ...]
    allocation: Allocation
    transfer_changes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Metric:
    numerator: float | int | None
    denominator: int
    value: float | int | None
    unit: str
    status: str


@dataclass(frozen=True, slots=True)
class Run:
    rows: Rows
    labels: Labels | None
    metrics: Mapping[str, Metric]
    path: Path | None = None
