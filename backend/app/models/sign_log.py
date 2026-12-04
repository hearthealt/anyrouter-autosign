"""
签到日志模型
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, BigInteger, ForeignKey, Index, case
from sqlalchemy.ext.hybrid import hybrid_property

from app.database import Base

SIGN_STATUSES = ("success", "already_signed", "failed")
COMPLETED_SIGN_STATUSES = ("success", "already_signed")


class SignLog(Base):
    """签到日志"""

    __tablename__ = "sign_logs"
    __table_args__ = (
        Index("ix_sign_logs_sign_time", "sign_time"),
        Index("ix_sign_logs_account_id_sign_time", "account_id", "sign_time"),
    )

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    sign_time = Column(DateTime, default=datetime.now)
    success = Column(Boolean, nullable=False)
    message = Column(Text, nullable=True)
    reward_quota = Column(BigInteger, default=0)
    reward_display = Column(String(100), nullable=True)
    # New API 奖励使用 quota；通用 HTTP 奖励使用平台配置的自定义单位。
    reward_unit = Column(String(50), nullable=True)
    retry_count = Column(Integer, default=0)  # 重试次数
    status = Column(Text, default="failed")  # success 成功有奖励 | already_signed 已签到 | failed 失败

    @hybrid_property
    def effective_status(self):
        if self.status in SIGN_STATUSES:
            return self.status
        return "success" if self.success else "failed"

    @effective_status.expression
    def effective_status(cls):
        return case(
            (cls.status.in_(SIGN_STATUSES), cls.status),
            (cls.success.is_(True), "success"),
            else_="failed",
        )

    @hybrid_property
    def completed(self):
        return self.effective_status in COMPLETED_SIGN_STATUSES

    @completed.expression
    def completed(cls):
        return cls.effective_status.in_(COMPLETED_SIGN_STATUSES)
