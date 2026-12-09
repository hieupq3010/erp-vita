"""Việc kho (WMS) 7 bước: Cần soạn, Đã soạn, Chờ gửi, Đang giao, Hoàn tất, Giao lỗi, Hủy."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum

from .common import ZERO
from .errors import InvalidTransitionError, InventoryOpsError


class Stage(str, Enum):
    NEED_PICK = "Cần soạn"
    PICKED = "Đã soạn"
    PENDING_SEND = "Chờ gửi"
    IN_DELIVERY = "Đang giao"
    DONE = "Hoàn tất"
    FAILED = "Giao lỗi"
    CANCELLED = "Hủy"


class RemoteResult(str, Enum):
    OK = "ok"
    TRANSIENT = "transient"  # mạng/5xx/401/403/429
    BUSINESS = "business"  # lỗi nghiệp vụ (417)


SELF_DELIVERY = "Tự giao"
DISPLAY_ORDER: tuple[Stage, ...] = (
    Stage.PENDING_SEND,
    Stage.NEED_PICK,
    Stage.PICKED,
    Stage.IN_DELIVERY,
    Stage.FAILED,
)
RETENTION_DAYS = 30


@dataclass(frozen=True)
class Job:
    job_id: str
    stage: Stage = Stage.NEED_PICK
    ship_method: str = SELF_DELIVERY
    remote_owner: bool = False  # chủ hàng gọi API (cần gửi remote)
    connection_enabled: bool = True
    cod_amount: Decimal = ZERO
    cash_collected: Decimal = ZERO
    picked_batches: tuple[tuple[str, Decimal], ...] = ()
    pending_action: str = ""
    fail_reason: str = ""
    delivered_on: date | None = None
    pii_purged: bool = False
    recipient: str = ""


_PICKABLE = frozenset({Stage.NEED_PICK, Stage.PICKED})
_CANCELLABLE = frozenset({Stage.NEED_PICK, Stage.PICKED, Stage.PENDING_SEND})


def _bad(msg: str) -> InvalidTransitionError:
    return InvalidTransitionError(msg)


def _need_connection(job: Job) -> None:
    if job.remote_owner and not job.connection_enabled:
        raise InventoryOpsError("kết nối chủ hàng đang tắt")


def pick_done(job: Job, picked: tuple[tuple[str, Decimal], ...]) -> Job:
    if job.stage not in _PICKABLE:
        raise _bad("không soạn lại được")
    if any(q <= 0 for _, q in picked):
        raise InventoryOpsError("số lượng lô soạn phải > 0")
    return replace(job, stage=Stage.PICKED, picked_batches=picked)


def ship(job: Job, remote: RemoteResult | None = None) -> Job:
    """Cần soạn|Đã soạn -> Đang giao. Chủ hàng API: kết quả remote quyết định bước tiếp."""
    if job.stage not in _PICKABLE:
        raise _bad("chỉ giao từ Cần soạn/Đã soạn")
    _need_connection(job)
    if not job.remote_owner:
        return replace(job, stage=Stage.IN_DELIVERY, pending_action="")
    if remote is None:
        raise InventoryOpsError("thiếu kết quả remote")
    if remote is RemoteResult.OK:
        return replace(job, stage=Stage.IN_DELIVERY, pending_action="")
    if remote is RemoteResult.TRANSIENT:
        return replace(job, stage=Stage.PENDING_SEND, pending_action="ship")
    raise InventoryOpsError("lỗi nghiệp vụ từ chủ hàng, giữ nguyên bước")


def resend(job: Job, remote: RemoteResult) -> Job:
    if job.stage is not Stage.PENDING_SEND or not job.pending_action:
        raise _bad("chỉ gửi lại khi Chờ gửi và có hành động treo")
    if remote is RemoteResult.OK:
        return replace(job, stage=Stage.IN_DELIVERY, pending_action="")
    if remote is RemoteResult.TRANSIENT:
        return job
    raise InventoryOpsError("lỗi nghiệp vụ từ chủ hàng khi gửi lại")


def delivered(job: Job, cash: Decimal, on: date, remote: RemoteResult = RemoteResult.OK) -> Job:
    if job.stage is Stage.PENDING_SEND:
        raise _bad("Bấm Gửi lại trước")
    if job.stage is not Stage.IN_DELIVERY:
        raise _bad("chỉ hoàn tất từ Đang giao")
    if cash < 0:
        raise InventoryOpsError("tiền thu không âm")
    if cash > 0 and job.ship_method != SELF_DELIVERY:
        raise InventoryOpsError("tiền mặt chỉ ghi với Tự giao")
    if remote is not RemoteResult.OK:
        raise InventoryOpsError("gửi chủ hàng lỗi, không đổi bước")
    return replace(job, stage=Stage.DONE, cash_collected=cash, delivered_on=on)


def delivery_failed(job: Job, reason: str) -> Job:
    if job.stage is Stage.PENDING_SEND:
        raise _bad("Bấm Gửi lại trước")
    if job.stage is not Stage.IN_DELIVERY:
        raise _bad("chỉ báo lỗi từ Đang giao")
    if not reason.strip():
        raise InventoryOpsError("cần lý do giao lỗi")
    return replace(job, stage=Stage.FAILED, fail_reason=reason.strip())


def cancel(job: Job) -> Job:
    if job.stage not in _CANCELLABLE:
        raise _bad("chỉ hủy khi Cần soạn/Đã soạn/Chờ gửi")
    return replace(job, stage=Stage.CANCELLED, pending_action="")


_SYNC: dict[str, Stage] = {
    "Đang đóng gói": Stage.NEED_PICK,
    "Đang giao": Stage.IN_DELIVERY,
    "Hoàn tất": Stage.DONE,
    "Hoàn hàng": Stage.FAILED,
    "Hủy": Stage.CANCELLED,
}


def sync_from_remote(job: Job | None, remote_stage: str, job_id: str) -> Job | None:
    """Đồng bộ từ chủ hàng. Chỉ TẠO job khi remote ở "Đang đóng gói"; Hủy chỉ khi còn hủy được."""
    target = _SYNC.get(remote_stage)
    if target is None:
        return job
    if job is None:
        return Job(job_id=job_id, remote_owner=True) if target is Stage.NEED_PICK else None
    if target is Stage.CANCELLED:
        return replace(job, stage=Stage.CANCELLED) if job.stage in _CANCELLABLE else job
    if target is Stage.NEED_PICK:
        return job
    return replace(job, stage=target, pending_action="")


def purge_due(job: Job, today: date, retention_days: int = RETENTION_DAYS) -> bool:
    """Xoá thông tin người nhận sau `retention_days` kể từ khi kết thúc."""
    return (
        job.stage in (Stage.DONE, Stage.FAILED, Stage.CANCELLED)
        and job.delivered_on is not None
        and not job.pii_purged
        and today - job.delivered_on >= timedelta(days=retention_days)
    )


def purge_pii(job: Job) -> Job:
    return replace(job, recipient="", pii_purged=True)


def expiry_band(expiry: date | None, today: date) -> str:
    """Đỏ < 6 tháng (180 ngày), vàng < 9 tháng (270 ngày), còn lại ok; không hạn = none."""
    if expiry is None:
        return "none"
    days = (expiry - today).days
    if days < 180:
        return "red"
    if days < 270:
        return "yellow"
    return "ok"
