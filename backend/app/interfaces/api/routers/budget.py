"""预算路由：GET/PUT /budget（金额整数分，阈值用 0~1 小数）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.domain.entities import Budget
from app.domain.errors import NotFoundError
from app.interfaces.api.deps import Container, get_container
from app.interfaces.api.schemas import BudgetRead, BudgetUpsertRequest, budget_to_read

router = APIRouter(prefix="/budget", tags=["预算"])

_PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("", response_model=BudgetRead, summary="读取预算与阈值（未设置返回 configured=false）")
def get_budget(
    month: str | None = Query(default=None, pattern=_PERIOD_PATTERN, description="YYYY-MM，默认当月"),
    container: Container = Depends(get_container),
) -> BudgetRead:
    period = month or container.current_period()
    try:
        budget = container.budgets.get(period)
    except NotFoundError:
        # 无论是否显式传入 month，未设置预算都统一返回「未设置」状态（N02）
        return BudgetRead(
            month=period,
            amount=None,
            warn_threshold=round(container.settings.warn_bps / 10000, 4),
            alert_threshold=round(container.settings.alert_bps / 10000, 4),
            configured=False,
        )
    return budget_to_read(budget)


@router.put("", response_model=BudgetRead, summary="保存预算与双阈值（warn < alert）")
def upsert_budget(
    payload: BudgetUpsertRequest,
    container: Container = Depends(get_container),
) -> BudgetRead:
    period = payload.month or container.current_period()
    saved = container.budgets.upsert(
        period=period,
        amount_cents=payload.amount,
        warn_threshold=payload.warn_threshold,
        alert_threshold=payload.alert_threshold,
    )
    return budget_to_read(saved)
