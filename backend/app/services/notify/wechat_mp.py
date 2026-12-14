"""微信公众号推送服务。"""
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from .base import NotifyBase, NotifyFactory
from .wechat_api import WeChatAPIError, call_wechat
from .wechat_detail import WeChatNotice, WeChatSignSummary

logger = logging.getLogger(__name__)
# 为现有四字段模板保留短预览；签到明细在通知专页显示。
KEYWORD_LIMIT = 20


def _short_keyword(value: str) -> str:
    text = " ".join(value.split())
    return text if len(text) <= KEYWORD_LIMIT else text[:KEYWORD_LIMIT - 1].rstrip() + "…"


def _sign_result_keyword(summary: WeChatSignSummary, *, is_test: bool) -> str:
    prefix = "测试 · " if is_test else ""
    if summary.total > 0 and summary.already_signed == summary.total:
        return f"{prefix}全部已签到"

    completed = f"{summary.success + summary.already_signed}/{summary.total}"
    if summary.failed:
        # 大批量时先缩短标签，无法同时保留时优先显示完整失败数。
        results = (
            f"完成 {completed} · 失败 {summary.failed}",
            f"完{completed} 败{summary.failed}",
            f"失败 {summary.failed}",
            "有签到失败",
        )
    else:
        results = (f"完成 {completed}", f"完{completed}", "签到完成")
    return prefix + next(result for result in results if len(prefix) + len(result) <= KEYWORD_LIMIT)


def _sign_summary_keyword(summary: WeChatSignSummary, detail_url: str) -> str:
    reward = " ".join(summary.reward.split())
    info = "无新增奖励" if not reward or re.fullmatch(r"[$¥￥]?0(?:\.0+)?", reward) else f"奖励 {reward}"
    if len(info) > KEYWORD_LIMIT:
        return "奖励见详情" if detail_url else "奖励见签到日志"
    return info


@NotifyFactory.register("wechat_mp")
class WeChatMPNotify(NotifyBase):
    """微信公众号推送。"""

    @staticmethod
    def _build_template_data(notice: WeChatNotice, detail_url: str) -> dict[str, dict[str, str]]:
        if notice.summary:
            result = _sign_result_keyword(notice.summary, is_test=notice.kind == "test")
            info = _sign_summary_keyword(notice.summary, detail_url)
        elif notice.kind == "health":
            if notice.show_real_names:
                result = notice.title
                info = "点击查看详情" if detail_url else "请尽快核查处理"
            else:
                result = "凭证异常"
                info = "查看原因" if detail_url else "请检查账号凭证"
        else:
            result = notice.title.split(" - ", 1)[0]
            info = "点击查看详情" if detail_url else "AnyRouter 通知"
        values = (result, "AnyRouter", notice.sent_at.strftime("%Y-%m-%d %H:%M"), info)
        return {f"keyword{i}": {"value": _short_keyword(value)} for i, value in enumerate(values, 1)}

    def send_notice(self, notice: WeChatNotice, db: Session | None = None, *, openid: str | None = None) -> bool:
        openid = openid or self.config.get("openid")
        if not openid:
            logger.error("未提供 OpenID")
            return False

        detail_url = notice.detail_url(db, self.config.get("detail_origin", "")) if db is not None else ""
        payload = {
            "touser": openid,
            "template_id": self.config.get("template_id"),
            "data": self._build_template_data(notice, detail_url),
        }
        if detail_url:
            payload["url"] = detail_url
        try:
            result = call_wechat(self.config, "message/template/send", payload)
        except WeChatAPIError as exc:
            logger.error("微信公众号推送失败: %s", exc)
            return False

        if result.get("errcode") != 0:
            logger.error("微信未确认模板消息发送")
            return False
        logger.info("微信公众号推送成功")
        return True

    def send(self, title: str, content: str, account_config: dict[str, Any] | None = None) -> bool:
        return self.send_notice(WeChatNotice(title), openid=(account_config or {}).get("openid"))

    def test(self, db: Session | None = None) -> bool:
        rows = [
            (True, False, 0.20, ""),
            (True, False, 0.30, ""),
            (True, True, 0, ""),
            (False, False, 0, "上游请求超时。"),
            (True, False, 0.15, ""),
        ]
        notice = WeChatNotice(
            "签到推送测试（示例）", kind="test",
            summary=WeChatSignSummary(total=len(rows), success=3, already_signed=1, failed=1, reward="$0.65"),
            account_results=[
                {
                    "success": success,
                    "already_signed": already_signed,
                    "reward_quota": reward,
                    "reward_display": f"${reward:.2f}" if reward else "",
                    "message": message,
                }
                for success, already_signed, reward, message in rows
            ],
        )
        return self.send_notice(notice, db)
