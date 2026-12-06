import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services.account_session import execute_with_session_refresh
from app.services.anrouter import anrouter_service
from app.services.newapi_credentials import (
    ACCESS_TOKEN_SKEW_SECONDS,
    AUTH_CODE_UPSTREAM_CHALLENGE,
    NewApiAuthError,
    RefreshCredential,
    SCHEME_REFRESH,
)


class RefreshFailureTests(unittest.TestCase):
    def test_blocked_early_refresh_keeps_access_token_only_until_actual_expiry(self):
        expires_at = 1_800_000_000
        block = NewApiAuthError("接口仍返回反爬挑战", code=AUTH_CODE_UPSTREAM_CHALLENGE, status=200)
        refresher = Mock(side_effect=block)
        on_rotate = Mock()
        credential = RefreshCredential(
            "mock-refresh", refresher, access_token="mock-access", access_expires_at=expires_at, on_rotate=on_rotate,
        )
        with patch("app.services.newapi_credentials.time.time", return_value=expires_at - ACCESS_TOKEN_SKEW_SECONDS // 2) as now:
            with self.assertLogs("app.services.newapi_credentials", "WARNING"):
                self.assertTrue(credential.ensure_fresh())
            self.assertTrue(credential.ensure_fresh())
            self.assertEqual(credential.auth_headers().get("authorization"), "Bearer mock-access")
            now.return_value = expires_at
            self.assertFalse(credential.ensure_fresh())
            self.assertNotIn("authorization", credential.auth_headers())
        refresher.assert_called_once_with("mock-refresh")
        on_rotate.assert_not_called()

    def test_sign_does_not_contact_account_endpoints_after_blocked_refresh(self):
        block = NewApiAuthError("接口仍返回反爬挑战", code=AUTH_CODE_UPSTREAM_CHALLENGE, status=200)
        refresher = Mock(side_effect=block)
        credential = RefreshCredential("mock-refresh", refresher)
        with patch.object(anrouter_service, "_get_session") as session:
            success, result = anrouter_service.sign_in(credential, "42", "https://platform.invalid")
        self.assertFalse(success)
        self.assertEqual(result, {"message": str(block), "code": AUTH_CODE_UPSTREAM_CHALLENGE})
        refresher.assert_called_once()
        session.assert_not_called()

    def test_refresh_reports_block_separately_from_invalid_credentials(self):
        for status in (200, 403):
            with self.subTest(status=status):
                response = SimpleNamespace(status_code=status, text="unstructured response")
                session = Mock()
                session.post.return_value = response
                with patch.object(anrouter_service, "_get_session", return_value=session), patch.object(
                    anrouter_service, "_is_anti_crawler_challenge", return_value=True
                ):
                    with self.assertRaises(NewApiAuthError) as failure:
                        anrouter_service.refresh_dashboard_token("https://platform.invalid", "mock-refresh")
                self.assertEqual(failure.exception.code, AUTH_CODE_UPSTREAM_CHALLENGE)
                self.assertEqual(failure.exception.status, status)
                self.assertFalse(failure.exception.needs_relogin)
                session.post.assert_called_once()

    def test_refresh_solves_anti_crawler_challenge_before_retrying(self):
        challenge = SimpleNamespace(status_code=200, text="<script>var arg1='x'; acw_sc__v2</script>")
        success = Mock(
            status_code=200,
            text=json.dumps({
                "success": True,
                "data": {"access_token": "mock-access", "access_expires_at": 1_800_000_000},
            }),
            cookies={"new_api_refresh": "rotated-refresh"},
        )
        success.json.return_value = json.loads(success.text)
        session = Mock()
        session.post.side_effect = [challenge, success]
        with patch.object(anrouter_service, "_get_session", return_value=session), patch.object(
            anrouter_service.anti_crawler, "solve", return_value="mock-acw"
        ) as solve, patch("app.services.anrouter.time.sleep") as sleep:
            result = anrouter_service.refresh_dashboard_token("https://platform.invalid", "mock-refresh")

        self.assertEqual(result["access_token"], "mock-access")
        self.assertEqual(result["refresh_token"], "rotated-refresh")
        solve.assert_called_once_with(challenge.text)
        sleep.assert_called_once()
        self.assertEqual(session.post.call_count, 2)
        # ``cookies`` is the same dict for both attempts and is mutated after the challenge.
        self.assertEqual(
            session.post.call_args_list[0].kwargs["cookies"],
            {"new_api_refresh": "mock-refresh", "acw_sc__v2": "mock-acw"},
        )
        self.assertEqual(
            session.post.call_args_list[1].kwargs["cookies"],
            {"new_api_refresh": "mock-refresh", "acw_sc__v2": "mock-acw"},
        )
        self.assertNotIn("cookie", session.post.call_args.kwargs["headers"])

    def test_blocked_refresh_is_not_repeated_or_treated_as_password_failure(self):
        account = SimpleNamespace(
            id=17,
            anrouter_user_id=42,
            auth_type=SCHEME_REFRESH,
            auth_data=json.dumps({"refresh_token": "mock-refresh"}),
            login_username="saved-user",
            login_password="mock-password",
        )
        for has_access_token in (False, True):
            with self.subTest(has_access_token=has_access_token):
                block = NewApiAuthError("接口仍返回反爬挑战", code=AUTH_CODE_UPSTREAM_CHALLENGE, status=200)
                refresher = Mock(side_effect=block)
                credential = RefreshCredential(
                    "mock-refresh", refresher, account_id=account.id,
                    access_token="mock-access" if has_access_token else "",
                    access_expires_at=int(time.time()) + 600,
                )

                def execute(auth, *_):
                    # Multiple header builds in one operation must not repeat a blocked refresh.
                    auth.auth_headers()
                    auth.auth_headers()
                    return False, {"message": "响应解析失败"}

                with patch("app.services.account_session.build_account_credential", return_value=credential), patch(
                    "app.services.account_session.refresh_account_session"
                ) as relogin, self.assertLogs("app.services.newapi_credentials", "WARNING") as logs:
                    success, result = execute_with_session_refresh(Mock(), account, execute, {"base_url": "https://platform.invalid"})

                self.assertFalse(success)
                self.assertEqual(result, {"message": str(block), "code": AUTH_CODE_UPSTREAM_CHALLENGE})
                refresher.assert_called_once()
                relogin.assert_not_called()
                self.assertFalse(credential.needs_relogin)
                self.assertEqual(logs.records[0].account_id, account.id)
                self.assertIn("HTTP=200", logs.output[0])
                self.assertNotIn("mock-refresh", logs.output[0])
