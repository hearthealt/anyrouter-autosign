import json
import unittest
from contextlib import ExitStack
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException, Request

from app.api.accounts import _create_account_record, update_account
from app.models import Account
from app.schemas import AccountCreate, AccountUpdate
from app.services.account_session import get_new_api_credential_method, persist_login_result


JWT_LOGIN_RESULT = {"auth_scheme": "new_api_refresh", "refresh_token": "issued.fixture", "user_id": "42"}


class AccountUpdateTests(unittest.TestCase):
    def setUp(self):
        self.account = Account(
            id=1, platform_id=3, anyrouter_user_id=42, username="demo", is_active=True,
            session_cookie="saved-session", login_username="saved-user", login_password="saved-password",
        )
        self.db = Mock()
        self.db.query.return_value.filter.return_value.first.return_value = self.account
        self.request = Request({"type": "http", "headers": [], "method": "PUT", "path": "/api/v1/accounts/1"})
        self.user = SimpleNamespace(id=1, username="demo-admin")
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.platform = self.mock("get_platform_by_id", SimpleNamespace(id=3))
        self.mock("get_platform_config", {
            "adapter_type": "new_api", "base_url": "https://platform.invalid", "user_api": "/user", "console_url": "/console",
        })
        self.mock("get_platform_adapter", SimpleNamespace(capabilities=SimpleNamespace(supports_tokens=False)))
        self.resolve = self.mock("resolve_session_cookie", (True, {"session_cookie": "verified-session", "user_id": "42"}))
        self.credential = self.mock("build_transient_credential", SimpleNamespace(is_usable=True))
        self.user_info = self.mock("anrouter_service.get_user_info", (True, {"id": 42, "username": "demo"}))
        self.mock("find_existing_account", None)
        self.mock("build_account_response", {"id": 1})
        self.mock("log_action", None)
        self.mock("publish_event", None)

    def mock(self, name, value):
        return self.stack.enter_context(patch(f"app.api.accounts.{name}", return_value=value))

    def update(self, **fields):
        return update_account(1, AccountUpdate(**fields), self.request, self.db, self.user)

    def test_note_and_group_do_not_check_or_overwrite_credentials(self):
        self.account.credential_method = "none"
        self.account.auth_type = "new_api_refresh"
        self.account.auth_data = '{"refresh_token": "issued.fixture"}'
        self.assertTrue(self.update(note="updated", group_id=5).success)
        self.platform.assert_not_called()
        self.resolve.assert_not_called()
        self.db.commit.assert_called_once()
        self.assertEqual((self.account.note, self.account.group_id), ("updated", 5))
        self.assertEqual((self.account.session_cookie, self.account.login_password), ("saved-session", "saved-password"))
        self.assertEqual((self.account.credential_method, self.account.auth_type), ("none", "new_api_refresh"))
        self.assertEqual(json.loads(self.account.auth_data)["refresh_token"], "issued.fixture")

    def test_password_only_uses_saved_username(self):
        self.assertTrue(self.update(login_password="replacement").success)
        self.assertEqual(self.resolve.call_args.kwargs["login_username"], "saved-user")
        self.assertTrue(self.resolve.call_args.kwargs["prefer_login"])
        self.assertEqual(self.account.login_password, "replacement")

    def test_proxy_save_does_not_refresh_or_replace_credentials(self):
        self.account.login_password = None
        self.account.credential_method = "none"
        self.account.auth_type = "new_api_refresh"
        self.account.auth_data = '{"refresh_token": "issued.fixture"}'
        self.account.health_status = "unhealthy"
        self.account.health_message = "Previous route failed"
        self.account.last_health_check = datetime.now()
        self.user_info.return_value = (False, {"code": "UPSTREAM_CHALLENGE", "message": "接口仍返回反爬挑战"})

        proxy = "http://proxy.invalid:8080"
        self.assertTrue(self.update(proxy_mode="custom", proxy_url=proxy, note="changed").success)
        self.assertEqual((self.account.proxy_mode, self.account.proxy_url, self.account.note), ("custom", proxy, "changed"))
        self.assertEqual((self.account.health_status, self.account.health_message, self.account.last_health_check), ("unknown", None, None))
        self.assertEqual((self.account.credential_method, self.account.auth_type), ("none", "new_api_refresh"))
        self.assertEqual(json.loads(self.account.auth_data)["refresh_token"], "issued.fixture")
        self.assertEqual(self.account.session_cookie, "saved-session")
        self.platform.assert_not_called()
        self.resolve.assert_not_called()
        self.credential.assert_not_called()
        self.user_info.assert_not_called()
        self.db.commit.assert_called_once()

    def test_proxy_only_update_can_switch_back_to_direct(self):
        self.account.proxy_mode = "custom"
        self.account.proxy_url = "http://proxy.invalid:8080"
        self.assertTrue(self.update(proxy_mode="direct").success)
        self.assertEqual((self.account.proxy_mode, self.account.proxy_url), ("direct", None))
        self.user_info.assert_not_called()

    def test_proxy_only_update_rejects_invalid_address_without_saving(self):
        for url in (None, "socks5://proxy.invalid:8080", "http://proxy.invalid:broken", "http://[broken"):
            with self.subTest(url=url), self.assertRaises(HTTPException) as error:
                self.update(proxy_mode="custom", proxy_url=url)
            self.assertEqual(error.exception.status_code, 400)
        self.assertIsNone(self.account.proxy_url)
        self.user_info.assert_not_called()
        self.db.commit.assert_not_called()

    def test_proxy_changes_with_new_credentials_still_verify_on_the_new_route(self):
        proxy = "http://proxy.invalid:8080"
        self.user_info.return_value = (False, {"code": "UPSTREAM_CHALLENGE", "message": "接口仍返回反爬挑战"})
        with self.assertRaises(HTTPException):
            self.update(proxy_mode="custom", proxy_url=proxy, login_password="replacement")
        self.assertEqual(self.user_info.call_args.kwargs["proxy_mode"], "custom")
        self.assertEqual(self.user_info.call_args.kwargs["proxy_url"], proxy)
        self.assertIsNone(self.account.proxy_url)
        self.db.commit.assert_not_called()

    def test_new_incomplete_login_configuration_is_rejected(self):
        self.account.login_password = None
        with self.assertRaises(HTTPException) as error:
            self.update(login_username="changed-user")
        self.assertIn("同时填写", error.exception.detail)
        self.resolve.assert_not_called()

    def test_create_stores_password_choice_before_login_issues_a_token(self):
        self.resolve.return_value = (True, JWT_LOGIN_RESULT)
        account = _create_account_record(self.db, AccountCreate(
            platform_id=3, login_username="user", login_password="password",
        ))
        self.assertEqual((account.credential_method, account.auth_type), ("none", "new_api_refresh"))
        self.assertEqual(json.loads(account.auth_data)["refresh_token"], "issued.fixture")

    def test_create_keeps_explicit_token_method_with_fallback_login(self):
        for method, auth_data in [("bearer", {"token": "pat"}), ("new_api_refresh", {"refresh_token": "manual.fixture"})]:
            with self.subTest(method=method):
                account = _create_account_record(self.db, AccountCreate(
                    platform_id=3, login_username="user", login_password="password", auth_type=method, auth_data=auth_data,
                ))
                self.assertEqual((account.credential_method, account.auth_type), (method, method))
                self.assertEqual(get_new_api_credential_method(account), method)
        self.resolve.assert_not_called()

    def test_switch_from_password_to_manual_refresh_requires_new_token(self):
        self.account.credential_method = "none"
        self.account.auth_type = "new_api_refresh"
        self.account.auth_data = '{"refresh_token": "issued.fixture"}'
        with self.assertRaises(HTTPException) as error:
            self.update(auth_type="new_api_refresh")
        self.assertIn("auth_data.refresh_token", error.exception.detail)

        self.assertTrue(self.update(
            auth_type="new_api_refresh", auth_data={"refresh_token": "manual.fixture"}, login_password="replacement",
        ).success)
        self.resolve.assert_not_called()
        self.assertEqual(self.account.credential_method, "new_api_refresh")
        self.assertEqual(json.loads(self.account.auth_data)["refresh_token"], "manual.fixture")

    def test_switch_to_password_reuses_saved_login_not_the_old_manual_token(self):
        self.account.credential_method = self.account.auth_type = "bearer"
        self.account.auth_data = '{"token": "pat"}'
        self.resolve.return_value = (True, JWT_LOGIN_RESULT)
        self.assertTrue(self.update(auth_type="none").success)
        self.assertTrue(self.resolve.call_args.kwargs["prefer_login"])
        self.assertEqual((self.account.credential_method, self.account.auth_type), ("none", "new_api_refresh"))

    def test_automatic_login_does_not_change_saved_choice(self):
        for method in ("none", "bearer", "new_api_refresh"):
            with self.subTest(method=method):
                self.account.credential_method = method
                self.assertTrue(persist_login_result(self.db, self.account, JWT_LOGIN_RESULT)[0])
                self.assertEqual(get_new_api_credential_method(self.account), method)
                self.assertEqual(self.account.auth_type, "new_api_refresh")

    def test_legacy_choice_is_inferred_without_rewriting_runtime_credentials(self):
        self.account.auth_type = "new_api_refresh"
        self.assertEqual(get_new_api_credential_method(self.account), "none")
        self.assertEqual(self.account.auth_type, "new_api_refresh")
        self.account.login_password = None
        self.assertEqual(get_new_api_credential_method(self.account), "new_api_refresh")
        self.account.auth_type = "bearer"
        self.account.login_password = "saved-password"
        self.assertTrue(persist_login_result(self.db, self.account, JWT_LOGIN_RESULT)[0])
        self.assertEqual(self.account.credential_method, "bearer")
