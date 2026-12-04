"""
账号模型
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship, synonym

from app.database import Base


class Account(Base):
    """AnyRouter 账号"""

    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True, index=True)
    # 旧版 New API 凭证。通用 HTTP 平台可以不使用这些字段。
    session_cookie = Column(Text, nullable=True)
    login_username = Column(String(255), nullable=True)
    login_password = Column(Text, nullable=True)
    anyrouter_user_id = Column(Integer, nullable=True)
    anrouter_user_id = synonym("anyrouter_user_id")

    # 通用平台账号标识与认证数据。auth_data 存储 JSON 文本，API 不回传明文。
    external_user_id = Column(String(255), nullable=True)
    # New API 用户选择的方式；none 表示账号密码 / 手填 Session Cookie。
    credential_method = Column(String(30), nullable=True)
    auth_type = Column(String(30), nullable=True)
    auth_data = Column(Text, nullable=True)
    username = Column(String(100), nullable=True)
    display_name = Column(String(100), nullable=True)
    note = Column(String(255), nullable=True)
    proxy_mode = Column(String(20), default="direct")  # direct, custom
    proxy_url = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 健康状态
    health_status = Column(String(20), default="unknown")  # healthy, unhealthy, unknown
    health_message = Column(String(255), nullable=True)
    last_health_check = Column(DateTime, nullable=True)

    # 平台
    platform_id = Column(Integer, ForeignKey("platforms.id"), nullable=True)
    platform = relationship("Platform", back_populates="accounts")

    # 分组
    group_id = Column(Integer, ForeignKey("account_groups.id"), nullable=True)
    group = relationship("AccountGroup", back_populates="accounts")

    # 配额缓存 (在签到、健康检查、刷新信息时更新)
    cached_quota = Column(Integer, default=0)
    cached_used_quota = Column(Integer, default=0)
    cached_request_count = Column(Integer, default=0)
    cached_user_group = Column(String(50), nullable=True)  # 用户组
    cached_aff_code = Column(String(50), nullable=True)    # 推广码
    cached_aff_count = Column(Integer, default=0)          # 推广人数
    cached_aff_history_quota = Column(Integer, default=0)  # 推广所得
    quota_updated_at = Column(DateTime, nullable=True)

    # 关联 tokens
    tokens = relationship("ApiToken", back_populates="account", cascade="all, delete-orphan")
