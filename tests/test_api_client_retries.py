# -*- coding: utf-8 -*-
import io
import json
import unittest
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

import api_client


class APIClientRetryTests(unittest.TestCase):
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
