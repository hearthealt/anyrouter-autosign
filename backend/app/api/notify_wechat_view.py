"""A WeChat link opens one standalone HTML snapshot, not the management SPA."""
from html import escape

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.notify.wechat_detail import DETAIL_VIEW_PATH, load_shared_detail

router = APIRouter()

VIEW_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
}

VIEW_STYLE = """
:root{color-scheme:light dark;--bg:#f1f5f9;--paper:#fff;--subtle:#f8fafc;--line:#e2e8f0;--ink:#0f172a;--sub:#64748b;--ok:#047857;--ok-bg:#ecfdf5;--ok-line:#a7f3d0;--bad:#b91c1c;--bad-bg:#fef2f2;--bad-line:#fecaca;--warn:#b45309;--warn-bg:#fffbeb;--warn-line:#fde68a;--accent:#10b981}
@media(prefers-color-scheme:dark){:root{--bg:#0f172a;--paper:#1e293b;--subtle:#162032;--line:#334155;--ink:#f8fafc;--sub:#94a3b8;--ok:#34d399;--ok-bg:#064e3b;--ok-line:#065f46;--bad:#fca5a5;--bad-bg:#450a0a;--bad-line:#7f1d1d;--warn:#fcd34d;--warn-bg:#451a03;--warn-line:#78350f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:42rem;margin:0 auto;padding:16px 12px 28px}
article{background:var(--paper);border:1px solid var(--line);border-radius:14px;overflow:hidden;overflow-wrap:anywhere;box-shadow:0 4px 16px rgba(15,23,42,.06)}
.bar{height:4px;background:var(--accent)}.bar.warn{background:#f59e0b}.bar.bad{background:#ef4444}
header{padding:16px 18px 14px;border-bottom:1px solid var(--line)}
h1{margin:0 0 4px;font-size:1.18rem;line-height:1.35;font-weight:700}
time,.sub,.note,.foot{font-size:.84rem;color:var(--sub)}
.sub{margin:2px 0 0}
time,dd,.amount,.bal{font-variant-numeric:tabular-nums}
dl{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:0;border-bottom:1px solid var(--line);background:var(--subtle)}
dl>div{padding:10px 6px;text-align:center}
dl>div+div{border-inline-start:1px solid var(--line)}
dt{font-size:.76rem;color:var(--sub);margin-bottom:2px}
dd{margin:0;font-size:1.22rem;font-weight:700}
.reward{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 12px;padding:10px 18px;background:var(--ok-bg);color:var(--ok);border-bottom:1px solid var(--line);font-size:.9rem;font-weight:600}
.reward .amount{font-size:1.05rem;font-weight:700}
.facts{margin:0;padding:0;list-style:none}
.facts li{display:flex;justify-content:space-between;gap:12px;padding:10px 18px;border-bottom:1px solid var(--line);font-size:.9rem}
.facts .k{color:var(--sub);flex:none}
.facts .v{text-align:right;font-weight:500}.facts .v.danger{color:var(--bad);font-weight:600}.facts .v.success{color:var(--ok);font-weight:600}
ul.accounts{list-style:none;margin:0;padding:0}
ul.accounts li{padding:11px 18px;border-bottom:1px solid var(--line)}
ul.accounts li:last-child{border-bottom:0}
.row{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px 10px}
.who{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.chip{display:inline-block;padding:1px 7px;border-radius:999px;background:var(--subtle);border:1px solid var(--line);color:var(--sub);font-size:.74rem;font-weight:500}
.state{display:inline-block;padding:2px 8px;border-radius:999px;font-size:.78rem;font-weight:600;background:var(--subtle);color:var(--sub);border:1px solid var(--line)}
.state.success{color:var(--ok);background:var(--ok-bg);border-color:var(--ok-line)}
.state.failed{color:var(--bad);background:var(--bad-bg);border-color:var(--bad-line)}
.meta{display:flex;flex-wrap:wrap;gap:10px;margin-top:4px;font-size:.82rem;color:var(--sub)}
.meta .rew{color:var(--ok);font-weight:600}
.note{margin:4px 0 0;white-space:pre-wrap}
.note.err{padding:6px 9px;border-radius:8px;background:var(--bad-bg);border:1px solid var(--bad-line);color:var(--bad)}
.copy{margin:0;padding:12px 18px;border-bottom:1px solid var(--line);font-size:.92rem;white-space:pre-wrap}
.tip{margin:12px 16px;padding:10px 12px;border-radius:10px;background:var(--warn-bg);border:1px solid var(--warn-line);color:var(--warn);font-size:.86rem;white-space:pre-wrap}
.tip strong{display:block;margin-bottom:2px}
.foot{padding:11px 18px;background:var(--subtle);border-top:1px solid var(--line);text-align:center}
.failed{color:var(--bad)}
"""

STATUS_LABEL = {"success": "成功", "already_signed": "已签到", "failed": "失败"}


def _page(body: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>微信通知详情</title><style>{VIEW_STYLE}</style></head>'
        f'<body><main><article>{body}</article></main></body></html>',
        status_code=status_code,
        headers=VIEW_HEADERS,
    )


def _notice_body(detail: dict) -> str:
    sent_at = detail["sent_at"]
    summary = detail.get("summary")
    bar_class = ""
    if summary and int(summary.get("failed", 0)) > 0:
        bar_class = " bad" if int(summary.get("success", 0)) + int(summary.get("already_signed", 0)) == 0 else " warn"
    elif summary is None and not detail.get("accounts"):
        bar_class = " bad"

    parts = [f'<div class="bar{bar_class}"></div><header><h1>{escape(detail["title"])}</h1>']
    if detail.get("subtitle"):
        parts.append(f'<p class="sub">{escape(detail["subtitle"])}</p>')
    else:
        parts.append(f'<time datetime="{escape(sent_at)}">{escape(sent_at.replace("T", " "))}</time>')
    parts.append('</header>')

    if detail.get("content"):
        parts.append(f'<p class="copy">{escape(detail["content"])}</p>')

    if summary:
        counts = (("账号", "total"), ("成功", "success"), ("已签", "already_signed"), ("失败", "failed"))
        parts.append('<dl aria-label="签到汇总">')
        for label, key in counts:
            count = int(summary[key])
            state = ' class="failed"' if key == "failed" and count else ""
            parts.append(f'<div><dt>{label}</dt><dd{state}>{count}</dd></div>')
        parts.append('</dl><div class="reward"><span>签到奖励</span>'
                     f'<strong class="amount">{escape(summary["reward"])}</strong></div>')

    if detail.get("facts"):
        parts.append('<ul class="facts">')
        for fact in detail["facts"]:
            emp = escape(str(fact.get("emphasis") or "normal"))
            parts.append(
                f'<li><span class="k">{escape(str(fact.get("label") or ""))}</span>'
                f'<span class="v {emp}">{escape(str(fact.get("value") or ""))}</span></li>'
            )
        parts.append('</ul>')

    if detail.get("accounts"):
        parts.append('<ul class="accounts" aria-label="账号签到结果">')
        for account in sorted(detail["accounts"], key=lambda row: row["status"] != "failed"):
            status = account["status"]
            chips = ""
            if account.get("platform"):
                chips += f'<span class="chip">{escape(str(account["platform"]))}</span>'
            if account.get("retry_count"):
                chips += f'<span class="chip">重试 {int(account["retry_count"])} 次</span>'

            meta_bits = []
            if status == "success" and account.get("message"):
                meta_bits.append(f'<span class="rew">奖励 {escape(str(account["message"]))}</span>')
            if account.get("balance"):
                meta_bits.append(f'<span class="bal">余额 {escape(str(account["balance"]))}</span>')
            meta_html = f'<div class="meta">{"".join(meta_bits)}</div>' if meta_bits else ""

            note = ""
            if status == "failed" and account.get("message"):
                note = f'<p class="note err">{escape(str(account["message"]))}</p>'
            elif status != "success" and account.get("message"):
                note = f'<p class="note">{escape(str(account["message"]))}</p>'

            parts.append(
                f'<li><div class="row"><div class="who"><strong>{escape(account["name"])}</strong>{chips}</div>'
                f'<span class="state {escape(status)}">{STATUS_LABEL[status]}</span></div>{meta_html}{note}</li>'
            )
        if detail.get("omitted_accounts"):
            parts.append(f'<li class="note">其余 {int(detail["omitted_accounts"])} 个账号请前往管理面板查看</li>')
        parts.append('</ul>')

    if detail.get("suggestion"):
        parts.append(f'<div class="tip"><strong>处理建议</strong>{escape(str(detail["suggestion"]))}</div>')

    if detail.get("footer"):
        parts.append(f'<div class="foot">{escape(str(detail["footer"]))}</div>')
    return "".join(parts)


@router.get(f"{DETAIL_VIEW_PATH}/{{token}}", response_class=HTMLResponse, include_in_schema=False)
def view_wechat_notice(token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    detail = load_shared_detail(db, token)
    if detail is None:
        return _page('<p class="copy">通知链接不存在或已过期。</p>', status_code=404)
    return _page(_notice_body(detail))
