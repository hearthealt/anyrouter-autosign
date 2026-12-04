import asyncio
import csv
import io
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine, null
from sqlalchemy.orm import Session

from app.api.audit import export_audit_logs, get_audit_logs
from app.api.sign import get_all_sign_logs
from app.database import Base
from app.models import Account, Platform, SignLog
from app.models.audit_log import AuditLog


class LogFilterTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.day = datetime(2026, 12, 4)
        self.account = Account(username="fixture", platform=Platform(name="Fixture", base_url="https://example.invalid"))
        self.db.add(self.account)
        self.db.commit()

    def sign_log(self, when, success, status):
        self.db.add(SignLog(account_id=self.account.id, sign_time=when, success=success, status=status))
        self.db.flush()

    def test_sign_log_filters_include_the_entire_end_day_and_count_already_signed_separately(self):
        self.sign_log(self.day, True, null())
        self.sign_log(self.day + timedelta(seconds=2), True, "already_signed")
        self.sign_log(self.day + timedelta(seconds=3), False, "failed")
        self.sign_log(self.day + timedelta(days=1, microseconds=-1), False, "already_signed")
        self.sign_log(self.day + timedelta(days=1), True, "success")
        filters = {"account_id": self.account.id, "start_date": "2026-12-04", "end_date": "2026-12-04", "db": self.db}
        result = get_all_sign_logs(**filters).data
        self.assertEqual((result["total"], result["success_count"], result["already_signed_count"], result["fail_count"]), (4, 1, 2, 1))
        self.assertEqual(result["items"][-1]["status"], "success")
        self.assertEqual(get_all_sign_logs(status="failed", **filters).data["total"], 1)
        page = get_all_sign_logs(status="already_signed", page=1, size=1, **filters).data
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["items"][0]["sign_time"], self.day + timedelta(days=1, microseconds=-1))
        self.assertEqual(get_all_sign_logs(success=False, **filters).data["total"], 2)

    def test_audit_export_uses_the_same_keyword_and_inclusive_date_range_as_the_list(self):
        for username, when in [
            ("operator-a", self.day + timedelta(days=1, microseconds=-1)),
            ("operator-b", self.day + timedelta(days=1)),
            ("someone-else", self.day),
        ]:
            self.db.add(AuditLog(username=username, action="login", created_at=when))
        self.db.flush()
        filters = {"keyword": "operator", "start_date": "2026-12-04", "end_date": "2026-12-04", "db": self.db}
        listed = get_audit_logs(page=1, size=10, **filters).data
        self.assertEqual([row["username"] for row in listed["items"]], ["operator-a"])
        response = export_audit_logs(format="csv", **filters)

        async def read_csv():
            return b"".join([chunk async for chunk in response.body_iterator]).decode("utf-8-sig")

        exported = list(csv.DictReader(io.StringIO(asyncio.run(read_csv()))))
        self.assertEqual([row["用户"] for row in exported], ["operator-a"])

    def test_audit_cleanup_preview_counts_rows_before_the_actual_cutoff_time(self):
        now = self.day + timedelta(hours=12)
        self.db.add_all([
            AuditLog(action="login", created_at=now - timedelta(days=7, microseconds=1)),
            AuditLog(action="login", created_at=now - timedelta(days=7)),
            AuditLog(action="login", created_at=now - timedelta(days=7) + timedelta(hours=1)),
        ])
        self.db.flush()
        with patch("app.api.audit.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            result = get_audit_logs(page=1, size=1, before_days=7, db=self.db).data
        self.assertEqual(result["total"], 1)
