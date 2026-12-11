"""The series' own Asset Store packages and 3D models: read, made (with a stand-in fal.ai), placed in a game and
told to the AI. No request leaves this PC and no Unity is started."""
import io
import json
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio import gamekit, images, models3d, unitypackage
from studio.fal import FalError
from studio.series_store import clean_series
from studio.server import Studio
from studio.store import Invalid
from studio.workorder import NO_UI, WITH_UI, work_order

try:
    from ai_fixture import legacy_settings
except ImportError:  # run as tests.test_gamekit
    from tests.ai_fixture import legacy_settings


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


def make_pack(path, assets):
    """A .unitypackage: assets is {guid: (pathname, bytes or None)}."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, 'w:gz') as tar:
        def add(name, data):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for guid, (pathname, data) in assets.items():
            add(f'{guid}/pathname', pathname.encode('utf-8'))
            add(f'{guid}/asset.meta', f'guid: {guid}\n'.encode('utf-8'))
            if data is not None:
                add(f'{guid}/asset', data)


PACK = {
    'a1': ('Assets/Hovl/Slash/Prefabs/Slash 1.prefab', b'prefab one'),
    'a2': ('Assets/Hovl/Slash/Prefabs/Slash 2.prefab', b'prefab two'),
    'a3': ('Assets/Hovl/Slash/Materials/Glow.mat', b'material'),
    'a4': ('Assets/Hovl/Slash', None),
    'a5': ('Packages/manifest.json', b'{"dependencies": {}}'),
    'a6': ('Packages/com.maker.tool/package.json', b'{}'),
    'a7': ('../outside.txt', b'no'),
    'a8': ('C:/Windows/evil.txt', b'no'),
    'a9': ('ProjectSettings/TagManager.asset', b'no'),
}


class UnityPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = self.root / 'Asset Store-5.x'
        self.pack = self.store / 'Hovl Studio' / 'Particle Systems' / 'Sword slashes.unitypackage'
        make_pack(self.pack, PACK)
        self.game = self.root / 'game'
        (self.game / 'Assets').mkdir(parents=True)
        (self.game / 'Packages').mkdir()
        (self.game / 'Packages' / 'manifest.json').write_text('{"dependencies": {"mine": "1.0.0"}}', encoding='utf-8')

    def test_lists_what_this_pc_holds(self):
        found = unitypackage.cached(self.store)
        self.assertEqual([(p['id'], p['name'], p['publisher']) for p in found],
                         [('Hovl Studio/Particle Systems/Sword slashes.unitypackage', 'Sword slashes', 'Hovl Studio')])
        self.assertEqual(unitypackage.cached(self.root / 'nowhere'), [])

    def test_an_id_is_a_relative_package_path_only(self):
        for bad in ('C:/x.unitypackage', '../x.unitypackage', 'a\\b.unitypackage', 'x.zip', 5):
            with self.assertRaises(Invalid):
                unitypackage.clean_ids([bad])
        self.assertEqual(unitypackage.clean_ids(['a/b.unitypackage', 'a/b.unitypackage']), ['a/b.unitypackage'])
        self.assertEqual(unitypackage.clean_ids(None), [])
        with self.assertRaises(Invalid):
            unitypackage.locate('Hovl Studio/gone.unitypackage', self.store)

    def test_summary_names_prefabs_and_keeps_out_what_is_not_an_asset(self):
        held = unitypackage.summary(self.pack, self.root / 'cache')
        self.assertEqual(held['files'], 4)   # two prefabs, a material, the embedded package's file
        self.assertEqual(held['prefabs'], ['Assets/Hovl/Slash/Prefabs/Slash 1.prefab', 'Assets/Hovl/Slash/Prefabs/Slash 2.prefab'])
        self.assertNotIn('Packages/manifest.json', held['paths'])
        self.assertEqual(unitypackage.summary(self.pack, self.root / 'cache'), held)   # read from the cache

    def test_extract_writes_assets_with_their_meta_and_never_replaces(self):
        mine = self.game / 'Assets' / 'Hovl' / 'Slash' / 'Materials' / 'Glow.mat'
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b'changed by the creator')
        done = unitypackage.extract(self.pack, self.game)
        self.assertEqual(done, {'written': 3, 'kept': 1})
        self.assertEqual((self.game / 'Assets/Hovl/Slash/Prefabs/Slash 1.prefab').read_bytes(), b'prefab one')
        self.assertIn('guid: a1', (self.game / 'Assets/Hovl/Slash/Prefabs/Slash 1.prefab.meta').read_text())
        self.assertTrue((self.game / 'Assets/Hovl/Slash.meta').is_file())   # a folder's meta keeps its guid
        self.assertEqual(mine.read_bytes(), b'changed by the creator')
        self.assertEqual(json.loads((self.game / 'Packages/manifest.json').read_text()), {'dependencies': {'mine': '1.0.0'}})
        self.assertTrue((self.game / 'Packages/com.maker.tool/package.json').is_file())
        self.assertFalse((self.root / 'outside.txt').exists())
        self.assertFalse((self.game / 'ProjectSettings').exists())
        self.assertEqual(unitypackage.missing(unitypackage.summary(self.pack)['paths'], self.game), [])
        self.assertEqual(list(self.game.rglob('*.aion-part')), [])

    def test_extract_refuses_a_folder_that_is_not_a_unity_project(self):
        with self.assertRaises(Invalid):
            unitypackage.extract(self.pack, self.root / 'nowhere')

    def test_a_series_keeps_its_packs_and_its_clip_ui(self):
        series = clean_series({'name': '검', 'assetPacks': ['Hovl Studio/x.unitypackage'], 'clipUi': True})
        self.assertEqual((series['assetPacks'], series['clipUi']), (['Hovl Studio/x.unitypackage'], True))
        with self.assertRaises(Invalid):
            clean_series({'name': '검', 'assetPacks': ['../x.unitypackage']})
        with self.assertRaises(Invalid):
            clean_series({'name': '검', 'clipUi': 'yes'})


FBX_BONES = b'Kaydara FBX Binary  \x00' + b''.join(
    name + b'\x00\x01Model' + b'S\x08\x00\x00\x00LimbNode' for name in (b'Hips', b'Spine', b'RightHand', b'Hips'))


class FakeFal:
    """fal.ai's queue: every submit is counted, results are fixed per endpoint."""

    def __init__(self):
        self.submitted, self.downloads, self.fail_next = [], [], None
        self.lose_result = set()

    def submit(self, endpoint, payload):
        if self.fail_next:
            error, self.fail_next = self.fail_next, None
            raise error
        self.submitted.append((endpoint, payload))
        number = len(self.submitted)
        return {'requestId': f'r{number}', 'statusUrl': f'status:{endpoint}', 'responseUrl': f'result:{endpoint}',
                'cancelUrl': None, 'queuePosition': 0}

    def status(self, url):
        return {'status': 'COMPLETED'}

    def result(self, url):
        endpoint = url.split(':', 1)[1]
        if endpoint in self.lose_result:
            self.lose_result.discard(endpoint)
            raise FalError('연결이 끊겼어요.', uncertain=True)
        if endpoint in images.MODELS:
            return {'images': [{'url': 'https://cdn/concept.png'}]}
        if endpoint == models3d.PROP:
            return {'game_glb': {'url': 'https://cdn/game.glb'}}
        if endpoint == models3d.CHARACTER:
            return {'model_glb': {'url': 'https://cdn/model.glb'}, 'model_urls': {'fbx': {'url': 'https://cdn/model.fbx'}}}
        return {'rigged_character_fbx': {'url': 'https://cdn/rigged_character.fbx'},
                'rigged_character_glb': {'url': 'https://cdn/rigged_character.glb'},
                'basic_animations': {'walking_fbx': {'url': 'https://cdn/walking.fbx'}, 'walking_glb': {'url': 'https://cdn/walking.glb'},
                                     'running_fbx': {'url': 'https://cdn/running.fbx'}},
                'animations': [{'animation_glb': {'url': 'https://cdn/a0.glb'}, 'animation_fbx': {'url': 'https://cdn/a0.fbx'}},
                               {'animation_fbx': {'url': 'https://cdn/a1.fbx'}}]}

    def download(self, url, destination):
        self.downloads.append(url)
        Path(destination).write_bytes(FBX_BONES if url.endswith('.fbx') else b'file of ' + url.encode())
        return Path(destination)


class Connected:
    def status(self):
        return {'connected': True}


class Models3DTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        legacy_settings(self.root / 'data')
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.fal = FakeFal()
        self.studio.fal.keys = Connected()
        self.models = self.studio.models3d = models3d.Models3D(self.studio, client=lambda: self.fal, poll=0)
        self.sid = self.studio.series.create({'name': '네온 사무라이'})['id']
        self.game = self.root / 'game'
        (self.game / 'Assets' / 'Scripts').mkdir(parents=True)
        (self.game / 'Packages').mkdir()
        (self.game / 'Packages' / 'manifest.json').write_text('{"dependencies": {"com.unity.ugui": "2.0.0"}}', encoding='utf-8')
        (self.game / 'Assets' / 'Scripts' / 'Game.asmdef').write_text('{"name": "Game", "references": ["Unity.InputSystem"]}',
                                                                      encoding='utf-8')

    def wait(self, job):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            now = self.studio.jobs.get(job['id'])
            if now['status'] not in ('queued', 'running'):
                return now
            time.sleep(.02)
        self.fail('the job did not end')

    def add(self, **spec):
        listing = self.models.add(self.sid, spec)
        return next(m for m in listing['models'] if m['name'] == spec['name'])

    def test_a_spec_is_a_folder_safe_name_a_size_and_known_moves(self):
        for bad in ({'name': '주인공', 'kind': 'prop'}, {'name': 'Hero', 'kind': 'robot'}, {'name': 'Hero', 'kind': 'prop', 'height': 0},
                    {'name': 'Hero', 'kind': 'character', 'moves': [99999]}, {'name': 'Hero', 'kind': 'prop', 'pivot': 'top'},
                    {'name': 'Hero', 'kind': 'character', 'moves': list(models3d.MOVES)[:11]}):
            with self.assertRaises(Invalid):
                models3d.clean_spec(bad)
        prop = models3d.clean_spec({'name': 'Torii', 'kind': 'prop', 'prompt': ' 붉은 도리이 ', 'height': 6, 'moves': [4]})
        self.assertEqual((prop['label'], prop['prompt'], prop['height'], prop['moves'], prop['pivot'], prop['turn']),
                         ('Torii', '붉은 도리이', 6.0, [], 'bottom', 0.0))
        self.assertEqual(models3d.clean_spec({'name': 'Hero', 'kind': 'character'})['moves'], list(models3d.DEFAULT_MOVES))

    def test_a_prop_costs_a_picture_and_a_mesh_and_asks_for_that_amount(self):
        model = self.add(name='Torii', kind='prop', prompt='붉은 도리이', height=6)
        self.assertEqual(model['quoteUsd'], .25)
        with self.assertRaises(Invalid):
            self.models.make(self.sid, model['id'], {'confirmUsd': .2})
        self.assertEqual(self.fal.submitted, [])
        done = self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))
        self.assertEqual(done['status'], 'succeeded', done)
        self.assertEqual([endpoint for endpoint, _ in self.fal.submitted], [models3d.IMAGE, models3d.PROP])
        self.assertIn('붉은 도리이', self.fal.submitted[0][1]['prompt'])
        self.assertEqual(self.fal.submitted[1][1], {'image_url': 'https://cdn/concept.png', 'image_type': 'synthetic'})
        made = self.models.listing(self.sid)['models'][0]
        self.assertEqual((made['status'], made['usd'], made['quoteUsd'], made['files']), ('ready', .25, 0, {'concept': 'concept.png', 'model': 'model.glb'}))
        self.assertTrue(self.models.concept_path(self.sid, model['id']).is_file())
        with self.assertRaises(Invalid):
            self.models.make(self.sid, model['id'], {'confirmUsd': 0})

    def test_a_character_gets_a_rig_and_its_moves_by_name(self):
        model = self.add(name='Hero', kind='character', prompt='네온 사무라이 로봇', height=1.7, moves=[89, 4])
        self.assertEqual(model['quoteUsd'], 1.65)
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': 1.65}))['status'], 'succeeded')
        self.assertEqual([endpoint for endpoint, _ in self.fal.submitted], [models3d.IMAGE, models3d.CHARACTER, models3d.RIG])
        self.assertEqual(self.fal.submitted[1][1]['pose_mode'], 'a-pose')
        self.assertEqual(self.fal.submitted[2][1], {'model_url': 'https://cdn/model.glb', 'height_meters': 1.7,
                                                    'animation_action_ids': [89, 4]})
        files = self.models.get(self.sid, model['id'])['files']
        self.assertEqual(files['model'], 'rigged.fbx')
        self.assertEqual([(c['name'], c['file'], c['loop']) for c in files['animations']],
                         [('Walking', 'anim_Walking.fbx', True), ('Running', 'anim_Running.fbx', True),
                          ('Combat_Stance', 'anim_Combat_Stance.fbx', True), ('Attack', 'anim_Attack.fbx', False)])
        self.assertEqual(files['bones'], ['Hips', 'Spine', 'RightHand'])
        self.assertIn('https://cdn/a0.fbx', self.fal.downloads)       # FBX before GLB: Unity reads it with no package
        self.assertNotIn('https://cdn/a0.glb', self.fal.downloads)

    def test_the_concept_picture_is_drawn_by_the_picture_model_in_the_settings(self):
        model = self.add(name='Torii', kind='prop', prompt='붉은 도리이', height=6)
        self.studio.set_settings({'provider': 'codex', 'imageModel': 'blackforestlabs/flux-3.1/text-to-image'})
        listed = self.models.listing(self.sid)
        self.assertEqual((listed['prices']['image'], listed['imageModel'], listed['models'][0]['quoteUsd']), (.03, 'FLUX 3.1', .23))
        with self.assertRaises(Invalid):   # the price of the model chosen before is no longer the one asked
            self.models.make(self.sid, model['id'], {'confirmUsd': .25})
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .23}))['status'], 'succeeded')
        (endpoint, payload), _ = self.fal.submitted
        self.assertEqual(endpoint, 'blackforestlabs/flux-3.1/text-to-image')
        self.assertEqual((payload['aspect_ratio'], payload['resolution']), ('1:1', '1k'))
        self.assertIn('붉은 도리이', payload['prompt'])
        self.assertEqual(self.models.listing(self.sid)['models'][0]['usd'], .23)
        # A character asks GPT Image for a standing picture by size.
        hero = self.add(name='Hero', kind='character', prompt='네온 사무라이 로봇', height=1.7, moves=[4])
        self.studio.set_settings({'provider': 'codex', 'imageModel': 'openai/gpt-image-2.6/flare/text-to-image'})
        self.wait(self.models.make(self.sid, hero['id'], {'confirmUsd': 1.65}))
        endpoint, payload = self.fal.submitted[2]
        self.assertEqual((endpoint, payload['image_size']), ('openai/gpt-image-2.6/flare/text-to-image', {'width': 960, 'height': 1280}))

    def test_a_picture_sent_before_the_model_changed_is_fetched_from_where_it_was_sent(self):
        model = self.add(name='Drone', kind='prop', prompt='드론')
        self.fal.lose_result.add(models3d.IMAGE)
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))['status'], 'failed')
        self.studio.set_settings({'provider': 'codex', 'imageModel': 'fal-ai/nano-banana-pro'})
        self.assertEqual(self.models.listing(self.sid)['models'][0]['quoteUsd'], .2)   # the picture is owed no more
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .2}))['status'], 'succeeded')
        self.assertEqual([endpoint for endpoint, _ in self.fal.submitted], [models3d.IMAGE, models3d.PROP])
        self.assertEqual(self.models.listing(self.sid)['models'][0]['usd'], .25)

    def test_a_lost_answer_is_fetched_again_never_paid_twice(self):
        model = self.add(name='Drone', kind='prop', prompt='드론')
        self.fal.lose_result.add(models3d.PROP)
        failed = self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))
        self.assertEqual(failed['status'], 'failed')
        now = self.models.listing(self.sid)['models'][0]
        self.assertEqual((now['status'], now['steps'], now['quoteUsd']), ('failed', {'image': 'done', 'mesh': 'pending'}, 0))
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': 0}))['status'], 'succeeded')
        self.assertEqual(len(self.fal.submitted), 2)   # the mesh request was not sent again

    def test_a_refused_request_is_owed_again_and_an_uncertain_one_waits_for_the_creator(self):
        model = self.add(name='Bomb', kind='prop', prompt='폭탄')
        self.fal.fail_next = FalError('잔액이 부족해요.', code='fal_balance')
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))['status'], 'failed')
        self.assertEqual(self.models.listing(self.sid)['models'][0]['quoteUsd'], .25)
        self.fal.fail_next = FalError('답이 없어요.', uncertain=True)
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))['status'], 'failed')
        with self.assertRaises(Invalid):   # maybe queued, maybe not: not sent again on its own
            self.models.make(self.sid, model['id'], {'confirmUsd': .2})
        self.assertTrue(self.models.listing(self.sid)['models'][0]['error'])
        freed = self.models.release(self.sid, model['id'])['models'][0]
        self.assertEqual((freed['status'], freed['error']), ('new', None))   # the card no longer shows the old failure
        self.assertEqual(self.wait(self.models.make(self.sid, model['id'], {'confirmUsd': .25}))['status'], 'succeeded')

    def test_a_model_the_closed_app_was_making_can_be_made_again_or_removed(self):
        drone, lamp = self.add(name='Drone', kind='prop', prompt='드론'), self.add(name='Lamp', kind='prop', prompt='석등')
        self.models._change(self.sid, drone['id'], lambda m: m.update(status='working', steps={'image': {
            'state': 'pending', 'usd': .04, 'requestId': 'r1', 'statusUrl': 'https://queue.fal.run/s', 'responseUrl': 'https://queue.fal.run/r'}}))
        for refused in (self.models.remove, self.models.release):
            with self.assertRaises(Invalid):   # as long as it reads as being made
                refused(self.sid, drone['id'])
        models3d.Models3D(self.studio, client=lambda: self.fal, poll=0).recover()   # the app starts again
        first, second = self.models.listing(self.sid)['models']
        self.assertEqual((first['status'], first['error'], first['steps']['image']), ('failed', models3d.STOPPED, 'pending'))
        self.assertEqual((second['status'], second['error']), ('new', None))     # others are left as they were
        self.models.remove(self.sid, drone['id'])
        self.assertEqual([m['name'] for m in self.models.listing(self.sid)['models']], ['Lamp'])
        models3d.Models3D(self.studio).recover()   # nothing stuck: nothing changes
        self.assertEqual(self.models.listing(self.sid)['models'][0]['status'], 'new')

    def test_no_key_means_no_request(self):
        model = self.add(name='Lantern', kind='prop', prompt='석등')
        self.studio.fal.keys = type('Off', (), {'status': lambda self: {'connected': False}})()
        with self.assertRaises(Invalid) as refused:
            self.models.make(self.sid, model['id'], {'confirmUsd': .25})
        self.assertIn('fal.ai 키', str(refused.exception))
        self.assertEqual(self.fal.submitted, [])

    def bring(self):
        files = self.root / 'files'
        files.mkdir(exist_ok=True)
        (files / 'hero.fbx').write_bytes(FBX_BONES)
        (files / 'slash.fbx').write_bytes(b'clip')
        (files / 'idle.fbx').write_bytes(b'clip')
        (files / 'hero.png').write_bytes(b'png')
        (files / 'torii.glb').write_bytes(b'glb')
        self.models.import_files(self.sid, {
            'name': 'Hero', 'label': '주인공', 'kind': 'character', 'height': 1.7, 'prompt': '네온 사무라이 로봇',
            'model': str(files / 'hero.fbx'), 'concept': str(files / 'hero.png'), 'usd': 1.64,
            'animations': [{'name': 'Idle', 'path': str(files / 'idle.fbx'), 'id': 0},
                           {'name': 'Slash', 'path': str(files / 'slash.fbx')}]})
        return self.models.import_files(self.sid, {'name': 'Torii', 'label': '도리이', 'kind': 'prop', 'height': 6,
                                                   'model': str(files / 'torii.glb')})

    def test_files_the_creator_already_has_join_as_ready_models(self):
        listing = self.bring()
        hero, torii = listing['models']
        self.assertEqual((hero['status'], hero['source'], hero['usd'], hero['quoteUsd']), ('ready', 'file', 1.64, 0))
        self.assertEqual(hero['files']['animations'], [{'name': 'Idle', 'file': 'anim_Idle.fbx', 'loop': True, 'id': 0},
                                                      {'name': 'Slash', 'file': 'anim_Slash.fbx', 'loop': False}])
        self.assertEqual(torii['files'], {'model': 'model.glb'})
        with self.assertRaises(Invalid):
            self.models.import_files(self.sid, {'name': 'hero', 'kind': 'prop', 'model': str(self.root / 'files' / 'torii.glb')})
        with self.assertRaises(Invalid):
            self.models.import_files(self.sid, {'name': 'Net', 'kind': 'prop', 'model': '\\\\host\\share\\a.glb'})
        with self.assertRaises(Invalid):   # two moves of one name would be one file
            self.models.import_files(self.sid, {'name': 'Twin', 'kind': 'character', 'model': str(self.root / 'files' / 'hero.fbx'),
                                                'animations': [{'name': 'Run', 'path': str(self.root / 'files' / 'idle.fbx')},
                                                               {'name': 'run', 'path': str(self.root / 'files' / 'slash.fbx')}]})
        with self.assertRaises(Invalid):
            self.models.import_files(self.sid, {'name': 'Text', 'kind': 'prop', 'model': str(self.root / 'files' / 'hero.png')})
        changed = self.models.update(self.sid, hero['id'], {'label': '은빛 사무라이', 'height': 1.8, 'turn': 180, 'name': 'Other'})
        self.assertEqual([(m['name'], m['label'], m['height'], m['turn'], len(m['files']['animations'])) for m in changed['models'][:1]],
                         [('Hero', '은빛 사무라이', 1.8, 180.0, 2)])
        with self.assertRaises(Invalid):
            self.models.update(self.sid, hero['id'], {'height': 0})
        self.models.remove(self.sid, torii['id'])
        self.assertEqual([m['name'] for m in self.models.listing(self.sid)['models']], ['Hero'])

    def test_placing_puts_files_the_list_the_scripts_and_the_package_into_the_game(self):
        self.bring()
        done = self.models.place(self.sid, self.game)
        self.assertEqual((done['changed'], [(m['name'], m['copied']) for m in done['models']]), (True, [('Hero', 3), ('Torii', 1)]))
        kit = self.game / 'Assets' / 'Models3D'
        self.assertTrue((kit / 'Hero' / 'rigged.fbx').is_file() and (kit / 'Hero' / 'anim_Slash.fbx').is_file())
        self.assertFalse((kit / 'Hero' / 'concept.png').exists())      # the picture is the app's, not the game's
        listed = json.loads((kit / 'models.json').read_text(encoding='utf-8'))['models']
        self.assertEqual(listed[0], {'name': 'Hero', 'kind': 'character', 'height': 1.7, 'turn': 0, 'pivot': 'bottom',
                                     'model': 'rigged.fbx',
                                     'animations': [{'name': 'Idle', 'file': 'anim_Idle.fbx', 'loop': True},
                                                    {'name': 'Slash', 'file': 'anim_Slash.fbx', 'loop': False}]})
        self.assertIn('class ModelClips', (kit / 'Runtime' / 'ModelClips.cs').read_text(encoding='utf-8'))
        self.assertIn('class ModelsImport', (kit / 'Editor' / 'ModelsImport.cs').read_text(encoding='utf-8'))
        self.assertEqual(json.loads((kit / 'Runtime' / 'Aion.Models3D.asmdef').read_text())['name'], 'Aion.Models3D')
        self.assertEqual(json.loads((self.game / 'Assets/Scripts/Game.asmdef').read_text())['references'],
                         ['Unity.InputSystem', 'Aion.Models3D'])
        packages = json.loads((self.game / 'Packages/manifest.json').read_text())['dependencies']
        self.assertEqual(packages, {'com.unity.ugui': '2.0.0', models3d.GLTFAST[0]: models3d.GLTFAST[1]})
        (kit / 'Hero' / 'rigged.fbx').write_bytes(b'the creator changed this')
        again = self.models.place(self.sid, self.game)
        self.assertEqual((again['changed'], [m['copied'] for m in again['models']]), (False, [0, 0]))
        self.assertEqual((kit / 'Hero' / 'rigged.fbx').read_bytes(), b'the creator changed this')

    def test_the_work_order_names_only_what_is_in_the_game(self):
        self.bring()
        self.assertEqual(gamekit.brief(self.studio, self.studio.series.get(self.sid), self.game), '')
        self.models.place(self.sid, self.game)
        store = self.root / 'Asset Store-5.x'
        make_pack(store / 'Hovl Studio' / 'Particle Systems' / 'Sword slashes.unitypackage', PACK)
        self.studio.series.update(self.sid, {'assetPacks': ['Hovl Studio/Particle Systems/Sword slashes.unitypackage',
                                                           'Gone/Away/Missing.unitypackage']})
        series = self.studio.series.get(self.sid)
        # the script's AI hears of them before they are in the game: what is made and what is picked
        self.assertEqual(gamekit.summary(self.studio, series),
                         {'models': [{'name': '주인공', 'kind': 'character', 'moves': ['Idle', 'Slash']},
                                     {'name': '도리이', 'kind': 'prop'}],
                          'assetPacks': ['Sword slashes', 'Missing']})
        self.assertIsNone(gamekit.summary(self.studio, self.studio.series.create({'name': '빈 시리즈'})))
        words = gamekit.brief(self.studio, series, self.game, store)
        self.assertIn('Hero «주인공» — 캐릭터, 키 1.7m', words)
        self.assertIn('움직임: Idle(반복) · Slash', words)
        self.assertIn('뼈: Hips, Spine, RightHand', words)
        self.assertIn('Torii «도리이» — 소품, 가장 긴 쪽 6m', words)
        self.assertIn('ModelClips', words)
        self.assertNotIn('Sword slashes', words)   # chosen, but not in the game yet

        class Quiet:
            def __init__(self):
                self.asked = []

            def command(self, *args, **options):
                self.asked.append(args)

            def eval(self, code, timeout=30):
                self.asked.append(('eval', code))
                for model in ('Hero', 'Torii'):   # Unity's importer makes the prefabs
                    (Path(game) / 'Assets' / 'Models3D' / model / f'{model}.prefab').write_bytes(b'prefab')
                return 0

        game, editor = self.game, Quiet()
        done = gamekit.prepare(self.studio, series, self.game, folder=store, editor=editor, pause=lambda seconds: None)
        self.assertEqual([(p['id'], p['written']) for p in done['packs']],
                         [('Hovl Studio/Particle Systems/Sword slashes.unitypackage', 4)])
        self.assertTrue(done['changed'])
        self.assertEqual(len(done['notes']), 1)   # the package that is not on this PC is said, not fatal
        self.assertIn('Missing', done['notes'][0])
        self.assertEqual(editor.asked[0], ('editor', 'set_auto_tick', '--enabled', 'true'))
        self.assertEqual(editor.asked[-1], ('editor', 'set_auto_tick', '--enabled', 'false'))
        words = gamekit.brief(self.studio, series, self.game, store)
        self.assertIn('Sword slashes (Hovl Studio)', words)
        self.assertIn('프리팹 Assets/Hovl/Slash/Prefabs: Slash 1, Slash 2', words)
        self.assertNotIn('Missing', words)
        # A file its user deleted afterwards is not put back, and nothing is asked of Unity for nothing.
        (self.game / 'Assets/Hovl/Slash/Prefabs/Slash 2.prefab').unlink()
        editor.asked.clear()
        again = gamekit.prepare(self.studio, series, self.game, folder=store, editor=editor, pause=lambda seconds: None)
        self.assertEqual((again['packs'], again['changed'], editor.asked), ([], False, []))
        self.assertFalse((self.game / 'Assets/Hovl/Slash/Prefabs/Slash 2.prefab').exists())

    def test_the_work_order_carries_the_kit_and_the_ui_rule(self):
        project = {'title': '편', 'episode': {'topic': {'title': '검'}}}
        scene = {'title': '베기', 'script': '[하이작]\n베어요', 'cuts': []}
        plain = work_order(project, scene, {})
        self.assertIn(NO_UI, plain)
        self.assertNotIn('딸깍 PD가 넣어 둔 것', plain)
        full = work_order(project, scene, {}, kit='이 게임에 딸깍 PD가 넣어 둔 것\n- Hero', show_ui=True)
        self.assertIn(WITH_UI, full)
        self.assertNotIn(NO_UI, full)
        self.assertLess(full.index('딸깍 PD가 넣어 둔 것'), full.index('마지막 줄에는 JSON'))

    def test_cancelling_stops_the_wait_for_unity(self):
        cancel = threading.Event()

        class Busy:
            def command(self, *args, **options):
                return None

            def eval(self, code, timeout=30):
                cancel.set()
                return 3

        with self.assertRaises(Invalid):
            gamekit.settle(self.game, [self.game / 'never.prefab'], cancel=cancel, editor=Busy(), pause=lambda seconds: None)


if __name__ == '__main__':
    unittest.main()
