import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import app


class TrackerApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.original_data_file = app.TRACKER_DATA_FILE
        app.TRACKER_DATA_FILE = os.path.join(cls.temp_dir.name, "tracker_jobs.json")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%s" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        app.TRACKER_DATA_FILE = cls.original_data_file
        cls.temp_dir.cleanup()

    def setUp(self):
        if os.path.exists(app.TRACKER_DATA_FILE):
            os.remove(app.TRACKER_DATA_FILE)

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

    def test_create_vacancy_is_persisted(self):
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

    def test_invalid_status_is_rejected(self):
        status, payload = self.call_api("/api/tracker/jobs", "POST", {
            "title": "Developer", "company": "Example", "status": "unknown"
        })
        self.assertEqual(status, 400)
        self.assertIn("категория", payload["error"].lower())

    def test_missing_job_returns_404(self):
        status, payload = self.call_api("/api/tracker/jobs/" + ("a" * 32), "PATCH", {"status": "sent"})
        self.assertEqual(status, 404)
        self.assertIn("не найдена", payload["error"].lower())


if __name__ == "__main__":
    unittest.main()
