"""Manage notification defaults without returning saved secrets."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import AuditAction, User
from app.models.notify import NotifyProvider
from app.schemas import ApiResponse
from app.services.audit import log_action
from app.services.notify.providers import MANAGED_TYPES, PROVIDER_LABELS, provider_status, save_provider

router = APIRouter(prefix="/settings/notify-providers", tags=["系统设置"])


def _require_provider(kind: str) -> None:
    if kind not in MANAGED_TYPES:
        raise HTTPException(404, "发件配置不存在")


@router.get("", response_model=ApiResponse)
def list_providers(db: Session = Depends(get_db)):
    return ApiResponse(success=True, data={kind: provider_status(db, kind) for kind in MANAGED_TYPES})


@router.put("/{kind}", response_model=ApiResponse)
def update_provider(kind: str, values: dict[str, str], request: Request,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _require_provider(kind)
    try:
        save_provider(db, kind, values)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    log_action(db=db, action=AuditAction.SETTING_UPDATE, user_id=user.id, username=user.username,
               target_type="notify_provider", target_name=PROVIDER_LABELS[kind], request=request)
    return ApiResponse(success=True, data=provider_status(db, kind))


@router.delete("/{kind}", response_model=ApiResponse)
def reset_provider(kind: str, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    _require_provider(kind)
    row = db.get(NotifyProvider, kind)
    if row:
        db.delete(row)
        db.commit()
        log_action(db=db, action=AuditAction.SETTING_UPDATE, user_id=user.id, username=user.username,
                   target_type="notify_provider", target_name=PROVIDER_LABELS[kind], request=request,
                   detail={"mode": "env"})
    return ApiResponse(success=True, data=provider_status(db, kind))
