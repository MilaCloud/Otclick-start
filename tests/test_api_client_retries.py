# -*- coding: utf-8 -*-
import io
import json
import os
import tempfile
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

import tests  # noqa: F401  изолирует тесты от локального .env (см. tests/__init__.py)
from fitly import api_client, env


class APIClientRetryTests(unittest.TestCase):
    def test_dotenv_can_be_read_when_saved_as_windows_1251(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dotenv_path = os.path.join(temp_dir, ".env")
            with open(dotenv_path, "wb") as file:
                file.write("# Ключ приложения\nROUTMY_API_KEY=test-key\n".encode("cp1251"))
            with patch.object(env, "ROOT", temp_dir):
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("ROUTMY_API_KEY", None)
                    env.load_dotenv()
                    self.assertEqual(os.environ.get("ROUTMY_API_KEY"), "test-key")
                    os.environ.pop("ROUTMY_API_KEY", None)

    def test_503_is_retried_and_then_succeeds(self):
        headers = Message()
        headers['Retry-After'] = '0'
        unavailable = HTTPError(
            'https://api.rout.my/v1/responses', 503, 'Unavailable', headers,
            io.BytesIO(b'{"error":{"message":"No providers available"}}')
        )
        success_body = json.dumps({
            'output': [{'type': 'message', 'content': [
                {'type': 'output_text', 'text': '{"ok": true}'}
            ]}]
        }).encode('utf-8')
        success = unittest.mock.MagicMock()
        success.__enter__.return_value.read.return_value = success_body
        with patch.object(api_client, 'urlopen', side_effect=[unavailable, success]) as mocked:
            with patch.object(api_client.time, 'sleep'):
                response, used_model = api_client._post_for_model(
                    'https://api.rout.my/v1/responses', {}, {'model': 'qwen/qwen3.7-max'}, 10,
                    'qwen/qwen3.7-max'
                )
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(used_model, 'qwen/qwen3.7-max')
        self.assertIn('output', response)


if __name__ == '__main__':
    unittest.main()
