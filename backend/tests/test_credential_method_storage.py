import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import Request, UploadFile
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.api.accounts import build_account_response
from app.api.backup import account_export_data, import_backup
from app.database import Base, _migrate_adapter_schema
from app.models import Account


class CredentialMethodStorageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)

    def test_sqlite_adds_nullable_choice_without_changing_old_credentials(self):
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE accounts (id INTEGER PRIMARY KEY, anyrouter_user_id INTEGER, auth_type TEXT, auth_data TEXT)"))
            conn.execute(text("INSERT INTO accounts VALUES (1, 42, 'new_api_refresh', 'existing-data')"))
        with patch("app.database.engine", self.engine):
            _migrate_adapter_schema()
            _migrate_adapter_schema()
        with self.engine.connect() as conn:
            row = conn.execute(text("SELECT credential_method, auth_type, auth_data FROM accounts")).one()
        self.assertEqual(row, (None, "new_api_refresh", "existing-data"))

    async def test_backup_restores_the_choice_separately_and_redacted_import_keeps_local_choice(self):
        Base.metadata.create_all(self.engine)
        source = Account(
            id=1, platform_id=1, anyrouter_user_id=42, credential_method="none", is_active=True,
            login_username="user", login_password="password", auth_type="new_api_refresh",
            auth_data='{"refresh_token": "fixture.token"}',
        )
        platform = {"id": 1, "name": "Example", "base_url": "https://platform.invalid", "adapter_type": "new_api"}
        request = Request({"type": "http", "headers": [], "method": "POST", "path": "/api/v1/backup/import"})
        user = SimpleNamespace(id=1, username="admin")

        def backup_file(include_credentials):
            return UploadFile(file=io.BytesIO(json.dumps({
                "version": "1.0",
                "credentials_included": include_credentials,
                "platforms": [platform],
                "accounts": [account_export_data(source, include_credentials)],
            }).encode("utf-8")))

        with Session(self.engine) as db, patch("app.api.backup.validate_public_hostname"), patch("app.api.backup.log_action"):
            await import_backup(request, backup_file(True), False, db, user)
            account = db.query(Account).one()
            response = build_account_response(db, account)
            self.assertEqual((response.credential_method, response.auth_type), ("none", "new_api_refresh"))
            self.assertEqual(json.loads(account.auth_data)["refresh_token"], "fixture.token")

            source.credential_method = "new_api_refresh"
            self.assertNotIn("auth_data", account_export_data(source, include_credentials=False))
            await import_backup(request, backup_file(False), True, db, user)
            self.assertEqual((account.credential_method, account.auth_type), ("none", "new_api_refresh"))
            self.assertEqual(json.loads(account.auth_data)["refresh_token"], "fixture.token")
