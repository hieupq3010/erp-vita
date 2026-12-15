"""Wave 2 / agent 3: 34 tỉnh (A-116), lead từ kênh (A-126), đồng bộ status<->giai_doan (A-134), việc kho từ đơn bán (A-155)."""

from __future__ import annotations

import importlib
import json
from types import SimpleNamespace
from typing import Any

import pytest
from vita_erp.modules.crm.domain import provinces as prov
from vita_erp.modules.omnichannel import ports as omni_ports
from vita_erp.modules.omnichannel.domain import inbox_ops
from vita_erp.vita_core.errors import InvalidArgumentError


def test_province_list_has_34_unique() -> None:
    assert len(prov.ALL) == 34
    assert len(set(prov.ALL)) == 34


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("tp hcm", "TP. Hồ Chí Minh"),
        ("TPHCM", "TP. Hồ Chí Minh"),
        ("  hà   nội ", "Hà Nội"),
        ("Da Nang", "Đà Nẵng"),
        ("thanh hoa", "Thanh Hóa"),
        ("", ""),
    ],
)
def test_province_canonical(typed: str, expected: str) -> None:
    assert prov.canonical(typed) == expected


@pytest.mark.parametrize("typed", ["Bình Dương", "Hà Giang", "xyz"])
def test_province_outside_list_rejected(typed: str) -> None:
    with pytest.raises(InvalidArgumentError):
        prov.canonical(typed)


def test_lead_source_by_channel() -> None:
    assert inbox_ops.lead_source("zalo") == "Zalo"
    assert inbox_ops.lead_source("FACEBOOK") == "Facebook Ads"
    assert inbox_ops.lead_source("webchat") == "Webchat"
    assert inbox_ops.lead_source("telephony") == "Khác"
    assert inbox_ops.lead_source("la") == "Khác"


def test_crm_port_null_object_when_module_off() -> None:
    omni_ports.reset_registry()
    port = omni_ports.crm_port({"mod_crm": False})
    with pytest.raises(omni_ports.CrmNotAvailableError):
        port.ensure_lead(source="Zalo", phone="0901234567", name="A")


def test_crm_port_uses_registered_factory_when_on() -> None:
    class Fake:
        def ensure_lead(self, *, source: str, phone: str, name: str) -> omni_ports.LeadRef:
            return omni_ports.LeadRef(name="L1", created=True, owner="u@x")

    omni_ports.register_crm(Fake)
    try:
        ref = omni_ports.crm_port({"mod_crm": True}).ensure_lead(source="Zalo", phone="1", name="A")
        assert (ref.name, ref.created) == ("L1", True)
    finally:
        omni_ports.reset_registry()


class _Doc(dict[str, Any]):
    __getattr__ = dict.get  # type: ignore[assignment]

    def __setattr__(self, k: str, v: Any) -> None:
        self[k] = v


def test_reconcile_stage_off_module_is_noop(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    package_hooks = importlib.import_module("vita_erp.modules.tender_kanban.services.package_hooks")
    monkeypatch.setattr(package_hooks, "requested_modules", lambda: {})
    monkeypatch.setattr(
        package_hooks.registry, "effective_state", lambda _r: {package_hooks.MODULE: False}
    )
    d = _Doc(status="Đã nộp", giai_doan="Chuẩn bị hồ sơ")
    package_hooks.reconcile_stage(d)
    assert (d["status"], d["giai_doan"]) == ("Đã nộp", "Chuẩn bị hồ sơ")


def test_reconcile_stage_aligns_pair(fake_frappe: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    package_hooks = importlib.import_module("vita_erp.modules.tender_kanban.services.package_hooks")
    monkeypatch.setattr(package_hooks, "requested_modules", lambda: {})
    monkeypatch.setattr(
        package_hooks.registry, "effective_state", lambda _r: {package_hooks.MODULE: True}
    )
    d = _Doc(status="Đã nộp", giai_doan="")
    package_hooks.reconcile_stage(d)
    assert d["giai_doan"] == "Nộp thầu"
    assert d["status"] == "Đã nộp"


def test_quotation_hook_ignores_non_confirmed(
    fake_frappe: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = importlib.import_module("vita_erp.modules.inventory_ops.services.wms_service")

    created: list[Any] = []
    monkeypatch.setattr(w, "_enabled", lambda: True)
    monkeypatch.setattr(w, "_create_order_job", lambda *a: created.append(a))
    cancelled: list[str] = []
    monkeypatch.setattr(w, "_cancel_order_job", cancelled.append)

    w.on_quotation_update(
        SimpleNamespace(name="Q1", get=lambda k, d=None: {"status": "Draft"}.get(k, d))
    )
    assert created == [] and cancelled == []

    rows = json.dumps([{"item": "A", "qty": "3", "warehouse": "K1"}, {"item": "B", "qty": "0"}])
    conf = {"status": "Confirmed", "lines_json": rows, "customer": "KH"}
    w.on_quotation_update(SimpleNamespace(name="Q1", get=lambda k, d=None: conf.get(k, d)))
    assert created == [("Q1", "KH", "K1", [{"item": "A", "qty": "3", "lot": "", "deadline": ""}])]

    w.on_quotation_update(
        SimpleNamespace(name="Q1", get=lambda k, d=None: {"status": "Cancelled"}.get(k, d))
    )
    assert cancelled == ["Q1"]

    monkeypatch.setattr(w, "_enabled", lambda: False)
    w.on_quotation_update(SimpleNamespace(name="Q2", get=lambda k, d=None: conf.get(k, d)))
    assert len(created) == 1
