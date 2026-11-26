"""App-owned desktop OAuth and confirmed, durable YouTube resumable uploads.

No work is performed at import. Legacy token stores are never read or changed.
The only legacy functions reused are the Windows DPAPI encryption primitives.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import http.server
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler
import webbrowser


class YouTubeError(RuntimeError):
    def __init__(self, message="", code=None):
        super().__init__(message)
        self.code = code


API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3/videos"
ANALYTICS_API = "https://youtubeanalytics.googleapis.com/v2/reports"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
ALLOWED_HOSTS = {"www.googleapis.com", "oauth2.googleapis.com", "youtubeanalytics.googleapis.com"}
DAY = 86400


def _crypto():
    # App-owned DPAPI helper (no dependency on files outside this project).
    from .secret_store import protect, unprotect
    return protect, unprotect


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _transport(method, url, headers, data):
    """Return HTTP errors as responses; never forward bearer tokens on redirect."""
    request = Request(url, method=method, headers=headers, data=data)
    try:
        response = build_opener(_NoRedirect()).open(request, timeout=60)
    except HTTPError as exc:
        response = exc
    with response:
        return response.code, dict(response.headers), response.read()


def _atomic(path, data):
    temporary = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class YouTubeService:
    REQUIRED_SCOPES = ("https://www.googleapis.com/auth/youtube.readonly",
                       "https://www.googleapis.com/auth/youtube.upload")
    # Optional for connections made before analytics existed: missing it shows a re-consent state.
    ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
    SCOPES = REQUIRED_SCOPES + (ANALYTICS_SCOPE,)
    CONFIRM_SECONDS = 15 * 60
    CHUNK_SIZE = 8 * 1024 * 1024  # multiple of 256 KiB, except final chunk

    def __init__(self, state_dir: Path, config: dict | None = None):
        self.config = dict(config or {})
        self.root = Path(state_dir) / "youtube"
        self.root.mkdir(parents=True, exist_ok=True)
        if self.root.is_symlink():
            raise YouTubeError("YouTube state must be an app-owned directory.")
        self.transport = self.config.get("transport", _transport)
        self._lock = threading.RLock()
        # Connect waits up to 5 minutes for the browser: it has its own lock so analytics and search keep working.
        self._connect_lock = threading.Lock()
        self.expected = self.config.get("expectedChannelId")
        self._prune_cache()

    def _prune_cache(self):
        cache = self.root / "inventory.json"
        if cache.exists() and time.time() - cache.stat().st_mtime >= 30 * DAY:
            cache.unlink(missing_ok=True)
        # Search and popular lists are cached for a day and removed after 30 days.
        for path in (self.root / "cache").glob("*.json") if (self.root / "cache").is_dir() else []:
            if time.time() - path.stat().st_mtime >= 30 * DAY:
                path.unlink(missing_ok=True)

    def _write_secret(self, name, value):
        protect, _ = _crypto()
        _atomic(self.root / name, base64.b64encode(protect(_json_bytes(value))))

    def _read_secret(self, name):
        path = self.root / name
        if not path.exists():
            return None
        try:
            _, unprotect = _crypto()
            return json.loads(unprotect(base64.b64decode(path.read_bytes(), validate=True)))
        except Exception:
            raise YouTubeError("App YouTube state cannot be decrypted by this Windows user.") from None

    def _save_credentials(self, value):
        self._write_secret("credentials.dpapi", value)

    def _credentials(self):
        value = self._read_secret("credentials.dpapi")
        if not value or not value.get("channel", {}).get("id"):
            raise YouTubeError("Connect YouTube in Creator Studio first. Codex login is separate.")
        if self.expected and value["channel"]["id"] != self.expected:
            raise YouTubeError("Connected YouTube channel does not match the configured channel.")
        if not set(self.REQUIRED_SCOPES).issubset(set(value.get("scopes", []))):
            raise YouTubeError("이 연결에는 읽기와 업로드 권한이 필요해요. 다시 연결해 주세요.", code="scope_missing")
        return value

    def status(self):
        self._prune_cache()
        try:
            credentials = self._credentials()
            return {"connected": True, "channel": credentials["channel"],
                    "analytics": self.ANALYTICS_SCOPE in credentials.get("scopes", []),
                    "message": "App OAuth connection saved; channel is checked live before upload.",
                    "expectedChannelId": self.expected}
        except YouTubeError as exc:
            return {"connected": False, "analytics": False, "message": str(exc), "code": exc.code,
                    "expectedChannelId": self.expected}

    def _send(self, method, url, headers=None, data=None, credential=None):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise YouTubeError("Refusing an untrusted Google endpoint.")
        request_headers = dict(headers or {})
        if credential is not None:
            request_headers["Authorization"] = "Bearer " + self._access_token(credential)
        code, returned_headers, body = self.transport(method, url, request_headers, data)
        return code, {k.lower(): v for k, v in returned_headers.items()}, body

    def _access_token(self, credential):
        if credential.get("access_token") and time.time() < credential.get("obtained_at", 0) + credential.get("expires_in", 0) - 60:
            return credential["access_token"]
        if not credential.get("refresh_token"):
            raise YouTubeError("YouTube authorization expired; reconnect explicitly in Creator Studio.")
        client = credential["client"]
        code, _, data = self._send("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
            urlencode({"client_id": client["client_id"], "client_secret": client["client_secret"],
                       "refresh_token": credential["refresh_token"], "grant_type": "refresh_token"}).encode())
        refreshed = self._decode(code, data)
        if not refreshed.get("access_token"):
            raise YouTubeError("Google did not return an access token.")
        credential.update(refreshed)
        credential["obtained_at"] = time.time()
        self._save_credentials(credential)
        return credential["access_token"]

    @staticmethod
    def _decode(code, body):
        if not 200 <= code < 300:
            # Do not expose OAuth bodies, Authorization values or session URLs.
            raise YouTubeError(f"Google request failed (HTTP {code}). Check permission, quota, or reconnect.")
        try:
            return json.loads(body) if body else {}
        except (ValueError, UnicodeError):
            raise YouTubeError("Google returned an invalid JSON response.") from None

    def _api(self, resource, params, credential):
        code, _, data = self._send("GET", API + "/" + resource + "?" + urlencode(params), credential=credential)
        return self._decode(code, data)

    def _channel(self, credential):
        items = self._api("channels", {"part": "id,snippet,contentDetails", "mine": "true"}, credential).get("items", [])
        if len(items) != 1:
            raise YouTubeError("Select an account that owns exactly one YouTube channel in this authorization.")
        channel = items[0]
        expected = credential.get("channel", {}).get("id", self.expected)
        if expected and channel["id"] != expected:
            raise YouTubeError("Live YouTube channel differs from the confirmed channel. Upload blocked.")
        if self.expected and channel["id"] != self.expected:
            raise YouTubeError("Selected YouTube channel differs from the configured channel.")
        return channel

    def inventory(self):
        with self._lock:
            self._prune_cache()
            credential = self._credentials()
            channel = self._channel(credential)
            playlist = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            ids, seen = [], set()
            token = None
            while playlist:
                params = {"part": "contentDetails", "playlistId": playlist, "maxResults": 50}
                if token:
                    params["pageToken"] = token
                page = self._api("playlistItems", params, credential)
                ids.extend(i["contentDetails"]["videoId"] for i in page.get("items", []))
                token = page.get("nextPageToken")
                if not token:
                    break
                if token in seen:
                    raise YouTubeError("Google returned a repeated inventory page.")
                seen.add(token)
            videos = []
            for offset in range(0, len(ids), 50):
                items = self._api("videos", {"part": "id,snippet,status,statistics", "id": ",".join(ids[offset:offset + 50])}, credential).get("items", [])
                for item in items:
                    snippet, statistics = item.get("snippet", {}), item.get("statistics", {})
                    if snippet.get("channelId") != channel["id"]:
                        raise YouTubeError("Inventory returned a video belonging to another channel.")
                    thumbnails = snippet.get("thumbnails", {})
                    thumb = next((thumbnails[k].get("url") for k in ("high", "medium", "default") if k in thumbnails), None)
                    video = {"id": item["id"], "title": snippet.get("title", ""), "thumbnail": thumb,
                             "publishedAt": snippet.get("publishedAt"), "privacyStatus": item.get("status", {}).get("privacyStatus")}
                    for field in ("viewCount", "likeCount", "commentCount"):
                        video[field] = int(statistics[field]) if field in statistics else None
                    videos.append(video)
            result = {"channel": {"id": channel["id"], "title": channel["snippet"]["title"]}, "videos": videos, "fetchedAt": _utc()}
            credential["channel"] = result["channel"]
            self._save_credentials(credential)
            _atomic(self.root / "inventory.json", _json_bytes(result))
            return result

    def connect(self, client_path: Path, progress=None, cancel=None):
        """Explicit UI action only. Loopback callback with state and S256 PKCE."""
        with self._connect_lock:
            self._cancel(cancel)
            try:
                client = json.loads(Path(client_path).read_text(encoding="utf-8-sig"))["installed"]
            except (OSError, ValueError, KeyError):
                raise YouTubeError("Choose a Google desktop OAuth client JSON file.") from None
            if not client.get("client_id") or not client.get("client_secret"):
                raise YouTubeError("Desktop OAuth client ID and secret are required.")
            if client.get("auth_uri", AUTHORIZE_URL) != AUTHORIZE_URL or client.get("token_uri", TOKEN_URL) != TOKEN_URL:
                raise YouTubeError("OAuth client must use the official Google authorization endpoints.")
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            result = {}
            class Callback(http.server.BaseHTTPRequestHandler):
                # A browser's idle preconnect socket would otherwise block handle_request() (and cancel) forever.
                timeout = 5

                def do_GET(handler):
                    parsed = urlparse(handler.path)
                    query = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}
                    if parsed.path != "/oauth2callback" or query.get("state") != state:
                        handler.send_error(400, "Invalid OAuth callback")
                        return
                    result.update(query)
                    body = b"YouTube authorization received. Return to Creator Studio."
                    handler.send_response(200)
                    handler.send_header("Content-Type", "text/plain; charset=utf-8")
                    handler.send_header("Content-Length", str(len(body)))
                    handler.end_headers()
                    handler.wfile.write(body)
                def log_message(handler, *args):
                    pass
            server = http.server.HTTPServer(("127.0.0.1", 0), Callback)
            server.timeout = 0.25
            redirect = f"http://127.0.0.1:{server.server_port}/oauth2callback"
            url = AUTHORIZE_URL + "?" + urlencode({"client_id": client["client_id"], "redirect_uri": redirect,
                "response_type": "code", "scope": " ".join(self.SCOPES), "access_type": "offline",
                "prompt": "consent select_account", "state": state,
                "code_challenge": challenge, "code_challenge_method": "S256"})
            try:
                if progress:
                    progress(0.1, "Choose the configured YouTube channel in the Google authorization window.")
                webbrowser.open(url)
                deadline = time.monotonic() + 300
                while not result and time.monotonic() < deadline:
                    self._cancel(cancel)
                    server.handle_request()
            finally:
                server.server_close()
            self._cancel(cancel)
            if not result:
                raise YouTubeError("YouTube authorization timed out. Retry explicitly when ready.")
            if result.get("error") or not result.get("code"):
                raise YouTubeError("YouTube authorization was not granted.")
            code, _, data = self._send("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                urlencode({"client_id": client["client_id"], "client_secret": client["client_secret"],
                    "code": result["code"], "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect}).encode())
            token = self._decode(code, data)
            if not token.get("access_token"):
                raise YouTubeError("Google did not return an access token.")
            token["obtained_at"] = time.time()
            token["client"] = {"client_id": client["client_id"], "client_secret": client["client_secret"]}
            token["scopes"] = token.get("scope", " ".join(self.SCOPES)).split()
            if not set(self.REQUIRED_SCOPES).issubset(token["scopes"]):
                raise YouTubeError("Both YouTube read and upload permissions are required.")
            channel = self._channel(token)
            token["channel"] = {"id": channel["id"], "title": channel["snippet"]["title"]}
            self._cancel(cancel)
            with self._lock:
                self._save_credentials(token)
            if progress:
                progress(1.0, "YouTube channel connected.")
            return self.status()

    def disconnect(self):
        with self._exclusive():
            # Local removal only: remote revocation may affect the existing tool's grant.
            # Upload checkpoints (upload-*) stay: they are the only record that an upload may already exist on YouTube (C-11).
            for path in self.root.iterdir():
                if path.is_file() and path.name.startswith("upload-") and path.suffix == ".dpapi":
                    continue
                if path.is_file() and (path.suffix == ".dpapi" or path.name == "inventory.json" or ".tmp-" in path.name):
                    path.unlink(missing_ok=True)
            cache = self.root / "cache"
            if cache.is_dir():
                for path in cache.glob("*.json"):
                    path.unlink(missing_ok=True)
            return self.status()

    # ---- Analytics, search and popular reference (read-only, cached, quota-aware) ----

    def _analytics(self, params, credential):
        if self.ANALYTICS_SCOPE not in credential.get("scopes", []):
            raise YouTubeError("분석 권한 추가가 필요해요. 다시 연결해 주세요.", code="analytics_scope")
        code, _, data = self._send("GET", ANALYTICS_API + "?" + urlencode(params), credential=credential)
        if code in (401, 403):
            raise YouTubeError("분석 권한을 확인하지 못했어요. 다시 연결해 주세요.", code="analytics_scope")
        return self._decode(code, data)

    def _video_details(self, ids, credential):
        details = {}
        for offset in range(0, len(ids), 50):
            items = self._api("videos", {"part": "snippet,statistics", "id": ",".join(ids[offset:offset + 50])}, credential).get("items", [])
            for item in items:
                snippet, statistics = item.get("snippet", {}), item.get("statistics", {})
                thumbnails = snippet.get("thumbnails", {})
                thumb = next((thumbnails[k].get("url") for k in ("medium", "default") if k in thumbnails), None)
                if thumb and urlparse(thumb).hostname != "i.ytimg.com":
                    thumb = None
                details[item["id"]] = {
                    "id": item["id"], "title": snippet.get("title", ""), "channelTitle": snippet.get("channelTitle", ""),
                    "channelId": snippet.get("channelId"), "publishedAt": snippet.get("publishedAt"), "thumbnail": thumb,
                    "url": "https://www.youtube.com/watch?v=" + item["id"],
                    "views": int(statistics["viewCount"]) if "viewCount" in statistics else None,
                    "likes": int(statistics["likeCount"]) if "likeCount" in statistics else None,
                    "comments": int(statistics["commentCount"]) if "commentCount" in statistics else None,
                }
        return details

    def _cache_path(self, key):
        return self.root / "cache" / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")

    def _cache_get(self, key):
        path = self._cache_path(key)
        if not path.is_file():
            return None
        try:
            saved = json.loads(path.read_bytes())
        except (OSError, ValueError):
            return None
        return saved.get("value") if time.time() - saved.get("savedAt", 0) < DAY else None

    def _cache_put(self, key, value):
        path = self._cache_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic(path, _json_bytes({"savedAt": time.time(), "value": value}))

    def analytics_summary(self, today=None):
        """Last 28 full days (analytics lags about one day): channel totals and top videos."""
        with self._lock:
            credential = self._credentials()
            end = (today or datetime.now(timezone.utc).date()) - timedelta(days=1)
            start = end - timedelta(days=27)
            window = {"startDate": start.isoformat(), "endDate": end.isoformat()}
            totals = self._analytics({"ids": "channel==MINE", **window,
                                      "metrics": "views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost"}, credential)
            headers = [h.get("name") for h in totals.get("columnHeaders", [])]
            row = (totals.get("rows") or [[0] * len(headers)])[0]
            values = dict(zip(headers, row))
            per_video = self._analytics({"ids": "channel==MINE", **window, "dimensions": "video",
                                         "metrics": "views,averageViewPercentage", "sort": "-views", "maxResults": 10}, credential)
            rows = per_video.get("rows") or []
            details = self._video_details([r[0] for r in rows], credential) if rows else {}
            own = credential["channel"]["id"]
            videos = []
            for video_id, views, average in rows:
                meta = details.get(video_id)
                if not meta or meta.get("channelId") != own:
                    continue
                videos.append({**meta, "views": int(views), "averageViewPercent": round(float(average), 1)})
            return {"window": window,
                    "totals": {"views": int(values.get("views", 0) or 0),
                               "minutesWatched": round(float(values.get("estimatedMinutesWatched", 0) or 0), 1),
                               "averageViewSeconds": round(float(values.get("averageViewDuration", 0) or 0), 1),
                               "subscribersNet": int(values.get("subscribersGained", 0) or 0) - int(values.get("subscribersLost", 0) or 0)},
                    "videos": videos, "fetchedAt": _utc()}

    def search_videos(self, query):
        text = query.strip() if isinstance(query, str) else ""
        if not 2 <= len(text) <= 100:
            raise YouTubeError("검색어는 2~100자로 입력해 주세요.")
        key = "search:KR:ko:" + text
        cached = self._cache_get(key)
        if cached:
            return {**cached, "cached": True}
        with self._lock:
            credential = self._credentials()
            found = self._api("search", {"part": "snippet", "type": "video", "regionCode": "KR",
                                         "relevanceLanguage": "ko", "q": text, "maxResults": 10}, credential)
            ids = [i["id"]["videoId"] for i in found.get("items", []) if i.get("id", {}).get("videoId")]
            details = self._video_details(ids, credential) if ids else {}
            result = {"query": text, "items": [details[i] for i in ids if i in details],
                      "quotaUnits": 100, "fetchedAt": _utc()}
            self._cache_put(key, result)
            return {**result, "cached": False}

    def popular_videos(self):
        key = "popular:KR"
        cached = self._cache_get(key)
        if cached:
            return {**cached, "cached": True}
        with self._lock:
            credential = self._credentials()
            found = self._api("videos", {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": "KR", "maxResults": 10}, credential)
            items = []
            for item in found.get("items", []):
                snippet, statistics = item.get("snippet", {}), item.get("statistics", {})
                thumbnails = snippet.get("thumbnails", {})
                thumb = next((thumbnails[k].get("url") for k in ("medium", "default") if k in thumbnails), None)
                if thumb and urlparse(thumb).hostname != "i.ytimg.com":
                    thumb = None
                items.append({"id": item["id"], "title": snippet.get("title", ""), "channelTitle": snippet.get("channelTitle", ""),
                              "channelId": snippet.get("channelId"), "publishedAt": snippet.get("publishedAt"), "thumbnail": thumb,
                              "url": "https://www.youtube.com/watch?v=" + item["id"],
                              "views": int(statistics["viewCount"]) if "viewCount" in statistics else None,
                              "likes": int(statistics["likeCount"]) if "likeCount" in statistics else None,
                              "comments": int(statistics["commentCount"]) if "commentCount" in statistics else None})
            result = {"items": items, "quotaUnits": 1, "fetchedAt": _utc()}
            self._cache_put(key, result)
            return {**result, "cached": False}

    def _metadata(self, metadata, channel_id):
        if not isinstance(metadata, dict):
            raise YouTubeError("Upload metadata must be an object.")
        for field in ("madeForKids", "containsSyntheticMedia"):
            if type(metadata.get(field)) is not bool:
                raise YouTubeError(f"Explicitly choose true or false for {field}.")
        title, description = metadata.get("title"), metadata.get("description", "")
        if not isinstance(title, str) or not title.strip() or len(title) > 100 or "<" in title or ">" in title:
            raise YouTubeError("Title must contain 1–100 characters without angle brackets.")
        if not isinstance(description, str) or len(description.encode("utf-8")) > 5000 or "<" in description or ">" in description:
            raise YouTubeError("Description must be at most 5000 UTF-8 bytes without angle brackets.")
        privacy = metadata.get("privacyStatus", "private")
        if privacy not in {"private", "unlisted", "public"}:
            raise YouTubeError("Choose private, unlisted, or public visibility.")
        for key in ("channelId", "expectedChannelId"):
            if key in metadata and metadata[key] != channel_id:
                raise YouTubeError("Upload can target only the connected YouTube channel.")
        allowed = {"title", "description", "privacyStatus", "madeForKids", "containsSyntheticMedia", "channelId", "expectedChannelId"}
        if set(metadata) - allowed:
            raise YouTubeError("Unsupported upload metadata fields.")
        return {"title": title, "description": description, "privacyStatus": privacy,
                "madeForKids": metadata["madeForKids"], "containsSyntheticMedia": metadata["containsSyntheticMedia"]}

    @staticmethod
    def _fingerprint(video_path):
        path = Path(video_path).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"}:
            raise YouTubeError("Choose an exported video file.")
        before = path.stat()
        if before.st_size <= 0:
            raise YouTubeError("Video file is empty.")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise YouTubeError("Video changed while preparing the confirmation.")
        return {"path": str(path), "size": after.st_size, "mtimeNs": after.st_mtime_ns, "sha256": digest.hexdigest()}

    def prepare_upload(self, video_path: Path, metadata: dict):
        with self._lock:
            credential = self._credentials()
            normalized = self._metadata(metadata, credential["channel"]["id"])
            fingerprint = self._fingerprint(video_path)
            binding = {"channel": credential["channel"], "metadata": normalized, "fileFingerprint": fingerprint}
            confirmation = secrets.token_urlsafe(32)
            prepared = {**binding, "expiresAt": time.time() + self.CONFIRM_SECONDS}
            self._write_secret("prepare-" + hashlib.sha256(confirmation.encode()).hexdigest() + ".dpapi", prepared)
            return {**binding, "confirmationToken": confirmation, "expiresAt": prepared["expiresAt"]}

    @staticmethod
    def _cancel(cancel):
        if cancel is not None and cancel.is_set():
            raise YouTubeError("YouTube operation cancelled; resumable state is preserved.")

    @contextmanager
    def _exclusive(self):
        # The file lock alone keeps uploads and disconnects one at a time (a second handle is refused, even in this
        # process). self._lock is held only while taking it: held for a whole upload it froze analytics and search.
        with (self.root / "operation.lock").open("a+b") as handle:
            with self._lock:
                handle.seek(0, 2)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                try:
                    if sys.platform == "win32":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    raise YouTubeError("Another YouTube operation is running. Wait before retrying.") from None
            try:
                yield
            finally:
                handle.seek(0)
                if sys.platform == "win32":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def upload(self, video_path: Path, metadata: dict, confirmation_token: str, progress=None, cancel=None):
        with self._exclusive():
            self._cancel(cancel)
            credential = self._credentials()
            if not isinstance(confirmation_token, str) or len(confirmation_token) > 256:
                raise YouTubeError("Prepare and confirm this upload first.")
            prepared = self._read_secret("prepare-" + hashlib.sha256(confirmation_token.encode()).hexdigest() + ".dpapi")
            if not prepared or prepared["expiresAt"] <= time.time():
                raise YouTubeError("Upload confirmation expired. Review and confirm the upload again.")
            fingerprint = self._fingerprint(video_path)
            normalized = self._metadata(metadata, credential["channel"]["id"])
            if prepared["channel"]["id"] != credential["channel"]["id"] or prepared["metadata"] != normalized or prepared["fileFingerprint"] != fingerprint:
                raise YouTubeError("File, channel, or metadata changed after confirmation. Prepare again.")
            # Bind stable identity rather than channel display title (which can change).
            binding = {"channelId": credential["channel"]["id"], "metadata": normalized, "fileFingerprint": fingerprint}
            checkpoint_name = "upload-" + hashlib.sha256(_json_bytes(binding)).hexdigest() + ".dpapi"
            checkpoint = self._read_secret(checkpoint_name)
            if checkpoint and checkpoint.get("result"):
                return checkpoint["result"]
            if checkpoint and checkpoint.get("retryAt", 0) > time.time():
                raise YouTubeError("Google requested Retry-After. Wait before resuming the saved upload session.")
            self._channel(credential)  # Must confirm the actual channel immediately before mutation.
            self._cancel(cancel)
            if checkpoint and not checkpoint.get("session"):
                raise YouTubeError("Previous initiation is uncertain. Verify the channel inventory before any new upload; automatic repeat is blocked.")
            if not checkpoint:
                checkpoint = {"binding": binding, "phase": "initiating", "offset": 0, "createdAt": _utc()}
                self._write_secret(checkpoint_name, checkpoint)  # Fence crash/lost response before POST.
                body = {"snippet": {"title": normalized["title"], "description": normalized["description"]},
                        "status": {"privacyStatus": normalized["privacyStatus"],
                                   "selfDeclaredMadeForKids": normalized["madeForKids"],
                                   "containsSyntheticMedia": normalized["containsSyntheticMedia"]}}
                mime = mimetypes.guess_type(str(video_path))[0] or "application/octet-stream"
                try:
                    code, headers, data = self._send("POST", UPLOAD_API + "?" + urlencode({"uploadType": "resumable", "part": "snippet,status"}),
                        {"Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": mime,
                         "X-Upload-Content-Length": str(fingerprint["size"])}, _json_bytes(body), credential)
                except Exception:
                    raise YouTubeError("Upload initiation is uncertain; automatic repeat is blocked. Check the channel inventory.") from None
                if 400 <= code < 500:
                    # Google answered and refused (quota, permission, bad request): no session exists, so there is
                    # nothing to duplicate. Lift the fence, or this file could never be uploaded again.
                    (self.root / checkpoint_name).unlink(missing_ok=True)
                    raise YouTubeError(f"YouTube가 업로드를 거절했어요 (HTTP {code}). 아무것도 올라가지 않았어요. "
                                       "할당량·권한을 확인한 뒤 다시 올려 주세요.")
                try:
                    self._decode(code, data)
                    session = headers.get("location")
                    if not session:
                        raise YouTubeError("Google did not provide a resumable session.")
                    parsed = urlparse(session)
                    if parsed.scheme != "https" or parsed.hostname != "www.googleapis.com":
                        raise YouTubeError("Google returned an untrusted resumable session endpoint.")
                    checkpoint.update(session=session, phase="uploading", mime=mime)
                    self._write_secret(checkpoint_name, checkpoint)
                except Exception:
                    raise YouTubeError("Upload initiation is uncertain; automatic repeat is blocked. Check the channel inventory.") from None
            else:
                self._query(checkpoint, checkpoint_name, credential, fingerprint["size"])
                if checkpoint.get("result"):
                    return checkpoint["result"]
            failures = 0
            with Path(video_path).open("rb") as stream:
                while checkpoint["offset"] < fingerprint["size"]:
                    self._cancel(cancel)
                    stat = Path(video_path).stat()
                    if (stat.st_size, stat.st_mtime_ns) != (fingerprint["size"], fingerprint["mtimeNs"]):
                        raise YouTubeError("Video changed during upload. Upload stopped; checkpoint preserved.")
                    start = checkpoint["offset"]
                    stream.seek(start)
                    chunk = stream.read(min(self.CHUNK_SIZE, fingerprint["size"] - start))
                    if not chunk:
                        raise YouTubeError("Video file ended unexpectedly; checkpoint preserved.")
                    try:
                        code, headers, data = self._send("PUT", checkpoint["session"],
                            {"Content-Type": checkpoint["mime"], "Content-Length": str(len(chunk)),
                             "Content-Range": f"bytes {start}-{start + len(chunk) - 1}/{fingerprint['size']}"}, chunk, credential)
                    except Exception:
                        code, headers, data = 599, {}, b""
                    if code in {200, 201}:
                        return self._complete(checkpoint, checkpoint_name, self._decode(code, data), credential)
                    if code == 308:
                        offset = self._offset(headers, fingerprint["size"])
                        if offset > start + len(chunk):
                            raise YouTubeError("Google acknowledged bytes beyond the uploaded chunk.")
                        failures = failures + 1 if offset <= start else 0
                        checkpoint["offset"] = offset
                        self._remember_retry(headers, checkpoint)
                        self._write_secret(checkpoint_name, checkpoint)
                        if checkpoint.get("retryAt", 0) > time.time():
                            raise YouTubeError("Google requested Retry-After. Wait before resuming the saved upload session.")
                    elif code >= 500 or code in {401, 408, 429}:
                        failures += 1
                        self._query(checkpoint, checkpoint_name, credential, fingerprint["size"])
                        if checkpoint.get("result"):
                            return checkpoint["result"]
                    else:
                        raise YouTubeError(f"Resumable upload stopped (HTTP {code}); checkpoint preserved. No new insert will be attempted.")
                    if failures >= 3:
                        raise YouTubeError("Upload paused after repeated network failures. Confirm again to resume the saved session.")
                    if progress:
                        progress(checkpoint["offset"] / fingerprint["size"], "Uploading to the confirmed YouTube channel.")
                    if failures:
                        # Cancellable bounded backoff; persistent session survives a restart.
                        if cancel is not None:
                            cancel.wait(min(2 ** failures, 8))
                        else:
                            time.sleep(min(2 ** failures, 8))
            self._query(checkpoint, checkpoint_name, credential, fingerprint["size"])
            if checkpoint.get("result"):
                return checkpoint["result"]
            raise YouTubeError("All bytes were sent but Google has not confirmed completion. Saved session will be queried on resume.")

    @staticmethod
    def _offset(headers, size):
        value = headers.get("range")
        if not value:
            return 0
        import re
        match = re.fullmatch(r"bytes=0-(\d+)", value)
        if not match or int(match[1]) >= size:
            raise YouTubeError("Google returned an invalid resumable byte range.")
        return int(match[1]) + 1

    def _query(self, checkpoint, name, credential, size):
        try:
            code, headers, data = self._send("PUT", checkpoint["session"],
                {"Content-Length": "0", "Content-Range": f"bytes */{size}"}, b"", credential)
        except Exception:
            raise YouTubeError("Upload state is uncertain; session query failed. Resume later; no new insert will be attempted.") from None
        if code in {200, 201}:
            self._complete(checkpoint, name, self._decode(code, data), credential)
        elif code == 308:
            checkpoint["offset"] = self._offset(headers, size)
            self._remember_retry(headers, checkpoint)
            self._write_secret(name, checkpoint)
            if checkpoint.get("retryAt", 0) > time.time():
                raise YouTubeError("Google requested Retry-After. Wait before resuming the saved upload session.")
        else:
            raise YouTubeError(f"Cannot reconcile saved upload session (HTTP {code}). Check channel inventory; automatic new insert is blocked.")

    @staticmethod
    def _remember_retry(headers, checkpoint):
        value = headers.get("retry-after")
        if value:
            try:
                retry_at = time.time() + max(0, int(value))
            except ValueError:
                from email.utils import parsedate_to_datetime
                try:
                    retry_at = parsedate_to_datetime(value).timestamp()
                except (ValueError, TypeError, OverflowError):
                    return
            checkpoint["retryAt"] = retry_at

    def _complete(self, checkpoint, name, video, credential):
        if not video.get("id"):
            raise YouTubeError("Google completion response lacks a video ID; checkpoint preserved.")
        channel_id = video.get("snippet", {}).get("channelId")
        if channel_id and channel_id != credential["channel"]["id"]:
            raise YouTubeError("Uploaded video channel differs from confirmed channel.")
        result = {"videoId": video["id"], "url": "https://www.youtube.com/watch?v=" + video["id"],
                  "status": video.get("status", {}).get("uploadStatus", "uploaded")}
        checkpoint.update(result=result, phase="completed")
        self._write_secret(name, checkpoint)
        (self.root / "inventory.json").unlink(missing_ok=True)
        return result
