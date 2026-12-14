"""
邮箱 SMTP 推送服务
"""
import smtplib
import ssl
import logging
from email.header import Header
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from typing import Dict, Any

from .base import NotifyBase, NotifyFactory
from .renderer import NotificationMessage, render_html, render_plain_text

logger = logging.getLogger(__name__)


def _infer_level(title: str):
    if any(word in title for word in ("失败", "异常", "告警", "错误")):
        return "danger"
    if any(word in title for word in ("测试",)):
        return "info"
    return "success"


@NotifyFactory.register("email")
class EmailNotify(NotifyBase):
    """邮箱 SMTP 推送"""

    def _send_email(self, title: str, plain_text: str, html_content: str, account_config: Dict[str, Any] = None) -> bool:
        to_email = (account_config or {}).get("to_email") or self.config.get("to_email")
        if not to_email:
            logger.error("未提供收件人邮箱")
            return False

        try:
            smtp_host = self.config.get("smtp_host")
            smtp_port = int(self.config.get("smtp_port", 465))
            username = self.config.get("username")
            password = self.config.get("password")
            use_ssl = self.config.get("use_ssl", True)
            from_name = self.config.get("from_name", "AnyRouter")

            msg = MIMEMultipart("alternative")
            msg["Subject"] = str(Header(title, "utf-8"))
            msg["From"] = formataddr((str(Header(from_name, "utf-8")), username))
            msg["To"] = to_email

            msg.attach(MIMEText(plain_text, "plain", "utf-8"))
            msg.attach(MIMEText(html_content, "html", "utf-8"))

            tls = {"context": ssl.create_default_context()} if self.config.get("verify_tls") else {}
            if use_ssl:
                server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=10, **tls)
            else:
                server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
                server.starttls(**tls)

            server.login(username, password)
            server.sendmail(username, [to_email], msg.as_string())
            server.quit()

            logger.info(f"邮件发送成功: {to_email}")
            return True

        except Exception as e:
            logger.error(f"邮件发送异常: {e}")
            return False

    def send_message(self, message: NotificationMessage, account_config: Dict[str, Any] = None) -> bool:
        return self._send_email(
            message.title,
            render_plain_text(message),
            render_html(message),
            account_config,
        )

    def send(self, title: str, content: str, account_config: Dict[str, Any] = None) -> bool:
        message = NotificationMessage(
            kind="sign",
            level=_infer_level(title),
            title=title,
            header_text=content,
            footer_text="此邮件由 AnyRouter 管理平台自动发送",
            plain_text=content,
        )
        return self.send_message(message, account_config)

    def test(self) -> bool:
        from .templates import build_test_notification

        to_email = self.config.get("to_email") or self.config.get("username")
        message, _ = build_test_notification(None, channel_name=to_email or "邮件渠道", channel_type="email")
        return self.send_message(message, {"to_email": to_email})
