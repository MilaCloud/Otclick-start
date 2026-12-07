import json
import os
import sqlite3
import tempfile
import time
import unittest

import database
from interview import InterviewSessionManager


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_file = os.path.join(self.temp_dir.name, "fitly.sqlite3")
        database.initialize(self.database_file)
        self.storage = database.SQLiteStorage(self.database_file)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_legacy_tracker_is_imported_only_once(self):
        legacy_file = os.path.join(self.temp_dir.name, "tracker_jobs.json")
        jobs = [{
            "id": "a" * 32,
            "title": "Data Analyst",
            "company": "Example",
            "status": "sent",
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-02T00:00:00+00:00",
        }]
        with open(legacy_file, "w", encoding="utf-8") as file:
            json.dump(jobs, file)
        self.assertEqual(database.import_legacy_tracker(legacy_file, self.database_file), 1)
        self.assertEqual(database.import_legacy_tracker(legacy_file, self.database_file), 0)
        self.assertEqual(database.list_jobs(self.database_file)[0]["title"], "Data Analyst")

    def test_analysis_is_saved_and_history_does_not_expose_resume_text(self):
        result = {"score": 74, "summary": {"total": 4, "covered": 2}}
        saved = database.save_analysis("Private resume text", "Vacancy text", result, self.database_file)
        history = database.list_history(database_file=self.database_file)
        self.assertEqual(history["analyses"][0]["id"], saved["id"])
        self.assertEqual(history["analyses"][0]["score"], 74)
        self.assertNotIn("Private resume text", json.dumps(history))
        with sqlite3.connect(self.database_file) as connection:
            self.assertEqual(connection.execute("SELECT resume_text FROM analyses").fetchone()[0], "Private resume text")

    def test_interview_session_survives_manager_recreation(self):
        requirements = [
            {"requirement": "Python", "status": "covered", "weight": 1},
            {"requirement": "SQL", "status": "partial", "weight": 1},
        ]
        first_manager = InterviewSessionManager(storage=self.storage)
        started = first_manager.start_session(requirements)
        first_manager.submit_answer(
            started["session_id"],
            "Я разработал небольшой сервис на Python, добавил проверки и измерил результат работы.",
        )

        restored_manager = InterviewSessionManager(storage=self.storage)
        restored = restored_manager.get_session_info(started["session_id"])
        self.assertFalse(restored["finished"])
        self.assertEqual(restored["question_number"], 2)
        self.assertTrue(restored["question"])


if __name__ == "__main__":
    unittest.main()
