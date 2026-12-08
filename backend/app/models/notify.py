"""
推送渠道模型
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey

from app.database import Base


class NotifyChannel(Base):
    """推送渠道"""

    __tablename__ = "notify_channels"

    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(50), nullable=False)
    name = Column(String(100), nullable=False)
    config = Column(Text, nullable=False)  # JSON 格式的配置
    is_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class AccountNotify(Base):
    """账号推送关联"""

    __tablename__ = "account_notify"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    channel_id = Column(Integer, ForeignKey("notify_channels.id"), nullable=False)
    notify_config = Column(Text, nullable=True)  # JSON 格式的账号专属配置
    is_enabled = Column(Boolean, default=True)


class NotifyProvider(Base):
    """系统设置里的发件配置覆盖值，不随应用备份导出。"""

    __tablename__ = "notify_providers"

    type = Column(String(50), primary_key=True)
    overrides = Column(Text, nullable=False)


class WeChatBinding(Base):
    """一次性绑定请求，只允许微信回调写入 OpenID。"""

    __tablename__ = "wechat_bindings"

    id = Column(String(48), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    app_id = Column(String(64), nullable=False)
    code = Column(String(16), unique=True, nullable=True)
    openid = Column(String(128), nullable=True)
    expires_at = Column(Integer, nullable=False, index=True)


class WeChatNotificationDetail(Base):
    """签到通知发出时的详情快照，不随重试更新。"""

    __tablename__ = "wechat_notification_details"

    id = Column(String(32), primary_key=True)
    payload = Column(Text, nullable=False)
    expires_at = Column(Integer, nullable=False, index=True)
