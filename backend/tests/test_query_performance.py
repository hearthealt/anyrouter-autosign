import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

from app.api.accounts import get_accounts
from app.api.dashboard import get_dashboard
from app.api.statistics import get_daily_stats, get_monthly_stats, get_overview
from app.config import settings
from app.database import Base, _migrate_sign_log_indexes
from app.models import Account, AccountGroup, AccountNotify, NotifyChannel, Platform, SignLog


class QueryPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.now = datetime(2026, 1, 1, 12)
        for module in ("accounts", "dashboard", "statistics"):
            clock = self.enterContext(patch(f"app.api.{module}.datetime", wraps=datetime))
            clock.now.return_value = self.now

        self.selects = []
        self.loaded_sign_logs = []

        @event.listens_for(self.engine, "before_cursor_execute")
        def capture_selects(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().startswith("SELECT"):
                self.selects.append(statement)

        @event.listens_for(self.db, "loaded_as_persistent")
        def capture_logs(session, obj):
            if isinstance(obj, SignLog):
                self.loaded_sign_logs.append(obj.id)

    def test_account_list_fetches_related_data_in_four_queries_for_a_full_page(self):
        self.db.add_all([
            Platform(id=1, name="Fixture Platform", base_url="https://example.invalid"),
            AccountGroup(id=1, name="Fixture Group"),
            NotifyChannel(id=1, name="Fixture Channel", type="custom", config="{}"),
        ])
        self.db.flush()
        self.db.execute(Account.__table__.insert(), [
            {
                "id": i, "username": f"account-{i}", "platform_id": 1, "group_id": 1,
                "created_at": self.now + timedelta(seconds=i),
                "is_active": i != 100, "health_status": "unhealthy" if i in (99, 100) else "healthy",
            }
            for i in range(1, 101)
        ])
        self.db.execute(AccountNotify.__table__.insert(), [
            {"account_id": 1, "channel_id": 1, "is_enabled": True},
            {"account_id": 2, "channel_id": 1, "is_enabled": False},
        ])
        self.db.add_all([
            SignLog(account_id=1, sign_time=self.now, success=True, message="first"),
            SignLog(account_id=1, sign_time=self.now, success=False, message="second"),
            SignLog(account_id=2, sign_time=self.now - timedelta(days=1), success=True),
        ])
        self.db.commit()
        self.selects.clear()

        result = get_accounts(page=1, size=100, keyword="Fixture Platform", db=self.db).data
        self.assertEqual(len(self.selects), 4)
        self.assertEqual(result["total"], 100)
        self.assertEqual(result["summary"], {
            "total": 100, "active_count": 99, "normal_count": 98, "healthy_count": 98,
            "unhealthy_count": 1, "disabled_count": 1, "pending_count": 98,
        })
        accounts = {item.id: item for item in result["items"]}
        self.assertEqual(accounts[1].last_sign.message, "second")
        self.assertEqual([c.name for c in accounts[1].notify_channels], ["Fixture Channel"])
        self.assertEqual(accounts[1].group.name, "Fixture Group")
        self.assertEqual(accounts[2].notify_channels, [])
        self.assertIsNone(accounts[3].last_sign)

        self.selects.clear()
        pending = get_accounts(page=1, size=2, status="pending", sort_by="last_sign", db=self.db).data
        self.assertEqual(len(self.selects), 4)
        self.assertEqual((pending["total"], [a.id for a in pending["items"]]), (98, [2, 99]))

    def test_unpaginated_account_list_batches_detail_lookups(self):
        self.db.execute(Account.__table__.insert(), [{"id": i} for i in range(1, 502)])
        self.db.commit()
        self.selects.clear()
        result = get_accounts(db=self.db).data
        self.assertEqual(len(result), 501)
        self.assertEqual(len(self.selects), 5)

    def test_monthly_trend_uses_one_query_and_dashboard_does_not_load_history(self):
        self.db.add_all([
            Account(id=1, platform=Platform(name="New API", base_url="https://new.invalid")),
            Account(id=2, platform=Platform(name="HTTP", base_url="https://http.invalid", adapter_type="http")),
        ])
        self.db.flush()
        midnight = self.now.replace(hour=0)
        last_microsecond = midnight - timedelta(microseconds=1)
        self.db.add_all([
            SignLog(account_id=1, sign_time=last_microsecond, success=True, status="success", reward_quota=settings.quota_to_usd_rate),
            SignLog(account_id=2, sign_time=last_microsecond, success=True, status="success", reward_unit="credits", reward_quota=10),
            SignLog(account_id=2, sign_time=last_microsecond, success=True, status="success", reward_unit="credits", reward_quota=-10),
            SignLog(account_id=1, sign_time=midnight, success=False, status="already_signed", reward_quota=100),
        ])
        self.db.commit()

        self.selects.clear()
        monthly = get_monthly_stats(months=3, db=self.db).data
        self.assertEqual(len(self.selects), 1)
        self.assertEqual([(m["month"], m["total"]) for m in monthly], [("2025-11", 0), ("2025-12", 3), ("2026-01", 1)])
        self.assertEqual(monthly[1]["reward_totals"], {"$": 1, "credits": 0})
        self.assertEqual(monthly[2]["reward_totals"], {})

        daily = get_daily_stats(days=7, db=self.db).data
        self.assertEqual([(d["date"], d["total"]) for d in daily[-2:]], [("2025-12-31", 3), ("2026-01-01", 1)])
        overview = get_overview(db=self.db).data
        self.assertEqual(overview["total_reward_totals"], monthly[1]["reward_totals"])

        self.selects.clear()
        dashboard = get_dashboard(self.db).data
        self.assertLessEqual(len(self.selects), 6)
        self.assertEqual((dashboard.today_sign_success, dashboard.month_reward), (1, 0))
        self.assertEqual(dashboard.daily_trend[-2].reward_totals, monthly[1]["reward_totals"])
        self.assertEqual(self.loaded_sign_logs, [])

    def test_old_sqlite_database_gets_indexes_once_and_queries_use_them(self):
        legacy = create_engine("sqlite://")
        self.addCleanup(legacy.dispose)
        with legacy.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE sign_logs (id INTEGER PRIMARY KEY, account_id INTEGER, sign_time DATETIME, message TEXT)")
            conn.exec_driver_sql("INSERT INTO sign_logs VALUES (1, 42, '2026-01-01 00:00:00', 'keep me')")
        with patch("app.database.engine", legacy):
            _migrate_sign_log_indexes()
            _migrate_sign_log_indexes()

        indexes = {entry["name"]: entry["column_names"] for entry in inspect(legacy).get_indexes("sign_logs")}
        self.assertEqual(indexes["ix_sign_logs_sign_time"], ["sign_time"])
        self.assertEqual(indexes["ix_sign_logs_account_id_sign_time"], ["account_id", "sign_time"])
        with legacy.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT message FROM sign_logs").scalar(), "keep me")
            plans = [
                ("WHERE account_id = 42", "ix_sign_logs_account_id_sign_time"),
                ("WHERE sign_time >= '2026-01-01 00:00:00'", "ix_sign_logs_sign_time"),
            ]
            for where, expected_index in plans:
                with self.subTest(where=where):
                    rows = conn.exec_driver_sql(
                        f"EXPLAIN QUERY PLAN SELECT message FROM sign_logs {where} ORDER BY sign_time DESC, id DESC LIMIT 10"
                    ).all()
                    plan = " ".join(row[3] for row in rows)
                    self.assertIn(expected_index, plan)
                    self.assertNotIn("TEMP B-TREE", plan)
