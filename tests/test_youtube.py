import json
import io
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.youtube import YouTubeService, YouTubeError


CHANNEL = {"id": "UC_OWN", "snippet": {"title": "Actual channel"},
           "contentDetails": {"relatedPlaylists": {"uploads": "PL_OWN"}}}
META = {"title": "My video", "description": "", "madeForKids": False,
        "containsSyntheticMedia": True}


class Transport:
    def __init__(self):
        self.calls = []
        self.upload_responses = []
        self.query_responses = []
        self.channel = CHANNEL

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url, headers, data))
        if "/channels?" in url:
            return 200, {}, json.dumps({"items": [self.channel]}).encode()
        if "/playlistItems?" in url:
            return 200, {}, b'{"items":[{"contentDetails":{"videoId":"v1"}}]}'
        if "/videos?" in url and method == "GET":
            return 200, {}, b'{"items":[{"id":"v1","snippet":{"channelId":"UC_OWN","title":"Published","thumbnails":{"default":{"url":"https://example.com/t.jpg"}}},"statistics":{"viewCount":"42","likeCount":"3"},"status":{"privacyStatus":"private"}}]}'
        if method == "POST":
            return 200, {"Location": "https://www.googleapis.com/upload/session/one"}, b""
        if headers.get("Content-Range", "").startswith("bytes */"):
            response = self.query_responses.pop(0) if self.query_responses else (308, {}, b"")
        else:
            response = self.upload_responses.pop(0) if self.upload_responses else (200, {}, b'{"id":"newvideo","snippet":{"channelId":"UC_OWN"},"status":{"uploadStatus":"uploaded"}}')
        if isinstance(response, Exception):
            raise response
        return response


class YouTubeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.root = Path(self.tmp.name)
        self.video = self.root / "final.mp4"
        self.video.write_bytes(b"video bytes")
        self.transport = Transport()
        self.config = {"expectedChannelId": "UC_OWN", "transport": self.transport}
        self.crypto = patch("studio.youtube._crypto", return_value=(lambda b: b, lambda b: b))
        self.crypto.start()
        self.service = YouTubeService(self.root / "state", self.config)

    def tearDown(self):
        self.crypto.stop()
        self.tmp.cleanup()

    def connect_fixture(self):
        self.service._save_credentials({"access_token": "secret", "expires_in": 3600,
             "obtained_at": __import__("time").time(), "refresh_token": "refresh",
             "client": {"client_id": "id", "client_secret": "secret"},
             "channel": {"id": "UC_OWN", "title": "Actual channel"},
             "scopes": list(self.service.SCOPES)})

    def prepare(self):
        self.connect_fixture()
        return self.service.prepare_upload(self.video, META)

    def test_disconnected_never_reads_legacy_token_or_contacts_google(self):
        status = self.service.status()
        self.assertFalse(status["connected"])
        self.assertEqual(self.transport.calls, [])

    def test_new_app_accepts_actual_user_channel_without_legacy_default(self):
        self.service = YouTubeService(self.root / "new-user-state", {"transport": self.transport})
        self.assertIsNone(self.service.expected)
        prepared = self.prepare()
        self.assertEqual(prepared["channel"]["id"], "UC_OWN")
        self.assertTrue(self.service.status()["connected"])
        result = self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "newvideo")

    def test_metadata_requires_real_bool_and_youtube_limits(self):
        self.connect_fixture()
        for bad in ({**META, "madeForKids": None}, {**META, "containsSyntheticMedia": "false"},
                    {**META, "title": "x" * 101}, {**META, "description": "가" * 1667},
                    {**META, "privacyStatus": "secret"}, {**META, "channelId": "UC_OTHER"}):
            with self.subTest(bad=bad), self.assertRaises(YouTubeError):
                self.service.prepare_upload(self.video, bad)

    def test_prepare_is_local_and_binds_private_default_channel_and_fingerprint(self):
        prepared = self.prepare()
        self.assertEqual(prepared["metadata"]["privacyStatus"], "private")
        self.assertEqual(prepared["channel"], {"id": "UC_OWN", "title": "Actual channel"})
        self.assertEqual(len(prepared["fileFingerprint"]["sha256"]), 64)
        self.assertEqual(self.transport.calls, [])

    def test_changed_file_metadata_or_expiration_rejects_before_network(self):
        prepared = self.prepare()
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, {**META, "title": "changed"}, prepared["confirmationToken"])
        self.video.write_bytes(b"changed")
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(self.transport.calls, [])
        prepared = self.service.prepare_upload(self.video, META)
        with patch("studio.youtube.time.time", return_value=10**12), self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"])

    def test_inventory_fetches_statistics_and_reports_unavailable_counts_as_none(self):
        self.connect_fixture()
        result = self.service.inventory()
        self.assertEqual(result["channel"]["title"], "Actual channel")
        self.assertEqual(result["videos"][0]["viewCount"], 42)
        self.assertIsNone(result["videos"][0]["commentCount"])
        self.assertIn("statistics", next(c[1] for c in self.transport.calls if "/videos?" in c[1]))
        self.assertIn("mine=true", self.transport.calls[0][1])

    def test_live_channel_mismatch_blocks_upload_before_insert(self):
        prepared = self.prepare()
        self.transport.channel = {**CHANNEL, "id": "UC_OTHER"}
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertFalse(any(c[0] == "POST" for c in self.transport.calls))

    def test_upload_includes_explicit_status_and_repeat_returns_saved_result(self):
        prepared = self.prepare()
        result = self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "newvideo")
        body = json.loads(next(c[3] for c in self.transport.calls if c[0] == "POST"))
        self.assertEqual(body["status"], {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True})
        again = self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(again, result)
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)

    def test_uncertain_final_chunk_queries_existing_session_before_any_retry(self):
        prepared = self.prepare()
        self.transport.upload_responses = [TimeoutError("lost response")]
        self.transport.query_responses = [(200, {}, b'{"id":"accepted","snippet":{"channelId":"UC_OWN"}}')]
        result = self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "accepted")
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)
        self.assertEqual(sum(c[0] == "PUT" and c[2]["Content-Range"].startswith("bytes */") for c in self.transport.calls), 1)

    def test_disconnect_keeps_resumable_upload_checkpoints(self):
        # Regression for C-11: disconnecting must not erase the upload resume record.
        checkpoint = "upload-" + "a" * 64 + ".dpapi"
        self.service._write_secret(checkpoint, {"phase": "uploading", "offset": 4, "session": "https://upload.example/s"})
        self.service.disconnect()
        self.assertTrue((self.service.root / checkpoint).is_file())
        self.assertFalse(self.service.status()["connected"])

    def test_cancel_and_restart_resume_checkpoint_without_second_insert(self):
        prepared = self.prepare()
        cancel = threading.Event()
        original = self.transport.__call__
        def transport(method, url, headers, data):
            answer = original(method, url, headers, data)
            if method == "POST":
                cancel.set()
            return answer
        self.service.transport = transport
        with self.assertRaisesRegex(YouTubeError, "cancel"):
            self.service.upload(self.video, META, prepared["confirmationToken"], cancel=cancel)
        restarted = YouTubeService(self.root / "state", self.config)
        result = restarted.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "newvideo")
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)
        self.assertTrue(any(c[2].get("Content-Range", "").startswith("bytes */") for c in self.transport.calls))

    def test_uncertain_initiation_is_fenced_against_second_insert(self):
        prepared = self.prepare()
        original = self.transport.__call__
        def transport(method, url, headers, data):
            if method == "POST":
                self.transport.calls.append((method, url, headers, data))
                raise TimeoutError("unknown")
            return original(method, url, headers, data)
        self.service.transport = transport
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        restarted = YouTubeService(self.root / "state", self.config)
        with self.assertRaisesRegex(YouTubeError, "uncertain"):
            restarted.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)

    def test_a_refused_initiation_does_not_fence_the_file_for_good(self):
        # Adversarial review: a 403 quotaExceeded left the 'initiating' fence, so this MP4 could never be uploaded.
        prepared = self.prepare()
        original = self.transport.__call__
        answers = [(403, {}, b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}')]
        def transport(method, url, headers, data):
            if method == "POST" and answers:
                self.transport.calls.append((method, url, headers, data))
                return answers.pop(0)
            return original(method, url, headers, data)
        self.service.transport = transport
        with self.assertRaisesRegex(YouTubeError, "아무것도 올라가지 않았어요"):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        result = self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "newvideo")
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 2)

    def test_an_upload_in_progress_does_not_freeze_the_other_youtube_panels(self):
        # Performance review: upload() held the service lock for the whole transfer; analytics and search hung.
        prepared = self.prepare()
        sending, release = threading.Event(), threading.Event()
        original = self.transport.__call__
        def transport(method, url, headers, data):
            if method == "PUT" and not headers.get("Content-Range", "").startswith("bytes */"):
                sending.set()
                release.wait(5)
            return original(method, url, headers, data)
        self.service.transport = transport
        upload = threading.Thread(target=lambda: self.service.upload(self.video, META, prepared["confirmationToken"]))
        upload.start()
        try:
            self.assertTrue(sending.wait(5))
            reader = threading.Thread(target=self.service.inventory)
            reader.start()
            reader.join(3)
            self.assertFalse(reader.is_alive())
        finally:
            release.set()  # the upload must end (and close the video) before tearDown removes the folder
            upload.join(5)

    def test_disconnect_deletes_owned_data_only(self):
        self.prepare()
        self.service.inventory()
        outside = self.root / "state" / "other-module.json"
        outside.write_text("preserve")
        result = self.service.disconnect()
        self.assertFalse(result["connected"])
        self.assertTrue(outside.exists())
        self.assertFalse(any(self.service.root.glob("*.dpapi")))
        self.assertFalse((self.service.root / "inventory.json").exists())

    def test_resume_uses_server_acknowledged_offset_not_local_offset(self):
        prepared = self.prepare()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"], cancel=cancel)
        cancel.clear()
        original = self.transport.__call__
        def transport(method, url, headers, data):
            answer = original(method, url, headers, data)
            if method == "POST":
                cancel.set()
            return answer
        self.service.transport = transport
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"], cancel=cancel)
        self.transport.query_responses = [(308, {"Range": "bytes=0-4"}, b"")]
        restarted = YouTubeService(self.root / "state", self.config)
        result = restarted.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(result["videoId"], "newvideo")
        sent = next(c for c in reversed(self.transport.calls) if c[0] == "PUT" and not c[2]["Content-Range"].startswith("bytes */"))
        self.assertEqual(sent[2]["Content-Range"], "bytes 5-10/11")
        self.assertEqual(sent[3], b" bytes")
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)

    def test_expired_session_never_starts_a_new_insert(self):
        prepared = self.prepare()
        self.transport.upload_responses = [TimeoutError("lost response")]
        self.transport.query_responses = [(410, {}, b"")]
        with self.assertRaisesRegex(YouTubeError, "reconcile"):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        restarted = YouTubeService(self.root / "state", self.config)
        self.transport.query_responses = [(404, {}, b"")]
        with self.assertRaises(YouTubeError):
            restarted.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(sum(c[0] == "POST" for c in self.transport.calls), 1)

    def test_cache_expired_after_30_days_is_deleted_even_while_disconnected(self):
        cached = self.service.root / "inventory.json"
        cached.write_text('{"videos": []}')
        os.utime(cached, (0, 0))
        self.service.status()
        self.assertFalse(cached.exists())

    def test_oauth_uses_mocked_browser_callback_pkce_and_app_credentials_only(self):
        client_path = self.root / "client.json"
        client_path.write_text(json.dumps({"installed": {"client_id": "desktop", "client_secret": "client-secret"}}))
        urls = []
        responses = []
        original = self.transport.__call__
        def transport(method, url, headers, data):
            if url == "https://oauth2.googleapis.com/token":
                responses.append(parse_qs(data.decode()))
                return 200, {}, json.dumps({"access_token": "mock-access", "refresh_token": "mock-refresh", "expires_in": 3600,
                       "scope": " ".join(self.service.SCOPES)}).encode()
            return original(method, url, headers, data)
        self.service.transport = transport
        class Server:
            server_port = 12345
            def __init__(server, address, handler):
                self.assertEqual(address[0], "127.0.0.1")
                server.handler = handler
            def handle_request(server):
                query = parse_qs(urlparse(urls[0]).query)
                handler = SimpleNamespace(path="/oauth2callback?state=" + query["state"][0] + "&code=mock-code",
                    send_response=lambda code: None, send_header=lambda *args: None, end_headers=lambda: None,
                    send_error=lambda *args: self.fail("Callback rejected"), wfile=io.BytesIO())
                server.handler.do_GET(handler)
            def server_close(server):
                pass
        with patch("studio.youtube.http.server.HTTPServer", Server), patch("studio.youtube.webbrowser.open", side_effect=urls.append):
            result = self.service.connect(client_path)
        self.assertTrue(result["connected"])
        query = parse_qs(urlparse(urls[0]).query)
        self.assertEqual(set(query["scope"][0].split()), set(self.service.SCOPES))
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertIn("code_verifier", responses[0])
        self.assertNotIn("mock-access", json.dumps(result))
        self.assertTrue((self.service.root / "credentials.dpapi").exists())

    def test_invalid_oauth_endpoints_rejected_before_browser(self):
        client_path = self.root / "client.json"
        client_path.write_text(json.dumps({"installed": {"client_id": "id", "client_secret": "secret", "token_uri": "https://evil.example/token"}}))
        with patch("studio.youtube.webbrowser.open") as browser, self.assertRaises(YouTubeError):
            self.service.connect(client_path)
        browser.assert_not_called()

    def test_foreign_resumable_location_is_never_sent_credentials(self):
        prepared = self.prepare()
        original = self.transport.__call__
        def transport(method, url, headers, data):
            if method == "POST":
                return 200, {"Location": "https://evil.example/session"}, b""
            return original(method, url, headers, data)
        self.service.transport = transport
        with self.assertRaises(YouTubeError):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertFalse(any("evil.example" in c[1] for c in self.transport.calls))

    def test_server_retry_after_pauses_without_resending_early(self):
        prepared = self.prepare()
        self.transport.upload_responses = [(308, {"Range": "bytes=0-4", "Retry-After": "120"}, b"")]
        with self.assertRaisesRegex(YouTubeError, "Retry-After"):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        count = len(self.transport.calls)
        with self.assertRaisesRegex(YouTubeError, "Retry-After"):
            self.service.upload(self.video, META, prepared["confirmationToken"])
        self.assertEqual(len(self.transport.calls), count)


if __name__ == "__main__":
    unittest.main()
