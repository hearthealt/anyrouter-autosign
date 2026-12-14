"""
企业微信推送服务（支持群机器人 Webhook 与自建应用 API）
"""
import requests
import logging
from typing import Dict, Any, Optional

from .base import NotifyBase, NotifyFactory
from .renderer import NotificationMessage, render_markdown

logger = logging.getLogger(__name__)


@NotifyFactory.register("wechat_work")
class WeChatWorkNotify(NotifyBase):
    """企业微信推送"""

    TOKEN_URL = "https://qyapi.weixin.qq.com/cgi-bin/gettoken"
    MESSAGE_URL = "https://qyapi.weixin.qq.com/cgi-bin/message/send"

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.access_token: Optional[str] = None

    def _get_access_token(self) -> bool:
        """获取访问令牌"""
        try:
            params = {
                "corpid": self.config.get("corp_id"),
                "corpsecret": self.config.get("corp_secret")
            }

            response = requests.get(self.TOKEN_URL, params=params, timeout=10)
            result = response.json()

            if result.get("errcode") == 0:
                self.access_token = result["access_token"]
                return True
            else:
                logger.error(f"获取企业微信令牌失败: {result.get('errmsg')}")
                return False

        except Exception as e:
            logger.error(f"获取企业微信令牌异常: {e}")
            return False

    def _send_webhook(self, markdown_text: str) -> bool:
        webhook = self.config.get("webhook_url") or self.config.get("webhook")
        if not webhook:
            return False
        try:
            data = {
                "msgtype": "markdown",
                "markdown": {
                    "content": markdown_text
                }
            }
            response = requests.post(webhook, json=data, timeout=10)
            result = response.json()
            if result.get("errcode") == 0:
                logger.info("企业微信机器人推送成功")
                return True
            logger.error(f"企业微信机器人推送失败: {result.get('errmsg')}")
            return False
        except Exception as e:
            logger.error(f"企业微信机器人推送异常: {e}")
            return False

    def _send_app(self, markdown_text: str, *, msgtype: str = "markdown", account_config: Dict[str, Any] = None) -> bool:
        if not self.access_token and not self._get_access_token():
            return False

        try:
            user_id = "@all"
            if account_config and account_config.get("user_id"):
                user_id = account_config["user_id"]

            data = {
                "touser": user_id,
                "msgtype": msgtype,
                "agentid": int(self.config.get("agent_id", 0)),
                msgtype: {
                    "content": markdown_text
                }
            }

            url = f"{self.MESSAGE_URL}?access_token={self.access_token}"
            response = requests.post(url, json=data, timeout=10)
            result = response.json()

            if result.get("errcode") == 0:
                logger.info("企业微信推送成功")
                return True

            logger.error(f"企业微信推送失败: {result.get('errmsg')}")
            return False

        except Exception as e:
            logger.error(f"企业微信推送异常: {e}")
            return False

    def send_message(self, message: NotificationMessage, account_config: Dict[str, Any] = None) -> bool:
        markdown_text = render_markdown(message, flavor="wechat_work")
        if self.config.get("webhook_url") or self.config.get("webhook"):
            return self._send_webhook(markdown_text)
        return self._send_app(markdown_text, msgtype="markdown", account_config=account_config)

    def send(self, title: str, content: str, account_config: Dict[str, Any] = None) -> bool:
        if self.config.get("webhook_url") or self.config.get("webhook"):
            return self._send_webhook(f"### {title}\n\n{content}")
        return self._send_app(f"{title}\n\n{content}", msgtype="text", account_config=account_config)

    def test(self) -> bool:
        from .templates import build_test_notification

        message, _ = build_test_notification(None, channel_name="企业微信", channel_type="wechat_work")
        return self.send_message(message)
