"""Module Registry thuần: trạng thái bật/tắt hiệu lực (có phụ thuộc cứng)."""

from __future__ import annotations

from collections.abc import Mapping

from .errors import CoreModuleLockedError, ModuleDisabledError, UnknownModuleError, VitaError

from .parity_registry import PARITY_HARD_DEPS, PARITY_KEYS

CORE_MODULES: tuple[str, ...] = (
    "mod_core",
    "mod_approvals",
    "mod_purchase",
    "mod_sales",
    "mod_contracts",
    "mod_inventory",
    "mod_accounting",
    "mod_retail",
    "mod_hrm",
    "mod_tender_moq",
)
# 12 module parity đứng sau lõi: phụ thuộc cứng của chúng chỉ trỏ tới module lõi đứng trước.
ALL_MODULES: tuple[str, ...] = (*CORE_MODULES, *PARITY_KEYS)
ALWAYS_ON: frozenset[str] = frozenset({"mod_core"})
# Phụ thuộc CỨNG (không có fallback). Phụ thuộc mềm (vd approvals) đi qua Port + fallback.
HARD_DEPS: Mapping[str, frozenset[str]] = {
    "mod_retail": frozenset({"mod_inventory"}),
    "mod_tender_moq": frozenset({"mod_inventory"}),
    **PARITY_HARD_DEPS,
}


def effective_state(requested: Mapping[str, bool]) -> dict[str, bool]:
    """Module bật hiệu lực khi được yêu cầu bật VÀ mọi phụ thuộc cứng cũng bật hiệu lực."""
    state: dict[str, bool] = {}
    for m in ALL_MODULES:  # HARD_DEPS chỉ trỏ tới module đứng trước -> một lượt là đủ
        wanted = True if m in ALWAYS_ON else bool(requested.get(m, False))
        state[m] = wanted and all(state.get(d, False) for d in HARD_DEPS.get(m, frozenset()))
    return state


def validate_toggle(requested: Mapping[str, bool], module: str, enable: bool) -> None:
    if module not in ALL_MODULES:
        raise UnknownModuleError(f"unknown module {module}")
    if module in ALWAYS_ON and not enable:
        raise CoreModuleLockedError("mod_core cannot be disabled")
    eff = effective_state(requested)
    if enable:
        missing = [d for d in HARD_DEPS.get(module, frozenset()) if not eff[d]]
        if missing:
            raise VitaError(f"enable {', '.join(sorted(missing))} first")
    else:
        dependents = [m for m, ds in HARD_DEPS.items() if module in ds and eff[m]]
        if dependents:
            raise VitaError(f"disable {', '.join(sorted(dependents))} first")


def require_enabled(requested: Mapping[str, bool], module: str) -> None:
    if not effective_state(requested).get(module, False):
        raise ModuleDisabledError(f"{module} is disabled")
