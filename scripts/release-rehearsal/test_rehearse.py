"""The rehearsal's read of the request log (`landed`): through --control-url alone, and skipped,
not failed, without it. Standard library only, like the script:

    python3 -m unittest scripts/release-rehearsal/test_rehearse.py
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("rehearse", Path(__file__).with_name("rehearse.py"))
assert spec and spec.loader
rehearse = importlib.util.module_from_spec(spec)
sys.modules["rehearse"] = rehearse
spec.loader.exec_module(rehearse)


def _run(**given: str) -> mock.Mock:
    args = argparse.Namespace(
        key="tm_key", base_url="https://api.test", control_secret="", control_url=""
    )
    vars(args).update(given)
    return mock.Mock(args=args, key="valid")


ME = {"org": "acme", "project": "p", "key_id": "k1"}
LOGS = {"entries": [{"key_id": "k1", "route": "/v2/memory/add", "user": "rehearsal-1"}]}


def _answers(url: str, bearer: str | None = None) -> tuple[int, str]:
    return 200, json.dumps(ME if url.endswith("/v2/me") else LOGS)


class Landed(unittest.TestCase):
    def test_the_log_is_read_through_the_control_url(self) -> None:
        run = _run(control_secret="s", control_url="http://172.29.1.20:8081/")
        with mock.patch.object(rehearse, "_get", side_effect=_answers) as get:
            seen = rehearse.landed(run)
        self.assertEqual(seen["requests"], 1)
        urls = [call.args[0] for call in get.call_args_list]
        self.assertEqual(urls[0], "https://api.test/v2/me")
        self.assertTrue(urls[1].startswith("http://172.29.1.20:8081/v1/control/logs?org=acme"))
        self.assertEqual(get.call_args_list[1].args[1], "s")

    def test_without_a_control_url_the_log_is_skipped_and_nothing_asked(self) -> None:
        run = _run(control_secret="s")
        with mock.patch.object(rehearse, "_get", side_effect=_answers) as get:
            seen = rehearse.landed(run)
        self.assertIn("--control-url", seen["skipped"])
        get.assert_not_called()

    def test_without_the_secret_nothing_is_asked(self) -> None:
        run = _run(control_url="http://172.29.1.20:8081")
        with mock.patch.object(rehearse, "_get", side_effect=_answers) as get:
            self.assertEqual(rehearse.landed(run), {})
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
