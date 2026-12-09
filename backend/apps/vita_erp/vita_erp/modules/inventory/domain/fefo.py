"""Re-export: FEFO thuần dùng chung nằm ở vita_core.fefo (module không import chéo nhau)."""

from __future__ import annotations

from vita_erp.vita_core.fefo import Lot, Reservation, reserve_fefo

__all__ = ["Lot", "Reservation", "reserve_fefo"]
