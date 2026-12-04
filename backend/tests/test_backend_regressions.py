import io
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import HTTPException, Request, UploadFile
from sqlalchemy import create_engine, null
from sqlalchemy.orm import Session, sessionmaker

from app.api.backup import import_backup
from app.api.dashboard import get_dashboard
from app.api.settings import update_settings
from app.api.statistics import export_stats, get_account_stats, get_daily_stats, get_monthly_stats, get_overview
from app.database import Base
from app.models import Account, Platform, Setting, SignLog
from app.schemas import SettingsUpdate
from app.services.scheduler import update_sign_schedule


def fixture_db(test):
    engine = create_engine("sqlite://")
    test.addCleanup(engine.dispose)
    Base.metadata.create_all(engine)
    db = Session(engine, autoflush=False)
    test.addCleanup(db.close)
    return db


def fixture_request():
    return Request({"type": "http", "headers": []})


OPERATOR = SimpleNamespace(id=1, username="admin")


class StatisticsRegressionTests(unittest.TestCase):
    def setUp(self):
        self.db = fixture_db(self)
        self.day = datetime(2026, 12, 4)
        for module in ("statistics", "dashboard"):
            clock = self.enterContext(patch(f"app.api.{module}.datetime", wraps=datetime))
            clock.now.return_value = self.day + timedelta(hours=12, microseconds=500_000)
        self.account = Account(username="fixture", platform=Platform(name="Fixture", base_url="https://example.invalid"))
        self.db.add(self.account)
        self.db.flush()

    def sign_log(self, when, success=True, status="success", reward=0):
        self.db.add(SignLog(account_id=self.account.id, sign_time=when, success=success, status=status, reward_quota=reward))
        self.db.flush()

    def test_daily_and_export_include_the_whole_end_date(self):
        day = self.day.date().isoformat()
        self.sign_log(self.day)
        self.sign_log(self.day + timedelta(days=1, microseconds=-1))
        self.sign_log(self.day + timedelta(days=1))
        self.sign_log(self.day - timedelta(days=6))

        daily = get_daily_stats(days=7, start_date=day, end_date=day, db=self.db).data
        self.assertEqual([(row["date"], row["total"]) for row in daily], [(day, 2)])
        exported = export_stats(start_date=day, end_date=day, format="json", db=self.db).data
        self.assertEqual([row["date"][-8:] for row in exported], ["23:59:59", "00:00:00"])
        default = get_daily_stats(days=7, db=self.db).data
        self.assertEqual((len(default), default[0]["total"], default[-1]["total"]), (7, 1, 2))

    def test_rejects_invalid_date_ranges_instead_of_ignoring_them(self):
        for start, end in [("2026-12-04", None), ("2026-12-05", "2026-12-04"), ("2026-01-01", "2026-12-04")]:
            with self.subTest(start=start, end=end):
                with self.assertRaises(HTTPException) as exc:
                    get_daily_stats(days=7, start_date=start, end_date=end, db=self.db)
                self.assertEqual(exc.exception.status_code, 400)
        for start, end in [("not-a-date", None), ("2026-12-05", "2026-12-04"), (None, "9999-12-31")]:
            with self.subTest(start=start, end=end):
                with self.assertRaises(HTTPException) as exc:
                    export_stats(start_date=start, end_date=end, format="json", db=self.db)
                self.assertEqual(exc.exception.status_code, 400)

    def test_counts_already_signed_as_completed_but_never_credits_it_again(self):
        self.sign_log(self.day - timedelta(days=1), True, null(), 100)
        self.sign_log(self.day, False, "already_signed", 999)
        self.sign_log(self.day + timedelta(seconds=1), True, "already_signed", 999)
        self.sign_log(self.day + timedelta(seconds=2), True, "failed", 999)
        self.sign_log(self.day + timedelta(seconds=3), True, "success", 200)

        overview = get_overview(db=self.db).data
        self.assertEqual((overview["today_success"], overview["today_fail"], overview["total_reward"], overview["success_rate"]), (3, 1, 300, 80))
        daily = get_daily_stats(days=7, db=self.db).data[-1]
        self.assertEqual((daily["success"], daily["fail"], daily["reward"]), (3, 1, 200))
        monthly = get_monthly_stats(months=3, db=self.db).data[-1]
        self.assertEqual(monthly["fail"], 1)
        self.assertEqual(monthly["reward"], 200 if self.day.day == 1 else 300)
        account = get_account_stats(page=1, size=10, sort_by="success_count", db=self.db).data["items"][0]
        self.assertEqual((account["success_count"], account["fail_count"], account["total_reward"], account["streak_days"]), (4, 1, 300, 2))
        dashboard = get_dashboard(db=self.db).data
        self.assertEqual((dashboard.today_sign_success, dashboard.success_rate, dashboard.daily_trend[-1].reward), (3, 80, 200))
        self.assertEqual([entry.success for entry in dashboard.recent_signs[:4]], [True, False, True, True])
        exported = export_stats(start_date=self.day.date().isoformat(), format="json", db=self.db).data
        self.assertEqual([row["success"] for row in exported], ["成功", "失败", "已签到", "已签到"])
        self.assertEqual([row["reward"] for row in exported[1:]], ["-", "-", "-"])

    def test_already_signed_without_a_success_flag_counts_toward_streak(self):
        self.sign_log(self.day - timedelta(days=1), False, "already_signed")
        self.sign_log(self.day - timedelta(days=2), True, "success")
        account = get_account_stats(page=1, size=10, sort_by="streak_days", db=self.db).data["items"][0]
        self.assertEqual(account["streak_days"], 2)

    def test_custom_reward_units_do_not_enter_new_api_quota_totals(self):
        self.account.platform.adapter_type = "http"
        self.sign_log(self.day, reward=20)
        self.db.query(SignLog).one().reward_unit = "credits"
        self.db.flush()
        daily = get_daily_stats(days=7, db=self.db).data[-1]
        self.assertEqual((daily["reward"], daily["reward_totals"]), (0, {"credits": 20}))
        dashboard = get_dashboard(db=self.db).data
        self.assertEqual((dashboard.month_reward, dashboard.month_reward_totals), (0, {"credits": 20}))


class ScheduleRegressionTests(unittest.TestCase):
    def setUp(self):
        self.db = fixture_db(self)
        self.scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        self.scheduler.start(paused=True)
        self.addCleanup(self.scheduler.shutdown)
        self.enterContext(patch("app.services.scheduler.scheduler", self.scheduler))
        self.enterContext(patch("app.services.scheduler.SessionLocal", sessionmaker(bind=self.db.bind)))

    def save(self, **kwargs):
        return update_settings(SettingsUpdate(**kwargs), fixture_request(), self.db, OPERATOR)

    def test_rejects_invalid_configuration_without_changing_settings_or_jobs(self):
        self.save(auto_sign_enabled=True, auto_sign_time="08:15", health_check_enabled=True, health_check_interval=6)
        auto_sign = self.scheduler.get_job("auto_sign")
        health_check = self.scheduler.get_job("health_check")
        for change in [{"auto_sign_time": "25:05"}, {"auto_sign_time": "08:15:30"}, {"health_check_interval": 0}]:
            with self.subTest(change=change):
                with self.assertRaises(HTTPException) as exc:
                    self.save(**change)
                self.assertEqual(exc.exception.status_code, 400)
                self.assertIs(self.scheduler.get_job("auto_sign"), auto_sign)
                self.assertIs(self.scheduler.get_job("health_check"), health_check)
        self.assertEqual(self.db.get(Setting, "auto_sign_time").value, "08:15")
        self.assertEqual(self.db.get(Setting, "health_check_interval").value, "6")

    def test_keeps_old_job_if_loading_a_bad_saved_time_and_can_replace_or_disable_it(self):
        self.save(auto_sign_enabled=True, auto_sign_time="08:15")
        original = self.scheduler.get_job("auto_sign")
        self.db.get(Setting, "auto_sign_time").value = "invalid"
        self.db.commit()
        with self.assertLogs("app.services.scheduler", level="ERROR"):
            update_sign_schedule()
        self.assertIs(self.scheduler.get_job("auto_sign"), original)
        self.save(auto_sign_time="19:20")
        self.assertIn("hour='19', minute='20'", str(self.scheduler.get_job("auto_sign").trigger))
        self.save(auto_sign_enabled=False)
        self.assertIsNone(self.scheduler.get_job("auto_sign"))

    def test_resaving_same_interval_does_not_postpone_next_health_check(self):
        self.save(health_check_enabled=True, health_check_interval=6)
        next_check = self.scheduler.get_job("health_check").next_run_time
        self.save(health_check_enabled=True, health_check_interval=6, quota_warning_threshold=10)
        self.assertEqual(self.scheduler.get_job("health_check").next_run_time, next_check)
        self.save(health_check_interval=12)
        self.assertGreater(self.scheduler.get_job("health_check").next_run_time, next_check)


class BackupRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = fixture_db(self)
        self.enterContext(patch("app.api.backup.validate_public_hostname"))

    async def restore(self, **sections):
        data = {"version": "1.0", **sections}
        with io.BytesIO(json.dumps(data).encode("utf-8")) as content:
            return await import_backup(fixture_request(), UploadFile(file=content), True, self.db, OPERATOR)

    async def test_malformed_backup_values_yield_400(self):
        for sections in (
            {"accounts": [None]},
            {"settings": {"key": "auto_sign_time"}},
            {"settings": [{"key": "auto_sign_time", "value": {}}]},
            {"settings": [{"key": "auto_sign_time", "value": "08:00"}, {"key": "auto_sign_time", "value": "09:00"}]},
            {"credentials_included": "false"},
            {"platforms": [{"id": []}]},
            {"sign_logs": [{"account_id": 1, "reward_quota": "not-a-number"}]},
            {"sign_logs": [{"account_id": 1, "reward_quota": 2**63}]},
        ):
            with self.subTest(sections=sections):
                with self.assertRaises(HTTPException) as exc:
                    await self.restore(**sections)
                self.assertEqual(exc.exception.status_code, 400)

    async def test_import_rolls_back_if_audit_fails_and_does_not_return_internal_details(self):
        with (
            patch("app.api.backup.log_action", side_effect=RuntimeError("internal fixture data")),
            self.assertLogs("app.api.backup", level="ERROR"),
        ):
            with self.assertRaises(HTTPException) as exc:
                await self.restore(settings=[{"key": "auto_sign_time", "value": "09:00"}])
        self.assertEqual(exc.exception.status_code, 500)
        self.assertNotIn("internal fixture data", str(exc.exception.detail))
        self.assertIsNone(self.db.get(Setting, "auto_sign_time"))

    async def test_successful_restore_keeps_legacy_settings_support(self):
        result = await self.restore(settings=[{"key": "auto_sign_time", "value": "09:00"}])
        self.assertEqual(result.data["settings"], 1)
        with Session(self.db.bind) as verification:
            self.assertEqual(verification.get(Setting, "auto_sign_time").value, "09:00")
