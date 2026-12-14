"""通知模板配置管理、变量替换、预设方案与示例/实战消息构造。"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models import Setting
from app.utils.format import format_quota

from .renderer import (
    NotificationAccountItem,
    NotificationFact,
    NotificationMessage,
    NotificationSummary,
    NotifyKind,
    NotifyLevel,
    render_feishu_card,
    render_html,
    render_markdown,
    render_plain_text,
    sanitize_http_url,
)
from .wechat_detail import WeChatNotice, WeChatSignSummary
from .wechat_mp import WeChatMPNotify

SETTING_KEY = "notify_templates"
TEMPLATE_KINDS: tuple[NotifyKind, ...] = ("sign", "alert", "test")
THEME_STYLES: tuple[str, ...] = ("auto", "emerald", "indigo", "slate", "amber")
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")

CHANNEL_TYPE_LABELS: dict[str, str] = {
    "qq_email": "邮箱",
    "email": "自定义 SMTP",
    "wechat_mp_managed": "微信公众号",
    "wechat_mp": "微信公众号（自定义）",
    "feishu": "飞书机器人",
    "dingtalk": "钉钉机器人",
    "wechat_work": "企业微信",
    "pushplus": "PushPlus",
}

DEFAULT_TEMPLATES: dict[NotifyKind, dict[str, Any]] = {
    "sign": {
        "title": "{task_name} · {status_text}",
        "subtitle": "执行时间 {sent_at} · 新增奖励 {reward}",
        "header_text": "",
        "footer_text": "由 AnyRouter 自动签到系统发送",
        "panel_url": "",
        "theme_style": "auto",
        "show_summary": True,
        "show_accounts": True,
        "show_only_failed": False,
        "show_platform": True,
        "show_reward": True,
        "show_balance": True,
        "show_failure_reason": True,
        "show_time": True,
        "notify_only_on_failure": False,
        "max_accounts": 20,
        "wechat_show_real_names": False,
    },
    "alert": {
        "title": "账号异常告警 · {username}",
        "subtitle": "{platform} · 检测时间 {sent_at}",
        "header_text": "检测到账号 {username} 状态异常，可能影响后续自动签到，请尽快核查处理。",
        "suggestion": "请登录对应平台核查账号状态，必要时重新获取并更新 Session Cookie 或登录凭证。",
        "footer_text": "由 AnyRouter 健康监控自动发送",
        "panel_url": "",
        "theme_style": "auto",
        "show_platform": True,
        "show_error": True,
        "show_balance": True,
        "show_group": True,
        "show_last_check": True,
        "show_suggestion": True,
        "show_time": True,
        "wechat_show_real_names": False,
    },
    "test": {
        "title": "通知渠道测试 · {channel_name}",
        "subtitle": "{channel_type} · 发送时间 {sent_at}",
        "header_text": "这是一条来自 AnyRouter 的测试通知，如果你看到了这条消息，说明当前推送渠道已配置成功。",
        "footer_text": "可在「系统设置 → 通知模板」自定义各类通知样式与内容",
        "panel_url": "",
        "theme_style": "auto",
        "use_sample_sign_preview": True,
        "show_channel_info": True,
        "show_platform": True,
        "show_reward": True,
        "show_balance": True,
        "show_time": True,
        "wechat_show_real_names": False,
    },
}

TEMPLATE_PRESETS: dict[NotifyKind, list[dict[str, Any]]] = {
    "sign": [
        {
            "id": "detailed",
            "name": "完整详情",
            "desc": "统计 + 全部明细",
            "patch": {
                "title": "{task_name} · {status_text}",
                "subtitle": "执行时间 {sent_at} · 新增奖励 {reward}",
                "header_text": "",
                "theme_style": "auto",
                "show_summary": True,
                "show_accounts": True,
                "show_only_failed": False,
                "show_platform": True,
                "show_reward": True,
                "show_balance": True,
                "show_failure_reason": True,
                "notify_only_on_failure": False,
                "max_accounts": 20,
            },
        },
        {
            "id": "compact",
            "name": "精简汇总",
            "desc": "统计 + 仅失败项",
            "patch": {
                "title": "[{date}] {task_name} · 奖励 {reward}",
                "subtitle": "完成 {completed}/{total} · 失败 {failed}",
                "header_text": "",
                "theme_style": "slate",
                "show_summary": True,
                "show_accounts": True,
                "show_only_failed": True,
                "show_platform": True,
                "show_reward": False,
                "show_balance": False,
                "show_failure_reason": True,
                "notify_only_on_failure": False,
                "max_accounts": 15,
            },
        },
        {
            "id": "quiet_ops",
            "name": "仅失败推送",
            "desc": "全成功时静默",
            "patch": {
                "title": "签到失败 · {failed}/{total} 个异常",
                "subtitle": "{sent_at} · 请核查失败账号",
                "header_text": "本次签到有 {failed} 个账号失败，已置顶列出。",
                "theme_style": "auto",
                "show_summary": True,
                "show_accounts": True,
                "show_only_failed": True,
                "show_platform": True,
                "show_reward": False,
                "show_balance": True,
                "show_failure_reason": True,
                "notify_only_on_failure": True,
                "max_accounts": 30,
            },
        },
    ],
    "alert": [
        {
            "id": "standard",
            "name": "标准告警",
            "desc": "账号 + 报错 + 建议",
            "patch": {
                "title": "账号异常告警 · {username}",
                "subtitle": "{platform} · 检测时间 {sent_at}",
                "header_text": "检测到账号 {username} 状态异常，请尽快处理。",
                "suggestion": "请登录平台核查账号状态，必要时更新 Cookie 或登录凭证。",
                "theme_style": "auto",
                "show_platform": True,
                "show_error": True,
                "show_balance": True,
                "show_group": True,
                "show_last_check": True,
                "show_suggestion": True,
            },
        },
        {
            "id": "brief",
            "name": "极简速报",
            "desc": "仅账号、平台与报错",
            "patch": {
                "title": "凭证异常 · {username} ({platform})",
                "subtitle": "{sent_at}",
                "header_text": "",
                "theme_style": "auto",
                "show_platform": True,
                "show_error": True,
                "show_balance": False,
                "show_group": False,
                "show_last_check": False,
                "show_suggestion": False,
            },
        },
    ],
    "test": [
        {
            "id": "rich_sample",
            "name": "卡片示例",
            "desc": "附带模拟签到明细",
            "patch": {
                "title": "通知渠道测试 · {channel_name}",
                "subtitle": "{channel_type} · {sent_at}",
                "header_text": "这是一条测试通知，说明当前推送渠道已配置成功。",
                "theme_style": "auto",
                "use_sample_sign_preview": True,
                "show_channel_info": True,
                "show_platform": True,
                "show_reward": True,
                "show_balance": True,
            },
        },
        {
            "id": "ping_only",
            "name": "纯连通测试",
            "desc": "仅发简短连通确认",
            "patch": {
                "title": "推送连通测试 · {channel_name}",
                "subtitle": "{channel_type} · {sent_at}",
                "header_text": "当前推送渠道已打通，可正常接收通知。",
                "theme_style": "indigo",
                "use_sample_sign_preview": False,
                "show_channel_info": True,
                "show_platform": False,
                "show_reward": False,
                "show_balance": False,
            },
        },
    ],
}

TEMPLATE_VARIABLES: dict[NotifyKind, list[dict[str, str]]] = {
    "sign": [
        {"key": "task_name", "label": "任务名称", "example": "定时签到汇总"},
        {"key": "status_text", "label": "状态摘要", "example": "完成 4/5 · 失败 1"},
        {"key": "date", "label": "日期", "example": "2026-12-14"},
        {"key": "sent_at", "label": "执行时间", "example": "2026-12-14 08:00:12"},
        {"key": "total", "label": "总账号数", "example": "5"},
        {"key": "success", "label": "成功数", "example": "3"},
        {"key": "already_signed", "label": "已签数", "example": "1"},
        {"key": "completed", "label": "已完成数", "example": "4"},
        {"key": "failed", "label": "失败数", "example": "1"},
        {"key": "reward", "label": "累计奖励", "example": "$0.65"},
    ],
    "alert": [
        {"key": "username", "label": "账号名称", "example": "alice_main"},
        {"key": "platform", "label": "所属平台", "example": "AnyRouter"},
        {"key": "error", "label": "异常原因", "example": "Session Cookie 已失效，接口返回 401"},
        {"key": "balance", "label": "当前余额", "example": "$18.40"},
        {"key": "group", "label": "账号分组", "example": "主力账号"},
        {"key": "date", "label": "日期", "example": "2026-12-14"},
        {"key": "sent_at", "label": "检测时间", "example": "2026-12-14 14:30:00"},
    ],
    "test": [
        {"key": "channel_name", "label": "渠道名称", "example": "我的工作邮箱"},
        {"key": "channel_type", "label": "渠道类型", "example": "邮箱"},
        {"key": "date", "label": "日期", "example": "2026-12-14"},
        {"key": "sent_at", "label": "发送时间", "example": "2026-12-14 13:25:00"},
    ],
}

_STRING_LIMITS: dict[str, int] = {
    "title": 120,
    "subtitle": 180,
    "header_text": 600,
    "suggestion": 600,
    "footer_text": 180,
    "panel_url": 512,
    "theme_style": 24,
}


def render_vars(template: str, variables: dict[str, Any]) -> str:
    """安全替换 `{key}` 占位符，未知变量保留原样，不抛出格式化异常。"""
    if not template:
        return ""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in variables and variables[key] is not None:
            return str(variables[key])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, template).strip()


def _sanitize_template(kind: NotifyKind, raw: Any, *, strict: bool = False) -> dict[str, Any]:
    defaults = copy.deepcopy(DEFAULT_TEMPLATES[kind])
    if not isinstance(raw, dict):
        if strict:
            raise ValueError("模板配置必须为对象")
        return defaults

    if strict:
        unknown = set(raw.keys()) - set(defaults.keys())
        if unknown:
            raise ValueError(f"包含未知的模板字段: {', '.join(sorted(unknown))}")

    result = dict(defaults)
    for key, default_val in defaults.items():
        if key not in raw:
            continue
        val = raw[key]
        if isinstance(default_val, bool):
            if strict and not isinstance(val, bool):
                raise ValueError(f"字段 {key} 必须为布尔值")
            result[key] = bool(val)
        elif isinstance(default_val, int):
            if strict and (isinstance(val, bool) or not isinstance(val, int)):
                raise ValueError(f"字段 {key} 必须为整数")
            try:
                num = int(val)
            except (TypeError, ValueError):
                num = default_val
            if key == "max_accounts":
                if strict and not 1 <= num <= 100:
                    raise ValueError("明细最多展示条数需在 1–100 之间")
                num = max(1, min(100, num))
            result[key] = num
        elif isinstance(default_val, str):
            if strict and not isinstance(val, str):
                raise ValueError(f"字段 {key} 必须为文本")
            text = str(val if val is not None else "").strip()
            limit = _STRING_LIMITS.get(key, 300)
            if len(text) > limit:
                if strict:
                    raise ValueError(f"字段 {key} 长度不能超过 {limit} 个字符")
                text = text[:limit]
            if key == "theme_style":
                if text not in THEME_STYLES:
                    if strict:
                        raise ValueError("未知的配色风格")
                    text = "auto"
            elif key == "panel_url" and text:
                cleaned_url = sanitize_http_url(text)
                if not cleaned_url:
                    if strict:
                        raise ValueError("面板链接需为有效的 http:// 或 https:// 地址")
                    text = ""
                else:
                    text = cleaned_url
            result[key] = text

    if strict and not result.get("title"):
        raise ValueError("通知标题模板不能为空")
    if not result.get("title"):
        result["title"] = defaults["title"]

    return result


def _read_raw_templates(db: Session | None) -> dict[str, Any]:
    if db is None:
        return {}
    setting = db.query(Setting).filter(Setting.key == SETTING_KEY).first()
    if not setting or not setting.value:
        return {}
    try:
        parsed = json.loads(setting.value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def get_all_templates(db: Session | None) -> dict[NotifyKind, dict[str, Any]]:
    raw = _read_raw_templates(db)
    return {kind: _sanitize_template(kind, raw.get(kind), strict=False) for kind in TEMPLATE_KINDS}


def get_template(db: Session | None, kind: NotifyKind) -> dict[str, Any]:
    raw = _read_raw_templates(db)
    return _sanitize_template(kind, raw.get(kind), strict=False)


def has_custom_template(db: Session | None, kind: NotifyKind) -> bool:
    raw = _read_raw_templates(db)
    return isinstance(raw.get(kind), dict)


def save_template(db: Session, kind: NotifyKind, payload: dict[str, Any]) -> dict[str, Any]:
    cleaned = _sanitize_template(kind, payload, strict=True)
    raw = _read_raw_templates(db)
    raw[kind] = cleaned
    serialized = json.dumps(raw, ensure_ascii=False)
    setting = db.query(Setting).filter(Setting.key == SETTING_KEY).first()
    if setting:
        setting.value = serialized
        setting.updated_at = datetime.now()
    else:
        db.add(Setting(key=SETTING_KEY, value=serialized))
    return cleaned


def reset_template(db: Session, kind: NotifyKind) -> dict[str, Any]:
    raw = _read_raw_templates(db)
    if kind in raw:
        raw.pop(kind, None)
        setting = db.query(Setting).filter(Setting.key == SETTING_KEY).first()
        if setting:
            setting.value = json.dumps(raw, ensure_ascii=False)
            setting.updated_at = datetime.now()
    return copy.deepcopy(DEFAULT_TEMPLATES[kind])


def _resolve_sign_status(summary: NotificationSummary) -> tuple[NotifyLevel, str, str]:
    completed = summary.success + summary.already_signed
    if summary.failed == 0:
        if summary.total > 0 and summary.already_signed == summary.total:
            return "success", "全部已签", "全部已签到"
        return "success", "全部完成", f"全部完成 ({completed}/{summary.total})"
    if completed == 0:
        return "danger", "签到失败", f"全部失败 ({summary.failed}/{summary.total})"
    return "warning", "部分异常", f"完成 {completed}/{summary.total} · 失败 {summary.failed}"


def build_sign_notification(
    db: Session | None,
    *,
    task_name: str,
    summary: NotificationSummary,
    account_results: list[dict[str, Any]],
    sent_at: datetime | None = None,
    template_override: dict[str, Any] | None = None,
) -> tuple[NotificationMessage, WeChatNotice]:
    """根据模板配置构造签到通知的结构化消息和微信通知对象。"""
    tpl = (
        _sanitize_template("sign", template_override, strict=False)
        if template_override is not None
        else get_template(db, "sign")
    )
    now = sent_at or datetime.now()
    level, badge, status_text = _resolve_sign_status(summary)
    completed = summary.success + summary.already_signed

    variables = {
        "task_name": task_name,
        "status_text": status_text,
        "date": now.strftime("%Y-%m-%d"),
        "sent_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "total": summary.total,
        "success": summary.success,
        "already_signed": summary.already_signed,
        "completed": completed,
        "failed": summary.failed,
        "reward": summary.reward,
    }

    title = render_vars(tpl["title"], variables) or task_name
    subtitle = render_vars(tpl["subtitle"], variables)
    header_text = render_vars(tpl["header_text"], variables)
    footer_text = render_vars(tpl["footer_text"], variables)

    items: list[NotificationAccountItem] = []
    if tpl["show_accounts"]:
        for row in account_results:
            if row.get("already_signed"):
                status = "already_signed"
            elif row.get("success"):
                status = "success"
            else:
                status = "failed"
            if tpl["show_only_failed"] and status != "failed":
                continue
            reward_val = ""
            if status == "success":
                raw_reward = row.get("reward_display") or ""
                if row.get("reward_quota", 0) and raw_reward:
                    reward_val = raw_reward if str(raw_reward).startswith(("+", "-", "$", "¥", "￥")) else str(raw_reward)
                elif row.get("reward_quota", 0):
                    reward_val = format_quota(int(row["reward_quota"]))
            items.append(
                NotificationAccountItem(
                    username=str(row.get("username") or f"账号 {row.get('account_id', '')}").strip(),
                    status=status,
                    platform=str(row.get("platform_name") or "").strip(),
                    reward=reward_val,
                    balance=str(row.get("balance_display") or "").strip(),
                    message=str(row.get("message") or "").strip(),
                    retry_count=int(row.get("retry_count") or 0),
                )
            )

    items.sort(key=lambda item: {"failed": 0, "success": 1, "already_signed": 2}.get(item.status, 3))
    max_accounts = int(tpl["max_accounts"])
    omitted = max(0, len(items) - max_accounts)
    visible_items = items[:max_accounts]

    message = NotificationMessage(
        kind="sign",
        level=level,
        title=title,
        subtitle=subtitle,
        badge=badge,
        sent_at=now,
        header_text=header_text,
        footer_text=footer_text,
        panel_url=tpl["panel_url"],
        summary=summary if tpl["show_summary"] else None,
        accounts=visible_items,
        omitted_accounts=omitted,
        show_platform=bool(tpl["show_platform"]),
        show_reward=bool(tpl["show_reward"]),
        show_balance=bool(tpl["show_balance"]),
        show_failure_reason=bool(tpl["show_failure_reason"]),
        show_time=bool(tpl["show_time"]),
        theme_style=tpl["theme_style"],
    )

    wechat_summary = WeChatSignSummary(
        total=summary.total,
        success=summary.success,
        already_signed=summary.already_signed,
        failed=summary.failed,
        reward=summary.reward,
    )
    use_real_names = bool(tpl["wechat_show_real_names"])
    wechat_notice = WeChatNotice(
        title=title if use_real_names or has_custom_template(db, "sign") or template_override is not None else task_name,
        sent_at=now,
        summary=wechat_summary,
        account_results=account_results,
        kind="generic",
        show_real_names=use_real_names,
        subtitle=subtitle if use_real_names else "",
        header_text=header_text if use_real_names else "",
        footer_text=footer_text if use_real_names else "",
        show_platform=bool(tpl["show_platform"]),
        show_reward=bool(tpl["show_reward"]),
        show_balance=bool(tpl["show_balance"]),
        show_failure_reason=bool(tpl["show_failure_reason"]),
        show_only_failed=bool(tpl["show_only_failed"]),
        max_accounts=max_accounts,
    )
    return message, wechat_notice


def build_alert_notification(
    db: Session | None,
    *,
    username: str,
    error_message: str,
    platform_name: str = "",
    balance_display: str = "",
    group_name: str = "",
    last_check_text: str = "",
    sent_at: datetime | None = None,
    template_override: dict[str, Any] | None = None,
) -> tuple[NotificationMessage, WeChatNotice]:
    """构造账号异常/健康检查告警通知。"""
    tpl = (
        _sanitize_template("alert", template_override, strict=False)
        if template_override is not None
        else get_template(db, "alert")
    )
    now = sent_at or datetime.now()
    safe_platform = platform_name or "默认平台"
    safe_error = error_message or "凭证验证失败"
    safe_balance = balance_display or "暂无缓存"
    safe_group = group_name or "未分组"

    variables = {
        "username": username,
        "platform": safe_platform,
        "error": safe_error,
        "balance": safe_balance,
        "group": safe_group,
        "date": now.strftime("%Y-%m-%d"),
        "sent_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    }

    title = render_vars(tpl["title"], variables) or f"账号异常告警 · {username}"
    subtitle = render_vars(tpl["subtitle"], variables)
    header_text = render_vars(tpl["header_text"], variables)
    suggestion = render_vars(tpl["suggestion"], variables) if tpl["show_suggestion"] else ""
    footer_text = render_vars(tpl["footer_text"], variables)

    facts: list[NotificationFact] = [
        NotificationFact("异常账号", username, "danger"),
    ]
    if tpl["show_platform"]:
        facts.append(NotificationFact("所属平台", safe_platform))
    if tpl["show_group"] and group_name:
        facts.append(NotificationFact("账号分组", safe_group))
    if tpl["show_balance"] and balance_display:
        facts.append(NotificationFact("当前余额", balance_display))
    if tpl["show_error"]:
        facts.append(NotificationFact("异常原因", safe_error, "danger"))
    if tpl["show_last_check"]:
        facts.append(NotificationFact("检测时间", last_check_text or now.strftime("%Y-%m-%d %H:%M:%S")))

    message = NotificationMessage(
        kind="alert",
        level="danger",
        title=title,
        subtitle=subtitle,
        badge="异常告警",
        sent_at=now,
        header_text=header_text,
        footer_text=footer_text,
        suggestion=suggestion,
        panel_url=tpl["panel_url"],
        facts=facts,
        show_time=bool(tpl["show_time"]),
        theme_style=tpl["theme_style"],
    )

    use_real_names = bool(tpl["wechat_show_real_names"])
    wechat_notice = WeChatNotice(
        title=title if use_real_names else f"账号健康告警 - {username}",
        sent_at=now,
        kind="health",
        show_real_names=use_real_names,
        subtitle=subtitle if use_real_names else "",
        header_text=header_text if use_real_names else "",
        footer_text=footer_text if use_real_names else "",
        suggestion=suggestion if use_real_names else "",
        facts=[{"label": f.label, "value": f.value, "emphasis": f.emphasis} for f in facts] if use_real_names else [],
    )
    return message, wechat_notice


def _sample_sign_rows(scenario: str = "mixed") -> tuple[NotificationSummary, list[dict[str, Any]]]:
    if scenario == "all_success":
        rows = [
            {
                "account_id": 1, "username": "alice_main", "platform_name": "AnyRouter",
                "success": True, "already_signed": False, "reward_quota": 150000,
                "reward_display": "$0.30", "balance_display": "$18.70", "message": "签到成功", "retry_count": 0,
            },
            {
                "account_id": 2, "username": "bob_work", "platform_name": "AnyRouter",
                "success": True, "already_signed": False, "reward_quota": 200000,
                "reward_display": "$0.40", "balance_display": "$42.50", "message": "签到成功", "retry_count": 0,
            },
            {
                "account_id": 3, "username": "charlie_api", "platform_name": "NewAPI 自建",
                "success": True, "already_signed": False, "reward_quota": 125000,
                "reward_display": "$0.25", "balance_display": "$9.85", "message": "签到成功", "retry_count": 0,
            },
            {
                "account_id": 4, "username": "studio_shared", "platform_name": "AnyRouter",
                "success": True, "already_signed": False, "reward_quota": 100000,
                "reward_display": "$0.20", "balance_display": "$27.00", "message": "签到成功", "retry_count": 0,
            },
        ]
        return NotificationSummary(total=4, success=4, already_signed=0, failed=0, reward="$1.15"), rows

    if scenario == "already_signed":
        rows = [
            {
                "account_id": 1, "username": "alice_main", "platform_name": "AnyRouter",
                "success": True, "already_signed": True, "reward_quota": 0,
                "reward_display": "", "balance_display": "$18.40", "message": "今日已签到", "retry_count": 0,
            },
            {
                "account_id": 2, "username": "bob_work", "platform_name": "NewAPI 自建",
                "success": True, "already_signed": True, "reward_quota": 0,
                "reward_display": "", "balance_display": "$42.10", "message": "今日已签到", "retry_count": 0,
            },
            {
                "account_id": 3, "username": "studio_shared", "platform_name": "AnyRouter",
                "success": True, "already_signed": True, "reward_quota": 0,
                "reward_display": "", "balance_display": "$26.80", "message": "今日已签到", "retry_count": 0,
            },
        ]
        return NotificationSummary(total=3, success=0, already_signed=3, failed=0, reward="$0.00"), rows

    if scenario == "all_failed":
        rows = [
            {
                "account_id": 1, "username": "alice_main", "platform_name": "AnyRouter",
                "success": False, "already_signed": False, "reward_quota": 0,
                "reward_display": "", "balance_display": "$18.40",
                "message": "Session Cookie 已失效，请重新登录更新凭证", "retry_count": 2,
            },
            {
                "account_id": 2, "username": "dev_backup", "platform_name": "OneAPI 备用",
                "success": False, "already_signed": False, "reward_quota": 0,
                "reward_display": "", "balance_display": "$2.35",
                "message": "上游请求超时（HTTP 504 Gateway Timeout）", "retry_count": 3,
            },
        ]
        return NotificationSummary(total=2, success=0, already_signed=0, failed=2, reward="$0.00"), rows

    rows = [
        {
            "account_id": 1, "username": "alice_main", "platform_name": "AnyRouter",
            "success": True, "already_signed": False, "reward_quota": 100000,
            "reward_display": "$0.20", "balance_display": "$18.40", "message": "签到成功，获得 $0.20", "retry_count": 0,
        },
        {
            "account_id": 2, "username": "bob_work", "platform_name": "AnyRouter",
            "success": True, "already_signed": False, "reward_quota": 150000,
            "reward_display": "$0.30", "balance_display": "$42.10", "message": "签到成功，获得 $0.30", "retry_count": 0,
        },
        {
            "account_id": 3, "username": "charlie_api", "platform_name": "NewAPI 自建",
            "success": True, "already_signed": True, "reward_quota": 0,
            "reward_display": "", "balance_display": "$9.60", "message": "今日已签到", "retry_count": 0,
        },
        {
            "account_id": 4, "username": "dev_backup", "platform_name": "OneAPI 备用",
            "success": False, "already_signed": False, "reward_quota": 0,
            "reward_display": "", "balance_display": "$2.35", "message": "上游请求超时。", "retry_count": 1,
        },
        {
            "account_id": 5, "username": "studio_shared", "platform_name": "AnyRouter",
            "success": True, "already_signed": False, "reward_quota": 75000,
            "reward_display": "$0.15", "balance_display": "$26.80", "message": "签到成功，获得 $0.15", "retry_count": 0,
        },
    ]
    return NotificationSummary(total=5, success=3, already_signed=1, failed=1, reward="$0.65"), rows


def build_test_notification(
    db: Session | None,
    *,
    channel_name: str = "示例渠道",
    channel_type: str = "qq_email",
    sent_at: datetime | None = None,
    template_override: dict[str, Any] | None = None,
) -> tuple[NotificationMessage, WeChatNotice]:
    """构造测试通知（可选附带示例签到卡片以便直观预览排版）。"""
    tpl = (
        _sanitize_template("test", template_override, strict=False)
        if template_override is not None
        else get_template(db, "test")
    )
    now = sent_at or datetime.now()
    channel_type_label = CHANNEL_TYPE_LABELS.get(channel_type, channel_type)
    variables = {
        "channel_name": channel_name,
        "channel_type": channel_type_label,
        "date": now.strftime("%Y-%m-%d"),
        "sent_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    }

    title = render_vars(tpl["title"], variables) or "通知渠道测试"
    subtitle = render_vars(tpl["subtitle"], variables)
    header_text = render_vars(tpl["header_text"], variables)
    footer_text = render_vars(tpl["footer_text"], variables)

    facts: list[NotificationFact] = []
    if tpl["show_channel_info"]:
        facts.append(NotificationFact("推送渠道", channel_name, "info"))
        facts.append(NotificationFact("渠道类型", channel_type_label))
        facts.append(NotificationFact("连通状态", "配置正常，可接收推送", "success"))
        if tpl["show_time"]:
            facts.append(NotificationFact("测试时间", now.strftime("%Y-%m-%d %H:%M:%S")))

    summary, sample_rows = _sample_sign_rows("mixed")
    accounts: list[NotificationAccountItem] = []
    if tpl["use_sample_sign_preview"]:
        for row in sample_rows:
            status = "already_signed" if row["already_signed"] else ("success" if row["success"] else "failed")
            accounts.append(
                NotificationAccountItem(
                    username=row["username"],
                    status=status,
                    platform=row["platform_name"],
                    reward=row["reward_display"],
                    balance=row["balance_display"],
                    message=row["message"],
                    retry_count=row["retry_count"],
                )
            )

    message = NotificationMessage(
        kind="test",
        level="info",
        title=title,
        subtitle=subtitle,
        badge="通道测试",
        sent_at=now,
        header_text=header_text,
        footer_text=footer_text,
        panel_url=tpl["panel_url"],
        summary=summary if tpl["use_sample_sign_preview"] else None,
        facts=facts,
        accounts=accounts,
        show_platform=bool(tpl["show_platform"]),
        show_reward=bool(tpl["show_reward"]),
        show_balance=bool(tpl["show_balance"]),
        show_failure_reason=True,
        show_time=bool(tpl["show_time"]),
        theme_style=tpl["theme_style"],
    )

    use_real_names = bool(tpl["wechat_show_real_names"])
    wechat_title = title if (use_real_names or template_override is not None or has_custom_template(db, "test")) else "签到推送测试（示例）"
    wechat_notice = WeChatNotice(
        title=wechat_title,
        sent_at=now,
        kind="test",
        summary=WeChatSignSummary(total=5, success=3, already_signed=1, failed=1, reward="$0.65"),
        account_results=sample_rows,
        show_real_names=use_real_names,
        subtitle=subtitle if use_real_names else "",
        header_text=header_text if use_real_names else "",
        footer_text=footer_text if use_real_names else "",
        facts=[{"label": f.label, "value": f.value, "emphasis": f.emphasis} for f in facts] if use_real_names else [],
        show_platform=bool(tpl["show_platform"]),
        show_reward=bool(tpl["show_reward"]),
        show_balance=bool(tpl["show_balance"]),
        show_failure_reason=True,
    )
    return message, wechat_notice


def build_sample_notification(
    db: Session | None,
    kind: NotifyKind,
    *,
    channel_name: str = "示例通知渠道",
    channel_type: str = "qq_email",
    scenario: str = "mixed",
    template_override: dict[str, Any] | None = None,
) -> tuple[NotificationMessage, WeChatNotice]:
    """构造指定通知类型和场景的示例消息，供前端实时预览和模板测试发送使用。"""
    now = datetime.now()
    if kind == "sign":
        summary, rows = _sample_sign_rows(scenario)
        return build_sign_notification(
            db,
            task_name="定时签到汇总",
            summary=summary,
            account_results=rows,
            sent_at=now,
            template_override=template_override,
        )
    if kind == "alert":
        if scenario == "network_error":
            return build_alert_notification(
                db,
                username="dev_backup",
                error_message="连接上游平台超时（HTTP 502 Bad Gateway），请检查代理或目标站点状态",
                platform_name="OneAPI 备用",
                balance_display="$2.35",
                group_name="备用节点",
                last_check_text=now.strftime("%Y-%m-%d %H:%M:%S"),
                sent_at=now,
                template_override=template_override,
            )
        return build_alert_notification(
            db,
            username="alice_main",
            error_message="Session Cookie 已失效，上游接口返回 401 Unauthorized",
            platform_name="AnyRouter",
            balance_display="$18.40",
            group_name="主力账号",
            last_check_text=now.strftime("%Y-%m-%d %H:%M:%S"),
            sent_at=now,
            template_override=template_override,
        )
    return build_test_notification(
        db,
        channel_name=channel_name,
        channel_type=channel_type,
        sent_at=now,
        template_override=template_override,
    )


def build_preview_bundle(
    db: Session | None,
    kind: NotifyKind,
    *,
    channel_type: str = "qq_email",
    channel_name: str = "示例通知渠道",
    scenario: str = "mixed",
    template_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一次返回各渠道的渲染预览数据，供前端实时切换预览。"""
    message, wechat_notice = build_sample_notification(
        db,
        kind,
        channel_name=channel_name,
        channel_type=channel_type,
        scenario=scenario,
        template_override=template_override,
    )
    wechat_keywords = WeChatMPNotify._build_template_data(wechat_notice, "https://panel.example/detail")
    return {
        "kind": kind,
        "channel_type": channel_type,
        "scenario": scenario,
        "level": message.level,
        "badge": message.badge,
        "title": message.title,
        "html": render_html(message),
        "plain_text": render_plain_text(message),
        "dingtalk_markdown": render_markdown(message, flavor="dingtalk"),
        "wechat_work_markdown": render_markdown(message, flavor="wechat_work"),
        "feishu_card": render_feishu_card(message),
        "wechat_mp": {
            "keywords": {k: v["value"] for k, v in wechat_keywords.items()},
            "detail": wechat_notice._shared_payload(),
        },
    }
