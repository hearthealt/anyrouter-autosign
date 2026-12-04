"""
签到 API
"""
import logging
from datetime import date, datetime, time, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import asc, case, desc, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Account, Platform, SignLog
from app.schemas import (
    SignResult, SignLogResponse, BatchSignResult, BatchSignResponse, ApiResponse
)
from app.services import execute_sign_request
from app.services.signing import (
    execute_sign_batch,
    refresh_account_cache_after_sign as refresh_cache_after_sign,
)
from app.services.events import publish_event
from app.utils import format_quota, get_account_platform_config

router = APIRouter(tags=["签到"])
logger = logging.getLogger(__name__)


def perform_sign_request(db: Session, account: Account, platform_config: dict):
    """执行签到请求，必要时自动刷新 session 后重试。"""
    return execute_sign_request(db, account, platform_config=platform_config)


def refresh_account_cache_after_sign(
    db: Session,
    account: Account,
    platform_config: dict,
    request_success: bool,
) -> None:
    """签到请求成功返回后，顺便刷新账号缓存额度。"""
    refresh_cache_after_sign(db, account, platform_config, request_success)


@router.post("/accounts/{account_id}/sign", response_model=ApiResponse)
def sign_account(account_id: int, db: Session = Depends(get_db)):
    """单账号签到"""
    account = db.query(Account).filter(Account.id == account_id).first()

    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")

    if not account.is_active:
        raise HTTPException(status_code=400, detail="账号已禁用")

    if not account.platform_id or not account.platform:
        raise HTTPException(status_code=400, detail="账号未配置平台")

    platform_config = get_account_platform_config(account)
    # 执行签到
    request_success, result = perform_sign_request(db, account, platform_config)

    sign_success = request_success and result.get("success", False)
    message = result.get("message", "")
    reward_quota = result.get("reward_quota", 0)
    reward_display = result.get("reward_display") or format_quota(reward_quota)
    reward_unit = result.get("reward_unit") or ("quota" if platform_config.get("adapter_type") == "new_api" else "count")
    already_signed = bool(result.get("already_signed", False))

    refresh_account_cache_after_sign(db, account, platform_config, request_success)

    if already_signed:
        log_message = "今日已签到"
        log_status = "already_signed"
    elif sign_success:
        log_message = message
        log_status = "success"
    else:
        log_message = message
        log_status = "failed"

    log = SignLog(
        account_id=account.id,
        success=sign_success,
        message=log_message,
        reward_quota=reward_quota,
        reward_display=reward_display,
        reward_unit=reward_unit,
        retry_count=0,
        status=log_status
    )
    db.add(log)
    db.commit()

    if already_signed:
        return_message = "今日已签到"
        status = "already_signed"
    elif sign_success:
        return_message = message or "签到成功"
        status = "success"
    else:
        return_message = message or "签到失败"
        status = "failed"

    publish_event(
        "sign_completed",
        {
            "account_id": account.id,
            "username": account.username or "",
            "success": sign_success,
            "already_signed": already_signed,
            "message": return_message,
            "reward_quota": reward_quota,
            "reward_display": reward_display,
            "reward_unit": reward_unit,
        }
    )

    return ApiResponse(
        success=True,
        message=return_message,
        data=SignResult(
            reward_quota=reward_quota,
            reward_display=reward_display,
            reward_unit=reward_unit,
            message=return_message,
            sign_time=datetime.now(),
            status=status
        )
    )


@router.post("/sign/batch", response_model=ApiResponse)
def batch_sign(db: Session = Depends(get_db)):
    """并发签到所有启用账号。"""
    account_ids = [
        account_id
        for (account_id,) in db.query(Account.id).filter(
            Account.is_active == True,
            Account.platform_id.isnot(None)
        ).all()
    ]

    # 结束查询事务后再启动各自持有独立 Session 的签到线程，避免共享 Session。
    db.commit()
    sign_results = execute_sign_batch(account_ids)
    existing_account_ids = {
        account_id
        for (account_id,) in db.query(Account.id).filter(Account.id.in_(account_ids)).all()
    } if account_ids else set()

    results = []
    success_count = 0
    fail_count = 0
    already_signed_count = 0

    for sign_result in sign_results:
        account_id = sign_result["account_id"]
        username = sign_result.get("username") or f"账号 {account_id}"
        sign_success = bool(sign_result.get("success", False))
        already_signed = bool(sign_result.get("already_signed", False))
        message = sign_result.get("message", "")
        reward_quota = sign_result.get("reward_quota", 0)
        reward_display = sign_result.get("reward_display") or format_quota(reward_quota)
        reward_unit = sign_result.get("reward_unit") or "quota"

        if sign_result.get("skipped"):
            log_message = message or "账号已跳过"
            log_status = "failed"
            fail_count += 1
        elif already_signed:
            log_message = "今日已签到"
            log_status = "already_signed"
            already_signed_count += 1
        elif sign_success:
            log_message = message
            log_status = "success"
            success_count += 1
        else:
            log_message = message
            log_status = "failed"
            fail_count += 1

        # 账号可能在并发执行期间被删除；这种情况下仅返回结果，不写入失效外键日志。
        if account_id in existing_account_ids:
            db.add(SignLog(
                account_id=account_id,
                success=sign_success,
                message=log_message,
                reward_quota=reward_quota,
                reward_display=reward_display,
                reward_unit=reward_unit,
                retry_count=0,
                status=log_status
            ))

        if already_signed:
            result_message = "今日已签到"
        elif sign_success:
            result_message = message or "签到成功"
        else:
            result_message = message or "签到失败"

        results.append(BatchSignResult(
            account_id=account_id,
            username=username,
            success=sign_success,
            message=result_message,
            reward_quota=reward_quota,
            reward_display=reward_display,
            reward_unit=reward_unit,
            status=log_status
        ))

    db.commit()

    for result_item in results:
        publish_event(
            "sign_completed",
            {
                "account_id": result_item.account_id,
                "username": result_item.username,
                "success": result_item.success,
                "already_signed": result_item.status == "already_signed",
                "message": result_item.message,
                "reward_quota": result_item.reward_quota,
                "reward_display": result_item.reward_display,
                "reward_unit": result_item.reward_unit,
            }
        )

    return ApiResponse(
        success=True,
        message=f"批量签到完成：成功 {success_count}，已签到 {already_signed_count}，失败 {fail_count}",
        data=BatchSignResponse(
            total=len(results),
            success_count=success_count,
            fail_count=fail_count,
            already_signed_count=already_signed_count,
            results=results
        )
    )


@router.get("/sign-logs", response_model=ApiResponse)
def get_all_sign_logs(
    page: int = 1,
    size: int = 20,
    account_id: int = None,
    success: bool = None,
    start_date: str = None,
    end_date: str = None,
    sort_by: str = "sign_time",
    sort_order: str = "desc",
    db: Session = Depends(get_db),
    status: Optional[Literal["success", "already_signed", "failed"]] = None,
):
    """获取所有签到日志，旧客户端仍可用 success 布尔值筛选。"""
    query = db.query(SignLog, Account, Platform).join(
        Account, Account.id == SignLog.account_id
    ).outerjoin(Platform, Platform.id == Account.platform_id)
    if account_id:
        query = query.filter(SignLog.account_id == account_id)
    try:
        if start_date:
            query = query.filter(SignLog.sign_time >= datetime.fromisoformat(start_date))
        if end_date:
            end = datetime.combine(date.fromisoformat(end_date) + timedelta(days=1), time.min)
            query = query.filter(SignLog.sign_time < end)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail="签到日期格式错误") from exc

    states = ("success", "already_signed", "failed")
    effective_status = case(
        (SignLog.status.in_(states), SignLog.status),
        (SignLog.success.is_(True), "success"),
        else_="failed",
    )
    if status is not None:
        query = query.filter(effective_status == status)
    elif success is not None:
        query = query.filter(SignLog.success == success)

    counts = dict(query.with_entities(effective_status, func.count(SignLog.id)).group_by(effective_status).all())
    total = sum(counts.values())

    normalized_order = (sort_order or "desc").lower()
    is_desc = normalized_order.startswith("desc")

    if sort_by == "username":
        sort_column = Account.username
    elif sort_by == "platform":
        sort_column = Platform.name
    elif sort_by == "status":
        sort_column = effective_status
    elif sort_by == "reward":
        sort_column = SignLog.reward_quota
    else:
        sort_column = SignLog.sign_time

    offset = (page - 1) * size
    logs = query.order_by(
        desc(sort_column) if is_desc else asc(sort_column),
        SignLog.id.desc()
    ).offset(offset).limit(size).all()

    items = [
        {
            "id": log.id,
            "account_id": log.account_id,
            "username": account.username,
            "sign_time": log.sign_time,
            "success": log.success,
            "message": log.message,
            "reward_quota": log.reward_quota,
            "reward_display": log.reward_display or format_quota(log.reward_quota),
            "reward_unit": log.reward_unit or "quota",
            "retry_count": log.retry_count,
            "status": log.status if log.status in states else ("success" if log.success else "failed"),
            "platform": {
                "id": platform.id,
                "name": platform.name,
                "base_url": platform.base_url,
            } if platform else None,
            "platform_name": platform.name if platform else None,
        }
        for log, account, platform in logs
    ]

    return ApiResponse(success=True, data={
        "items": items,
        "total": total,
        "success_count": counts.get("success", 0),
        "fail_count": counts.get("failed", 0),
        "already_signed_count": counts.get("already_signed", 0),
        "page": page,
        "size": size
    })


@router.get("/accounts/{account_id}/sign-logs", response_model=ApiResponse)
def get_sign_logs(
    account_id: int,
    page: int = 1,
    size: int = 20,
    db: Session = Depends(get_db)
):
    """获取签到历史"""
    account = db.query(Account).filter(Account.id == account_id).first()

    if not account:
        raise HTTPException(status_code=404, detail="账号不存在")

    total = db.query(SignLog).filter(SignLog.account_id == account_id).count()

    offset = (page - 1) * size
    logs = db.query(SignLog).filter(
        SignLog.account_id == account_id
    ).order_by(SignLog.sign_time.desc()).offset(offset).limit(size).all()

    items = [
        SignLogResponse(
            id=log.id,
            account_id=log.account_id,
            sign_time=log.sign_time,
            success=log.success,
            message=log.message,
            reward_quota=log.reward_quota,
            reward_display=log.reward_display or format_quota(log.reward_quota),
            reward_unit=log.reward_unit or "quota",
            retry_count=log.retry_count,
            status=log.status
        )
        for log in logs
    ]

    return ApiResponse(success=True, data={
        "items": items,
        "total": total,
        "page": page,
        "size": size
    })
