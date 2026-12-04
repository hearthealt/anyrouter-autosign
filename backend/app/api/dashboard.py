"""
仪表盘 API
"""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import and_, case, func, literal

from app.database import get_db
from app.models import Account, SignLog
from app.schemas import ApiResponse, DashboardResponse, RecentSign, DailyTrend
from app.services.sign_statistics import SIGN_DAY, SignAggregate, aggregate_sign_logs
from app.utils import format_quota, serialize_reward_totals

router = APIRouter(tags=["仪表盘"])


@router.get("/dashboard", response_model=ApiResponse)
def get_dashboard(db: Session = Depends(get_db)):
    """获取仪表盘数据"""
    # 账号状态和缓存额度一次汇总，只统计启用账号的额度。
    active = Account.is_active.is_(True)
    account_stats = db.query(
        func.count(Account.id).label("total"),
        func.count(case((active, 1))).label("active"),
        func.count(case((and_(active, Account.health_status == "unhealthy"), 1))).label("unhealthy"),
        func.count(case((Account.is_active.is_(False), 1))).label("disabled"),
        func.sum(case((active, Account.cached_quota))).label("quota"),
        func.sum(case((active, Account.cached_used_quota))).label("used_quota"),
        func.sum(case((active, Account.cached_request_count))).label("requests"),
    ).one()

    # 今日签到统计
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    counts_query = db.query(func.count(SignLog.id), func.count(case((SignLog.completed, 1))))
    today_sign_count, today_sign_success = counts_query.filter(
        SignLog.sign_time >= today,
        SignLog.sign_time < today + timedelta(days=1),
    ).one()

    # 本月奖励统计
    month_start = today.replace(day=1)
    month_end = (month_start + timedelta(days=32)).replace(day=1)
    month = aggregate_sign_logs(
        db,
        literal(0),
        SignLog.sign_time >= month_start,
        SignLog.sign_time < month_end,
        SignLog.effective_status == "success",
    ).get(0, SignAggregate())

    # 总体成功率
    all_logs_count, all_success_count = counts_query.one()
    success_rate = round(all_success_count / all_logs_count * 100, 1) if all_logs_count > 0 else 0

    total_quota = account_stats.quota or 0
    total_used_quota = account_stats.used_quota or 0
    total_request_count = account_stats.requests or 0

    # 最近签到记录
    recent_logs = db.query(Account.username, SignLog.sign_time, SignLog.completed).select_from(SignLog).join(
        Account, Account.id == SignLog.account_id
    ).order_by(SignLog.sign_time.desc(), SignLog.id.desc()).limit(10).all()

    recent_signs = [
        RecentSign(
            username=username or "",
            sign_time=sign_time.strftime("%Y-%m-%d %H:%M:%S"),
            success=completed,
        )
        for username, sign_time, completed in recent_logs
    ]

    # 7天签到趋势
    daily_trend = []
    days = aggregate_sign_logs(
        db,
        SIGN_DAY,
        SignLog.sign_time >= today - timedelta(days=6),
        SignLog.sign_time < today + timedelta(days=1),
    )
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        data = days.get(day.date().isoformat(), SignAggregate())
        daily_trend.append(DailyTrend(
            date=day.strftime("%m-%d"),
            success=data.success,
            fail=data.total - data.success,
            reward=data.reward,
            reward_display=format_quota(data.reward),
            reward_totals=serialize_reward_totals(data.reward_totals),
        ))

    return ApiResponse(
        success=True,
        data=DashboardResponse(
            account_count=account_stats.total,
            active_account_count=account_stats.active,
            normal_account_count=account_stats.active - account_stats.unhealthy,
            unhealthy_account_count=account_stats.unhealthy,
            disabled_account_count=account_stats.disabled,
            today_sign_count=today_sign_count,
            today_sign_success=today_sign_success,
            total_quota=total_quota,
            total_used_quota=total_used_quota,
            total_quota_display=format_quota(total_quota),
            total_used_quota_display=format_quota(total_used_quota),
            total_request_count=total_request_count,
            month_reward=month.reward,
            month_reward_display=format_quota(month.reward),
            month_reward_totals=serialize_reward_totals(month.reward_totals),
            success_rate=success_rate,
            recent_signs=recent_signs,
            daily_trend=daily_trend
        )
    )
