"""结构化通知消息模型与多渠道渲染器。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from typing import Any, Literal
from urllib.parse import urlsplit


NotifyKind = Literal["sign", "alert", "test"]
NotifyLevel = Literal["success", "warning", "danger", "info"]
NotifyThemeStyle = Literal["auto", "emerald", "indigo", "slate", "amber"]
AccountSignStatus = Literal["success", "already_signed", "failed"]


@dataclass
class NotificationAccountItem:
    username: str
    status: AccountSignStatus
    platform: str = ""
    reward: str = ""
    balance: str = ""
    message: str = ""
    retry_count: int = 0


@dataclass
class NotificationSummary:
    total: int
    success: int
    already_signed: int
    failed: int
    reward: str


@dataclass
class NotificationFact:
    label: str
    value: str
    emphasis: Literal["normal", "success", "warning", "danger", "info"] = "normal"


@dataclass
class NotificationMessage:
    kind: NotifyKind
    level: NotifyLevel
    title: str
    subtitle: str = ""
    badge: str = ""
    sent_at: datetime = field(default_factory=datetime.now)
    header_text: str = ""
    footer_text: str = ""
    suggestion: str = ""
    panel_url: str = ""
    summary: NotificationSummary | None = None
    facts: list[NotificationFact] = field(default_factory=list)
    accounts: list[NotificationAccountItem] = field(default_factory=list)
    omitted_accounts: int = 0
    show_platform: bool = True
    show_reward: bool = True
    show_balance: bool = True
    show_failure_reason: bool = True
    show_time: bool = True
    theme_style: NotifyThemeStyle = "auto"
    plain_text: str = ""


LEVEL_PALETTE: dict[NotifyLevel, dict[str, str]] = {
    "success": {
        "accent": "#10b981",
        "accent_deep": "#047857",
        "soft_bg": "#ecfdf5",
        "soft_border": "#a7f3d0",
        "feishu": "green",
        "wecom_color": "info",
        "label": "全部完成",
    },
    "warning": {
        "accent": "#f59e0b",
        "accent_deep": "#b45309",
        "soft_bg": "#fffbeb",
        "soft_border": "#fde68a",
        "feishu": "orange",
        "wecom_color": "warning",
        "label": "部分异常",
    },
    "danger": {
        "accent": "#ef4444",
        "accent_deep": "#b91c1c",
        "soft_bg": "#fef2f2",
        "soft_border": "#fecaca",
        "feishu": "red",
        "wecom_color": "warning",
        "label": "异常告警",
    },
    "info": {
        "accent": "#3b82f6",
        "accent_deep": "#1d4ed8",
        "soft_bg": "#eff6ff",
        "soft_border": "#bfdbfe",
        "feishu": "blue",
        "wecom_color": "info",
        "label": "通道测试",
    },
}

THEME_OVERRIDES: dict[str, dict[str, str]] = {
    "emerald": {
        "accent": "#10b981",
        "accent_deep": "#047857",
        "soft_bg": "#ecfdf5",
        "soft_border": "#a7f3d0",
        "feishu": "green",
    },
    "indigo": {
        "accent": "#6366f1",
        "accent_deep": "#4338ca",
        "soft_bg": "#eef2ff",
        "soft_border": "#c7d2fe",
        "feishu": "indigo",
    },
    "slate": {
        "accent": "#334155",
        "accent_deep": "#1e293b",
        "soft_bg": "#f8fafc",
        "soft_border": "#cbd5e1",
        "feishu": "wathet",
    },
    "amber": {
        "accent": "#f59e0b",
        "accent_deep": "#b45309",
        "soft_bg": "#fffbeb",
        "soft_border": "#fde68a",
        "feishu": "orange",
    },
}

STATUS_META: dict[AccountSignStatus, dict[str, str]] = {
    "success": {
        "label": "签到成功",
        "short": "成功",
        "icon": "✅",
        "fg": "#047857",
        "bg": "#ecfdf5",
        "border": "#a7f3d0",
        "wecom": "info",
    },
    "already_signed": {
        "label": "今日已签",
        "short": "已签到",
        "icon": "☑️",
        "fg": "#475569",
        "bg": "#f1f5f9",
        "border": "#cbd5e1",
        "wecom": "comment",
    },
    "failed": {
        "label": "签到失败",
        "short": "失败",
        "icon": "❌",
        "fg": "#b91c1c",
        "bg": "#fef2f2",
        "border": "#fecaca",
        "wecom": "warning",
    },
}

FACT_COLOR = {
    "normal": "#0f172a",
    "success": "#047857",
    "warning": "#b45309",
    "danger": "#b91c1c",
    "info": "#1d4ed8",
}


def resolve_palette(msg: NotificationMessage) -> dict[str, str]:
    base = dict(LEVEL_PALETTE.get(msg.level, LEVEL_PALETTE["info"]))
    override = THEME_OVERRIDES.get(msg.theme_style)
    if override:
        base.update(override)
    return base


def sanitize_http_url(url: str) -> str:
    value = (url or "").strip()
    if not value or len(value) > 512 or any(ch.isspace() or ord(ch) < 32 for ch in value):
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    return value


def _sorted_accounts(accounts: list[NotificationAccountItem]) -> list[NotificationAccountItem]:
    order = {"failed": 0, "success": 1, "already_signed": 2}
    return sorted(accounts, key=lambda item: order.get(item.status, 3))


def _nl2br(text: str) -> str:
    return "<br>".join(escape(line) for line in text.splitlines())


def _completion_rate(summary: NotificationSummary) -> int:
    if summary.total <= 0:
        return 0
    return round(((summary.success + summary.already_signed) / summary.total) * 100)


def _render_progress_bar_html(summary: NotificationSummary) -> str:
    if summary.total <= 0:
        return ""
    rate = _completion_rate(summary)
    segments = [
        (summary.success, "#10b981"),
        (summary.already_signed, "#94a3b8"),
        (summary.failed, "#ef4444"),
    ]
    tds = []
    for count, color in segments:
        if count <= 0:
            continue
        pct = max(2, round((count / summary.total) * 100, 1))
        tds.append(f'<td width="{pct}%" style="height:6px;background:{color};font-size:0;line-height:0;">&nbsp;</td>')
    if not tds:
        return ""
    return (
        '<div style="margin:0 0 12px;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin-bottom:5px;">'
        '<tr>'
        '<td style="font-size:12px;color:#64748b;">本次完成率</td>'
        f'<td style="font-size:12px;font-weight:700;color:#0f172a;text-align:right;font-variant-numeric:tabular-nums;">{rate}%</td>'
        '</tr></table>'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse;border-radius:999px;overflow:hidden;background:#e2e8f0;">'
        f'<tr>{"".join(tds)}</tr></table>'
        '</div>'
    )


def render_plain_text(msg: NotificationMessage) -> str:
    """渲染清晰易读的纯文本版本（用于邮件 text/plain 备选及降级输出）。"""
    if msg.plain_text:
        return msg.plain_text

    lines: list[str] = []
    if msg.subtitle:
        lines.append(msg.subtitle)
    elif msg.show_time:
        lines.append(f"时间: {msg.sent_at:%Y-%m-%d %H:%M:%S}")

    if msg.header_text:
        lines.extend(["", msg.header_text])

    if msg.summary:
        s = msg.summary
        rate = _completion_rate(s)
        lines.extend([
            "",
            f"签到概览: 共 {s.total} 个 | 成功 {s.success} | 已签 {s.already_signed} | 失败 {s.failed}（完成率 {rate}%）",
            f"本次奖励: {s.reward}",
        ])

    if msg.facts:
        lines.append("")
        for fact in msg.facts:
            lines.append(f"{fact.label}: {fact.value}")

    if msg.accounts:
        lines.extend(["", "账号明细:"])
        for item in _sorted_accounts(msg.accounts):
            meta = STATUS_META[item.status]
            parts = [f"- [{meta['short']}] {item.username}"]
            if msg.show_platform and item.platform:
                parts.append(f"({item.platform})")
            extras: list[str] = []
            if msg.show_reward and item.reward:
                extras.append(f"奖励 {item.reward}")
            if msg.show_balance and item.balance:
                extras.append(f"余额 {item.balance}")
            if item.retry_count > 0:
                extras.append(f"第 {item.retry_count} 次重试")
            if extras:
                parts.append(" · ".join(extras))
            if item.status == "failed" and msg.show_failure_reason and item.message:
                parts.append(f"— {item.message}")
            lines.append(" ".join(parts))
        if msg.omitted_accounts > 0:
            lines.append(f"- 其余 {msg.omitted_accounts} 个账号请前往管理面板查看")

    if msg.suggestion:
        lines.extend(["", f"处理建议: {msg.suggestion}"])

    safe_url = sanitize_http_url(msg.panel_url)
    if safe_url:
        lines.extend(["", f"管理面板: {safe_url}"])

    if msg.footer_text:
        lines.extend(["", f"— {msg.footer_text}"])

    return "\n".join(lines).strip()


def render_html(msg: NotificationMessage) -> str:
    """渲染邮件与 PushPlus 通用的现代卡片式 HTML（内联样式，兼容主流邮箱客户端）。"""
    palette = resolve_palette(msg)
    badge_text = msg.badge or palette["label"]
    safe_url = sanitize_http_url(msg.panel_url)
    sections: list[str] = []

    # 顶部引导说明
    if msg.header_text:
        sections.append(
            f'<div style="margin:0 0 18px;padding:12px 14px;border-radius:10px;'
            f'background:#f8fafc;border:1px solid #e2e8f0;color:#334155;'
            f'font-size:14px;line-height:1.65;">{_nl2br(msg.header_text)}</div>'
        )

    # 签到核心统计 4 格卡片 + 完成率进度条 + 奖励横幅
    if msg.summary:
        s = msg.summary
        fail_color = "#dc2626" if s.failed > 0 else "#0f172a"
        fail_bg = "#fef2f2" if s.failed > 0 else "#f8fafc"
        fail_border = "#fecaca" if s.failed > 0 else "#e2e8f0"
        metrics = [
            ("总计", str(s.total), "#0f172a", "#f8fafc", "#e2e8f0"),
            ("成功", str(s.success), "#047857", "#ecfdf5", "#a7f3d0"),
            ("已签", str(s.already_signed), "#475569", "#f8fafc", "#e2e8f0"),
            ("失败", str(s.failed), fail_color, fail_bg, fail_border),
        ]
        cells = "".join(
            f'<td width="25%" style="padding:4px;">'
            f'<div style="background:{bg};border:1px solid {bd};border-radius:10px;'
            f'padding:10px 4px;text-align:center;">'
            f'<div style="font-size:11.5px;color:#64748b;margin-bottom:3px;white-space:nowrap;">{label}</div>'
            f'<div style="font-size:20px;font-weight:700;color:{color};'
            f'font-variant-numeric:tabular-nums;line-height:1.2;">{val}</div>'
            f'</div></td>'
            for label, val, color, bg, bd in metrics
        )
        sections.append(
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse;margin:0 -4px 12px;width:calc(100% + 8px);">'
            f'<tr>{cells}</tr></table>'
        )
        progress_bar = _render_progress_bar_html(s)
        if progress_bar:
            sections.append(progress_bar)
        sections.append(
            f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            f'style="border-collapse:collapse;margin:0 0 20px;background:{palette["soft_bg"]};'
            f'border:1px solid {palette["soft_border"]};border-radius:10px;">'
            f'<tr>'
            f'<td style="padding:11px 16px;font-size:13px;font-weight:600;color:{palette["accent_deep"]};">本次累计奖励</td>'
            f'<td style="padding:11px 16px;font-size:17px;font-weight:700;color:{palette["accent_deep"]};'
            f'text-align:right;font-variant-numeric:tabular-nums;">{escape(s.reward)}</td>'
            f'</tr></table>'
        )

    # 键值信息表（告警 / 测试渠道信息）
    if msg.facts:
        rows = []
        for idx, fact in enumerate(msg.facts):
            border_top = "border-top:1px solid #f1f5f9;" if idx > 0 else ""
            val_color = FACT_COLOR.get(fact.emphasis, "#0f172a")
            val_weight = "600" if fact.emphasis != "normal" else "500"
            rows.append(
                f'<tr>'
                f'<td style="{border_top}padding:10px 14px;width:104px;color:#64748b;font-size:13px;'
                f'vertical-align:top;white-space:nowrap;">{escape(fact.label)}</td>'
                f'<td style="{border_top}padding:10px 14px;color:{val_color};font-size:13px;'
                f'font-weight:{val_weight};line-height:1.55;word-break:break-word;">{_nl2br(fact.value)}</td>'
                f'</tr>'
            )
        sections.append(
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:separate;border-spacing:0;margin:0 0 18px;'
            'border:1px solid #e2e8f0;border-radius:10px;background:#ffffff;overflow:hidden;">'
            f'{"".join(rows)}</table>'
        )

    # 账号明细列表
    if msg.accounts:
        sorted_items = _sorted_accounts(msg.accounts)
        item_rows = []
        for idx, item in enumerate(sorted_items):
            meta = STATUS_META[item.status]
            border_top = "border-top:1px solid #f1f5f9;" if idx > 0 else ""
            row_bg = "#fffafa" if item.status == "failed" else "#ffffff"
            platform_chip = (
                f'<span style="display:inline-block;margin-left:6px;padding:1px 7px;'
                f'border-radius:999px;background:#f1f5f9;border:1px solid #e2e8f0;color:#475569;font-size:11px;'
                f'font-weight:500;vertical-align:middle;">{escape(item.platform)}</span>'
                if msg.show_platform and item.platform else ""
            )
            retry_chip = (
                f'<span style="display:inline-block;margin-left:6px;padding:1px 6px;'
                f'border-radius:999px;background:#fffbeb;border:1px solid #fde68a;color:#b45309;font-size:11px;'
                f'font-weight:500;vertical-align:middle;">重试 {item.retry_count} 次</span>'
                if item.retry_count > 0 else ""
            )
            meta_pieces: list[str] = []
            if msg.show_reward and item.reward:
                meta_pieces.append(
                    f'<span style="display:inline-block;padding:1px 7px;border-radius:6px;'
                    f'background:#ecfdf5;color:#047857;font-weight:600;font-variant-numeric:tabular-nums;">'
                    f'+{escape(item.reward.lstrip("+"))}</span>'
                )
            if msg.show_balance and item.balance:
                meta_pieces.append(
                    f'<span style="color:#64748b;font-variant-numeric:tabular-nums;">'
                    f'余额 {escape(item.balance)}</span>'
                )
            sub_meta = (
                f'<div style="margin-top:5px;font-size:12px;line-height:1.5;">'
                f'{"&nbsp;&nbsp;".join(meta_pieces)}</div>'
                if meta_pieces else ""
            )
            err_block = (
                f'<div style="margin-top:6px;padding:6px 9px;border-radius:6px;'
                f'background:#fef2f2;border:1px solid #fecaca;color:#b91c1c;'
                f'font-size:12px;line-height:1.5;word-break:break-word;">{escape(item.message)}</div>'
                if item.status == "failed" and msg.show_failure_reason and item.message else ""
            )
            item_rows.append(
                f'<tr style="background:{row_bg};">'
                f'<td style="{border_top}padding:11px 14px;vertical-align:top;">'
                f'<div style="font-size:13.5px;font-weight:600;color:#0f172a;line-height:1.45;'
                f'word-break:break-word;">{escape(item.username)}{platform_chip}{retry_chip}</div>'
                f'{sub_meta}{err_block}'
                f'</td>'
                f'<td style="{border_top}padding:11px 14px 11px 6px;vertical-align:top;'
                f'text-align:right;white-space:nowrap;">'
                f'<span style="display:inline-block;padding:2px 9px;border-radius:999px;'
                f'background:{meta["bg"]};border:1px solid {meta["border"]};'
                f'color:{meta["fg"]};font-size:11.5px;font-weight:600;">{meta["short"]}</span>'
                f'</td></tr>'
            )

        if msg.omitted_accounts > 0:
            item_rows.append(
                f'<tr><td colspan="2" style="border-top:1px solid #f1f5f9;padding:10px 14px;'
                f'text-align:center;color:#64748b;font-size:12px;background:#f8fafc;">'
                f'其余 {msg.omitted_accounts} 个账号未展开，请登录管理面板查看完整记录'
                f'</td></tr>'
            )

        total_listed = len(sorted_items) + msg.omitted_accounts
        sections.append(
            '<div style="margin:0 0 18px;">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin:0 0 8px;">'
            '<tr>'
            '<td style="font-size:12px;font-weight:600;color:#64748b;letter-spacing:0.04em;">账号明细</td>'
            f'<td style="font-size:11.5px;color:#94a3b8;text-align:right;font-variant-numeric:tabular-nums;">共 {total_listed} 项</td>'
            '</tr></table>'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:separate;border-spacing:0;border:1px solid #e2e8f0;'
            'border-radius:10px;overflow:hidden;">'
            f'{"".join(item_rows)}</table></div>'
        )

    # 处理建议
    if msg.suggestion:
        sections.append(
            f'<div style="margin:0 0 18px;padding:12px 14px;border-radius:10px;'
            f'background:#fffbeb;border:1px solid #fde68a;color:#92400e;'
            f'font-size:13px;line-height:1.6;">'
            f'<div style="font-weight:700;margin-bottom:3px;">处理建议</div>'
            f'<div>{_nl2br(msg.suggestion)}</div></div>'
        )

    # 快捷入口按钮
    if safe_url:
        sections.append(
            f'<div style="margin:6px 0 4px;text-align:center;">'
            f'<a href="{escape(safe_url)}" target="_blank" rel="noopener noreferrer" '
            f'style="display:inline-block;padding:10px 24px;border-radius:8px;'
            f'background:{palette["accent"]};color:#ffffff;font-size:13px;font-weight:600;'
            f'text-decoration:none;letter-spacing:0.01em;">前往管理面板 →</a></div>'
        )

    subtitle_html = (
        f'<div style="margin-top:6px;font-size:13px;color:#64748b;line-height:1.5;">'
        f'{escape(msg.subtitle)}</div>'
        if msg.subtitle else (
            f'<div style="margin-top:6px;font-size:13px;color:#64748b;'
            f'font-variant-numeric:tabular-nums;">{msg.sent_at:%Y-%m-%d %H:%M:%S}</div>'
            if msg.show_time else ""
        )
    )

    footer_parts = [escape(msg.footer_text)] if msg.footer_text else []
    if msg.show_time:
        footer_parts.append(f'{msg.sent_at:%Y-%m-%d %H:%M:%S}')
    footer_html = (
        f'<div style="padding:14px 24px;border-top:1px solid #f1f5f9;background:#f8fafc;'
        f'color:#94a3b8;font-size:12px;line-height:1.5;text-align:center;">'
        f'{" · ".join(footer_parts)}</div>'
        if footer_parts else ""
    )

    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:20px 10px;background:#f1f5f9;'
        'font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',\'PingFang SC\','
        '\'Microsoft YaHei\',sans-serif;color:#0f172a;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse;"><tr><td align="center">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:600px;border-collapse:separate;border-spacing:0;'
        'background:#ffffff;border:1px solid #e2e8f0;border-radius:14px;overflow:hidden;'
        'box-shadow:0 4px 18px rgba(15,23,42,0.06);">'
        f'<tr><td style="height:4px;background:{palette["accent"]};font-size:0;line-height:0;">&nbsp;</td></tr>'
        '<tr><td style="padding:20px 24px 16px;border-bottom:1px solid #f1f5f9;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin-bottom:9px;">'
        '<tr>'
        f'<td><span style="display:inline-block;padding:3px 10px;border-radius:999px;'
        f'background:{palette["soft_bg"]};border:1px solid {palette["soft_border"]};'
        f'color:{palette["accent_deep"]};font-size:11.5px;font-weight:600;">{escape(badge_text)}</span></td>'
        '<td style="text-align:right;font-size:11.5px;font-weight:600;color:#94a3b8;letter-spacing:0.05em;">ANYROUTER</td>'
        '</tr></table>'
        f'<h1 style="margin:0;font-size:19px;font-weight:700;color:#0f172a;line-height:1.35;'
        f'word-break:break-word;">{escape(msg.title)}</h1>'
        f'{subtitle_html}'
        '</td></tr>'
        f'<tr><td style="padding:18px 24px 20px;">{"".join(sections)}</td></tr>'
        f'<tr><td>{footer_html}</td></tr>'
        '</table></td></tr></table></body></html>'
    )


def render_markdown(msg: NotificationMessage, *, flavor: Literal["dingtalk", "wechat_work"] = "dingtalk") -> str:
    """渲染钉钉或企业微信 Markdown 内容。"""
    palette = resolve_palette(msg)
    badge_text = msg.badge or palette["label"]
    safe_url = sanitize_http_url(msg.panel_url)
    lines: list[str] = []

    if flavor == "wechat_work":
        color = palette["wecom_color"]
        lines.append(f'### <font color="{color}">[{badge_text}]</font> {msg.title}')
    else:
        lines.append(f"### [{badge_text}] {msg.title}")

    if msg.subtitle:
        lines.append(f"> {msg.subtitle}")
    elif msg.show_time:
        lines.append(f"> 时间：{msg.sent_at:%Y-%m-%d %H:%M:%S}")

    if msg.header_text:
        lines.extend(["", msg.header_text])

    if msg.summary:
        s = msg.summary
        rate = _completion_rate(s)
        lines.append("")
        if flavor == "wechat_work":
            fail_str = f'<font color="warning">{s.failed}</font>' if s.failed > 0 else "0"
            lines.append(
                f'**总账号**：{s.total}　**成功**：<font color="info">{s.success}</font>　'
                f'**已签**：{s.already_signed}　**失败**：{fail_str}　**完成率**：{rate}%'
            )
            lines.append(f'**本次奖励**：<font color="info">{s.reward}</font>')
        else:
            lines.append(
                f"- **总账号**：{s.total}　|　**成功**：{s.success}　|　"
                f"**已签**：{s.already_signed}　|　**失败**：{s.failed}（{rate}%）"
            )
            lines.append(f"- **本次奖励**：**{s.reward}**")

    if msg.facts:
        lines.append("")
        for fact in msg.facts:
            if flavor == "wechat_work" and fact.emphasis in ("danger", "warning"):
                lines.append(f'> **{fact.label}**：<font color="warning">{fact.value}</font>')
            elif flavor == "wechat_work" and fact.emphasis == "success":
                lines.append(f'> **{fact.label}**：<font color="info">{fact.value}</font>')
            else:
                lines.append(f"- **{fact.label}**：{fact.value}")

    if msg.accounts:
        lines.extend(["", "#### 账号明细"])
        for item in _sorted_accounts(msg.accounts):
            meta = STATUS_META[item.status]
            platform_part = f" `{item.platform}`" if msg.show_platform and item.platform else ""
            retry_part = f" (重试{item.retry_count}次)" if item.retry_count > 0 else ""
            extras: list[str] = []
            if msg.show_reward and item.reward:
                extras.append(f"奖励 {item.reward}")
            if msg.show_balance and item.balance:
                extras.append(f"余额 {item.balance}")
            extra_text = f" · {' / '.join(extras)}" if extras else ""
            if flavor == "wechat_work":
                status_tag = f'<font color="{meta["wecom"]}">{meta["short"]}</font>'
                lines.append(f"- {meta['icon']} **{item.username}**{platform_part} · {status_tag}{retry_part}{extra_text}")
            else:
                lines.append(f"- {meta['icon']} **{item.username}**{platform_part} · {meta['short']}{retry_part}{extra_text}")
            if item.status == "failed" and msg.show_failure_reason and item.message:
                lines.append(f"  > 原因：{item.message}")
        if msg.omitted_accounts > 0:
            lines.append(f"- *其余 {msg.omitted_accounts} 个账号请前往管理面板查看*")

    if msg.suggestion:
        lines.extend(["", f"> **处理建议**：{msg.suggestion}"])

    if safe_url:
        lines.extend(["", f"[前往管理面板]({safe_url})"])

    if msg.footer_text:
        footer_line = f"{msg.footer_text} · {msg.sent_at:%H:%M:%S}" if msg.show_time else msg.footer_text
        if flavor == "wechat_work":
            lines.extend(["", f'<font color="comment">{footer_line}</font>'])
        else:
            lines.extend(["", f"*{footer_line}*"])

    return "\n".join(lines).strip()


def render_feishu_card(msg: NotificationMessage) -> dict[str, Any]:
    """渲染飞书结构化交互卡片 JSON。"""
    palette = resolve_palette(msg)
    badge_text = msg.badge or palette["label"]
    safe_url = sanitize_http_url(msg.panel_url)
    elements: list[dict[str, Any]] = []

    if msg.subtitle:
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"<font color='grey'>{msg.subtitle}</font>"},
        })

    if msg.header_text:
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": msg.header_text},
        })

    if msg.summary:
        s = msg.summary
        rate = _completion_rate(s)
        fail_display = f"<font color='red'>**{s.failed}**</font>" if s.failed > 0 else f"**{s.failed}**"
        elements.append({
            "tag": "div",
            "fields": [
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**总账号**\n{s.total}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**签到成功**\n<font color='green'>**{s.success}**</font>"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**今日已签**\n{s.already_signed}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**签到失败**\n{fail_display}"}},
            ],
        })
        elements.append({
            "tag": "div",
            "fields": [
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**本次累计奖励**\n<font color='green'>**{s.reward}**</font>"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**完成率**\n**{rate}%**"}},
            ],
        })

    if msg.facts:
        fields = []
        for fact in msg.facts:
            val = fact.value
            if fact.emphasis == "danger":
                val = f"<font color='red'>{val}</font>"
            elif fact.emphasis == "success":
                val = f"<font color='green'>{val}</font>"
            elif fact.emphasis == "warning":
                val = f"<font color='orange'>{val}</font>"
            fields.append({
                "is_short": len(fact.value) <= 24 and "\n" not in fact.value,
                "text": {"tag": "lark_md", "content": f"**{fact.label}**\n{val}"},
            })
        elements.append({"tag": "div", "fields": fields})

    if msg.accounts:
        elements.append({"tag": "hr"})
        account_lines = ["**账号明细**"]
        for item in _sorted_accounts(msg.accounts):
            meta = STATUS_META[item.status]
            platform_part = f" · `{item.platform}`" if msg.show_platform and item.platform else ""
            retry_part = f" · 重试{item.retry_count}次" if item.retry_count > 0 else ""
            extras: list[str] = []
            if msg.show_reward and item.reward:
                extras.append(f"奖励 {item.reward}")
            if msg.show_balance and item.balance:
                extras.append(f"余额 {item.balance}")
            extra_part = f"（{'，'.join(extras)}）" if extras else ""
            account_lines.append(f"{meta['icon']} **{item.username}**{platform_part} · {meta['short']}{retry_part}{extra_part}")
            if item.status == "failed" and msg.show_failure_reason and item.message:
                account_lines.append(f"　　<font color='red'>原因：{item.message}</font>")
        if msg.omitted_accounts > 0:
            account_lines.append(f"<font color='grey'>其余 {msg.omitted_accounts} 个账号请前往管理面板查看</font>")
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "\n".join(account_lines)},
        })

    if msg.suggestion:
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**处理建议**\n{msg.suggestion}"},
        })

    if safe_url:
        elements.append({
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "前往管理面板"},
                    "type": "primary",
                    "url": safe_url,
                }
            ],
        })

    footer_parts = [msg.footer_text] if msg.footer_text else []
    if msg.show_time:
        footer_parts.append(f"{msg.sent_at:%Y-%m-%d %H:%M:%S}")
    if footer_parts:
        elements.append({
            "tag": "note",
            "elements": [{"tag": "plain_text", "content": " · ".join(footer_parts)}],
        })

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"[{badge_text}] {msg.title}"},
            "template": palette["feishu"],
        },
        "elements": elements,
    }
