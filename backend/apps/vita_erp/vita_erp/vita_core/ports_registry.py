"""Điểm tra cứu Ports cho module. Composition root nạp bằng importlib (không import tĩnh).

Nhờ vậy `modules.A` không phụ thuộc `modules.B` qua composition (import-linter independence).
"""

from __future__ import annotations

import importlib
from typing import Any

from .contracts import Ports


def get_ports() -> Ports:
    from .frappe_api import requested_modules

    comp: Any = importlib.import_module("vita_erp.composition")
    ports: Ports = comp.build_ports(requested_modules())
    return ports
