import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import app
import database
from interview import InterviewSessionManager


class TrackerApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.original_database_file = app.DATABASE_FILE
        app.DATABASE_FILE = os.path.join(cls.temp_dir.name, "fitly.sqlite3")
        database.initialize(app.DATABASE_FILE)
        app.INTERVIEW_SESSIONS = InterviewSessionManager(storage=database.SQLiteStorage(app.DATABASE_FILE))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%s" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        app.DATABASE_FILE = cls.original_database_file
        cls.temp_dir.cleanup()

    def setUp(self):
        with sqlite3.connect(app.DATABASE_FILE) as connection:
            connection.execute("DELETE FROM tracker_jobs")

    def call_api(self, path, method="GET", payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_empty_board_has_no_demo_vacancies(self):
        status, payload = self.call_api("/api/tracker/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(payload["jobs"], [])

    def test_create_vacancy_is_persisted_in_sqlite(self):
        status, payload = self.call_api("/api/tracker/jobs", "POST", {
            "title": "Python Developer", "company": "Example", "status": "planned"
        })
        self.assertEqual(status, 201)
        job_id = payload["job"]["id"]
        self.assertEqual(payload["job"]["title"], "Python Developer")
        status, listed = self.call_api("/api/tracker/jobs")
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["jobs"]), 1)
        self.assertEqual(listed["jobs"][0]["id"], job_id)
        with sqlite3.connect(app.DATABASE_FILE) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM tracker_jobs").fetchone()[0], 1)

    def test_vacancy_can_move_between_categories(self):
        _, created = self.call_api("/api/tracker/jobs", "POST", {
            "title": "Data Analyst", "company": "Example", "status": "planned"
        })
        job_id = created["job"]["id"]
        status, moved = self.call_api("/api/tracker/jobs/" + job_id, "PATCH", {"status": "interview"})
        self.assertEqual(status, 200)
        self.assertEqual(moved["job"]["status"], "interview")
        _, listed = self.call_api("/api/tracker/jobs")
        self.assertEqual(listed["jobs"][0]["status"], "interview")

    def test_successful_analysis_is_saved_and_history_is_available(self):
        from unittest.mock import patch
        fake_result = {"score": 81, "summary": {"total": 2, "covered": 2}}
        with patch("app.analyze", return_value=fake_result):
            status, payload = self.call_api("/api/analyze", "POST", {
                "resume": "A resume text long enough for this endpoint validation. " * 3,
                "vacancy": "A vacancy text long enough for this endpoint validation. " * 3,
            })
        self.assertEqual(status, 200)
        self.assertTrue(payload.get("history_id"))
        _, history = self.call_api("/api/history")
        self.assertEqual(history["analyses"][0]["id"], payload["history_id"])
        self.assertEqual(history["analyses"][0]["score"], 81)

    def test_interview_session_can_be_restored_from_sql(self):
        requirements = [
            {"requirement": "Python", "status": "covered", "weight": 1},
            {"requirement": "SQL", "status": "partial", "weight": 1},
        ]
        status, started = self.call_api("/api/interview/start", "POST", {"requirements": requirements})
        self.assertEqual(status, 200)
        session_id = started["session_id"]
        status, _ = self.call_api("/api/interview/answer", "POST", {
            "session_id": session_id,
            "answer": "Я разработал небольшой сервис на Python, добавил проверки и измерил результат работы.",
        })
        self.assertEqual(status, 200)
        app.INTERVIEW_SESSIONS = InterviewSessionManager(storage=database.SQLiteStorage(app.DATABASE_FILE))
        status, restored = self.call_api("/api/interview/session/" + session_id)
        self.assertEqual(status, 200)
        self.assertEqual(restored["question_number"], 2)

    def test_invalid_status_is_rejected(self):
        status, payload = self.call_api("/api/tracker/jobs", "POST", {
            "title": "Developer", "company": "Example", "status": "unknown"
        })
        self.assertEqual(status, 400)
        self.assertIn("категория", payload["error"].lower())

    def test_database_and_python_sources_are_not_served_as_static_files(self):
        for path, method in (("/instance/fitly.sqlite3", "GET"), ("/database.py", "GET"), ("/instance/fitly.sqlite3", "HEAD")):
            request = Request(self.base_url + path, method=method)
            with self.assertRaises(HTTPError) as error:
                urlopen(request, timeout=3)
            self.assertEqual(error.exception.code, 404)

    def test_missing_job_returns_404(self):
        status, payload = self.call_api("/api/tracker/jobs/" + ("a" * 32), "PATCH", {"status": "sent"})
        self.assertEqual(status, 404)
        self.assertIn("не найдена", payload["error"].lower())


if __name__ == "__main__":
    unittest.main()
