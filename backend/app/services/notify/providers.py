"""Resolve server-managed senders without putting credentials into channel records."""
import base64
import binascii
import json
from ipaddress import ip_address
import re
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.config import settings
from app.models.notify import NotifyProvider

from .base import NotifyFactory
from .email import EmailNotify
from .wechat_detail import normalize_detail_origin
from .wechat_mp import WeChatMPNotify

# 保留历史渠道和发件配置的存储类型，避免升级后失效。
MANAGED_EMAIL = "qq_email"
LEGACY_SMTP_HOST = "smtp.qq.com"
DEFAULT_SMTP_PORT = "465"
WECHAT_MP = "wechat_mp_managed"
CALLBACK_PATH = "/api/v1/notify/wechat/callback"

ENV_FIELDS = {
    MANAGED_EMAIL: {
        "smtp_host": "smtp_host", "smtp_port": "smtp_port",
        "smtp_from": "smtp_from", "auth_code": "smtp_password",
    },
    WECHAT_MP: {
        "app_id": "wechat_mp_app_id",
        "app_secret": "wechat_mp_app_secret",
        "template_id": "wechat_mp_template_id",
        "detail_origin": "wechat_mp_detail_origin",
        "qr_url": "wechat_mp_qr_url",
        "callback_token": "wechat_mp_callback_token",
        "encoding_aes_key": "wechat_mp_encoding_aes_key",
    },
}
MANAGED_TYPES = frozenset(ENV_FIELDS)
SECRET_FIELDS = frozenset(("auth_code", "app_secret", "callback_token", "encoding_aes_key"))
PROVIDER_LABELS = {MANAGED_EMAIL: "邮箱", WECHAT_MP: "微信公众号"}
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]{3,32}")


def valid_email(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 254 and EMAIL_PATTERN.fullmatch(value) is not None


def valid_smtp_host(value: str) -> bool:
    if not value or len(value) > 253:
        return False
    try:
        ip_address(value)
        return True
    except ValueError:
        return all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                   for label in value.split("."))


def valid_smtp_port(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{1,5}", value)) and 1 <= int(value) <= 65535


def valid_openid(value: object) -> bool:
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def decode_encoding_key(value: str) -> bytes:
    if len(value) != 43:
        raise ValueError("EncodingAESKey 应为 43 位")
    try:
        key = base64.b64decode(value + "=", validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("EncodingAESKey 格式不正确") from exc
    if len(key) != 32:
        raise ValueError("EncodingAESKey 格式不正确")
    return key


def valid_qr_url(value: str) -> bool:
    if not value or len(value) > 2048 or any(ch.isspace() for ch in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None
    except ValueError:
        return False


def _saved_values(row: NotifyProvider | None) -> dict[str, str]:
    return json.loads(row.overrides) if row else {}


def _effective_values(kind: str, overrides: dict[str, str]) -> dict[str, str]:
    defaults = {key: getattr(settings, env_key).strip() for key, env_key in ENV_FIELDS[kind].items()}
    if kind == WECHAT_MP:
        config = {key: overrides.get(key, value).strip() for key, value in defaults.items()}
        config["detail_origin"] = normalize_detail_origin(config["detail_origin"])
        return config

    legacy_from = settings.qq_smtp_from.strip()
    legacy_code = settings.qq_smtp_auth_code.strip()
    legacy_row = bool(overrides) and "smtp_host" not in overrides
    new_env = any(defaults[key] for key in ("smtp_host", "smtp_from", "auth_code"))
    # 旧记录只存发件地址和授权码，原本只能发往 QQ 的 SMTP 服务器。
    if legacy_row or ((legacy_from or legacy_code) and (
        not new_env or (
            overrides.get("smtp_host", "").lower() == LEGACY_SMTP_HOST
            and defaults["smtp_host"].lower() != LEGACY_SMTP_HOST
        )
    )):
        defaults.update(smtp_host=LEGACY_SMTP_HOST, smtp_from=legacy_from, auth_code=legacy_code)

    config = {key: overrides.get(key, value).strip() for key, value in defaults.items()}
    config["smtp_port"] = config["smtp_port"] or DEFAULT_SMTP_PORT
    # .env 中的密码不可跟着系统设置发往另一台服务器或另一个发件账号。
    if "auth_code" not in overrides and (
        config["smtp_host"].lower() != defaults["smtp_host"].lower() or (
            defaults["smtp_from"] and config["smtp_from"] != defaults["smtp_from"]
        )
    ):
        config["auth_code"] = ""
    return config


def get_provider(db: Session, kind: str) -> dict[str, str]:
    return _effective_values(kind, _saved_values(db.get(NotifyProvider, kind)))


def provider_ready(kind: str, config: dict[str, str]) -> bool:
    if kind == MANAGED_EMAIL:
        return bool(valid_smtp_host(config["smtp_host"]) and valid_smtp_port(config["smtp_port"])
                    and valid_email(config["smtp_from"]) and config["auth_code"])
    return bool(
        ID_PATTERN.fullmatch(config["app_id"]) and len(config["app_id"]) <= 64
        and config["app_secret"] and ID_PATTERN.fullmatch(config["template_id"])
    )


def callback_ready(config: dict[str, str]) -> bool:
    if not config["app_id"] or not TOKEN_PATTERN.fullmatch(config["callback_token"]):
        return False
    if config["encoding_aes_key"]:
        try:
            decode_encoding_key(config["encoding_aes_key"])
        except ValueError:
            return False
    return True


def provider_status(db: Session, kind: str) -> dict:
    row = db.get(NotifyProvider, kind)
    config = _effective_values(kind, _saved_values(row))
    result = {
        "overridden": row is not None,
        "ready": provider_ready(kind, config),
        "values": {key: value for key, value in config.items() if key not in SECRET_FIELDS},
        "secrets": {key: bool(value) for key, value in config.items() if key in SECRET_FIELDS},
    }
    if kind == WECHAT_MP:
        result.update(can_bind=result["ready"] and callback_ready(config), callback_path=CALLBACK_PATH)
        result["values"]["qr_url"] = config["qr_url"] if valid_qr_url(config["qr_url"]) else ""
    return result


def save_provider(db: Session, kind: str, values: dict[str, str]) -> None:
    if values.keys() - ENV_FIELDS[kind].keys():
        raise ValueError("未知的发件配置字段")
    updates = {key: value.strip() for key, value in values.items()}
    for key, value in updates.items():
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value) or len(value) > (2048 if key == "qr_url" else 256):
            raise ValueError("发件配置格式不正确")
        if not value:
            continue
        if key == "smtp_host" and not valid_smtp_host(value):
            raise ValueError("SMTP 服务器应填写主机名或 IP，不要带协议、路径或端口")
        if key == "smtp_port" and not valid_smtp_port(value):
            raise ValueError("SMTP 端口应为 1–65535 的整数")
        if key == "smtp_from" and not valid_email(value):
            raise ValueError("发件邮箱格式不正确")
        if key in {"app_id", "template_id"} and (not ID_PATTERN.fullmatch(value) or (key == "app_id" and len(value) > 64)):
            raise ValueError("AppID 或模板 ID 格式不正确")
        if key == "detail_origin":
            origin = normalize_detail_origin(value)
            if not origin:
                raise ValueError("详情页地址请填写公网 HTTPS 源，不要带路径、查询参数或账号密码")
            updates[key] = origin
        if key == "qr_url" and not valid_qr_url(value):
            raise ValueError("二维码图片需要使用 HTTPS 地址")
        if key == "callback_token" and not TOKEN_PATTERN.fullmatch(value):
            raise ValueError("回调 Token 需要是 3–32 位字母或数字")
        if key == "encoding_aes_key":
            decode_encoding_key(value)

    row = db.get(NotifyProvider, kind)
    overrides = _saved_values(row)
    previous = _effective_values(kind, overrides)
    if kind == MANAGED_EMAIL and updates:
        host_changed = bool(updates.get("smtp_host")) and updates["smtp_host"].lower() != previous["smtp_host"].lower()
        sender_changed = bool(updates.get("smtp_from")) and updates["smtp_from"] != previous["smtp_from"]
        if previous["auth_code"] and (host_changed or sender_changed) and not updates.get("auth_code"):
            raise ValueError("更换 SMTP 服务器或发件邮箱时，请重新填写密码或授权码")
        updates.setdefault("smtp_host", previous["smtp_host"])
        if updates.get("auth_code"):
            updates.setdefault("smtp_from", previous["smtp_from"])
    if kind == WECHAT_MP and previous["app_id"] and updates.get("app_id", previous["app_id"]) != previous["app_id"]:
        if updates["app_id"] and (not updates.get("app_secret") or not updates.get("template_id")):
            raise ValueError("更换 AppID 时请同时填写新的 AppSecret 和模板 ID")
        # 二维码和回调设置不能隐式沿用旧公众号的值。
        for key in ("app_secret", "template_id", "qr_url", "callback_token", "encoding_aes_key"):
            updates.setdefault(key, "")

    overrides.update(updates)
    if not overrides:
        return
    payload = json.dumps(overrides, ensure_ascii=False)
    if row:
        row.overrides = payload
    else:
        db.add(NotifyProvider(type=kind, overrides=payload))


def create_channel_notifier(db: Session, channel_type: str, config: dict):
    if channel_type == "wechat_mp":
        return WeChatMPNotify({**config, "detail_origin": get_provider(db, WECHAT_MP)["detail_origin"]})
    if channel_type not in MANAGED_TYPES:
        return NotifyFactory.create(channel_type, config)
    provider = get_provider(db, channel_type)
    if not provider_ready(channel_type, provider):
        raise ValueError(f"请先在发件配置中设置{PROVIDER_LABELS[channel_type]}")
    if channel_type == MANAGED_EMAIL:
        if not valid_email(config.get("to_email")):
            raise ValueError("请填写有效的收件邮箱")
        port = int(provider["smtp_port"])
        return EmailNotify({
            "smtp_host": provider["smtp_host"], "smtp_port": port, "use_ssl": port == 465, "verify_tls": True,
            "username": provider["smtp_from"], "password": provider["auth_code"], "to_email": config["to_email"],
        })
    if config.get("app_id") != provider["app_id"]:
        raise ValueError("公众号已更换，请重新绑定或填写接收者 OpenID")
    if not valid_openid(config.get("openid")):
        raise ValueError("请绑定微信或填写有效的接收者 OpenID")
    return WeChatMPNotify({**provider, "openid": config["openid"]})
