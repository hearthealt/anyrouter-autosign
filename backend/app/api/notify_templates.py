"""通知模板配置、实时预览与模板测试发送 API。"""
import copy
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import AuditAction, NotifyChannel, User
from app.schemas import ApiResponse
from app.services.audit import log_action
from app.services.notify.providers import create_channel_notifier
from app.services.notify.templates import (
    DEFAULT_TEMPLATES,
    TEMPLATE_KINDS,
    TEMPLATE_PRESETS,
    TEMPLATE_VARIABLES,
    build_preview_bundle,
    build_sample_notification,
    get_all_templates,
    has_custom_template,
    reset_template,
    save_template,
)
from app.services.notify.wechat_mp import WeChatMPNotify

templates_router = APIRouter(prefix="/templates")

KIND_LABELS = {
    "sign": "签到通知",
    "alert": "异常通知",
    "test": "测试通知",
}


class NotifyTemplatePreviewRequest(BaseModel):
    kind: str
    channel_type: str = "qq_email"
    channel_name: str = "示例通知渠道"
    scenario: str = "mixed"
    template: dict[str, Any] = Field(default_factory=dict)


class NotifyTemplateTestSendRequest(BaseModel):
    kind: str
    channel_id: int
    scenario: str = "mixed"
    template: dict[str, Any] | None = None


def _require_kind(kind: str):
    if kind not in TEMPLATE_KINDS:
        raise HTTPException(status_code=404, detail="未知的通知模板类型")
    return kind


def _channel_extra_config(channel_type: str, config: dict[str, Any]) -> dict[str, Any]:
    if channel_type == "email":
        return {"to_email": config.get("to_email") or config.get("username")}
    return {}


@templates_router.get("", response_model=ApiResponse)
def list_templates(db: Session = Depends(get_db)):
    """获取全部通知模板（签到/异常/测试）、默认值和可用变量。"""
    current = get_all_templates(db)
    customized = {kind: has_custom_template(db, kind) for kind in TEMPLATE_KINDS}
    return ApiResponse(
        success=True,
        data={
            "templates": current,
            "defaults": copy.deepcopy(DEFAULT_TEMPLATES),
            "variables": TEMPLATE_VARIABLES,
            "presets": copy.deepcopy(TEMPLATE_PRESETS),
            "customized": customized,
        },
    )


@templates_router.put("/{kind}", response_model=ApiResponse)
def update_template(
    kind: str,
    payload: dict[str, Any],
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """保存指定类型的通知模板配置。"""
    valid_kind = _require_kind(kind)
    try:
        saved = save_template(db, valid_kind, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.commit()
    log_action(
        db=db,
        action=AuditAction.SETTING_UPDATE,
        user_id=current_user.id,
        username=current_user.username,
        target_type="notify_template",
        target_name=KIND_LABELS[valid_kind],
        detail={"kind": valid_kind},
        request=request,
    )
    return ApiResponse(success=True, message=f"{KIND_LABELS[valid_kind]}模板已保存", data=saved)


@templates_router.delete("/{kind}", response_model=ApiResponse)
def restore_template(
    kind: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """恢复指定类型的通知模板为默认配置。"""
    valid_kind = _require_kind(kind)
    restored = reset_template(db, valid_kind)
    db.commit()
    log_action(
        db=db,
        action=AuditAction.SETTING_UPDATE,
        user_id=current_user.id,
        username=current_user.username,
        target_type="notify_template",
        target_name=KIND_LABELS[valid_kind],
        detail={"kind": valid_kind, "mode": "reset"},
        request=request,
    )
    return ApiResponse(success=True, message=f"{KIND_LABELS[valid_kind]}已恢复默认模板", data=restored)


@templates_router.post("/preview", response_model=ApiResponse)
def preview_template(data: NotifyTemplatePreviewRequest, db: Session = Depends(get_db)):
    """根据前端当前草稿实时渲染各渠道预览结果（不写入数据库）。"""
    valid_kind = _require_kind(data.kind)
    bundle = build_preview_bundle(
        db,
        valid_kind,
        channel_type=data.channel_type,
        channel_name=data.channel_name or "示例通知渠道",
        scenario=data.scenario or "mixed",
        template_override=data.template,
    )
    return ApiResponse(success=True, data=bundle)


@templates_router.post("/test-send", response_model=ApiResponse)
def test_send_template(data: NotifyTemplateTestSendRequest, db: Session = Depends(get_db)):
    """使用指定模板草稿（或已保存模板）向指定渠道发送一条示例通知。"""
    valid_kind = _require_kind(data.kind)
    channel = db.query(NotifyChannel).filter(NotifyChannel.id == data.channel_id).first()
    if not channel:
        raise HTTPException(status_code=404, detail="推送渠道不存在")

    try:
        config = json.loads(channel.config)
        notifier = create_channel_notifier(db, channel.type, config)
        message, wechat_notice = build_sample_notification(
            db,
            valid_kind,
            channel_name=channel.name,
            channel_type=channel.type,
            scenario=data.scenario or "mixed",
            template_override=data.template,
        )
        if isinstance(notifier, WeChatMPNotify):
            success = notifier.send_notice(wechat_notice, db)
        else:
            success = notifier.send_message(message, _channel_extra_config(channel.type, config))

        if success:
            return ApiResponse(success=True, message=f"{KIND_LABELS[valid_kind]}示例已发送至「{channel.name}」")
        return ApiResponse(success=False, message="示例通知发送失败，请检查渠道配置或查看后端日志")
    except ValueError as exc:
        return ApiResponse(success=False, message=str(exc))
    except Exception:
        return ApiResponse(success=False, message="示例通知发送异常，请查看后端日志")
