"""Update-check parsing and failure handling (no real network)."""
import json
import unittest
import urllib.error
from unittest import mock

import updates


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(updates.parse_version("v1.1.2"), (1, 1, 2))
        self.assertEqual(updates.parse_version("1.1"), (1, 1, 0))
        self.assertEqual(updates.parse_version("Melora 2.0.1-beta"), (2, 0, 1))
        self.assertIsNone(updates.parse_version(""))
        self.assertIsNone(updates.parse_version("none"))

    def test_is_newer(self):
        self.assertTrue(updates.is_newer("1.1.10", "1.1.2"))
        self.assertTrue(updates.is_newer("v1.2.0", "1.1.9"))
        self.assertFalse(updates.is_newer("1.1.1", "1.1.1"))
        self.assertFalse(updates.is_newer("1.0.9", "1.1.0"))
        self.assertFalse(updates.is_newer("", "1.1.0"))
        self.assertFalse(updates.is_newer("1.2.0", ""))


def _release(version="1.2.0", **overrides):
    row = {
        "tag": "v" + version,
        "version": version,
        "name": "Melora v" + version,
        "url": "https://github.com/hz4922204-lgtm/Melora/releases/tag/v" + version,
        "published_at": "2026-12-31T00:00:00Z",
        "body": "",
    }
    row.update(overrides)
    return row


class CheckTests(unittest.TestCase):
    def test_newer_release(self):
        result = updates.check_for_update(
            "1.1.1", fetch=lambda timeout: _release("1.2.0"))
        self.assertTrue(result["ok"])
        self.assertTrue(result["newer"])
        self.assertEqual(result["current"], "1.1.1")
        self.assertEqual(result["latest"], "1.2.0")
        self.assertEqual(result["tag"], "v1.2.0")
        self.assertTrue(result["url"].startswith("https://github.com/"))
        self.assertEqual(result["error"], "")

    def test_same_version_is_not_newer(self):
        result = updates.check_for_update(
            "1.1.1", fetch=lambda timeout: _release("1.1.1"))
        self.assertTrue(result["ok"])
        self.assertFalse(result["newer"])

    def test_network_errors_are_data(self):
        def timeout(timeout_arg):
            raise TimeoutError("timed out")

        result = updates.check_for_update("1.1.1", fetch=timeout)
        self.assertFalse(result["ok"])
        self.assertFalse(result["newer"])
        self.assertEqual(result["error_kind"], "timeout")
        self.assertEqual(result["url"], updates.RELEASES_URL)
        self.assertIn("TimeoutError", result["error"])

        def offline(timeout_arg):
            raise urllib.error.URLError("no route")

        result = updates.check_for_update("1.1.1", fetch=offline)
        self.assertEqual(result["error_kind"], "network")
        self.assertFalse(result["newer"])

    def test_http_errors_keep_the_code(self):
        def limited(timeout_arg):
            raise urllib.error.HTTPError(
                updates.LATEST_API, 403, "rate limited", None, None)

        result = updates.check_for_update("1.1.1", fetch=limited)
        self.assertEqual(result["error_kind"], "http_403")
        self.assertFalse(result["ok"])
        self.assertIn("GitHub", updates.describe_error(result["error_kind"]))

    def test_bad_payload_is_reported_not_raised(self):
        result = updates.check_for_update(
            "1.1.1", fetch=lambda timeout: "not-a-dict")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_kind"], "bad_response")

    def test_untrusted_url_falls_back_to_the_release_page(self):
        result = updates.check_for_update(
            "1.1.1",
            fetch=lambda timeout: _release(
                "1.2.0", url="https://example.invalid/download.exe"))
        self.assertTrue(result["newer"])
        self.assertEqual(result["url"], updates.RELEASES_URL)


class _FakeResponse:
    def __init__(self, body):
        self._body = body

    def read(self, limit=-1):
        return self._body if limit < 0 else self._body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FetchTests(unittest.TestCase):
    def _fetch(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8") if isinstance(payload, dict) else payload
        with mock.patch("updates.urllib.request.urlopen",
                        return_value=_FakeResponse(body)):
            return updates.fetch_latest_release(timeout=1.0)

    def test_parses_release(self):
        release = self._fetch({
            "tag_name": "v1.2.0", "name": "Melora v1.2.0",
            "html_url": "https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.0",
            "published_at": "2026-12-31T00:00:00Z", "body": "notes",
            "draft": False, "prerelease": False,
        })
        self.assertEqual(release["tag"], "v1.2.0")
        self.assertEqual(release["version"], "1.2.0")
        self.assertEqual(release["name"], "Melora v1.2.0")
        self.assertEqual(release["body"], "notes")

    def test_rejects_draft_and_prerelease(self):
        with self.assertRaises(ValueError):
            self._fetch({"tag_name": "v1.2.0", "draft": True})
        with self.assertRaises(ValueError):
            self._fetch({"tag_name": "v1.2.0", "prerelease": True})

    def test_rejects_missing_tag(self):
        with self.assertRaises(ValueError):
            self._fetch({"tag_name": ""})

    def test_foreign_html_url_is_replaced(self):
        release = self._fetch({
            "tag_name": "v1.2.0", "html_url": "https://evil.example/x",
        })
        self.assertEqual(
            release["url"],
            updates.RELEASES_URL + "/tag/v1.2.0")


if __name__ == "__main__":
    unittest.main()
