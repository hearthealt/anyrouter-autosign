"""Short WeChat previews can link to authenticated notification snapshots."""
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.notify import WeChatNotificationDetail

logger = logging.getLogger(__name__)
DETAIL_PATH = "/notify/wechat/details/"
DETAIL_RETENTION_SECONDS = 30 * 24 * 60 * 60
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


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
    content: str
    sent_at: datetime = field(default_factory=datetime.now)
    summary: WeChatSignSummary | None = None
    account_results: list[dict] = field(default_factory=list)
    kind: Literal["generic", "health", "test"] = "generic"
    _detail_id: str | None = field(init=False, default=None)

    def _detail_payload(self) -> dict:
        accounts = []
        for result in self.account_results:
            status = "already_signed" if result["already_signed"] else "success" if result["success"] else "failed"
            accounts.append({
                "name": result["username"],
                "status": status,
                "message": result["message"],
            })
        return {
            "title": self.title,
            "sent_at": self.sent_at.isoformat(timespec="seconds"),
            "summary": asdict(self.summary) if self.summary else None,
            "accounts": accounts,
            "content": self.content if self.summary is None else "",
        }

    def detail_url(self, db: Session, origin: str) -> str:
        if not origin:
            return ""
        if self._detail_id is None:
            identifier = uuid4().hex
            now = int(time.time())
            try:
                db.execute(delete(WeChatNotificationDetail).where(WeChatNotificationDetail.expires_at <= now))
                db.add(WeChatNotificationDetail(
                    id=identifier,
                    payload=json.dumps(self._detail_payload(), ensure_ascii=False),
                    expires_at=now + DETAIL_RETENTION_SECONDS,
                ))
                db.commit()
            except SQLAlchemyError:
                db.rollback()
                logger.warning("保存微信公众号通知详情失败，本次只发送摘要")
                return ""
            self._detail_id = identifier
        return f"{origin}{DETAIL_PATH}{self._detail_id}"
