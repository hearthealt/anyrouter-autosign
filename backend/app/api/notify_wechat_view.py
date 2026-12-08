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
:root{color-scheme:light dark;--bg:#f5f6f8;--paper:#fff;--line:#e1e5eb;--ink:#192734;--sub:#566575;--ok:#176649;--bad:#a52b35}
@media(prefers-color-scheme:dark){:root{--bg:#111820;--paper:#1a232d;--line:#344253;--ink:#f1f4f8;--sub:#bdcad8;--ok:#8bdbb9;--bad:#ffa9aa}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,"PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:42rem;margin:0 auto;padding:12px}
article{background:var(--paper);border:1px solid var(--line);border-radius:12px;overflow-wrap:anywhere}
header{padding:14px 16px}
h1{margin:0 0 2px;font-size:1.2rem;line-height:1.35}
time,.note{font-size:.86rem;color:var(--sub)}
time,dd,.amount{font-variant-numeric:tabular-nums}
dl{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:0;border-block:1px solid var(--line);background:var(--bg)}
dl>div{padding:7px 4px;text-align:center}
dl>div+div{border-inline-start:1px solid var(--line)}
dt{font-size:.78rem;color:var(--sub)}
dd{margin:0;font-size:1.15rem;font-weight:700}
ul{list-style:none;margin:0;padding:0}
li,.reward,.copy{padding:9px 16px}
li,.copy{border-top:1px solid var(--line)}
.row,.reward{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:2px 12px}
.note{margin:2px 0 0}.copy{margin:0}
.state{font-size:.86rem;font-weight:600;color:var(--sub)}
.success{color:var(--ok)}.failed{color:var(--bad)}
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
    parts = [f'<header><h1>{escape(detail["title"])}</h1>'
             f'<time datetime="{escape(sent_at)}">{escape(sent_at.replace("T", " "))}</time></header>']
    if summary := detail["summary"]:
        counts = (("账号", "total"), ("成功", "success"), ("已签", "already_signed"), ("失败", "failed"))
        parts.append('<dl aria-label="签到汇总">')
        for label, key in counts:
            count = int(summary[key])
            state = ' class="failed"' if key == "failed" and count else ""
            parts.append(f'<div><dt>{label}</dt><dd{state}>{count}</dd></div>')
        parts.append('</dl><div class="reward">签到奖励'
                     f'<strong class="amount">{escape(summary["reward"])}</strong></div>')
    if detail["accounts"]:
        parts.append('<ul aria-label="账号签到结果">')
        for account in sorted(detail["accounts"], key=lambda row: row["status"] != "failed"):
            status = account["status"]
            note = f'<p class="note">{escape(account["message"])}</p>' if account["message"] else ""
            parts.append(f'<li><div class="row"><strong>{escape(account["name"])}</strong>'
                         f'<span class="state {escape(status)}">{STATUS_LABEL[status]}</span></div>{note}</li>')
        parts.append('</ul>')
    if detail["content"]:
        parts.append(f'<p class="copy">{escape(detail["content"])}</p>')
    return "".join(parts)


@router.get(f"{DETAIL_VIEW_PATH}/{{token}}", response_class=HTMLResponse, include_in_schema=False)
def view_wechat_notice(token: str, db: Session = Depends(get_db)) -> HTMLResponse:
    detail = load_shared_detail(db, token)
    if detail is None:
        return _page('<p class="copy">通知链接不存在或已过期。</p>', status_code=404)
    return _page(_notice_body(detail))
