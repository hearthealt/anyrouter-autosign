"""
推送渠道管理 API
"""
import json
import re
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import NotifyChannel, AccountNotify, User, AuditAction, Setting
from app.models.notify import WeChatNotificationDetail
from app.schemas import (
    NotifyChannelCreate, NotifyChannelUpdate, NotifyChannelResponse,
    AccountNotifyResponse, AccountNotifyUpdate,
    ApiResponse
)
from app.services import NotifyFactory
from app.services.audit import log_action
from app.api.deps import get_current_user
from app.api.notify_templates import templates_router
from app.api.notify_wechat import binding_router
from app.services.notify.providers import (
    MANAGED_TYPES, PROVIDER_LABELS, MANAGED_EMAIL, WECHAT_MP, create_channel_notifier,
    get_provider, provider_ready, valid_email, valid_openid,
)
from app.services.notify.templates import build_test_notification, has_custom_template
from app.services.notify.wechat_binding import get_binding
from app.services.notify.wechat_mp import WeChatMPNotify

router = APIRouter(prefix="/notify", tags=["推送管理"])
router.include_router(binding_router)
router.include_router(templates_router)


def _managed_config(db: Session, kind: str, config: dict, user_id: int) -> dict:
    provider = get_provider(db, kind)
    if not provider_ready(kind, provider):
        raise HTTPException(400, f"请先在发件配置中设置{PROVIDER_LABELS[kind]}")
    if kind == MANAGED_EMAIL:
        address = config.get("to_email")
        address = address.strip() if isinstance(address, str) else None
        if not valid_email(address):
            raise HTTPException(400, "请填写有效的收件邮箱")
        return {"to_email": address}

    app_id = provider["app_id"]
    binding_id = config.get("binding_id")
    if binding_id is not None:
        binding = get_binding(db, binding_id, user_id, app_id) if isinstance(binding_id, str) else None
        if not binding or binding.expires_at <= int(time.time()) or not binding.openid:
            raise HTTPException(400, "绑定未完成或已过期，请重新扫码")
        openid = binding.openid
    else:
        openid = config.get("openid")
        openid = openid.strip() if isinstance(openid, str) else None
    if not valid_openid(openid):
        raise HTTPException(400, "请扫码绑定或填写有效的接收者 OpenID")
    return {"openid": openid, "app_id": app_id}


def _managed_name(kind: str, config: dict) -> str:
    return config["to_email"][:100] if kind == MANAGED_EMAIL else f"微信公众号 · {config['openid'][-6:]}"


def remove_channel_from_sign_notify(db: Session, channel_id: int) -> bool:
    """从全局签到推送设置中移除不可用渠道。"""
    setting = db.query(Setting).filter(Setting.key == "sign_notify_channel_ids").first()
    if not setting or not setting.value:
        return False

    try:
        raw_channel_ids = json.loads(setting.value)
    except (TypeError, json.JSONDecodeError):
        raw_channel_ids = []
    if not isinstance(raw_channel_ids, list):
        raw_channel_ids = []

    channel_ids = []
    removed = False
    for item in raw_channel_ids:
        try:
            current_id = int(item)
        except (TypeError, ValueError):
            removed = True
            continue
        if current_id == channel_id:
            removed = True
            continue
        if current_id not in channel_ids:
            channel_ids.append(current_id)

    if not removed:
        return False

    setting.value = json.dumps(channel_ids)
    if not channel_ids:
        enabled_setting = db.query(Setting).filter(Setting.key == "sign_notify_enabled").first()
        if enabled_setting:
            enabled_setting.value = json.dumps(False)
    return True


@router.get("/channels", response_model=ApiResponse)
def get_channels(db: Session = Depends(get_db)):
    """获取所有推送渠道"""
    channels = db.query(NotifyChannel).order_by(NotifyChannel.created_at.desc()).all()

    result = []
    for channel in channels:
        config = json.loads(channel.config)
        if channel.type in MANAGED_TYPES:
            keys = ("to_email",) if channel.type == MANAGED_EMAIL else ("openid", "app_id")
            config = {key: config[key] for key in keys if key in config}
        # 隐藏敏感信息
        safe_config = {}
        for key, value in config.items():
            if 'secret' in key.lower() or 'password' in key.lower() or 'token' in key.lower():
                safe_config[key] = "******" if value else ""
            else:
                safe_config[key] = value

        result.append(NotifyChannelResponse(
            id=channel.id,
            type=channel.type,
            name=channel.name,
            config=safe_config,
            is_enabled=channel.is_enabled,
            created_at=channel.created_at,
            updated_at=channel.updated_at
        ))

    return ApiResponse(success=True, data=result)


@router.post("/channels", response_model=ApiResponse)
def create_channel(
    data: NotifyChannelCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """添加推送渠道"""
    # 验证渠道类型
    supported_types = [*NotifyFactory.get_supported_types(), *sorted(MANAGED_TYPES)]
    if data.type not in supported_types:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的渠道类型，支持: {', '.join(supported_types)}"
        )

    config = data.config
    name = data.name.strip()
    if data.type in MANAGED_TYPES:
        config = _managed_config(db, data.type, config, current_user.id)
        name = name or _managed_name(data.type, config)
    if not name:
        raise HTTPException(400, "请输入渠道名称")

    channel = NotifyChannel(
        type=data.type,
        name=name,
        config=json.dumps(config),
        is_enabled=data.is_enabled
    )

    db.add(channel)
    db.commit()
    db.refresh(channel)

    # 记录审计日志
    log_action(
        db=db,
        action=AuditAction.CHANNEL_CREATE,
        user_id=current_user.id,
        username=current_user.username,
        target_type="channel",
        target_id=channel.id,
        target_name=channel.name,
        detail={"type": data.type},
        request=request
    )

    return ApiResponse(
        success=True,
        message="推送渠道添加成功",
        data={"id": channel.id}
    )


@router.put("/channels/{channel_id}", response_model=ApiResponse)
def update_channel(
    channel_id: int,
    data: NotifyChannelUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新推送渠道"""
    channel = db.query(NotifyChannel).filter(NotifyChannel.id == channel_id).first()

    if not channel:
        raise HTTPException(status_code=404, detail="渠道不存在")

    changes = {}
    name = data.name
    if data.config is not None and channel.type in MANAGED_TYPES:
        config = _managed_config(db, channel.type, data.config, current_user.id)
        if channel.type == WECHAT_MP and not data.config.get("binding_id"):
            old_config = json.loads(channel.config)
            if old_config.get("app_id") not in (None, config["app_id"]) and old_config.get("openid") == config["openid"]:
                raise HTTPException(400, "公众号已更换，请重新绑定或填写新的接收者 OpenID")
        channel.config = json.dumps(config)
        if name == "":
            name = _managed_name(channel.type, config)
        changes["config"] = "已更新"

    if name is not None:
        if not name.strip():
            raise HTTPException(400, "请输入渠道名称")
        if channel.name != name:
            changes["name"] = f"{channel.name} -> {name}"
        channel.name = name

    if data.config is not None and channel.type not in MANAGED_TYPES:
        # 合并配置，保留未更新的敏感字段
        old_config = json.loads(channel.config)
        new_config = data.config

        for key, value in new_config.items():
            if value == "******":
                # 保留原值
                new_config[key] = old_config.get(key, "")

        channel.config = json.dumps(new_config)
        changes["config"] = "已更新"

    if data.is_enabled is not None:
        if channel.is_enabled != data.is_enabled:
            changes["is_enabled"] = f"{channel.is_enabled} -> {data.is_enabled}"
        channel.is_enabled = data.is_enabled
        if data.is_enabled is False and remove_channel_from_sign_notify(db, channel.id):
            changes["sign_notify_channel_ids"] = "已移除该渠道"

    channel.updated_at = datetime.now()
    db.commit()

    # 记录审计日志
    log_action(
        db=db,
        action=AuditAction.CHANNEL_UPDATE,
        user_id=current_user.id,
        username=current_user.username,
        target_type="channel",
        target_id=channel.id,
        target_name=channel.name,
        detail=changes if changes else None,
        request=request
    )

    return ApiResponse(success=True, message="渠道更新成功")


@router.delete("/channels/{channel_id}", response_model=ApiResponse)
def delete_channel(
    channel_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除推送渠道"""
    channel = db.query(NotifyChannel).filter(NotifyChannel.id == channel_id).first()

    if not channel:
        raise HTTPException(status_code=404, detail="渠道不存在")

    channel_name = channel.name
    channel_type = channel.type

    # 删除关联配置
    db.query(AccountNotify).filter(AccountNotify.channel_id == channel_id).delete()
    remove_channel_from_sign_notify(db, channel_id)

    db.delete(channel)
    db.commit()

    # 记录审计日志
    log_action(
        db=db,
        action=AuditAction.CHANNEL_DELETE,
        user_id=current_user.id,
        username=current_user.username,
        target_type="channel",
        target_id=channel_id,
        target_name=channel_name,
        detail={"type": channel_type},
        request=request
    )

    return ApiResponse(success=True, message="渠道删除成功")


@router.get("/wechat/details/{detail_id}", response_model=ApiResponse)
def get_wechat_detail(detail_id: str, response: Response, db: Session = Depends(get_db)):
    """微信链接只导航到页面；详情接口仍走面板的登录鉴权。"""
    detail = db.get(WeChatNotificationDetail, detail_id) if re.fullmatch(r"[0-9a-f]{32}", detail_id) else None
    if detail is None or detail.expires_at <= int(time.time()):
        raise HTTPException(404, "通知详情不存在或已过期")
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse(success=True, data=json.loads(detail.payload))


@router.post("/channels/{channel_id}/test", response_model=ApiResponse)
def test_channel(channel_id: int, db: Session = Depends(get_db)):
    """测试推送渠道"""
    channel = db.query(NotifyChannel).filter(NotifyChannel.id == channel_id).first()

    if not channel:
        raise HTTPException(status_code=404, detail="渠道不存在")

    try:
        config = json.loads(channel.config)
        notifier = create_channel_notifier(db, channel.type, config)
        message, wechat_notice = build_test_notification(
            db,
            channel_name=channel.name,
            channel_type=channel.type,
        )
        if isinstance(notifier, WeChatMPNotify):
            success = notifier.send_notice(wechat_notice, db) if has_custom_template(db, "test") else notifier.test(db)
        else:
            extra = {"to_email": config.get("to_email") or config.get("username")} if channel.type == "email" else {}
            success = notifier.send_message(message, extra)

        if success:
            return ApiResponse(success=True, message="测试消息发送成功")
        else:
            return ApiResponse(success=False, message="测试消息发送失败")

    except ValueError as exc:
        return ApiResponse(success=False, message=str(exc))
    except Exception:
        return ApiResponse(success=False, message="推送测试失败，请查看后端日志")


@router.get("/accounts/{account_id}", response_model=ApiResponse)
def get_account_notify(account_id: int, db: Session = Depends(get_db)):
    """获取账号的推送配置"""
    # 获取所有渠道
    channels = db.query(NotifyChannel).filter(NotifyChannel.is_enabled == True).all()

    # 获取账号已配置的渠道
    account_notifies = db.query(AccountNotify).filter(
        AccountNotify.account_id == account_id
    ).all()

    notify_map = {n.channel_id: n for n in account_notifies}

    result = []
    for channel in channels:
        account_notify = notify_map.get(channel.id)
        result.append(AccountNotifyResponse(
            channel_id=channel.id,
            channel_name=channel.name,
            channel_type=channel.type,
            is_enabled=account_notify.is_enabled if account_notify else False,
            notify_config=json.loads(account_notify.notify_config) if account_notify and account_notify.notify_config else {}
        ))

    return ApiResponse(success=True, data=result)


@router.put("/accounts/{account_id}", response_model=ApiResponse)
def update_account_notify(account_id: int, data: AccountNotifyUpdate, db: Session = Depends(get_db)):
    """更新账号的推送配置"""
    # 删除旧配置
    db.query(AccountNotify).filter(AccountNotify.account_id == account_id).delete()

    # 添加新配置
    for config in data.channels:
        account_notify = AccountNotify(
            account_id=account_id,
            channel_id=config.channel_id,
            is_enabled=config.is_enabled,
            notify_config=json.dumps(config.notify_config)
        )
        db.add(account_notify)

    db.commit()

    return ApiResponse(success=True, message="推送配置更新成功")
