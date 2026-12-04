"""
签到统计 API
"""
from datetime import date, datetime, timedelta
from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, desc, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Account, Platform, SignLog
from app.schemas import ApiResponse
from app.services.sign_statistics import SIGN_DAY, SIGN_MONTH, SignAggregate, aggregate_sign_logs
from app.utils import format_quota, serialize_reward_totals

router = APIRouter(prefix="/statistics", tags=["统计"])
MAX_DAILY_DAYS = 90


def _date_bounds(start_date: str | None, end_date: str | None) -> tuple[datetime | None, datetime | None]:
    """将包含结束日的日期范围转换为左闭右开的时间范围。"""
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d") if start_date is not None else None
        end = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1) if end_date is not None else None
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail="日期无效，应为 YYYY-MM-DD") from exc
    if start is not None and end is not None and start >= end:
        raise HTTPException(status_code=400, detail="开始日期不能晚于结束日期")
    return start, end


@router.get("/overview", response_model=ApiResponse)
def get_overview(db: Session = Depends(get_db)):
    """获取统计概览"""
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_end = (month_start + timedelta(days=32)).replace(day=1)

    # 总账号数
    total_accounts, active_accounts = db.query(
        func.count(Account.id), func.count(case((Account.is_active.is_(True), 1)))
    ).one()

    counts_query = db.query(func.count(SignLog.id), func.count(case((SignLog.completed, 1))))
    # 今日签到
    today_total, today_success = counts_query.filter(SignLog.sign_time >= today, SignLog.sign_time < tomorrow).one()
    today_fail = today_total - today_success

    # 本月签到
    month_total, month_success = counts_query.filter(SignLog.sign_time >= month_start, SignLog.sign_time < month_end).one()

    # 一次按“是否在本月”分组，返回本月和累计奖励，不加载明细。
    rewards = aggregate_sign_logs(
        db,
        case((and_(SignLog.sign_time >= month_start, SignLog.sign_time < month_end), True), else_=False),
        SignLog.effective_status == "success",
    )
    month_rewards = rewards.get(True, SignAggregate())
    all_rewards = rewards.get(False, SignAggregate())
    all_rewards.merge(month_rewards)

    # 签到成功率
    all_logs, all_success = counts_query.one()
    success_rate = round(all_success / all_logs * 100, 1) if all_logs > 0 else 0

    return ApiResponse(
        success=True,
        data={
            "total_accounts": total_accounts,
            "active_accounts": active_accounts,
            "today_success": today_success,
            "today_fail": today_fail,
            "month_success": month_success,
            "month_total": month_total,
            "month_success_rate": round(month_success / month_total * 100, 1) if month_total > 0 else 0,
            "total_reward": all_rewards.reward,
            "total_reward_display": format_quota(all_rewards.reward),
            "month_reward": month_rewards.reward,
            "month_reward_display": format_quota(month_rewards.reward),
            "total_reward_totals": serialize_reward_totals(all_rewards.reward_totals),
            "month_reward_totals": serialize_reward_totals(month_rewards.reward_totals),
            "success_rate": success_rate,
        }
    )


@router.get("/daily", response_model=ApiResponse)
def get_daily_stats(
    days: int = Query(30, ge=7, le=MAX_DAILY_DAYS),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """获取每日签到统计（支持按日期范围或最近N天）"""
    start, end = _date_bounds(start_date, end_date)
    if start is None and end is None:
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = today + timedelta(days=1)
        start = end - timedelta(days=days)
    else:
        if start is None or end is None:
            raise HTTPException(status_code=400, detail="请同时填写开始日期和结束日期")
        if (end - start).days > MAX_DAILY_DAYS:
            raise HTTPException(status_code=400, detail=f"每日统计范围不能超过 {MAX_DAILY_DAYS} 天")

    daily_data = aggregate_sign_logs(db, SIGN_DAY, SignLog.sign_time >= start, SignLog.sign_time < end)
    result = []
    current = start
    while current < end:
        key = current.date().isoformat()
        data = daily_data.get(key, SignAggregate())
        result.append({
            "date": key,
            "success": data.success,
            "fail": data.total - data.success,
            "total": data.total,
            "reward": data.reward,
            "reward_display": format_quota(data.reward),
            "reward_totals": serialize_reward_totals(data.reward_totals),
        })
        current += timedelta(days=1)

    return ApiResponse(success=True, data=result)


@router.get("/monthly", response_model=ApiResponse)
def get_monthly_stats(
    months: int = Query(12, ge=3, le=24),
    db: Session = Depends(get_db)
):
    """获取月度签到统计"""
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (month_start + timedelta(days=32)).replace(day=1)
    periods = [month_start]
    for _ in range(months - 1):
        periods.append((periods[-1] - timedelta(days=1)).replace(day=1))

    monthly_data = aggregate_sign_logs(db, SIGN_MONTH, SignLog.sign_time >= periods[-1], SignLog.sign_time < end)
    result = []
    for period in reversed(periods):
        key = period.date().isoformat()[:7]
        data = monthly_data.get(key, SignAggregate())
        result.append({
            "month": key,
            "success": data.success,
            "fail": data.total - data.success,
            "total": data.total,
            "success_rate": round(data.success / data.total * 100, 1) if data.total else 0,
            "reward": data.reward,
            "reward_display": format_quota(data.reward),
            "reward_totals": serialize_reward_totals(data.reward_totals),
        })

    return ApiResponse(success=True, data=result)


@router.get("/accounts", response_model=ApiResponse)
def get_account_stats(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=5, le=100),
    sort_by: str = Query("success_count", enum=["streak_days", "success_count", "success_rate", "total_reward"]),
    db: Session = Depends(get_db)
):
    """获取各账号签到统计"""
    total = db.query(func.count(Account.id)).scalar() or 0
    offset = (page - 1) * size

    success_count_expr = func.coalesce(func.sum(case((SignLog.completed, 1), else_=0)), 0)
    total_signs_expr = func.count(SignLog.id)
    total_reward_expr = func.coalesce(func.sum(case((and_(SignLog.effective_status == "success", Platform.adapter_type == "new_api"), SignLog.reward_quota), else_=0)), 0)
    fail_count_expr = total_signs_expr - success_count_expr
    success_rate_expr = case(
        (total_signs_expr > 0, success_count_expr * 100.0 / total_signs_expr),
        else_=0.0
    )

    base_query = (
        db.query(
            Account.id.label("account_id"),
            Account.username,
            Account.is_active,
            Account.health_status,
            total_signs_expr.label("total_signs"),
            success_count_expr.label("success_count"),
            fail_count_expr.label("fail_count"),
            success_rate_expr.label("success_rate"),
            total_reward_expr.label("total_reward"),
        )
        .outerjoin(Platform, Platform.id == Account.platform_id)
        .outerjoin(SignLog, SignLog.account_id == Account.id)
        .group_by(Account.id)
    )

    if sort_by == "success_rate":
        sort_column = success_rate_expr
    elif sort_by == "total_reward":
        sort_column = total_reward_expr
    else:
        sort_column = success_count_expr

    if sort_by == "streak_days":
        rows = base_query.all()
    else:
        rows = (
            base_query
            .order_by(desc(sort_column), desc(success_count_expr), desc(success_rate_expr), desc(total_reward_expr), Account.id.asc())
            .offset(offset)
            .limit(size)
            .all()
        )

    row_account_ids = [row.account_id for row in rows]
    streaks = calculate_streaks(db, row_account_ids)
    if sort_by == "streak_days":
        rows.sort(
            key=lambda row: (
                streaks[row.account_id],
                row.success_count,
                round(float(row.success_rate or 0), 1),
                row.total_reward,
                -row.account_id,
            ),
            reverse=True,
        )
        rows = rows[offset:offset + size]
        row_account_ids = [row.account_id for row in rows]

    rewards = aggregate_sign_logs(
        db,
        SignLog.account_id,
        SignLog.account_id.in_(row_account_ids),
        SignLog.effective_status == "success",
    ) if row_account_ids else {}

    result = []
    for row in rows:
        result.append({
            "account_id": row.account_id,
            "username": row.username,
            "total_signs": int(row.total_signs or 0),
            "success_count": int(row.success_count or 0),
            "fail_count": int(row.fail_count or 0),
            "success_rate": round(float(row.success_rate or 0), 1),
            "total_reward": int(row.total_reward or 0),
            "total_reward_display": format_quota(int(row.total_reward or 0)),
            "reward_totals": serialize_reward_totals(rewards[row.account_id].reward_totals) if row.account_id in rewards else {},
            "streak_days": streaks.get(row.account_id, 0),
            "is_active": row.is_active,
            "health_status": row.health_status
        })

    return ApiResponse(success=True, data={
        "items": result,
        "total": total,
        "page": page,
        "size": size
    })


def _calculate_streak_from_dates(signed_dates: set) -> int:
    streak = 0
    today = datetime.now().date()
    current_date = today

    while current_date in signed_dates or (current_date == today and today not in signed_dates):
        if current_date in signed_dates:
            streak += 1
        elif current_date != today:
            break
        current_date -= timedelta(days=1)

    return streak


def calculate_streaks(db: Session, account_ids: list[int]) -> dict[int, int]:
    """批量计算账号连续签到天数。"""
    if not account_ids:
        return {}

    rows = (
        db.query(SignLog.account_id, SIGN_DAY)
        .filter(
            SignLog.account_id.in_(account_ids),
            SignLog.completed,
            SignLog.sign_time.isnot(None),
        )
        .group_by(SignLog.account_id, SIGN_DAY)
        .all()
    )

    signed_dates_by_account = {account_id: set() for account_id in account_ids}
    for account_id, sign_date in rows:
        signed_dates_by_account[account_id].add(date.fromisoformat(sign_date))

    return {
        account_id: _calculate_streak_from_dates(signed_dates)
        for account_id, signed_dates in signed_dates_by_account.items()
    }


def calculate_streak(db: Session, account_id: int) -> int:
    """计算账号连续签到天数"""
    return calculate_streaks(db, [account_id])[account_id]


@router.get("/export", response_model=ApiResponse)
def export_stats(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    format: Literal["json", "csv"] = "json",
    db: Session = Depends(get_db)
):
    """导出签到统计数据"""
    query = db.query(SignLog, Account).join(Account, Account.id == SignLog.account_id)

    start, end = _date_bounds(start_date, end_date)
    if start is not None:
        query = query.filter(SignLog.sign_time >= start)
    if end is not None:
        query = query.filter(SignLog.sign_time < end)

    logs = query.order_by(SignLog.sign_time.desc()).all()

    data = []
    status_labels = {"success": "成功", "already_signed": "已签到", "failed": "失败"}
    for log, account in logs:
        status = log.effective_status
        data.append({
            "date": log.sign_time.strftime("%Y-%m-%d %H:%M:%S"),
            "account": account.username,
            "success": status_labels[status],
            "message": log.message,
            "reward": (log.reward_display or format_quota(log.reward_quota or 0)) if status == "success" else "-"
        })

    if format == "csv":
        import io
        import csv
        from fastapi.responses import StreamingResponse

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["日期", "账号", "状态", "消息", "奖励"])
        for row in data:
            writer.writerow([row["date"], row["account"], row["success"], row["message"], row["reward"]])

        output.seek(0)
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode('utf-8-sig')),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=sign_stats_{datetime.now().strftime('%Y%m%d')}.csv"}
        )

    return ApiResponse(success=True, data=data)
