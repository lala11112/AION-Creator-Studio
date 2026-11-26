import builtins
import io
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from studio import channel_setup as cs
from studio.ai import AIError
from studio.planning import build_packet
from studio.server import Studio
from studio.store import Invalid


def split_excerpt(excerpt):
    parts = re.split(r'(?m)^### (.+?)(?: \(이어짐\))?\n', excerpt)
    return [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]


class FakeAI:
    provider = 'codex'

    def structured(self, prompt, progress=None, cancel=None):
        if prompt.startswith('다음은 한 유튜브'):
            excerpt = json.loads(prompt[prompt.index('{"documentNames"'):])['excerpt']
            items = []
            for name, body in split_excerpt(excerpt):
                quote = body.strip()[:12]
                items += [
                    {'category': 'tone', 'rule': '담백한 존댓말을 쓴다', 'quote': quote, 'file': name},
                    {'category': 'avoid', 'rule': '결과를 먼저 밝히지 않는다', 'quote': '문서에 없는 구절입니다', 'file': name},
                    {'category': 'caption', 'rule': '자막은 짧게 쓴다', 'quote': quote, 'file': name},
                ]
            return {'items': items}
        if prompt.startswith('아래는 한 채널'):
            candidates = json.loads(prompt[prompt.index('{"documentNames"'):])['candidates']
            return {'summary': '실제 개발 기록을 담백하게 보여주는 채널',
                    'rules': [{'category': c['category'], 'rule': c['rule'], 'sourceIds': [c['id']]} for c in candidates],
                    'structure': [{'title': '훅', 'purpose': '문제를 먼저 보여준다'}, {'title': '결과', 'purpose': '확인 장면'}],
                    'caption': {'captionColor': '#FFFFFF', 'captionPosition': 'bottom', 'fontSize': 40, 'fontFamily': 'Pretendard'}}
        raise AssertionError('unexpected prompt')


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class OpenRecorder:
    """Records every path passed to open(), including io.open used by Path.open."""

    def __enter__(self):
        self.paths = []
        self._builtin, self._io = builtins.open, io.open
        recorder = self

        def wrapper(file, *args, **kwargs):
            if isinstance(file, (str, os.PathLike)):
                recorder.paths.append(os.fspath(file))
            return recorder._builtin(file, *args, **kwargs)
        builtins.open = wrapper
        io.open = wrapper
        return self

    def __exit__(self, *exc):
        builtins.open, io.open = self._builtin, self._io


def write(path, text, encoding='utf-8'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode(encoding) if isinstance(text, str) else text)


def sample_folder(root):
    write(root / '기획.md', '# 채널 기획\n\n말투는 담백한 존댓말을 사용합니다.\n자막은 짧게, 색상은 #FFFFFF, 위치는 하단으로 합니다.\n')
    write(root / 'plan-notes.md', '# 전략\n이번 주 기획 메모입니다. 결과를 먼저 밝히지 않습니다.\n')
    write(root / 'README.md', '# 안내\n이 폴더의 기획 문서 목록입니다.\n')
    write(root / 'docs' / 'tools-plan.md', '# tools plan\n도구 설명\n')
    write(root / 'legacy-plan.md', '# 옛 기획\n이전 사본입니다. 이 문서는 철회되었습니다.\n')
    write(root / 'cp949-style.txt', '기획 스타일 가이드: 짧은 자막', 'cp949')
    write(root / '.secrets' / 'deploy-plan.md', '# secret plan\n내부 메모\n')
    write(root / 'secrets' / 'plan.md', '# secrets\n')
    write(root / 'token-plan.md', '# token\n토큰 메모\n')
    write(root / 'api.env', 'KEY=1\n')
    write(root / '.env', 'KEY=2\n')
    write(root / 'id_rsa', 'key\n')
    write(root / 'key-leak-plan.md', '# 기획\nsk-abcdefghijklmnopqrstuvwxyz123456 is pasted here\n')
    write(root / 'binary-plan.md', b'plan\x00\x00binary')
    write(root / 'big-plan.md', 'a' * (200 * 1024 + 1))
    write(root / 'node_modules' / 'pkg' / 'plan.md', '# plan in node modules\n')


class ScanRulesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'channel'
        sample_folder(self.root)

    def test_secret_paths_are_excluded_and_never_opened(self):
        with OpenRecorder() as recorder:
            result = cs.scan_folder(str(self.root))
        opened = [p.lower() for p in recorder.paths if p.startswith(str(self.root))]
        for forbidden in ('.secrets', '\\secrets\\', 'token-plan', 'api.env', '\\.env', 'id_rsa', 'big-plan', 'node_modules'):
            self.assertFalse(any(forbidden.lower() in p for p in opened), forbidden)
        reasons = {row['relPath']: row['reason'] for row in result['excluded']}
        self.assertIn('.secrets/', reasons)
        self.assertIn('secrets/', reasons)
        self.assertIn('token-plan.md', reasons)
        self.assertIn('api.env', reasons)
        self.assertIn('.env', reasons)
        self.assertIn('id_rsa', reasons)
        self.assertIn('key-leak-plan.md', reasons)
        self.assertIn('패턴', reasons['key-leak-plan.md'])
        self.assertNotIn('node_modules', ' '.join(reasons))

    def test_content_is_never_returned_for_excluded_files(self):
        result = cs.scan_folder(str(self.root))
        payload = json.dumps(result, ensure_ascii=False)
        self.assertNotIn('sk-abcdefghijklmnopqrstuvwxyz123456', payload)
        self.assertNotIn('내부 메모', payload)

    def test_text_limits_encodings_and_stale_tags(self):
        result = cs.scan_folder(str(self.root))
        files = {f['relPath']: f for f in result['files']}
        self.assertIn('cp949-style.txt', files)
        self.assertEqual(files['cp949-style.txt']['chars'], len('기획 스타일 가이드: 짧은 자막'))
        self.assertNotIn('big-plan.md', files)
        self.assertNotIn('binary-plan.md', files)
        reasons = {row['relPath']: row['reason'] for row in result['excluded']}
        self.assertIn('200KB', reasons['big-plan.md'])
        self.assertIn('바이너리', reasons['binary-plan.md'])
        self.assertIn('오래된 문서일 수 있음', files['legacy-plan.md']['flags'])
        self.assertFalse(files['legacy-plan.md']['recommended'])
        self.assertTrue(files['기획.md']['recommended'])
        self.assertGreater(files['기획.md']['score'], files['docs/tools-plan.md']['score'])
        self.assertEqual(files['README.md']['categoryGuess'], '안내')

    def test_dot_folders_are_included_but_build_folders_are_skipped(self):
        write(self.root / '.omx' / 'planning' / 'plan.md', '# 기획 메모\n계획 본문입니다.\n')
        result = cs.scan_folder(str(self.root))
        names = {f['relPath'] for f in result['files']}
        self.assertIn('.omx/planning/plan.md', names)
        self.assertFalse(any(n.startswith('node_modules') for n in names))

    def test_selection_stays_within_sixty_thousand_characters(self):
        for name in ('plan-a.md', 'plan-b.md', 'plan-c.md'):
            write(self.root / name, '기획' * 12500)
        result = cs.scan_folder(str(self.root))
        selected = result['selection']['relPaths']
        self.assertLessEqual(result['selection']['chars'], 60000)
        self.assertEqual(len([s for s in selected if s in ('plan-a.md', 'plan-b.md', 'plan-c.md')]), 2)
        self.assertEqual(result['selection']['limitChars'], 60000)

    def test_unc_relative_and_file_paths_are_rejected(self):
        for value in ('\\\\server\\share\\plans', '//server/share', 'relative/path', str(self.root / '기획.md'), ''):
            with self.subTest(value=value):
                with self.assertRaises(Invalid):
                    cs.resolve_folder(value)

    def test_links_and_junctions_are_not_followed(self):
        target = Path(self.temp.name) / 'linked-target'
        write(target / 'plan.md', '# 링크된 기획\n본문입니다.\n')
        link = self.root / 'linked'
        completed = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], capture_output=True)
        if completed.returncode != 0:
            self.skipTest('directory junction could not be created in this environment')
        result = cs.scan_folder(str(self.root))
        self.assertFalse(any(f['relPath'].startswith('linked/') for f in result['files']))
        self.assertTrue(any(row['relPath'] == 'linked' and '링크' in row['reason'] for row in result['excluded']))

    def test_selected_root_junction_is_resolved_once_while_inner_links_stay_unfollowed(self):
        real = Path(self.temp.name) / 'real-project'
        write(real / 'plan.md', '# 기획\n본문입니다.\n')
        root_link = Path(self.temp.name) / 'picked-through-junction'
        completed = subprocess.run(['cmd', '/c', 'mklink', '/J', str(root_link), str(real)], capture_output=True)
        if completed.returncode != 0:
            self.skipTest('directory junction could not be created in this environment')
        result = cs.scan_folder(str(root_link))
        self.assertEqual(Path(result['resolvedFolder']).resolve(), real.resolve())
        self.assertEqual(result['folderName'], 'picked-through-junction')
        self.assertIn('plan.md', {f['relPath'] for f in result['files']})
        inner = real / 'inner-link'
        if subprocess.run(['cmd', '/c', 'mklink', '/J', str(inner), str(self.root)], capture_output=True).returncode == 0:
            again = cs.scan_folder(str(root_link))
            self.assertFalse(any(f['relPath'].startswith('inner-link/') for f in again['files']))

    def test_default_selection_stops_before_the_map_call_cap(self):
        original = cs.MAX_MAP_CALLS
        cs.MAX_MAP_CALLS = 1
        self.addCleanup(setattr, cs, 'MAX_MAP_CALLS', original)
        write(self.root / 'plan-a.md', '기획' * 5000)
        write(self.root / 'plan-b.md', '기획' * 5000)
        result = cs.scan_folder(str(self.root))
        files = {f['relPath']: f for f in result['files']}
        self.assertTrue(files['plan-a.md']['recommended'])
        self.assertFalse(files['plan-b.md']['recommended'])
        self.assertLessEqual(result['selection']['mapCalls'], 1)

    def test_equal_score_short_documents_are_not_crowded_out_by_a_long_one(self):
        write(self.root / 'a-plan.md', '# 기획\n' + '가' * 58000)
        write(self.root / 'b-plan.md', '# 기획\n' + '나' * 3000)
        files = {f['relPath']: f for f in cs.scan_folder(str(self.root))['files']}
        self.assertEqual(files['a-plan.md']['score'], files['b-plan.md']['score'])
        self.assertTrue(files['b-plan.md']['recommended'])
        self.assertFalse(files['a-plan.md']['recommended'])

    def test_production_rules_rank_above_implementation_plans(self):
        write(self.root / 'work-packages' / 'stellar-blade-first-play' / 'THREE_PART_PRODUCTION_RULES.md', '# 3파트 제작 규칙\n오프닝은 짧게 씁니다.\n')
        write(self.root / 'skills' / 'haijak-context-cut' / 'SKILL.md', '# Context cut\n컷 규칙을 적습니다.\n')
        write(self.root / 'docs' / 'superpowers' / 'plans' / '2026-08-17-gpu-caption-pipeline.md', '# Implementation plan\n구현 단계 본문입니다.\n')
        files = {f['relPath']: f for f in cs.scan_folder(str(self.root))['files']}
        rules = files['work-packages/stellar-blade-first-play/THREE_PART_PRODUCTION_RULES.md']
        skill = files['skills/haijak-context-cut/SKILL.md']
        plan = files['docs/superpowers/plans/2026-08-17-gpu-caption-pipeline.md']
        self.assertGreater(rules['score'], skill['score'])
        self.assertGreater(skill['score'], plan['score'])
        self.assertTrue(rules['recommended'] and skill['recommended'])
        self.assertFalse(plan['recommended'])

    def test_listing_is_capped_and_selection_comes_from_listed_files(self):
        original = cs.MAX_LIST
        cs.MAX_LIST = 2
        self.addCleanup(setattr, cs, 'MAX_LIST', original)
        result = cs.scan_folder(str(self.root))
        self.assertLessEqual(len(result['files']), 2)
        self.assertTrue(set(result['selection']['relPaths']) <= {f['relPath'] for f in result['files']})


class AnalysisGuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'channel'
        sample_folder(self.root)
        self.studio = Studio(Path(self.temp.name) / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)

    def wait(self, job):
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def test_load_document_reapplies_rules_on_the_server(self):
        for rel in ('../outside.md', '/etc/passwd', 'C:/x.md', '.secrets/deploy-plan.md', 'docs/../기획.md', 'token-plan.md', 'api.env'):
            with self.subTest(rel=rel):
                with self.assertRaises(Invalid):
                    cs.load_document(self.root, rel)
        document = cs.load_document(self.root, '기획.md')
        self.assertEqual(document['relPath'], '기획.md')
        self.assertEqual(len(document['sha256']), 64)

    def test_analysis_refuses_links_and_non_text_files(self):
        with self.assertRaises(Invalid):
            cs.load_document(self.root, 'binary-plan.md')
        with self.assertRaises(Invalid):
            self.studio.channel_analyze({'path': str(self.root), 'files': ['docs']})

    def test_limits_block_before_the_job_starts(self):
        big = {'relPath': 'x', 'chars': 12001}
        self.assertEqual(cs.plan_documents([{'relPath': 'a', 'chars': 12000}])['mapCalls'], 2)
        self.assertEqual(cs.plan_documents([{'relPath': f'p{i}.md', 'chars': 2000} for i in range(16)])['mapCalls'], 4)
        with self.assertRaises(Invalid):
            cs.plan_documents([{'relPath': f'p{i}', 'chars': 12000 * 2} for i in range(7)])
        with self.assertRaises(Invalid):
            cs.plan_documents([{'relPath': f'p{i}', 'chars': 40000} for i in range(4)])
        with self.assertRaises(Invalid):
            cs.plan_documents([{'relPath': f'p{i}.md', 'chars': 11000} for i in range(13)])
        self.assertEqual(cs.packed_chunk_count([(big['relPath'], big['chars'])]), 2)

    def test_map_items_verify_quotes_against_their_own_file(self):
        source = '말투는 담백한 존댓말을 사용합니다.'
        rows = cs.validated_map_items({'items': [
            {'category': 'tone', 'rule': '존댓말', 'file': 'a.md', 'quote': '담백한   존댓말을 사용합니다.'},
            {'category': 'tone', 'rule': '가짜 근거', 'file': 'a.md', 'quote': '없는 문장'},
            {'category': 'unknown', 'rule': '무시', 'file': 'a.md', 'quote': source},
        ]}, {'a.md': source})
        self.assertEqual([r['verified'] for r in rows], [True, False])
        self.assertEqual(rows[1]['quote'], '')
        self.assertEqual(rows[0]['file'], 'a.md')

    def test_long_document_is_mapped_in_chunks_and_each_quote_is_checked_in_its_file(self):
        long_text = ('# 긴 기획\n' + '말투는 담백한 존댓말을 사용합니다. ' * 1500)
        write(self.root / 'long-plan.md', long_text)
        document = cs.load_document(self.root, 'long-plan.md')
        self.assertGreater(document['chars'], cs.CHUNK_CHARS * 2)
        calls = []

        class CountingAI(FakeAI):
            def structured(self, prompt, progress=None, cancel=None):
                if prompt.startswith('다음은 한 유튜브'):
                    calls.append(prompt)
                return super().structured(prompt, progress, cancel)

        result = cs.run_analysis(CountingAI(), [document], lambda *a: None, None)
        self.assertEqual(len(calls), cs.packed_chunk_count([(document['relPath'], document['chars'])]))
        self.assertGreaterEqual(len(calls), 3)
        self.assertTrue(any(r['evidence'] == 'document' for r in result['rules']))
        self.assertEqual(result['chunkCount'], len(calls))

    def test_map_quotes_are_attributed_to_the_file_that_contains_them(self):
        docs = {'a.md': 'alpha 본문입니다. 첫 문장.', 'b.md': 'beta 두 번째 문서의 문장.'}
        rows = cs.validated_map_items({'items': [
            {'category': 'tone', 'rule': '규칙 1', 'file': 'a.md', 'quote': 'beta 두 번째 문서의 문장.'},
            {'category': 'tone', 'rule': '규칙 2', 'file': 'missing.md', 'quote': 'alpha 본문입니다.'},
            {'category': 'tone', 'rule': '규칙 3', 'file': 'a.md', 'quote': '어디에도 없는 구절'},
        ]}, docs)
        self.assertEqual([(r['file'], r['verified']) for r in rows], [('b.md', True), ('a.md', True), ('a.md', False)])
        self.assertEqual(rows[2]['quote'], '')

    def test_small_documents_share_one_map_call(self):
        write(self.root / 'x.md', '# 짧은 기획\n말투는 담백한 존댓말을 사용합니다.\n')
        write(self.root / 'y.md', '# 짧은 기획 둘\n자막은 짧게 씁니다.\n')
        documents = [cs.load_document(self.root, 'x.md'), cs.load_document(self.root, 'y.md')]
        calls = []

        class CountingAI(FakeAI):
            def structured(self, prompt, progress=None, cancel=None):
                if prompt.startswith('다음은 한 유튜브'):
                    calls.append(prompt)
                return super().structured(prompt, progress, cancel)

        result = cs.run_analysis(CountingAI(), documents, lambda *a: None, None)
        self.assertEqual(len(calls), 1)
        self.assertIn('### x.md', calls[0])
        self.assertIn('### y.md', calls[0])
        self.assertEqual(result['chunkCount'], 1)
        self.assertEqual({r['file'] for r in result['rules'] if r['evidence'] == 'document'}, {'x.md', 'y.md'})

    def test_packing_rule_matches_the_web_estimate(self):
        # web/src/aionRules.test.ts asserts the same counts for these inputs.
        self.assertEqual(cs.packed_chunk_count([('a.md', 5000), ('b.md', 5000), ('c.md', 5000), ('d.md', 13000)]), 3)
        self.assertEqual(cs.packed_chunk_count([('a.md', 1), ('b.md', 24001)]), 3)
        self.assertEqual(cs.packed_chunk_count([(f'p{i}.md', 2000) for i in range(16)]), 4)

    def test_analysis_creates_versioned_profile_with_evidence(self):
        job = self.studio.channel_analyze({'path': str(self.root), 'files': [
            {'relPath': '기획.md', 'sha256': '0' * 64}, {'relPath': 'plan-notes.md'}]})
        state = self.wait(job)
        self.assertEqual(state['status'], 'succeeded', state)
        profile = self.studio.profiles.get(state['result']['profileId'])
        self.assertEqual(profile['version'], 1)
        self.assertEqual(profile['provider'], 'codex')
        self.assertTrue(any('바뀌어' in w and '기획.md' in w for w in profile['analysis']['warnings']))
        self.assertEqual({f['relPath'] for f in profile['files']}, {'기획.md', 'plan-notes.md'})
        evidence = {r['rule']: r['evidence'] for r in profile['analysis']['rules']}
        self.assertEqual(evidence['담백한 존댓말을 쓴다'], 'document')
        self.assertEqual(evidence['결과를 먼저 밝히지 않는다'], 'inferred')
        job = self.studio.channel_analyze({'path': str(self.root), 'files': ['기획.md']})
        second = self.wait(job)['result']['profileId']
        self.assertEqual(self.studio.profiles.get(second)['version'], 2)
        self.assertEqual(self.studio.profiles.get(state['result']['profileId'])['version'], 1)


class ProfileApplyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'channel'
        sample_folder(self.root)
        self.studio = Studio(Path(self.temp.name) / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        job = self.studio.channel_analyze({'path': str(self.root), 'files': ['기획.md', 'plan-notes.md']})
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                break
            time.sleep(.02)
        self.profile_id = state['result']['profileId']

    def review(self, rules=None):
        profile = self.studio.profiles.get(self.profile_id)
        return {'name': 'AION 테스트 채널', 'summary': '담백한 개발 기록 채널',
                'rules': rules if rules is not None else [
                    {'id': r['id'], 'category': r['category'], 'rule': r['rule'], 'checked': True}
                    for r in profile['analysis']['rules']],
                'structure': [{'title': '훅', 'purpose': '문제를 먼저 보여준다'}, {'title': '결과', 'purpose': '확인 장면'}],
                'caption': {'captionColor': '#FFD400', 'fontSize': 44, 'captionPosition': 'top', 'stroke': 4}}

    def test_apply_creates_one_preset_with_mapped_notes_and_activates_it(self):
        result = self.studio.channel_apply(self.profile_id, {'review': self.review()})
        styles = self.studio.store.styles()
        self.assertEqual(len(styles), 1)
        self.assertEqual(styles[0]['name'], 'AION 테스트 채널 채널 스타일')
        style = styles[0]['style']
        self.assertEqual(style['captionColor'], '#FFD400')
        self.assertEqual(style['captionPosition'], 'top')
        self.assertIn('자막은 짧게 쓴다', style['captionNotes'])
        self.assertIn('담백한 존댓말을 쓴다', style['referenceNotes'])
        self.assertIn('결과를 먼저 밝히지 않는다', style['referenceNotes'])
        self.assertEqual(result['settings']['activeChannelProfileId'], self.profile_id)
        self.assertEqual(result['channel']['name'], 'AION 테스트 채널')
        self.studio.channel_apply(self.profile_id, {'review': self.review(rules=[])})
        self.assertEqual(len(self.studio.store.styles()), 1)
        self.assertEqual(self.studio.store.styles()[0]['style'].get('captionNotes', ''), '')

    def test_template_creates_new_videos_only_when_enabled(self):
        project = self.studio.store.create('기존 영상', 'script')
        self.studio.channel_apply(self.profile_id, {'review': self.review()})
        new = self.studio.new_project('나의 새 영상 · 10월 26일', 'script')
        self.assertEqual([s['title'] for s in new['scenes']], ['훅', '결과'])
        self.assertEqual([s['description'] for s in new['scenes']], ['문제를 먼저 보여준다', '확인 장면'])
        self.assertTrue(all(s['script'] == '' and s['included'] for s in new['scenes']))
        self.assertEqual(new['style']['captionColor'], '#FFD400')
        self.assertEqual(self.studio.store.get(project['id'])['scenes'], [])
        self.studio.set_settings({'channelTemplateEnabled': False})
        plain = self.studio.new_project('끈 뒤 영상', 'script')
        self.assertEqual(plain['scenes'], [])
        self.assertEqual(plain['style']['captionColor'], '#ffffff')
        self.studio.set_settings({'channelTemplateEnabled': True})
        highlight = self.studio.new_project('하이라이트', 'highlight')
        self.assertEqual(highlight['scenes'], [])

    def test_settings_flags_and_ids_are_validated(self):
        with self.assertRaises(Invalid):
            self.studio.set_settings({'channelTemplateEnabled': 'yes'})
        with self.assertRaises(Invalid):
            self.studio.set_settings({'activeChannelProfileId': 'missing-profile'})
        with self.assertRaises(Invalid):
            self.studio.set_settings({'lastProjectId': '../escape'})
        saved = self.studio.set_settings({'lastProjectId': 'abc123', 'channelTemplateEnabled': False})
        self.assertEqual(saved['lastProjectId'], 'abc123')
        self.assertFalse(saved['channelTemplateEnabled'])

    def test_profile_brief_stays_within_limit_and_feeds_the_packet(self):
        self.studio.channel_apply(self.profile_id, {'review': self.review()})
        brief = cs.planning_brief(self.studio.profiles.get(self.profile_id))
        self.assertLessEqual(len(brief), 1200)
        self.assertTrue(brief.startswith('채널: AION 테스트 채널'))
        packet = build_packet('다음 편 제목을 정하자', '문서', [], brief)
        self.assertIn('channelProfile', packet)
        self.assertLessEqual(len(packet), 6000)
        with self.assertRaises(Invalid):
            build_packet('너무 큰 요청', '가' * 5800, [], brief)

    def test_review_rejects_unknown_structure_and_out_of_range_values(self):
        profile = self.studio.profiles.get(self.profile_id)
        bad = self.review()
        bad['caption']['fontSize'] = 999
        result = cs.normalize_review(profile, bad)
        self.assertNotIn('fontSize', result['caption'])
        bad_structure = self.review()
        bad_structure['structure'] = [{'title': '가' * 61, 'purpose': ''}]
        with self.assertRaises(Invalid):
            cs.normalize_review(profile, bad_structure)


class ReviewMappingTest(unittest.TestCase):
    def test_caption_values_and_unknown_fonts_are_dropped_with_a_warning(self):
        warnings = []
        values = cs.validated_caption({'captionColor': '#ABCDEF', 'fontSize': 300, 'captionPosition': 'left',
                                       'stroke': 2, 'fontFamily': 'NoSuchFontFamilyXYZ'}, warnings)
        self.assertEqual(values, {'captionColor': '#ABCDEF', 'stroke': 2})
        self.assertTrue(any('글꼴' in w for w in warnings))

    def test_profile_brief_truncates_long_summary(self):
        profile = {'name': '채널', 'analysis': {'summary': '요약', 'rules': [], 'structure': [], 'caption': {}},
                   'review': {'name': '채널', 'summary': '요약' * 500, 'rules': [], 'structure': [], 'caption': {}}}
        brief = cs.planning_brief(profile)
        self.assertLessEqual(len(brief), 1200)


class SecretPatternTest(unittest.TestCase):
    def test_provider_like_strings_are_detected_without_matching_normal_words(self):
        self.assertIsNotNone(cs.SECRET_TEXT.search('key sk-abcdefghijklmnopqrstuvwxyz123456'))
        self.assertIsNotNone(cs.SECRET_TEXT.search('-----BEGIN RSA PRIVATE KEY-----'))
        self.assertIsNotNone(cs.SECRET_TEXT.search('Refresh_Token: abc'))
        self.assertIsNone(cs.SECRET_TEXT.search('risk-management-plan-v2 is a normal title'))


if __name__ == '__main__':
    unittest.main()
