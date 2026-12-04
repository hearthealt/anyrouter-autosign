import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.sign import sign_account
from app.database import Base
from app.models import Account, Platform, SignLog
from app.services.newapi_credentials import AUTH_CODE_UPSTREAM_CHALLENGE
from app.services.scheduler import auto_sign_job, retry_sign_job


class SignAccountTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        platform = Platform(name="Fixture", base_url="https://platform.invalid")
        self.account = Account(username="fixture", platform=platform, is_active=True)
        self.db.add(self.account)
        self.db.commit()
        self.now = datetime(2026, 12, 4, 16, 0)

    def log(self, when, success, status):
        self.db.add(SignLog(account_id=self.account.id, sign_time=when, success=success, status=status))
        self.db.commit()

    def test_existing_success_does_not_skip_a_manual_sign_request(self):
        self.log(self.now - timedelta(hours=2), True, "success")
        platform_result = (True, {"success": True, "already_signed": True})
        with (
            patch("app.api.sign.datetime", wraps=datetime) as clock,
            patch("app.api.sign.perform_sign_request", return_value=platform_result) as request,
            patch("app.api.sign.refresh_account_cache_after_sign"),
            patch("app.api.sign.publish_event"),
        ):
            clock.now.return_value = self.now
            response = sign_account(self.account.id, self.db)
        request.assert_called_once()
        self.assertEqual(response.data.status, "already_signed")
        self.assertEqual(response.data.sign_time, self.now)
        self.assertEqual(self.db.query(SignLog).filter_by(status="already_signed").count(), 1)
        self.assertEqual(self.db.query(SignLog).count(), 2)

    def test_todays_success_does_not_mask_a_new_blocked_sign(self):
        self.log(self.now - timedelta(hours=2), True, "success")
        message = "接口仍返回反爬挑战"
        result = (False, {"message": message, "code": AUTH_CODE_UPSTREAM_CHALLENGE})
        with (
            patch("app.api.sign.datetime", wraps=datetime) as clock,
            patch("app.api.sign.perform_sign_request", return_value=result) as request,
            patch("app.api.sign.refresh_account_cache_after_sign"),
            patch("app.api.sign.publish_event"),
        ):
            clock.now.return_value = self.now
            response = sign_account(self.account.id, self.db)
        request.assert_called_once()
        self.assertEqual((response.data.status, response.data.message), ("failed", message))
        entry = self.db.query(SignLog).filter_by(status="failed").one()
        self.assertEqual((entry.success, entry.message), (False, message))


class SignRetryTests(unittest.TestCase):
    def test_challenge_is_logged_but_not_queued_for_both_scheduler_paths(self):
        results = [
            {"account_id": 1, "success": False, "message": "接口仍返回反爬挑战", "code": AUTH_CODE_UPSTREAM_CHALLENGE},
            {"account_id": 2, "success": False, "message": "连接超时"},
        ]
        jobs = [
            auto_sign_job,
            lambda: retry_sign_job([{"account_id": 1}, {"account_id": 2}], max_retries=3, retry_interval=30),
        ]
        for job in jobs:
            with self.subTest(job=job.__name__):
                db = Mock()
                db.query.return_value.filter.return_value.all.return_value = [(1,), (2,)]
                with (
                    patch("app.services.scheduler.SessionLocal", return_value=db),
                    patch("app.services.scheduler.get_setting_value", side_effect=lambda db, key, default: True if key == "auto_sign_enabled" else default),
                    patch("app.services.scheduler.execute_sign_batch", return_value=results),
                    patch("app.services.scheduler.publish_event"),
                    patch("app.services.scheduler.send_sign_summary_notification"),
                    patch("app.services.scheduler.schedule_retry_sign") as retry,
                ):
                    job()
                self.assertEqual([call.args[0].status for call in db.add.call_args_list], ["failed", "failed"])
                retry.assert_called_once()
                self.assertEqual([item["account_id"] for item in retry.call_args.args[0]], [2])
