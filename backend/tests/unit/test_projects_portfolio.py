"""Domain danh mục dự án: WBS, Gantt, rủi ro, mốc."""

from __future__ import annotations

from datetime import date

from vita_erp.modules.projects.domain import portfolio as pf

TODAY = date(2026, 12, 9)


def _w(name: str, parent: str | None = None, **kw: object) -> pf.WbsInput:
    base: dict[str, object] = {
        "title": name, "status": "Open", "progress": 0, "start": None, "due": None, "is_milestone": False,
    }  # fmt: skip
    base.update(kw)
    return pf.WbsInput(name=name, parent=parent, **base)  # type: ignore[arg-type]


def test_wbs_codes_and_group_average() -> None:
    rows = pf.build_wbs(
        [
            _w("G1"),
            _w("a", "G1", progress=100, status="Completed"),
            _w("b", "G1", progress=50),
            _w("c", "G1", status="Cancelled", progress=90),
            _w("G2"),
        ]
    )
    codes = {r["name"]: r["code"] for r in rows}
    assert codes == {"G1": "1", "a": "1.1", "b": "1.2", "c": "1.3", "G2": "2"}
    g1 = next(r for r in rows if r["name"] == "G1")
    assert g1["progress"] == 75  # (100+50)/2, việc hủy không tính
    assert g1["is_group"] is True


def test_wbs_rounds_half_up_and_survives_cycle() -> None:
    rows = pf.build_wbs([_w("a", "b", progress=1), _w("b", "a", progress=2)])
    assert rows == []  # vòng cha-con: không nút gốc, không lặp vô hạn
    r = pf.build_wbs([_w("g"), _w("x", "g", progress=1), _w("y", "g", progress=2)])
    assert r[0]["progress"] == 2  # 1.5 -> 2


def test_avg_pct_bounds() -> None:
    assert pf.avg_pct([]) == 0
    assert pf.avg_pct([100, 100]) == 100
    assert pf.avg_pct([0, 1]) == 1


def test_gantt_percent_axis_and_today() -> None:
    rows = pf.build_wbs([_w("a", start=date(2026, 12, 1), due=date(2026, 12, 10), progress=40)])
    g = pf.gantt(rows, TODAY)
    assert g["from"] == "2026-12-01" and g["to"] == "2026-12-10" and g["days"] == 10
    bar = g["bars"][0]  # type: ignore[index]
    assert bar["left_pct"] == "0.00" and bar["width_pct"] == "100.00"
    assert g["today_pct"] == "80.00"


def test_gantt_empty_and_late() -> None:
    assert pf.gantt([], TODAY)["bars"] == []
    rows = pf.build_wbs([_w("a", due=date(2026, 12, 1))])
    assert pf.gantt(rows, TODAY)["bars"][0]["late"] is True  # type: ignore[index]


def test_risk_score_level_transitions() -> None:
    assert pf.risk_score(9, 0) == 5  # kẹp 1..5
    assert (
        pf.risk_level(15) == "high" and pf.risk_level(8) == "medium" and pf.risk_level(7) == "low"
    )
    assert pf.can_change_risk("Open", "Mitigating") and not pf.can_change_risk(
        "Closed", "Mitigating"
    )


def test_milestone_flags_and_card() -> None:
    assert pf.milestone_flags(date(2026, 12, 1), "Open", TODAY) == (True, False)
    assert pf.milestone_flags(date(2026, 12, 20), "Open", TODAY) == (False, True)
    assert pf.milestone_flags(date(2026, 12, 1), "Completed", TODAY) == (False, False)
    card = pf.project_card(
        milestones=[("M1", date(2026, 12, 1), "Open"), ("M2", date(2027, 1, 5), "Open")],
        risks=[("Open", 20), ("Closed", 25), ("Mitigating", 4)],
        today=TODAY,
    )
    assert card["late_milestones"] == 1
    assert card["next_milestone"] == {"title": "M2", "due": "2027-01-05"}
    assert card["high_risks"] == 1


def test_templates_are_listed() -> None:
    ids = {t["id"] for t in pf.template_choices()}
    assert {"blank", "rollout", "warehouse"} <= ids
