"""Store short-lived pairings and handle signed WeChat messages."""
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from xml.etree import ElementTree

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.models.notify import WeChatBinding

from .providers import decode_encoding_key, valid_openid, valid_qr_url
from .wechat_api import WeChatAPIError, create_qr_url

BIND_TTL = 300
MAX_MESSAGE_BYTES = 64 * 1024
_SCENE = re.compile(r"[A-Za-z0-9_-]{24}")
_CODE = re.compile(r"(?:(?:绑定码|绑定)\s*:?\s*)?([A-F0-9]{10})")
_MESSAGE_FIELDS = ("MsgType", "Event", "EventKey", "FromUserName", "Content", "Encrypt")


def start_binding(db: Session, user_id: int, config: dict, *, fixed: bool = False) -> dict:
    binding_id = secrets.token_urlsafe(18)
    qr_url = config["qr_url"]
    code = None
    ttl = BIND_TTL
    if not fixed:
        try:
            qr_url, ttl = create_qr_url(config, binding_id, BIND_TTL)
        except WeChatAPIError:
            if not valid_qr_url(qr_url):
                raise
            fixed = True
    if fixed:
        if not valid_qr_url(qr_url):
            raise ValueError("请先设置固定关注二维码图片")
        code = secrets.token_hex(5).upper()
    now = int(time.time())
    expires_at = now + ttl
    db.execute(delete(WeChatBinding).where(WeChatBinding.expires_at <= now))
    db.add(WeChatBinding(id=binding_id, user_id=user_id, app_id=config["app_id"], code=code, expires_at=expires_at))
    db.commit()
    return {"id": binding_id, "qr_url": qr_url, "code": code, "expires_at": expires_at}


def get_binding(db: Session, binding_id: str, user_id: int, app_id: str) -> WeChatBinding | None:
    if not _SCENE.fullmatch(binding_id):
        return None
    binding = db.get(WeChatBinding, binding_id)
    if binding and binding.user_id == user_id and binding.app_id == app_id:
        return binding
    return None


def signature_valid(token: str, signature: str, timestamp: str, nonce: str, *parts: str) -> bool:
    if not re.fullmatch(r"[0-9a-f]{40}", signature) or not re.fullmatch(r"[0-9]{1,12}", timestamp):
        return False
    if not nonce or len(nonce) > 128 or abs(time.time() - int(timestamp)) > 600:
        return False
    expected = hashlib.sha1("".join(sorted((token, timestamp, nonce, *parts))).encode("utf-8")).hexdigest()
    return hmac.compare_digest(signature, expected)


def parse_message(body: bytes) -> dict[str, str]:
    text = body.decode("utf-8-sig").strip()
    if text.startswith("{"):
        source = json.loads(text)
        return {key: source[key] for key in _MESSAGE_FIELDS if isinstance(source.get(key), str)}

    # 微信消息为 UTF-8；在解析前拒绝 DTD，避免实体展开。
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("不接受带 DTD 的微信消息")
    root = ElementTree.fromstring(text)
    if root.tag != "xml":
        raise ValueError("无效的微信消息")
    return {key: root.findtext(key, "") for key in _MESSAGE_FIELDS if root.find(key) is not None}


def decrypt_message(wire: str, encoding_key: str, app_id: str) -> bytes:
    key = decode_encoding_key(encoding_key)
    try:
        encrypted = base64.b64decode(wire, validate=True)
        decryptor = Cipher(algorithms.AES(key), modes.CBC(key[:16])).decryptor()
        padded = decryptor.update(encrypted) + decryptor.finalize()
        unpadder = PKCS7(256).unpadder()
        clear = unpadder.update(padded) + unpadder.finalize()
    except (ValueError, binascii.Error) as exc:
        raise ValueError("无效的微信加密消息") from exc
    if len(clear) < 20:
        raise ValueError("无效的微信加密消息")
    end = 20 + int.from_bytes(clear[16:20], "big")
    if not hmac.compare_digest(clear[end:], app_id.encode("utf-8")):
        raise ValueError("微信消息不属于该公众号")
    return clear[20:end]


def accept_message(db: Session, message: dict[str, str], app_id: str) -> str:
    """Return a safe diagnostic without including user IDs, scene IDs or message text."""
    openid = message.get("FromUserName", "").strip()
    if not valid_openid(openid):
        return "消息缺少有效的发送者 OpenID"

    message_type = message.get("MsgType", "").strip().lower()
    if message_type == "event":
        event = message.get("Event", "").strip().lower()
        key = message.get("EventKey", "").strip()
        if event == "subscribe":
            if not key.startswith("qrscene_"):
                return "收到关注事件，但没有绑定场景；请扫面板动态码或发送绑定码"
            key = key.removeprefix("qrscene_")
        elif event != "scan":
            return "收到与绑定无关的事件"
        if not _SCENE.fullmatch(key):
            return "收到扫码事件，但场景不属于面板绑定请求"
        selector = (WeChatBinding.id == key) & WeChatBinding.code.is_(None)
        unmatched = "收到扫码事件，但没有匹配的有效绑定请求"
    elif message_type == "text":
        text = unicodedata.normalize("NFKC", message.get("Content", "")).strip().upper()
        code = _CODE.fullmatch(text)
        if not code:
            return "收到文本消息，但不是面板生成的绑定码"
        selector = WeChatBinding.code == code[1]
        unmatched = "收到绑定码，但未匹配；请发送面板当前显示的未过期绑定码"
    else:
        return "收到与绑定无关的消息"

    # 微信可能重试：只有第一条有效消息可以占用绑定请求。
    result = db.execute(update(WeChatBinding).where(
        selector, WeChatBinding.app_id == app_id, WeChatBinding.openid.is_(None),
        WeChatBinding.expires_at > int(time.time()),
    ).values(openid=openid, code=None))
    db.commit()
    return "已绑定接收者 OpenID" if result.rowcount else unmatched
