"""签到统计的数据库聚合，避免把历史签到明细搬到 Python。"""
from dataclasses import dataclass, field

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models import Account, Platform, SignLog
from app.utils import add_reward_total

# SQLite 的 DateTime 是 ISO 文本；用日期前缀保留午夜前最后一微秒，
# 避免 date()/strftime() 解析小数秒时把这类记录四舍五入到下一天。
SIGN_DAY = func.substr(SignLog.sign_time, 1, 10)
SIGN_MONTH = func.substr(SignLog.sign_time, 1, 7)


@dataclass
class SignAggregate:
    total: int = 0
    success: int = 0
    reward: int = 0  # 旧版数值字段仅使用 New API quota
    reward_totals: dict[str, float] = field(default_factory=dict)

    def merge(self, other: "SignAggregate") -> None:
        self.total += other.total
        self.success += other.success
        self.reward += other.reward
        for unit, amount in other.reward_totals.items():
            self.reward_totals[unit] = self.reward_totals.get(unit, 0.0) + amount


def aggregate_sign_logs(db: Session, bucket, *filters) -> dict:
    """按日期、月份或账号分组，同时保留不同平台的奖励单位。"""
    reward = case((SignLog.effective_status == "success", SignLog.reward_quota))
    rows = (
        db.query(
            bucket.label("bucket"),
            Platform.adapter_type,
            SignLog.reward_unit,
            func.count(SignLog.id),
            func.count(case((SignLog.completed, 1))),
            func.sum(reward),
            func.count(func.nullif(reward, 0)),
        )
        .select_from(SignLog)
        .join(Account, Account.id == SignLog.account_id)
        .outerjoin(Platform, Platform.id == Account.platform_id)
        .filter(*filters)
        .group_by(bucket, Platform.adapter_type, SignLog.reward_unit)
        .all()
    )

    aggregates = {}
    for key, adapter_type, unit, total, success, amount, nonzero_rewards in rows:
        if key not in aggregates:
            aggregates[key] = SignAggregate()
        data = aggregates[key]
        data.total += total
        data.success += success
        if adapter_type == "new_api":
            data.reward += amount or 0
        if nonzero_rewards:
            # 有实际奖励但正负相抵时，仍保留该单位的 0 值。
            add_reward_total(data.reward_totals, amount, unit, adapter_type=adapter_type, include_zero=True)
    return aggregates
