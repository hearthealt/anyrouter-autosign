import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.notify import create_channel, test_channel
from app.api.notify_templates import (
    NotifyTemplatePreviewRequest,
    NotifyTemplateTestSendRequest,
    list_templates,
    preview_template,
    restore_template,
    test_send_template,
    update_template,
)
from app.database import Base
from app.models import NotifyChannel, Setting
from app.schemas import NotifyChannelCreate
from app.services.notify.renderer import (
    NotificationAccountItem,
    NotificationMessage,
    NotificationSummary,
    render_feishu_card,
    render_html,
    render_markdown,
    render_plain_text,
)
from app.services.notify.templates import (
    DEFAULT_TEMPLATES,
    build_alert_notification,
    build_sign_notification,
    render_vars,
)
from app.services.notify.wechat_detail import load_shared_detail
from app.services.scheduler import send_sign_summary_notification

OPERATOR = SimpleNamespace(id=1, username="admin")


def dummy_request():
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request({"type": "http", "method": "PUT", "headers": [], "query_string": b""}, receive)


class NotifyTemplateTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine, autoflush=False)
        self.addCleanup(self.db.close)

    def test_render_vars_keeps_unknown_placeholders(self):
        result = render_vars("签到 {total} 个 {unknown_var}", {"total": 5})
        self.assertEqual(result, "签到 5 个 {unknown_var}")

    def test_templates_crud_validation_and_reset(self):
        initial = list_templates(self.db).data
        self.assertEqual(set(initial["templates"].keys()), {"sign", "alert", "test"})
        self.assertFalse(initial["customized"]["sign"])

        for bad_payload in (
            {"title": "   "},
            {"title": "OK", "panel_url": "javascript:alert(1)"},
            {"title": "OK", "max_accounts": 0},
            {"title": "OK", "unknown_key": True},
        ):
            with self.subTest(bad_payload=bad_payload), self.assertRaises(HTTPException) as exc:
                update_template("sign", bad_payload, dummy_request(), self.db, OPERATOR)
            self.assertEqual(exc.exception.status_code, 400)

        saved = update_template(
            "sign",
            {
                **DEFAULT_TEMPLATES["sign"],
                "title": "每日签到 · {status_text}",
                "panel_url": "https://panel.example.com",
                "show_balance": False,
                "max_accounts": 10,
            },
            dummy_request(),
            self.db,
            OPERATOR,
        ).data
        self.assertEqual(saved["title"], "每日签到 · {status_text}")
        self.assertEqual(saved["panel_url"], "https://panel.example.com")
        self.assertFalse(saved["show_balance"])
        self.assertEqual(saved["max_accounts"], 10)
        self.assertTrue(list_templates(self.db).data["customized"]["sign"])

        restored = restore_template("sign", dummy_request(), self.db, OPERATOR).data
        self.assertEqual(restored["title"], DEFAULT_TEMPLATES["sign"]["title"])
        self.assertFalse(list_templates(self.db).data["customized"]["sign"])

    def test_sign_renderer_semantics_escaping_and_toggles(self):
        summary = NotificationSummary(total=2, success=2, already_signed=0, failed=0, reward="$0.50")
        msg, _ = build_sign_notification(
            self.db,
            task_name="定时签到汇总",
            summary=summary,
            account_results=[
                {
                    "username": "alice<script>",
                    "platform_name": "AnyRouter",
                    "success": True,
                    "already_signed": False,
                    "reward_quota": 100000,
                    "reward_display": "$0.20",
                    "balance_display": "$12.00",
                    "message": "签到成功",
                    "retry_count": 0,
                },
                {
                    "username": "bob",
                    "platform_name": "NewAPI",
                    "success": True,
                    "already_signed": False,
                    "reward_quota": 150000,
                    "reward_display": "$0.30",
                    "balance_display": "$8.00",
                    "message": "签到成功",
                    "retry_count": 0,
                },
            ],
            template_override={
                **DEFAULT_TEMPLATES["sign"],
                "panel_url": "https://panel.example.com",
                "show_balance": True,
            },
        )
        self.assertEqual(msg.level, "success")
        html = render_html(msg)
        self.assertIn("#10b981", html)
        self.assertIn("alice&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("AnyRouter", html)
        self.assertIn("$12.00", html)
        self.assertIn("https://panel.example.com", html)

        card = render_feishu_card(msg)
        self.assertEqual(card["header"]["template"], "green")
        md = render_markdown(msg, flavor="dingtalk")
        self.assertIn("alice<script>", md)
        plain = render_plain_text(msg)
        self.assertIn("AnyRouter", plain)

    def test_alert_and_preview_bundle_support_wechat_real_names_opt_in(self):
        msg, wx_default = build_alert_notification(
            self.db,
            username="alice_secret",
            error_message="401 cookie expired",
            platform_name="AnyRouter",
            balance_display="$9.99",
            group_name="主力组",
        )
        self.assertEqual(msg.level, "danger")
        self.assertIn("AnyRouter", render_html(msg))
        self.assertIn("401 cookie expired", render_html(msg))
        self.assertNotIn("alice_secret", json.dumps(wx_default._shared_payload(), ensure_ascii=False))

        _, wx_real = build_alert_notification(
            self.db,
            username="alice_secret",
            error_message="401 cookie expired",
            platform_name="AnyRouter",
            balance_display="$9.99",
            group_name="主力组",
            template_override={**DEFAULT_TEMPLATES["alert"], "wechat_show_real_names": True},
        )
        real_payload = wx_real._shared_payload()
        self.assertIn("alice_secret", real_payload["title"])
        self.assertTrue(any(f["value"] == "401 cookie expired" for f in real_payload["facts"]))

        bundle = preview_template(
            NotifyTemplatePreviewRequest(
                kind="sign",
                channel_type="feishu",
                template={**DEFAULT_TEMPLATES["sign"], "title": "预览标题 {total}"},
            ),
            self.db,
        ).data
        self.assertEqual(bundle["title"], "预览标题 5")
        self.assertIn("html", bundle)
        self.assertIn("feishu_card", bundle)
        self.assertIn("wechat_mp", bundle)

    def test_dingtalk_and_wechat_work_webhook_url_and_template_test_send(self):
        dd_res = create_channel(
            NotifyChannelCreate(
                type="dingtalk",
                name="钉钉测试",
                config={"webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=abc"},
            ),
            dummy_request(),
            self.db,
            OPERATOR,
        )
        ww_res = create_channel(
            NotifyChannelCreate(
                type="wechat_work",
                name="企微群机器人",
                config={"webhook_url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xyz"},
            ),
            dummy_request(),
            self.db,
            OPERATOR,
        )

        ok_resp = Mock()
        ok_resp.json.return_value = {"errcode": 0}

        with patch("requests.post", return_value=ok_resp) as post:
            self.assertTrue(test_channel(dd_res.data["id"], self.db).success)
            self.assertTrue(test_channel(ww_res.data["id"], self.db).success)
            self.assertTrue(
                test_send_template(
                    NotifyTemplateTestSendRequest(
                        kind="alert",
                        channel_id=dd_res.data["id"],
                        template={**DEFAULT_TEMPLATES["alert"], "title": "自定义告警 · {username}"},
                    ),
                    self.db,
                ).success
            )

        self.assertEqual(post.call_count, 3)
        self.assertIn("oapi.dingtalk.com", post.call_args_list[0].args[0])
        self.assertIn("qyapi.weixin.qq.com", post.call_args_list[1].args[0])
        self.assertEqual(post.call_args_list[1].kwargs["json"]["msgtype"], "markdown")
        self.assertIn("自定义告警 · alice_main", post.call_args_list[2].kwargs["json"]["markdown"]["text"])

    def test_presets_scenarios_theme_style_and_notify_only_on_failure(self):
        catalog = list_templates(self.db).data
        self.assertEqual(set(catalog["presets"].keys()), {"sign", "alert", "test"})
        self.assertGreaterEqual(len(catalog["presets"]["sign"]), 3)

        with self.assertRaises(HTTPException) as bad_theme:
            update_template("sign", {**DEFAULT_TEMPLATES["sign"], "theme_style": "neon"}, dummy_request(), self.db, OPERATOR)
        self.assertEqual(bad_theme.exception.status_code, 400)

        # 场景切换：all_success / all_failed / network_error + 自定义靛蓝主题
        ok_bundle = preview_template(
            NotifyTemplatePreviewRequest(
                kind="sign",
                channel_type="feishu",
                scenario="all_success",
                template={**DEFAULT_TEMPLATES["sign"], "theme_style": "indigo"},
            ),
            self.db,
        ).data
        self.assertEqual(ok_bundle["level"], "success")
        self.assertIn("100%", ok_bundle["html"])
        self.assertIn("#6366f1", ok_bundle["html"])
        self.assertEqual(ok_bundle["feishu_card"]["header"]["template"], "indigo")

        fail_bundle = preview_template(
            NotifyTemplatePreviewRequest(kind="sign", channel_type="qq_email", scenario="all_failed", template=DEFAULT_TEMPLATES["sign"]),
            self.db,
        ).data
        self.assertEqual(fail_bundle["level"], "danger")

        net_alert = preview_template(
            NotifyTemplatePreviewRequest(kind="alert", channel_type="qq_email", scenario="network_error", template=DEFAULT_TEMPLATES["alert"]),
            self.db,
        ).data
        self.assertIn("502", net_alert["html"])

        # 仅在有失败时推送策略
        ch = create_channel(
            NotifyChannelCreate(
                type="dingtalk",
                name="仅失败告警群",
                config={"webhook_url": "https://oapi.dingtalk.com/robot/send?access_token=quiet"},
            ),
            dummy_request(),
            self.db,
            OPERATOR,
        )
        self.db.add_all([
            Setting(key="sign_notify_enabled", value="true"),
            Setting(key="sign_notify_channel_ids", value=json.dumps([ch.data["id"]])),
        ])
        self.db.commit()
        update_template(
            "sign",
            {**DEFAULT_TEMPLATES["sign"], "notify_only_on_failure": True},
            dummy_request(),
            self.db,
            OPERATOR,
        )
        ok_resp = Mock()
        ok_resp.json.return_value = {"errcode": 0}
        with patch("requests.post", return_value=ok_resp) as post:
            send_sign_summary_notification(
                self.db, "定时签到汇总", 1, 1, 0, 0, 100000, [],
                account_results=[{"username": "u1", "success": True, "already_signed": False, "reward_quota": 100000}],
            )
            self.assertEqual(post.call_count, 0)
            send_sign_summary_notification(
                self.db, "定时签到汇总", 1, 0, 0, 1, 0, [{"username": "u1", "message": "失败"}],
                account_results=[{"username": "u1", "success": False, "already_signed": False, "message": "失败"}],
            )
            self.assertEqual(post.call_count, 1)


if __name__ == "__main__":
    unittest.main()
