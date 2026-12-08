import asyncio
import base64
import hashlib
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.backup import export_backup
from app.api.deps import get_current_user
from app.api.notify import create_channel, get_channels, test_channel as send_test, update_channel
from app.api.notify_providers import list_providers, reset_provider, update_provider
from app.api.notify_wechat import binding_status, create_binding, receive_callback, verify_callback
from app.config import settings
from app.database import Base
from app.main import app
from app.models import AccountNotify, NotifyChannel
from app.models.notify import WeChatBinding
from app.schemas import NotifyChannelCreate, NotifyChannelUpdate
from app.services.notify.providers import ENV_FIELDS, MANAGED_EMAIL, WECHAT_MP
from app.services.notify.wechat_api import WeChatAPIError, create_qr_url
from app.services.scheduler import send_global_notification, send_health_alert_for_account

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
        engine = create_engine("sqlite://")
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

    def test_only_signed_callback_is_public(self):
        routes = [route for route in app.routes if route.path.startswith((
            "/api/v1/notify/wechat", "/api/v1/settings/notify-providers",
        ))]
        self.assertEqual(len(routes), 7)
        self.assertEqual(sum(route.path.endswith("/callback") for route in routes), 2)
        for route in routes:
            calls = [dependency.call for dependency in route.dependant.dependencies]
            self.assertEqual(get_current_user in calls, not route.path.endswith("/callback"))
