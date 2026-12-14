"""
飞书机器人推送服务
"""
import hmac
import hashlib
import base64
import time
import requests
import logging
from typing import Dict, Any

from .base import NotifyBase, NotifyFactory
from .renderer import NotificationMessage, render_feishu_card

logger = logging.getLogger(__name__)


def _infer_level(title: str):
    if any(word in title for word in ("失败", "异常", "告警", "错误")):
        return "danger"
    if "测试" in title:
        return "info"
    return "success"


@NotifyFactory.register("feishu")
class FeishuNotify(NotifyBase):
    """飞书机器人推送"""

    def _get_sign(self, timestamp: str) -> str:
        """生成签名
        飞书签名验证与钉钉、企业微信等不同
        key = timestamp + "\n" + secret
        message = ""（空字符串）
        """
        secret = self.config.get("secret", "")
        if not secret:
            return ""

        key = f'{timestamp}\n{secret}'
        hmac_code = hmac.new(key.encode("utf-8"), "".encode("utf-8"), digestmod=hashlib.sha256).digest()
        sign = base64.b64encode(hmac_code).decode('utf-8')
        return sign

    def _post_card(self, card: dict[str, Any]) -> bool:
        try:
            webhook = self.config.get("webhook_url") or self.config.get("webhook")
            if not webhook:
                logger.error("飞书 webhook 未配置")
                return False

            timestamp = str(int(time.time()))
            data: dict[str, Any] = {
                "msg_type": "interactive",
                "card": card,
            }

            secret = self.config.get("secret")
            if secret:
                data["timestamp"] = timestamp
                data["sign"] = self._get_sign(timestamp)

            response = requests.post(webhook, json=data, timeout=10)
            result = response.json()

            if result.get("code") == 0 or result.get("StatusCode") == 0:
                logger.info("飞书推送成功")
                return True

            logger.error(f"飞书推送失败: {result.get('msg')}")
            return False

        except Exception as e:
            logger.error(f"飞书推送异常: {e}")
            return False

    def send_message(self, message: NotificationMessage, account_config: Dict[str, Any] = None) -> bool:
        return self._post_card(render_feishu_card(message))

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

        message, _ = build_test_notification(None, channel_name="飞书机器人", channel_type="feishu")
        return self.send_message(message)
