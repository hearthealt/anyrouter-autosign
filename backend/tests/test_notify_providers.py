import asyncio
import base64
import hashlib
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode, urlsplit

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from fastapi import HTTPException, Request, Response
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.backup import export_backup
from app.api.deps import get_current_user
from app.api.notify import create_channel, get_channels, get_wechat_detail, test_channel as send_test, update_channel
from app.api.notify_providers import list_providers, reset_provider, update_provider
from app.api.notify_wechat import binding_status, create_binding, receive_callback, verify_callback
from app.api.notify_wechat_view import view_wechat_notice
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import AccountNotify, NotifyChannel, Setting
from app.models.notify import WeChatBinding, WeChatNotificationDetail
from app.schemas import NotifyChannelCreate, NotifyChannelUpdate
from app.services.notify.providers import ENV_FIELDS, MANAGED_EMAIL, WECHAT_MP, create_channel_notifier
from app.services.notify.wechat_api import WeChatAPIError, create_qr_url
from app.services.notify.wechat_detail import DETAIL_LINK_TTL_SECONDS, WeChatNotice, WeChatSignSummary, load_shared_detail
from app.services.notify.wechat_mp import WeChatMPNotify
from app.services.scheduler import send_global_notification, send_health_alert_for_account, send_sign_summary_notification

OPERATOR = SimpleNamespace(id=1, username="admin")
OTHER = SimpleNamespace(id=2, username="other")
APP_ID = "wx_sample"
TOKEN = "sampleBindingToken"
QR_URL = "https://example.invalid/wechat.png"


def request(params=None, body=b""):
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    return Request({
        "type": "http", "method": "POST" if body else "GET", "headers": [],
        "query_string": urlencode(params or {}).encode(),
    }, receive)


async def anonymous_get(path):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app({
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
        "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"panel.example")], "server": ("panel.example", 443),
    }, receive, send)
    start = messages[0]
    return start["status"], dict(start["headers"]), messages[1]["body"].decode()


def signed_query(*parts):
    timestamp, nonce = str(int(time.time())), "testNonce"
    signature = hashlib.sha1("".join(sorted((TOKEN, timestamp, nonce, *parts))).encode()).hexdigest()
    query = {"timestamp": timestamp, "nonce": nonce}
    if parts:
        return {**query, "msg_signature": signature, "encrypt_type": "aes"}
    return {**query, "signature": signature}


def event(openid, event_type, scene):
    return (f"<xml><FromUserName>{openid}</FromUserName><MsgType>event</MsgType>"
            f"<Event>{event_type}</Event><EventKey>{scene}</EventKey></xml>").encode()


def encrypt(text, key, app_id):
    pad = PKCS7(256).padder()
    data = b"0" * 16 + len(text).to_bytes(4, "big") + text + app_id.encode()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(key[:16])).encryptor()
    return base64.b64encode(encryptor.update(pad.update(data) + pad.finalize()) + encryptor.finalize()).decode()


class NotifyProviderTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine, autoflush=False)
        self.addCleanup(self.db.close)
        values = {env: "" for fields in ENV_FIELDS.values() for env in fields.values()}
        values.update(qq_smtp_from="sender@qq.com", qq_smtp_auth_code="mailFixtureSecret",
                      wechat_mp_app_id=APP_ID, wechat_mp_app_secret="weChatFixtureSecret",
                      wechat_mp_template_id="sample_template", wechat_mp_qr_url=QR_URL, wechat_mp_callback_token=TOKEN)
        self.enterContext(patch.multiple(settings, **values))

    def add_channel(self, kind, config, name=""):
        result = create_channel(NotifyChannelCreate(type=kind, name=name, config=config), request(), self.db, OPERATOR)
        return self.db.get(NotifyChannel, result.data["id"])

    def test_provider_settings_override_env_and_do_not_expose_secrets(self):
        status = list_providers(self.db).data
        self.assertTrue(status[MANAGED_EMAIL]["ready"])
        self.assertFalse(status[MANAGED_EMAIL]["overridden"])
        self.assertTrue(status[WECHAT_MP]["can_bind"])
        self.assertNotIn(settings.wechat_mp_app_secret, json.dumps(status))
        self.assertNotIn(TOKEN, json.dumps(status))

        stored = update_provider(MANAGED_EMAIL, {"smtp_from": "override@qq.com", "auth_code": "dbFixtureSecret"},
                                 request(), self.db, OPERATOR).data
        self.assertTrue(stored["overridden"])
        self.assertEqual(stored["values"], {
            "smtp_host": "smtp.qq.com", "smtp_port": "465", "smtp_from": "override@qq.com",
        })
        self.assertTrue(stored["secrets"]["auth_code"])
        self.assertNotIn("dbFixtureSecret", json.dumps(stored))

        backup = export_backup(request(), include_credentials=True, db=self.db, current_user=OPERATOR)

        async def read_backup():
            return b"".join([chunk async for chunk in backup.body_iterator])

        self.assertNotIn(b"dbFixtureSecret", asyncio.run(read_backup()))
        restored = reset_provider(MANAGED_EMAIL, request(), self.db, OPERATOR).data
        self.assertEqual(restored["values"]["smtp_from"], "sender@qq.com")
        self.assertFalse(restored["overridden"])

    def test_qq_test_sign_and_health_use_selected_recipient(self):
        channel = self.add_channel(MANAGED_EMAIL, {"to_email": "target@example.invalid", "username": "ignored@elsewhere.invalid"})
        self.assertEqual(channel.name, "target@example.invalid")
        self.assertEqual(json.loads(channel.config), {"to_email": "target@example.invalid"})
        self.db.add(AccountNotify(account_id=42, channel_id=channel.id, is_enabled=True,
                                  notify_config=json.dumps({"to_email": "must-not-use@example.invalid"})))
        self.db.commit()
        with patch("app.services.notify.email.smtplib.SMTP_SSL") as smtp:
            self.assertTrue(send_test(channel.id, self.db).success)
            send_global_notification(self.db, "签到", "ok", [channel.id])
            send_health_alert_for_account(self.db, SimpleNamespace(id=42, username="account", health_message="test"))
        self.assertEqual(smtp.call_count, 3)
        for call in smtp.call_args_list:
            self.assertEqual(call.args, ("smtp.qq.com", 465))
        self.assertEqual(smtp.return_value.login.call_args.args, ("sender@qq.com", settings.qq_smtp_auth_code))
        self.assertEqual([c.args[1] for c in smtp.return_value.sendmail.call_args_list], [["target@example.invalid"]] * 3)

    def test_non_qq_smtp_uses_configured_port_and_verifies_starttls(self):
        result = update_provider(MANAGED_EMAIL, {
            "smtp_host": "smtp.example.invalid", "smtp_port": "587", "smtp_from": "sender@example.invalid",
            "auth_code": "smtpFixtureSecret",
        }, request(), self.db, OPERATOR).data
        self.assertTrue(result["ready"])
        self.assertEqual(result["values"]["smtp_port"], "587")
        self.assertNotIn("smtpFixtureSecret", json.dumps(result))
        channel = self.add_channel(MANAGED_EMAIL, {"to_email": "target@example.invalid"})
        with patch("app.services.notify.email.smtplib.SMTP") as smtp:
            self.assertTrue(send_test(channel.id, self.db).success)
        smtp.assert_called_once_with("smtp.example.invalid", 587, timeout=10)
        server = smtp.return_value
        self.assertEqual([call[0] for call in server.mock_calls], ["starttls", "login", "sendmail", "quit"])
        self.assertTrue(server.starttls.call_args.kwargs["context"].check_hostname)
        server.login.assert_called_once_with("sender@example.invalid", "smtpFixtureSecret")
        self.assertEqual(server.sendmail.call_args.args[1], ["target@example.invalid"])

    def test_smtp_endpoint_validation_and_credentials_do_not_follow_host_changes(self):
        for data in ({"smtp_host": "https://smtp.example.invalid"}, {"smtp_port": "65536"},
                     {"smtp_port": "0"}, {"smtp_host": "smtp.example.invalid"}):
            with self.subTest(data=data), self.assertRaises(HTTPException) as error:
                update_provider(MANAGED_EMAIL, data, request(), self.db, OPERATOR)
            self.assertEqual(error.exception.status_code, 400)

        # A .env-only SMTP provider works without any historical QQ credentials.
        settings.qq_smtp_from = settings.qq_smtp_auth_code = ""
        settings.smtp_host = "relay.example.invalid"
        settings.smtp_port = "587"
        settings.smtp_from = "sender@example.invalid"
        settings.smtp_password = "envFixtureSecret"
        status = list_providers(self.db).data[MANAGED_EMAIL]
        self.assertTrue(status["ready"])
        self.assertEqual(status["values"]["smtp_host"], "relay.example.invalid")
        self.assertEqual(status["values"]["smtp_port"], "587")

    def test_plain_follow_binds_only_matching_request_and_is_idempotent(self):
        with patch("app.services.notify.wechat_binding.create_qr_url", return_value=("https://example.invalid/dynamic", 300)) as qr:
            binding = create_binding(False, self.db, OPERATOR).data
            other = create_binding(False, self.db, OPERATOR).data
        identifier = binding["id"]
        self.assertEqual(qr.call_args_list[0].args[1], identifier)
        self.assertIsNone(binding["code"])
        self.assertEqual(binding_status(identifier, self.db, OTHER).data["status"], "expired")
        self.assertEqual(verify_callback(request({**signed_query(), "echostr": "1234"}), self.db), "1234")

        body = event("openid_first", "subscribe", f"qrscene_{identifier}")
        with self.assertRaises(HTTPException) as failure:
            asyncio.run(receive_callback(request({}, body), self.db))
        self.assertEqual(failure.exception.status_code, 403)
        self.assertEqual(binding_status(identifier, self.db, OPERATOR).data["status"], "pending")
        self.assertEqual(asyncio.run(receive_callback(request(signed_query(), body), self.db)), "success")
        asyncio.run(receive_callback(request(signed_query(), event("openid_second", "SCAN", identifier)), self.db))
        self.assertEqual(binding_status(identifier, self.db, OPERATOR).data, {"status": "bound", "openid": "openid_first"})
        self.assertEqual(binding_status(other["id"], self.db, OPERATOR).data["status"], "pending")
        asyncio.run(receive_callback(request(signed_query(), event("openid_second", "SCAN", other["id"])), self.db))
        self.assertEqual(binding_status(other["id"], self.db, OPERATOR).data["openid"], "openid_second")
        channel = self.add_channel(WECHAT_MP, {"binding_id": identifier, "openid": "ignored", "app_secret": "ignored"})
        self.assertEqual(json.loads(channel.config), {"app_id": APP_ID, "openid": "openid_first"})
        self.assertNotIn("app_secret", get_channels(self.db).data[0].config)

    def test_plain_json_callback_matches_fixed_code_with_prefix_and_logs_result(self):
        binding = create_binding(True, self.db, OPERATOR).data
        with self.assertLogs("app.api.notify_wechat", "INFO") as log:
            no_scene = event("private_openid", "subscribe", "")
            self.assertEqual(asyncio.run(receive_callback(request(signed_query(), no_scene), self.db)), "success")
            self.assertEqual(binding_status(binding["id"], self.db, OPERATOR).data["status"], "pending")
            text = json.dumps({"FromUserName": "private_openid", "MsgType": "text",
                               "Content": f"绑定码：{binding['code'].lower()}"}, ensure_ascii=False).encode()
            self.assertEqual(asyncio.run(receive_callback(request(signed_query(), text), self.db)), "success")
        self.assertEqual(binding_status(binding["id"], self.db, OPERATOR).data["openid"], "private_openid")
        output = "\n".join(log.output)
        self.assertIn("没有绑定场景", output)
        self.assertIn("已绑定接收者 OpenID", output)
        for private in (binding["code"], "private_openid", TOKEN):
            self.assertNotIn(private, output)

    def test_fixed_qr_code_fallback_with_encrypted_callback(self):
        key = bytes(range(32))
        settings.wechat_mp_encoding_aes_key = base64.b64encode(key).decode().rstrip("=")
        with patch("app.services.notify.wechat_binding.create_qr_url", side_effect=WeChatAPIError(48001)):
            binding = create_binding(False, self.db, OPERATOR).data
        self.assertEqual(binding["qr_url"], QR_URL)
        self.assertRegex(binding["code"], "^[A-F0-9]{10}$")
        text = (f"<xml><FromUserName>openid_code</FromUserName><MsgType>text</MsgType>"
                f"<Content>{binding['code']}</Content></xml>").encode()
        with self.assertRaises(HTTPException) as failure:
            asyncio.run(receive_callback(request(signed_query(), text), self.db))
        self.assertEqual(failure.exception.status_code, 403)
        for app_id in ("wx_wrong", APP_ID):
            wire = encrypt(text, key, app_id)
            params = signed_query(wire)
            params.pop("encrypt_type")
            cb = request(params, json.dumps({"Encrypt": wire}).encode())
            if app_id != APP_ID:
                with self.assertRaises(HTTPException) as failure:
                    asyncio.run(receive_callback(cb, self.db))
                self.assertEqual(failure.exception.status_code, 400)
            else:
                self.assertEqual(asyncio.run(receive_callback(cb, self.db)), "success")
        self.assertEqual(binding_status(binding["id"], self.db, OPERATOR).data["openid"], "openid_code")
        self.assertIsNone(self.db.get(WeChatBinding, binding["id"]).code)

    def test_manual_openid_works_without_callback_but_not_after_switching_appid(self):
        settings.wechat_mp_callback_token = ""
        channel = self.add_channel(WECHAT_MP, {"openid": "openid_manual"})
        with patch("app.services.notify.wechat_mp.call_wechat", return_value={"errcode": 0}) as send:
            self.assertTrue(send_test(channel.id, self.db).success)
            self.assertEqual(send.call_args.args[2]["touser"], "openid_manual")
            settings.wechat_mp_app_id = "wx_replacement"
            self.assertFalse(send_test(channel.id, self.db).success)
            self.assertEqual(send.call_count, 1)
            update_channel(channel.id, NotifyChannelUpdate(config={"openid": "openid_new"}), request(), self.db, OPERATOR)
            self.assertTrue(send_test(channel.id, self.db).success)
            self.assertEqual(send.call_args.args[2]["touser"], "openid_new")

    def test_official_qr_request_and_cache(self):
        first, second, third = [Mock(status_code=200) for _ in range(3)]
        first.json.return_value = {"access_token": "fixture_token", "expires_in": 7200}
        second.json.return_value = third.json.return_value = {"ticket": "+/?=", "expire_seconds": 299}
        config = {"app_id": APP_ID, "app_secret": "fixture"}
        with patch("app.services.notify.wechat_api._tokens", {}), \
             patch("app.services.notify.wechat_api.requests.request", side_effect=[first, second, third]) as http:
            url, ttl = create_qr_url(config, "identifier", 300)
            self.assertTrue(url.endswith("%2B%2F%3F%3D"))
            self.assertEqual(ttl, 299)
            create_qr_url(config, "other", 300)
        self.assertEqual(http.call_count, 3)
        self.assertEqual(http.call_args_list[1].args[1], "https://api.weixin.qq.com/cgi-bin/qrcode/create")
        self.assertEqual(http.call_args_list[1].kwargs["json"], {
            "expire_seconds": 300, "action_name": "QR_STR_SCENE", "action_info": {"scene": {"scene_str": "identifier"}},
        })

    def test_detail_origin_is_optional_and_only_accepts_a_public_https_origin(self):
        settings.wechat_mp_detail_origin = "https://env.panel.example/"
        self.assertEqual(list_providers(self.db).data[WECHAT_MP]["values"]["detail_origin"], "https://env.panel.example")
        for origin in ("http://panel.example", "https://127.0.0.1", "https://panel.local", "https://panel.example/a",
                       "https://user:pass@panel.example", "https://panel.example?x=1", "https://panel.example:99999"):
            with self.subTest(origin=origin), self.assertRaises(HTTPException) as failure:
                update_provider(WECHAT_MP, {"detail_origin": origin}, request(), self.db, OPERATOR)
            self.assertEqual(failure.exception.status_code, 400)
        saved = update_provider(WECHAT_MP, {"detail_origin": "https://Panel.Example:443/"}, request(), self.db, OPERATOR).data
        self.assertEqual(saved["values"]["detail_origin"], "https://panel.example")
        cleared = update_provider(WECHAT_MP, {"detail_origin": ""}, request(), self.db, OPERATOR).data
        self.assertTrue(cleared["ready"])
        self.assertEqual(cleared["values"]["detail_origin"], "")

    def test_scheduled_wechat_previews_share_a_complete_snapshot_and_retries_get_a_new_one(self):
        settings.wechat_mp_detail_origin = "https://panel.example/"
        channels = [self.add_channel(WECHAT_MP, {"openid": f"openid_{i}"}) for i in (1, 2)]
        self.db.add_all([
            Setting(key="sign_notify_enabled", value="true"),
            Setting(key="sign_notify_channel_ids", value=json.dumps([channel.id for channel in channels])),
        ])
        self.db.commit()
        failures = [{"username": f"private_account_{i}", "message": "异常原因：" + "很长的错误消息" * 30} for i in range(12)]
        failures[-1]["message"] = "请求超时；Authorization: Bearer fake-upstream-secret"
        results = [
            {"username": "account_success", "message": "获得 $1.00", "success": True, "already_signed": False,
             "reward_quota": 500000, "reward_display": "$1.00"},
            {"username": "account_already", "message": "今日已签到", "success": True, "already_signed": True},
            *[{**item, "success": False, "already_signed": False} for item in failures],
        ]
        with patch("app.services.notify.wechat_mp.call_wechat", return_value={"errcode": 0}) as send:
            send_sign_summary_notification(self.db, "定时签到汇总", 14, 1, 1, 12, 500000, failures, account_results=results)
            payloads = [call.args[2] for call in send.call_args_list]
            self.assertEqual({payload["touser"] for payload in payloads}, {"openid_1", "openid_2"})
            first, second = payloads
            self.assertEqual(first["url"], second["url"])
            self.assertRegex(first["url"], r"^https://panel\.example/api/v1/notify/wechat/view/[A-Za-z0-9_-]{32}$")
            values = {key: field["value"] for key, field in first["data"].items()}
            self.assertEqual(set(values), {"keyword1", "keyword2", "keyword3", "keyword4"})
            self.assertEqual(values["keyword1"], "完成 2/14 · 失败 12")
            self.assertEqual(values["keyword2"], "AnyRouter")
            self.assertEqual(values["keyword4"], "奖励 $1.00")
            self.assertTrue(all(len(value) <= 20 for value in values.values()))
            self.assertNotIn("private_account", json.dumps(first))
            self.assertNotIn("openid_1", first["url"])
            self.assertEqual(self.db.query(WeChatNotificationDetail).count(), 1)

            token = first["url"].rsplit("/", 1)[1]
            stored = self.db.query(WeChatNotificationDetail).one()
            self.assertNotEqual(stored.id, token)
            self.assertNotIn(token, stored.payload)
            snapshot = load_shared_detail(self.db, token)
            self.assertEqual(snapshot["summary"]["failed"], 12)
            self.assertEqual(snapshot["summary"]["reward"], "$1.00")
            self.assertEqual([item["status"] for item in snapshot["accounts"][:2]], ["success", "already_signed"])
            self.assertEqual(snapshot["accounts"][0], {"name": "账号 01", "status": "success", "message": "+$1.00"})
            self.assertEqual(snapshot["accounts"][-1], {"name": "账号 14", "status": "failed", "message": "上游请求超时。"})
            self.assertEqual(snapshot["accounts"][2]["message"], "")
            for private in ("openid_", "private_account_", "fake-upstream-secret", "很长的错误消息"):
                self.assertNotIn(private, stored.payload)
            self.assertEqual(snapshot["sent_at"][:16].replace("T", " "), values["keyword3"])

            send_sign_summary_notification(self.db, "定时签到重试汇总", 1, 1, 0, 0, 500000, [], account_results=results[:1])
            retry = send.call_args.args[2]
            self.assertNotEqual(retry["url"], first["url"])
            self.assertEqual(retry["data"]["keyword1"]["value"], "完成 1/1")
            self.assertEqual(retry["data"]["keyword4"]["value"], "奖励 $1.00")
            self.assertEqual(self.db.query(WeChatNotificationDetail).count(), 2)
            self.assertEqual(load_shared_detail(self.db, token), snapshot)

    def test_wechat_sign_preview_shows_no_new_reward_and_distinguishes_all_already_signed(self):
        for already_signed, reward, expected in ((0, "$0.0000", "完成 5/5"), (5, "$0.00", "全部已签到")):
            with self.subTest(already_signed=already_signed):
                summary = WeChatSignSummary(5, 5 - already_signed, already_signed, 0, reward)
                data = WeChatMPNotify._build_template_data(WeChatNotice("签到", summary=summary), "")
                self.assertEqual(data["keyword1"]["value"], expected)
                self.assertEqual(data["keyword4"]["value"], "无新增奖励")

    def test_wechat_sign_preview_does_not_truncate_counts_or_long_rewards(self):
        reward = "123456 次数、234567 赠送积分、9876 次请求"
        for summary, expected in (
            (WeChatSignSummary(12345, 2000, 345, 10000, reward), "完2345/12345 败10000"),
            (WeChatSignSummary(9123456, 1234567, 0, 7888889, reward), "失败 7888889"),
        ):
            for url, hint in (("", "奖励见签到日志"), ("https://panel.example/detail", "奖励见详情")):
                with self.subTest(total=summary.total, has_detail=bool(url)):
                    data = WeChatMPNotify._build_template_data(WeChatNotice("签到", summary=summary), url)
                    self.assertEqual(data["keyword1"]["value"], expected)
                    self.assertEqual(data["keyword4"]["value"], hint)
                    self.assertTrue(all(len(field["value"]) <= 20 for field in data.values()))

    def test_wechat_health_preview_and_shared_detail_do_not_include_account_or_error(self):
        channel = self.add_channel(WECHAT_MP, {"openid": "openid_manual"})
        account = SimpleNamespace(id=42, username="private_account", health_message="private_error")
        self.db.add(AccountNotify(account_id=account.id, channel_id=channel.id, is_enabled=True))
        self.db.commit()
        with patch("app.services.notify.wechat_mp.call_wechat", return_value={"errcode": 0}) as send:
            send_health_alert_for_account(self.db, account)
            text_only = send.call_args.args[2]
            self.assertNotIn("url", text_only)
            self.assertEqual(text_only["data"]["keyword1"]["value"], "凭证异常")
            self.assertEqual(text_only["data"]["keyword4"]["value"], "请检查账号凭证")

            settings.wechat_mp_detail_origin = "https://panel.example"
            send_health_alert_for_account(self.db, account)
            linked = send.call_args.args[2]
            self.assertEqual(linked["data"]["keyword1"]["value"], "凭证异常")
            self.assertEqual(linked["data"]["keyword4"]["value"], "查看原因")
            detail = load_shared_detail(self.db, linked["url"].rsplit("/", 1)[1])
            self.assertEqual(detail["title"], "账号凭证异常")
            self.assertEqual(detail["content"], "请检查账号凭证后重试。")
            for value in (account.username, account.health_message):
                self.assertNotIn(value, json.dumps([text_only, linked, detail]))

    def test_wechat_channel_test_can_open_a_detail_and_expired_snapshots_are_unavailable(self):
        channel = self.add_channel(WECHAT_MP, {"openid": "openid_manual"})
        with patch("app.services.notify.wechat_mp.call_wechat", return_value={"errcode": 0}) as send:
            self.assertTrue(send_test(channel.id, self.db).success)
            text_only = send.call_args.args[2]
            self.assertNotIn("url", text_only)
            self.assertEqual(text_only["data"]["keyword1"]["value"], "测试 · 完成 4/5 · 失败 1")
            self.assertEqual(text_only["data"]["keyword4"]["value"], "奖励 $0.65")
            self.assertEqual(self.db.query(WeChatNotificationDetail).count(), 0)
            settings.wechat_mp_detail_origin = "https://panel.example"
            before = int(time.time())
            self.assertTrue(send_test(channel.id, self.db).success)
            payload = send.call_args.args[2]
            self.assertEqual(payload["data"]["keyword1"]["value"], "测试 · 完成 4/5 · 失败 1")
            self.assertEqual(payload["data"]["keyword4"]["value"], "奖励 $0.65")
            token = payload["url"].rsplit("/", 1)[1]
            detail = load_shared_detail(self.db, token)
            self.assertEqual(detail["title"], "签到推送测试（示例）")
            self.assertEqual(detail["summary"], {"total": 5, "success": 3, "already_signed": 1, "failed": 1, "reward": "$0.65"})
            self.assertEqual([item["name"] for item in detail["accounts"]], [f"演示账号 {i:02d}" for i in range(1, 6)])
            self.assertEqual([item["status"] for item in detail["accounts"]], ["success", "success", "already_signed", "failed", "success"])
            self.assertEqual([item["message"] for item in detail["accounts"] if item["status"] == "success"], ["+$0.20", "+$0.30", "+$0.15"])
            self.assertIn("模拟失败", detail["accounts"][3]["message"])
            stored = self.db.query(WeChatNotificationDetail).one()
            self.assertGreaterEqual(stored.expires_at, before + DETAIL_LINK_TTL_SECONDS)
            self.assertLessEqual(stored.expires_at, int(time.time()) + DETAIL_LINK_TTL_SECONDS)
            record_id = stored.id
            stored.expires_at = 0
            self.db.commit()
            expired = view_wechat_notice(token, self.db)
            self.assertEqual(expired.status_code, 404)
            self.assertEqual(expired.headers["cache-control"], "no-store")
            self.assertIn("通知链接不存在或已过期", expired.body.decode())
            self.assertNotIn("演示账号", expired.body.decode())
            self.assertTrue(send_test(channel.id, self.db).success)
            self.assertIsNone(self.db.get(WeChatNotificationDetail, record_id))

    def test_new_link_opens_standalone_html_without_an_admin_session(self):
        notice = WeChatNotice(
            "签到 & 汇总 <示例>", summary=WeChatSignSummary(2, 1, 0, 1, "$1.00"),
            account_results=[
                {"username": "actual-account-1", "success": True, "already_signed": False},
                {"username": "actual-account-2", "success": False, "already_signed": False,
                 "message": "连接失败：fixture-raw-upstream-error"},
            ],
        )
        path = urlsplit(notice.detail_url(self.db, "https://panel.example")).path
        legacy_id = "f" * 32
        legacy = {"title": "旧通知", "content": "仅面板可见"}
        self.db.add(WeChatNotificationDetail(
            id=legacy_id, payload=json.dumps(legacy), expires_at=int(time.time()) + 3600,
        ))
        self.db.commit()

        with patch.dict(app.dependency_overrides, {get_db: lambda: self.db}):
            status, headers, body = asyncio.run(anonymous_get(path))
            self.assertEqual(status, 200)
            self.assertTrue(headers[b"content-type"].startswith(b"text/html"))
            self.assertEqual(headers[b"cache-control"], b"no-store")
            self.assertEqual(headers[b"referrer-policy"], b"no-referrer")
            self.assertEqual(headers[b"x-robots-tag"], b"noindex, nofollow")
            self.assertNotIn(b"set-cookie", headers)
            self.assertIn("签到 &amp; 汇总 &lt;示例&gt;", body)
            self.assertIn("无法连接上游服务", body)
            self.assertLess(body.index("账号 02"), body.index("账号 01"))
            for text in ("actual-account-", "fixture-raw-upstream-error", "href=", "<script", "/login"):
                self.assertNotIn(text, body)

            prefix, token = path.rsplit("/", 1)
            changed_token = token[:-1] + ("a" if token[-1] != "a" else "b")
            for invalid in ("too-short", changed_token, legacy_id):
                self.assertEqual(asyncio.run(anonymous_get(f"{prefix}/{invalid}"))[0], 404)
            for protected in (f"/api/v1/notify/wechat/details/{legacy_id}", "/api/v1/notify/channels"):
                self.assertIn(asyncio.run(anonymous_get(protected))[0], (401, 403))
        self.assertEqual(get_wechat_detail(legacy_id, Response(), self.db).data, legacy)

    def test_wechat_still_sends_a_preview_if_detail_storage_fails(self):
        settings.wechat_mp_detail_origin = "https://panel.example"
        channel = self.add_channel(WECHAT_MP, {"openid": "openid_manual"})
        notifier = create_channel_notifier(self.db, channel.type, json.loads(channel.config))
        with (
            patch.object(self.db, "execute", side_effect=SQLAlchemyError("test")),
            patch("app.services.notify.wechat_mp.call_wechat", return_value={"errcode": 0}) as send,
        ):
            self.assertTrue(notifier.test(self.db))
        payload = send.call_args.args[2]
        self.assertNotIn("url", payload)
        self.assertEqual(payload["data"]["keyword4"]["value"], "奖励 $0.65")

    def test_only_signed_callback_and_token_scoped_view_are_public(self):
        routes = [route for route in app.routes if route.path.startswith((
            "/api/v1/notify/wechat", "/api/v1/settings/notify-providers",
        ))]
        self.assertEqual(len(routes), 9)
        self.assertIn("/api/v1/notify/wechat/details/{detail_id}", {route.path for route in routes})
        self.assertEqual(sum(route.path.endswith("/callback") for route in routes), 2)
        self.assertEqual({frozenset(route.methods) for route in routes if route.path.endswith("/view/{token}")},
                         {frozenset({"GET"})})
        for route in routes:
            calls = [dependency.call for dependency in route.dependant.dependencies]
            self.assertEqual(get_current_user in calls, not route.path.endswith(("/callback", "/view/{token}")))
