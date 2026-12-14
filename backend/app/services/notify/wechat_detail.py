"""Short WeChat previews can link to an expiring read-only snapshot."""
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from hashlib import sha256
from ipaddress import ip_address
from secrets import token_urlsafe
from typing import Any, Literal
from urllib.parse import urlsplit

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.notify import WeChatNotificationDetail

logger = logging.getLogger(__name__)
DETAIL_VIEW_PATH = "/notify/wechat/view"
DETAIL_LINK_TTL_SECONDS = 7 * 24 * 60 * 60
DETAIL_LINK_TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
REWARD_AMOUNT = re.compile(r"[$¥￥]?[0-9]{1,12}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?")


def normalize_detail_origin(value: str) -> str:
    """Use an explicitly configured HTTPS origin, not the callback or request Host."""
    if len(value) > 256 or any(ch.isspace() or ord(ch) < 32 or ch in "?#\\" for ch in value):
        return ""
    try:
        url = urlsplit(value)
        host, port = url.hostname, url.port
        if (url.scheme != "https" or not host or url.username is not None
                or url.path not in ("", "/") or port == 0):
            return ""
    except ValueError:
        return ""

    try:
        address = ip_address(host)
    except ValueError:
        labels = host.split(".")
        if (len(labels) < 2 or labels[-1] in ("localhost", "local", "internal")
                or labels[-1].isdigit() or not all(DNS_LABEL.fullmatch(part) for part in labels)):
            return ""
    else:
        if not address.is_global or address.is_multicast:
            return ""
    authority = f"[{host}]" if ":" in host else host
    return f"https://{authority}" if port in (None, 443) else f"https://{authority}:{port}"


def _shared_record_id(token: str) -> str:
    # The prefix separates shared rows from the 32-hex IDs of old, login-only links.
    # Store a digest in the existing column, not the bearer token from the URL.
    return "s" + sha256(token.encode("ascii")).hexdigest()[:31]


def load_shared_detail(db: Session, token: str) -> dict | None:
    if not DETAIL_LINK_TOKEN.fullmatch(token):
        return None
    detail = db.get(WeChatNotificationDetail, _shared_record_id(token))
    if detail is None or detail.expires_at <= int(time.time()):
        return None
    return json.loads(detail.payload)


def _failure_hint(message: str) -> str:
    text = message.casefold()
    for terms, hint in (
        (("超时", "timeout", "timed out"), "上游请求超时。"),
        (("凭证", "未登录", "登录失效", "unauthorized"), "账号凭证异常。"),
        (("连接失败", "connection refused", "failed to connect"), "无法连接上游服务。"),
    ):
        if any(term in text for term in terms):
            return hint
    return ""


@dataclass(frozen=True)
class WeChatSignSummary:
    total: int
    success: int
    already_signed: int
    failed: int
    reward: str


@dataclass
class WeChatNotice:
    title: str
    sent_at: datetime = field(default_factory=datetime.now)
    summary: WeChatSignSummary | None = None
    account_results: list[dict] = field(default_factory=list)
    kind: Literal["generic", "health", "test"] = "generic"
    show_real_names: bool = False
    subtitle: str = ""
    header_text: str = ""
    footer_text: str = ""
    suggestion: str = ""
    facts: list[dict[str, Any]] = field(default_factory=list)
    show_platform: bool = True
    show_reward: bool = True
    show_balance: bool = True
    show_failure_reason: bool = True
    show_only_failed: bool = False
    max_accounts: int = 100
    _detail_token: str | None = field(init=False, default=None, repr=False)

    def _shared_payload(self) -> dict:
        if not self.show_real_names:
            # 默认脱敏模式：不把真实账号名和原始上游报错写入公开只读快照。
            accounts = []
            account_label = "演示账号" if self.kind == "test" else "账号"
            for index, result in enumerate(self.account_results, 1):
                status = "already_signed" if result["already_signed"] else "success" if result["success"] else "failed"
                message = ""
                if status == "failed":
                    message = _failure_hint(result.get("message") or "")
                    if message and self.kind == "test":
                        message = f"模拟失败：{message}"
                elif status == "success":
                    amount = result.get("reward_display") or ""
                    if result.get("reward_quota", 0) > 0 and len(amount) <= 20 and REWARD_AMOUNT.fullmatch(amount):
                        message = f"+{amount}"
                accounts.append({
                    "name": f"{account_label} {index:02d}",
                    "status": status,
                    "message": message,
                })
            health = self.kind == "health"
            return {
                "title": "账号凭证异常" if health else self.title,
                "sent_at": self.sent_at.isoformat(timespec="seconds"),
                "summary": asdict(self.summary) if self.summary else None,
                "accounts": accounts,
                "content": "请检查账号凭证后重试。" if health else "",
            }

        # 用户在通知模板中显式启用展示真实明细
        accounts = []
        omitted = 0
        filtered_rows = []
        for index, result in enumerate(self.account_results, 1):
            status = "already_signed" if result.get("already_signed") else "success" if result.get("success") else "failed"
            if self.show_only_failed and status != "failed":
                continue
            filtered_rows.append((index, status, result))
        filtered_rows.sort(key=lambda pair: {"failed": 0, "success": 1, "already_signed": 2}.get(pair[1], 3))
        if len(filtered_rows) > self.max_accounts:
            omitted = len(filtered_rows) - self.max_accounts
            filtered_rows = filtered_rows[:self.max_accounts]

        for index, status, result in filtered_rows:
            name = str(result.get("username") or f"账号 {index:02d}").strip()
            message = ""
            if status == "failed" and self.show_failure_reason:
                message = str(result.get("message") or "").strip()[:300]
            elif status == "success" and self.show_reward:
                amount = str(result.get("reward_display") or "").strip()
                if result.get("reward_quota", 0) > 0 and amount:
                    message = amount if amount.startswith(("+", "-")) else f"+{amount}"
            item: dict[str, Any] = {
                "name": name,
                "status": status,
                "message": message,
            }
            if self.show_platform and result.get("platform_name"):
                item["platform"] = str(result["platform_name"]).strip()[:60]
            if self.show_balance and result.get("balance_display"):
                item["balance"] = str(result["balance_display"]).strip()[:40]
            if result.get("retry_count"):
                item["retry_count"] = int(result["retry_count"])
            accounts.append(item)

        payload: dict[str, Any] = {
            "title": self.title,
            "sent_at": self.sent_at.isoformat(timespec="seconds"),
            "summary": asdict(self.summary) if self.summary else None,
            "accounts": accounts,
            "content": self.header_text,
        }
        if self.subtitle:
            payload["subtitle"] = self.subtitle
        if self.facts:
            payload["facts"] = self.facts
        if self.suggestion:
            payload["suggestion"] = self.suggestion
        if self.footer_text:
            payload["footer"] = self.footer_text
        if omitted:
            payload["omitted_accounts"] = omitted
        return payload

    def detail_url(self, db: Session, origin: str) -> str:
        if not origin or (self.summary is None and self.kind != "health"):
            return ""
        if self._detail_token is None:
            token = token_urlsafe(24)
            now = int(time.time())
            try:
                db.execute(delete(WeChatNotificationDetail).where(WeChatNotificationDetail.expires_at <= now))
                db.add(WeChatNotificationDetail(
                    id=_shared_record_id(token),
                    payload=json.dumps(self._shared_payload(), ensure_ascii=False),
                    expires_at=now + DETAIL_LINK_TTL_SECONDS,
                ))
                db.commit()
            except SQLAlchemyError:
                db.rollback()
                logger.warning("保存微信公众号通知详情失败，本次只发送摘要")
                return ""
            self._detail_token = token
        return f"{origin}/api/v1{DETAIL_VIEW_PATH}/{self._detail_token}"
