"""Lead Time 4 phần (Sea/Air/Local) và đèn SLA."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

GREEN_MIN_SLACK = 7


@dataclass(frozen=True)
class LeadTimes:
    production: int
    transit_sea: int
    transit_air: int
    customs_qc: int
    internal_buffer: int

    @property
    def sea(self) -> int:
        return self.production + self.transit_sea + self.customs_qc + self.internal_buffer

    @property
    def air(self) -> int:
        return self.production + self.transit_air + self.customs_qc + self.internal_buffer


@dataclass(frozen=True)
class SlaResult:
    level: str  # GREEN | YELLOW | RED
    slack_sea: int
    slack_air: int
    latest_po_sea: date
    latest_po_air: date
    recommended_mode: str  # SEA | AIR | LOCAL
    needs_exception_approval: bool
    suggest_extension_request: bool


def evaluate_sla(required_date: date, today: date, lt: LeadTimes) -> SlaResult:
    latest_sea = required_date - timedelta(days=lt.sea)
    latest_air = required_date - timedelta(days=lt.air)
    slack_sea = (latest_sea - today).days
    slack_air = (latest_air - today).days
    if slack_sea >= GREEN_MIN_SLACK:
        return SlaResult("GREEN", slack_sea, slack_air, latest_sea, latest_air, "SEA", False, False)
    if slack_sea >= 0:
        return SlaResult(
            "YELLOW", slack_sea, slack_air, latest_sea, latest_air, "SEA", False, False
        )
    if slack_air >= 0:
        return SlaResult("RED", slack_sea, slack_air, latest_sea, latest_air, "AIR", True, False)
    return SlaResult("RED", slack_sea, slack_air, latest_sea, latest_air, "LOCAL", False, True)
