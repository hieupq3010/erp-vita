"""Token bucket thuần (số nguyên, không float) cho webhook guest: trạng thái chỉ là (units, ts_ms).

Đơn vị: 1 token = SCALE đơn vị; nạp lại `rate_per_min` đơn vị mỗi mili-giây (đúng `rate_per_min` token/phút
mà không làm tròn). Hàm không I/O: nơi lưu (Redis/bộ nhớ) và đồng hồ do tầng services cấp.
"""

from __future__ import annotations

from dataclasses import dataclass

from vita_erp.vita_core.errors import InvalidArgumentError

SCALE = 60_000


@dataclass(frozen=True)
class BucketConfig:
    rate_per_min: int  # token nạp lại mỗi phút (tốc độ bền vững)
    burst: int  # số token tối đa tích được (đỉnh cho phép)

    def __post_init__(self) -> None:
        if self.rate_per_min <= 0 or self.burst <= 0:
            raise InvalidArgumentError("rate_per_min và burst phải dương")

    @property
    def capacity(self) -> int:
        return self.burst * SCALE

    @property
    def ttl_seconds(self) -> int:
        """Thời gian để bucket cạn đầy lại + biên an toàn: quá mốc này có thể bỏ trạng thái."""
        full_after = -(-self.burst * 60 // self.rate_per_min)
        return full_after + 60


@dataclass(frozen=True)
class BucketState:
    units: int
    ts_ms: int


@dataclass(frozen=True)
class BucketDecision:
    allowed: bool
    state: BucketState
    retry_after: int  # giây (>= 1 khi bị chặn, 0 khi được phép)
    remaining: int  # token nguyên còn lại sau quyết định


def take(
    cfg: BucketConfig, state: BucketState | None, now_ms: int, cost: int = 1
) -> BucketDecision:
    """Lấy `cost` token. Đồng hồ lùi (now < ts) coi như không có thời gian trôi, không nạp thêm."""
    if cost <= 0 or cost > cfg.burst:
        raise InvalidArgumentError("cost phải trong 1..burst")
    cur = state if state is not None else BucketState(cfg.capacity, now_ms)
    elapsed = max(0, now_ms - cur.ts_ms)
    units = min(cfg.capacity, cur.units + elapsed * cfg.rate_per_min)
    ts = max(cur.ts_ms, now_ms)
    need = cost * SCALE
    if units >= need:
        left = units - need
        return BucketDecision(True, BucketState(left, ts), 0, left // SCALE)
    wait_ms = -(-(need - units) // cfg.rate_per_min)
    return BucketDecision(
        False, BucketState(units, ts), max(1, -(-wait_ms // 1000)), units // SCALE
    )
