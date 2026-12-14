"""
PushPlus 推送服务
"""
import requests
import logging
from typing import Dict, Any

from .base import NotifyBase, NotifyFactory
from .renderer import NotificationMessage, render_html

logger = logging.getLogger(__name__)


def _infer_level(title: str):
    if any(word in title for word in ("失败", "异常", "告警", "错误")):
        return "danger"
    if "测试" in title:
        return "info"
    return "success"


@NotifyFactory.register("pushplus")
class PushPlusNotify(NotifyBase):
    """PushPlus 推送"""

    API_URL = "http://www.pushplus.plus/send"

    def _send_html(self, title: str, html_content: str) -> bool:
        try:
            data = {
                "token": self.config.get("token"),
                "title": title,
                "content": html_content,
                "template": "html"
            }

            topic = self.config.get("topic")
            if topic:
                data["topic"] = topic

            response = requests.post(self.API_URL, json=data, timeout=10)
            result = response.json()

            if result.get("code") == 200:
                logger.info("PushPlus 推送成功")
                return True
            else:
                logger.error(f"PushPlus 推送失败: {result.get('msg')}")
                return False

        except Exception as e:
            logger.error(f"PushPlus 推送异常: {e}")
            return False

    def send_message(self, message: NotificationMessage, account_config: Dict[str, Any] = None) -> bool:
        return self._send_html(message.title, render_html(message))

    def send(self, title: str, content: str, account_config: Dict[str, Any] = None) -> bool:
        message = NotificationMessage(
            kind="sign",
            level=_infer_level(title),
            title=title,
            header_text=content,
            footer_text="AnyRouter 自动推送",
        )
        return self.send_message(message, account_config)

    def test(self) -> bool:
        from .templates import build_test_notification

        message, _ = build_test_notification(None, channel_name="PushPlus", channel_type="pushplus")
        return self.send_message(message)
