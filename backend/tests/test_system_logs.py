import json
import logging
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app.api.logs import get_logs, parse_log_line
from app.core.logging import ColoredFormatter, JsonFormatter


class SystemLogTests(unittest.TestCase):
    def test_log_file_saves_china_time_at_second_precision(self):
        record = logging.LogRecord("app.test", logging.WARNING, "test.py", 5, "签到失败", (), None)
        record.created = datetime(2026, 12, 4, 6, 14, 8, 88550, tzinfo=timezone.utc).timestamp()
        record.request_id = "request-1"
        record.extra_data = {"retries": 2}
        console = ColoredFormatter("%(asctime)s [%(levelname)s] %(message)s")
        self.assertIn("2026-12-04 14:14:08", console.format(record))

        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "app.log"
            handler = logging.FileHandler(file, encoding="utf-8")
            try:
                handler.setFormatter(JsonFormatter())
                handler.handle(record)
            finally:
                handler.close()
            saved = json.loads(file.read_text(encoding="utf-8"))

        self.assertEqual(saved["timestamp"], "2026-12-04 14:14:08")
        self.assertEqual(saved["level"], "WARNING")
        self.assertEqual(saved["message"], "签到失败")
        self.assertEqual(saved["request_id"], "request-1")
        self.assertEqual(saved["retries"], 2)

    def test_parser_normalizes_old_iso_timestamps_and_preserves_raw_line(self):
        for timestamp in ("2026-12-04T14:14:08.088550+08:00", "2026-12-04T06:14:08Z", "2026-12-04 14:14:08"):
            with self.subTest(timestamp=timestamp):
                line = json.dumps({"timestamp": timestamp, "level": "\x1b[31mERROR\x1b[0m", "exception": "stack\nerror"})
                item = parse_log_line(line)
                self.assertEqual(item["timestamp"], "2026-12-04 14:14:08")
                self.assertEqual(item["level"], "ERROR")
                self.assertEqual(item["extra"]["exception"], "stack\nerror")
                self.assertEqual(item["raw"], line)

    def test_legacy_file_can_be_filtered_by_visible_timestamp_and_level(self):
        old_line = json.dumps({
            "timestamp": "2026-12-04T14:14:08.088550+08:00", "level": "\x1b[31mERROR\x1b[0m", "message": "old log",
        })
        new_line = json.dumps({"timestamp": "2026-12-04 14:14:08", "level": "INFO", "message": "new log"})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            archive = path / "app.log.1"
            content = f"{old_line}\n{new_line}\n"
            archive.write_text(content, encoding="utf-8")
            with patch("app.api.logs.get_log_dir", return_value=path):
                result = get_logs(file=archive.name, level="ERROR", keyword="2026-12-04 14:14:08", lines=100, offset=0)
            self.assertEqual(result.data["total"], 1)
            self.assertEqual(result.data["logs"][0]["message"], "old log")
            self.assertEqual(archive.read_text(encoding="utf-8"), content)

    def test_text_and_unstructured_lines_stay_readable(self):
        text = parse_log_line("2026-12-04 14:14:08 [\x1b[33mWARNING\x1b[0m] app.test - details")
        self.assertEqual(text["timestamp"], "2026-12-04 14:14:08")
        self.assertEqual(text["level"], "WARNING")
        self.assertEqual(parse_log_line("unstructured")["message"], "unstructured")
