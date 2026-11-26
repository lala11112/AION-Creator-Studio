import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.youtube import YouTubeService, YouTubeError
from studio.planning import build_packet
from studio.store import Invalid, ProjectStore

OWN = {'id': 'UC_OWN', 'snippet': {'title': 'My channel'}, 'contentDetails': {'relatedPlaylists': {'uploads': 'PL'}}}
READ_UPLOAD = ('https://www.googleapis.com/auth/youtube.readonly', 'https://www.googleapis.com/auth/youtube.upload')
ANALYTICS = 'https://www.googleapis.com/auth/yt-analytics.readonly'


class Google:
    """Transport double. Only the Google hosts this app is allowed to call."""

    def __init__(self):
        self.calls = []
        self.analytics_status = 200

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url))
        if 'youtubeanalytics.googleapis.com' in url:
            if self.analytics_status != 200:
                return self.analytics_status, {}, b'{"error":{"message":"insufficient"}}'
            if 'dimensions=video' in url:
                return 200, {}, json.dumps({'columnHeaders': [{'name': 'video'}, {'name': 'views'}, {'name': 'averageViewPercentage'}],
                                            'rows': [['v1', 120, 46.25], ['foreign', 5, 10.0]]}).encode()
            return 200, {}, json.dumps({'columnHeaders': [{'name': 'views'}, {'name': 'estimatedMinutesWatched'},
                                                           {'name': 'averageViewDuration'}, {'name': 'subscribersGained'}, {'name': 'subscribersLost'}],
                                        'rows': [[300, 1200.5, 42.2, 9, 2]]}).encode()
        if '/channels?' in url:
            return 200, {}, json.dumps({'items': [OWN]}).encode()
        if '/search?' in url:
            return 200, {}, json.dumps({'items': [{'id': {'videoId': 'x1'}}, {'id': {'videoId': 'x2'}}]}).encode()
        if '/videos?' in url:
            decoded = unquote(url)
            ids = decoded.split('id=')[1].split('&')[0] if 'id=' in decoded else ''
            items = []
            for vid in [v for v in ids.split(',') if v] or ['top1']:
                channel = 'UC_OWN' if vid in ('v1', 'top1') else 'UC_OTHER'
                items.append({'id': vid, 'snippet': {'title': 'T ' + vid, 'channelTitle': 'Ch', 'channelId': channel,
                                                      'publishedAt': '2026-10-01T00:00:00Z',
                                                      'thumbnails': {'medium': {'url': 'https://i.ytimg.com/vi/' + vid + '/mq.jpg'}}},
                              'statistics': {'viewCount': '1000', 'likeCount': '50', 'commentCount': '4'}})
            return 200, {}, json.dumps({'items': items}).encode()
        return 404, {}, b'{}'


class YouTubeReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.root = Path(self.tmp.name)
        self.google = Google()
        self.patch = patch('studio.youtube._crypto', return_value=(lambda b: b, lambda b: b))
        self.patch.start()
        self.service = YouTubeService(self.root / 'state', {'transport': self.google, 'expectedChannelId': 'UC_OWN'})

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def connect(self, scopes):
        self.service._save_credentials({'access_token': 'token', 'expires_in': 3600, 'obtained_at': time.time(),
                                        'refresh_token': 'refresh', 'client': {'client_id': 'id', 'client_secret': 'secret'},
                                        'channel': {'id': 'UC_OWN', 'title': 'My channel'}, 'scopes': list(scopes)})

    def test_connection_without_analytics_scope_is_connected_but_needs_reconsent(self):
        self.connect(READ_UPLOAD)
        status = self.service.status()
        self.assertTrue(status['connected'])
        self.assertFalse(status['analytics'])
        with self.assertRaises(YouTubeError) as caught:
            self.service.analytics_summary()
        self.assertEqual(caught.exception.code, 'analytics_scope')
        self.assertIn('분석 권한 추가가 필요해요', str(caught.exception))
        self.assertFalse(any('youtubeanalytics' in url for _, url in self.google.calls))

    def test_missing_read_or_upload_scope_is_not_connected(self):
        self.connect(('https://www.googleapis.com/auth/youtube.readonly',))
        status = self.service.status()
        self.assertFalse(status['connected'])
        self.assertEqual(status['code'], 'scope_missing')

    def test_analytics_summary_parses_totals_and_only_own_videos(self):
        self.connect(READ_UPLOAD + (ANALYTICS,))
        summary = self.service.analytics_summary(today=__import__('datetime').date(2026, 10, 30))
        self.assertEqual(summary['window'], {'startDate': '2026-10-02', 'endDate': '2026-10-29'})
        self.assertEqual(summary['totals'], {'views': 300, 'minutesWatched': 1200.5, 'averageViewSeconds': 42.2, 'subscribersNet': 7})
        self.assertEqual([v['id'] for v in summary['videos']], ['v1'])
        self.assertEqual(summary['videos'][0]['averageViewPercent'], 46.2)
        self.assertEqual(summary['videos'][0]['url'], 'https://www.youtube.com/watch?v=v1')

    def test_analytics_403_becomes_reconsent_state_not_a_crash(self):
        self.connect(READ_UPLOAD + (ANALYTICS,))
        self.google.analytics_status = 403
        with self.assertRaises(YouTubeError) as caught:
            self.service.analytics_summary()
        self.assertEqual(caught.exception.code, 'analytics_scope')

    def test_search_is_korean_region_limited_quota_aware_and_cached_for_a_day(self):
        self.connect(READ_UPLOAD)
        first = self.service.search_videos('게임 개발')
        self.assertFalse(first['cached'])
        self.assertEqual(first['quotaUnits'], 100)
        search_call = next(url for _, url in self.google.calls if '/search?' in url)
        self.assertIn('regionCode=KR', search_call)
        self.assertIn('relevanceLanguage=ko', search_call)
        self.assertIn('maxResults=10', search_call)
        calls_before = len(self.google.calls)
        second = self.service.search_videos('게임 개발')
        self.assertTrue(second['cached'])
        self.assertEqual(len(self.google.calls), calls_before)
        with self.assertRaises(YouTubeError):
            self.service.search_videos('a')

    def test_popular_is_mostpopular_kr_and_keeps_only_safe_thumbnail_hosts(self):
        self.connect(READ_UPLOAD)
        result = self.service.popular_videos()
        popular_call = next(url for _, url in self.google.calls if 'chart=mostPopular' in url)
        self.assertIn('regionCode=KR', popular_call)
        self.assertEqual(result['items'][0]['thumbnail'], 'https://i.ytimg.com/vi/top1/mq.jpg')

    def test_cache_older_than_a_day_is_refreshed(self):
        self.connect(READ_UPLOAD)
        self.service.popular_videos()
        cache = next((self.root / 'state' / 'youtube' / 'cache').glob('*.json'))
        saved = json.loads(cache.read_text(encoding='utf-8'))
        saved['savedAt'] = time.time() - 2 * 86400
        cache.write_text(json.dumps(saved), encoding='utf-8')
        self.assertFalse(self.service.popular_videos()['cached'])

    def test_only_allowed_google_hosts_receive_a_bearer_token(self):
        self.connect(READ_UPLOAD + (ANALYTICS,))
        with self.assertRaisesRegex(YouTubeError, 'untrusted'):
            self.service._send('GET', 'https://evil.example.com/collect', credential={'access_token': 'x', 'obtained_at': time.time(), 'expires_in': 3600})
        self.assertFalse(any('evil.example' in url for _, url in self.google.calls))

    def test_disconnect_removes_cached_reference_data(self):
        self.connect(READ_UPLOAD)
        self.service.popular_videos()
        cache_dir = self.root / 'state' / 'youtube' / 'cache'
        self.assertEqual(len(list(cache_dir.glob('*.json'))), 1)
        self.service.disconnect()
        self.assertEqual(list(cache_dir.glob('*.json')), [])


class PlanningReferenceTests(unittest.TestCase):
    def test_references_are_packed_visibly_and_never_silently_cut(self):
        packet = build_packet('정리해 줘', '문서', [], None, [{'title': '영상 A', 'text': '조회수 1,000 · 게시 2026-10-01'}])
        self.assertIn('youtubeReferences', packet)
        self.assertIn('영상 A', packet)

    def test_reference_limits_are_enforced(self):
        with self.assertRaises(Invalid):
            build_packet('질문', '문서', [], None, [{'title': 'x', 'text': 'y'}] * 4)
        with self.assertRaises(Invalid):
            build_packet('질문', '문서', [], None, [{'title': 'x', 'text': 'y' * 1501}])

    def test_six_thousand_character_rule_still_refuses_instead_of_truncating(self):
        big = [{'title': 't', 'text': 'z' * 1500}, {'title': 't', 'text': 'z' * 1500}, {'title': 't', 'text': 'z' * 1500}]
        with self.assertRaisesRegex(Invalid, '6,000자 한도'):
            build_packet('질문', 'd' * 2500, [], None, big)


class StoreProtectionTests(unittest.TestCase):
    def test_client_save_cannot_overwrite_generation_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(Path(tmp) / 'data')
            project = store.create('x', 'script')
            store.mutate(project['id'], lambda p: p.update(aiVideoGenerations=[{'id': 'g1', 'state': 'submitted'}]))
            stale = store.get(project['id'])
            stale['aiVideoGenerations'] = []
            stale['title'] = 'changed'
            saved = store.save(project['id'], stale, stale['revision'])
            self.assertEqual(saved['aiVideoGenerations'], [{'id': 'g1', 'state': 'submitted'}])
            self.assertEqual(saved['title'], 'changed')


if __name__ == '__main__':
    unittest.main()
