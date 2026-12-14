"""
钉钉机器人推送服务
"""
import hmac
import hashlib
import base64
import time
import urllib.parse
import requests
import logging
from typing import Dict, Any

from .base import NotifyBase, NotifyFactory
from .renderer import NotificationMessage, render_markdown

logger = logging.getLogger(__name__)


@NotifyFactory.register("dingtalk")
class DingTalkNotify(NotifyBase):
    """钉钉机器人推送"""

    def _get_sign(self) -> str:
        """生成签名"""
        secret = self.config.get("secret", "")
        if not secret:
            return ""

        timestamp = str(round(time.time() * 1000))
        secret_enc = secret.encode('utf-8')
        string_to_sign = f'{timestamp}\n{secret}'
        string_to_sign_enc = string_to_sign.encode('utf-8')
        hmac_code = hmac.new(secret_enc, string_to_sign_enc, digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))

        return f"&timestamp={timestamp}&sign={sign}"

    def _send_markdown(self, title: str, markdown_text: str, account_config: Dict[str, Any] = None) -> bool:
        try:
            webhook = self.config.get("webhook_url") or self.config.get("webhook")
            if not webhook:
                logger.error("钉钉 webhook 未配置")
                return False

            url = webhook + self._get_sign()

            data: dict[str, Any] = {
                "msgtype": "markdown",
                "markdown": {
                    "title": title,
                    "text": markdown_text,
                }
            }

            if account_config and account_config.get("at_mobiles"):
                data["at"] = {
                    "atMobiles": account_config["at_mobiles"],
                    "isAtAll": False
                }

            response = requests.post(url, json=data, timeout=10)
            result = response.json()

            if result.get("errcode") == 0:
                logger.info("钉钉推送成功")
                return True

            logger.error(f"钉钉推送失败: {result.get('errmsg')}")
            return False

        except Exception as e:
            logger.error(f"钉钉推送异常: {e}")
            return False

    def send_message(self, message: NotificationMessage, account_config: Dict[str, Any] = None) -> bool:
        return self._send_markdown(
            message.title,
            render_markdown(message, flavor="dingtalk"),
            account_config,
        )

    def send(self, title: str, content: str, account_config: Dict[str, Any] = None) -> bool:
        return self._send_markdown(title, f"## {title}\n\n{content}", account_config)

    def test(self) -> bool:
        from .templates import build_test_notification

        message, _ = build_test_notification(None, channel_name="钉钉机器人", channel_type="dingtalk")
        return self.send_message(message)
