"""Authenticated pairing routes and the separately signed WeChat callback."""
import logging
import time
from typing import NoReturn
from xml.etree.ElementTree import ParseError

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import User
from app.schemas import ApiResponse
from app.services.notify.providers import WECHAT_MP, callback_ready, get_provider, provider_ready
from app.services.notify.wechat_api import WeChatAPIError
from app.services.notify.wechat_binding import (
    MAX_MESSAGE_BYTES, accept_message, decrypt_message, get_binding, parse_message, signature_valid, start_binding,
)

logger = logging.getLogger(__name__)

binding_router = APIRouter(prefix="/wechat/bindings")
callback_router = APIRouter(prefix="/notify/wechat", include_in_schema=False)


@binding_router.post("", response_model=ApiResponse)
def create_binding(fixed: bool = False, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    config = get_provider(db, WECHAT_MP)
    if not provider_ready(WECHAT_MP, config) or not callback_ready(config):
        raise HTTPException(400, "请先配置公众号和有效的回调 Token")
    try:
        result = start_binding(db, user.id, config, fixed=fixed)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except WeChatAPIError as exc:
        raise HTTPException(502, f"无法生成微信二维码：{exc}。可设置备用二维码或手填 OpenID") from exc
    logger.info("微信绑定请求已创建：%s，等待回调", "固定码" if result["code"] else "动态码")
    return ApiResponse(success=True, data=result)


@binding_router.get("/{binding_id}", response_model=ApiResponse)
def binding_status(binding_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    config = get_provider(db, WECHAT_MP)
    binding = get_binding(db, binding_id, user.id, config["app_id"])
    if not binding or binding.expires_at <= int(time.time()):
        return ApiResponse(success=True, data={"status": "expired"})
    if binding.openid:
        return ApiResponse(success=True, data={"status": "bound", "openid": binding.openid})
    return ApiResponse(success=True, data={"status": "pending"})


def _reject_callback(request: Request, reason: str, status: int = 403, detail: str = "微信回调验签失败") -> NoReturn:
    if request.method == "POST" or request.query_params.get("signature") or request.query_params.get("msg_signature"):
        logger.warning("微信回调 %s 被拒绝：%s", request.method, reason)
    raise HTTPException(status, detail)


def _callback_config(request: Request, db: Session) -> dict:
    config = get_provider(db, WECHAT_MP)
    if not callback_ready(config):
        _reject_callback(request, "请检查面板中的 AppID、回调 Token 和加密配置", 404, "微信回调未配置")
    return config


def _valid_signature(request: Request, config: dict, *parts: str) -> bool:
    query = request.query_params
    sign = query.get("msg_signature" if parts else "signature", "")
    return signature_valid(config["callback_token"], sign, query.get("timestamp", ""), query.get("nonce", ""), *parts)


@callback_router.get("/callback", response_class=PlainTextResponse)
def verify_callback(request: Request, db: Session = Depends(get_db)):
    config = _callback_config(request, db)
    echo = request.query_params.get("echostr", "")
    if not _valid_signature(request, config) or not echo or len(echo) > 256:
        _reject_callback(request, "URL 验证未通过，请检查 Token、查询参数和服务器时间")
    logger.info("微信回调 URL 验证通过（GET）")
    return echo


@callback_router.post("/callback", response_class=PlainTextResponse)
async def receive_callback(request: Request, db: Session = Depends(get_db)):
    config = _callback_config(request, db)
    key = config["encoding_aes_key"]
    query = request.query_params
    encrypted = query.get("encrypt_type", "").lower() == "aes" or bool(query.get("msg_signature"))
    if bool(key) != encrypted:
        _reject_callback(request, "加密模式不一致，请确认微信后台模式与面板 EncodingAESKey 设置")
    if not encrypted and not _valid_signature(request, config):
        _reject_callback(request, "明文验签失败，请检查 Token、查询参数和服务器时间")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_MESSAGE_BYTES:
            _reject_callback(request, "消息超出大小限制", 413, "微信消息过大")
        body.extend(chunk)
    try:
        message = parse_message(body)
    except (ValueError, ParseError, RecursionError):
        _reject_callback(request, "正文不是有效的 XML 或 JSON", 400, "微信消息格式不正确")
    if encrypted:
        wire = message.get("Encrypt", "")
        if not wire or not _valid_signature(request, config, wire):
            _reject_callback(request, "加密消息验签失败，请检查 Token 和查询参数")
        try:
            message = parse_message(decrypt_message(wire, key, config["app_id"]))
        except (ValueError, ParseError, RecursionError):
            _reject_callback(request, "消息解密失败，请检查 EncodingAESKey 和 AppID", 400, "微信消息格式不正确")
    elif "Encrypt" in message:
        _reject_callback(request, "收到加密正文，但没有正确的加密配置或签名")

    result = accept_message(db, message, config["app_id"])
    logger.info("微信回调 POST 已收到（%s）：%s", "加密" if encrypted else "明文", result)
    return "success"
