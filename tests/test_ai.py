import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import types
import struct
import zlib
import unittest
from unittest.mock import patch

try:
    from studio.ai import AIService, AIError
except ImportError:
    AIService = None
    AIError = RuntimeError

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGPkEpFjYGBgYgADAALmAEAUQs4PAAAAAElFTkSuQmCC')
def png_chunk(kind,data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
OTHER_PNG=b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+png_chunk(b'IDAT',zlib.compress((b'\x00'+b'\x55\x66\x77'*2)*2))+png_chunk(b'IEND',b'')

FAKE = '''import sys,json,time,base64,pathlib
for line in sys.stdin:
 m=json.loads(line); method=m.get('method'); i=m.get('id'); p=m.get('params',{})
 if method=='initialize': r={'userAgent':'codex/0.162.0'}
 elif method=='account/read': r={'account':{'type':'chatgpt'},'requiresOpenaiAuth':False}
 elif method=='model/list': r={'data':[{'id':'gpt-6-astra','model':'gpt-6-astra'}]}
 elif method=='modelProvider/capabilities/read': r={'imageGeneration':True,'webSearch':True}
 elif method=='thread/start':
  if p.get('sandbox') != 'workspace-write':
   print(json.dumps({'id':i,'error':{'message':'sandbox must use official workspace-write enum'}}),flush=True); continue
  r={'thread':{'id':'t'}}
 elif method=='turn/start':
  print(json.dumps({'id':i,'result':{'turn':{'id':'u','status':'inProgress'}}}),flush=True)
  prompt=p['input'][0]['text']
  if 'SLEEP' in prompt: time.sleep(20)
  elif 'NO_IMAGE' in prompt:
   print(json.dumps({'method':'item/completed','params':{'item':{'type':'agentMessage','text':'I cannot generate an image.'}}}),flush=True)
  elif 'IMAGE_FAILURE' in prompt:
   print(json.dumps({'method':'item/completed','params':{'item':{'type':'imageGeneration','id':'im','status':'failed','result':'','failure':{'type':'usageLimitExceeded'}}}}),flush=True)
  elif 'image generation tool' in prompt:
   path=(pathlib.Path(__file__).parent/'native-return.png') if 'SAVED_PATH' in prompt or 'AUTHORITATIVE' in prompt else pathlib.Path(p['cwd'])/'native.png'
   path.write_bytes(base64.b64decode(PNG_DATA))
   image={'type':'imageGeneration','id':'im','status':'completed','result':str(path)}
   if 'SAVED_PATH' in prompt or 'AUTHORITATIVE' in prompt: image.update(result='opaque-native-result',savedPath=str(path))
   if 'AUTHORITATIVE' in prompt: (pathlib.Path(p['cwd'])/'zzz-unrelated.png').write_bytes(base64.b64decode(OTHER_PNG_DATA))
   print(json.dumps({'method':'item/completed','params':{'item':image}}),flush=True)
  else:
   result={'description':'A quiet desk','shotPrompt':'Wide shot'} if 'shotPrompt' in prompt else {'highlights':[{'start':0,'end':2,'title':'Beat','reason':'Payoff'}]}
   print(json.dumps({'method':'item/completed','params':{'item':{'type':'agentMessage','text':json.dumps(result)}}}),flush=True)
  print(json.dumps({'method':'turn/completed','params':{'turn':{'id':'u','status':'completed'}}}),flush=True); continue
 else: continue
 print(json.dumps({'id':i,'result':r}),flush=True)
'''.replace('OTHER_PNG_DATA', repr(base64.b64encode(OTHER_PNG).decode())).replace('PNG_DATA', repr(base64.b64encode(PNG).decode()))


class AITests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(AIService, 'AIService must implement the approved contract')
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fake = self.root / 'fake.py'
        self.fake.write_text(FAKE, encoding='utf-8')
        self.real_popen = subprocess.Popen

    def tearDown(self):
        self.temp.cleanup()

    def service(self, **config):
        self.assertIsNotNone(AIService, 'AIService must implement the approved contract')
        return AIService({'codexPath':sys.executable,'timeout':3, **config}, self.root)

    def launch(self, command, **kwargs):
        return self.real_popen([sys.executable, str(self.fake)], **kwargs)

    def test_status_uses_normal_account_protocol(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            status = self.service().status()
        self.assertTrue(status['available'])
        self.assertTrue(status['capabilities']['planning'])
        self.assertTrue(status['capabilities']['image'], 'Image capability must come from normal provider capability metadata')

    def test_plan_preserves_input_script(self):
        scene = {'script':'Original Korean narration'}
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            result = self.service().plan_scene(scene, {})
        self.assertEqual(scene['script'], 'Original Korean narration')
        self.assertEqual(result['description'], 'A quiet desk')

    def test_generation_recovers_real_image_and_preserves_previous_output(self):
        events = []
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            service = self.service()
            first = service.generate_image('desk', self.root/'outputs', progress=lambda f,m:events.append(f))
            second = service.generate_image('warmer lamp', self.root/'outputs', references=[Path(first['path'])])
        self.assertNotEqual(first['path'], second['path'])
        self.assertEqual(Path(first['path']).read_bytes(), PNG)
        self.assertEqual(Path(second['path']).read_bytes(), PNG)
        self.assertTrue(first['actual'])
        self.assertEqual(events[-1], 1)

    def test_cancel_stops_process(self):
        cancel = threading.Event(); cancel.set()
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            with self.assertRaisesRegex(AIError, 'cancel'):
                self.service().plan_scene({'script':'SLEEP'}, {}, cancel=cancel)

    def test_timeout_stops_process(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            with self.assertRaisesRegex(AIError, 'timed out'):
                self.service(timeout=.2).plan_scene({'script':'SLEEP'}, {})

    def test_highlights_use_transcript_timing(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            result=self.service().suggest_highlights([{'start':0,'end':2,'text':'A payoff'}], {})
        self.assertEqual(result[0]['end'],2)

    def test_api_does_not_fallback_or_expose_key(self):
        service=self.service(provider='api',apiKey='secret-key')
        with patch('studio.ai.subprocess.Popen') as launch:
            status=service.status()
        launch.assert_not_called()
        self.assertNotIn('secret-key', json.dumps(status))
        self.assertEqual(status['provider'],'api')

    def test_api_rejects_unofficial_base(self):
        with self.assertRaisesRegex(AIError, 'official'):
            self.service(provider='api',apiKey='secret',apiBase='https://example.com')

    def test_native_saved_path_artifact_is_recovered(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            result=self.service().generate_image('SAVED_PATH',self.root/'outputs')
        self.assertEqual(Path(result['path']).read_bytes(),PNG)

    def test_api_redirect_is_blocked_before_key_forwarding(self):
        from studio.ai import _NoRedirect
        import urllib.request
        handler=_NoRedirect()
        request=urllib.request.Request('https://api.openai.com/v1/responses',headers={'Authorization':'Bearer secret'})
        with self.assertRaisesRegex(AIError,'redirect'):
            handler.redirect_request(request,None,302,'found',{},'https://example.com/capture')

    def test_final_structured_response_ignores_commentary(self):
        service=self.service()
        result=service._json_text({'items':[
            {'type':'agentMessage','phase':'commentary','text':'Planning your scene now.'},
            {'type':'agentMessage','phase':'final_answer','text':'{"description":"Desk","shotPrompt":"Wide"}'}]})
        self.assertEqual(result['description'],'Desk')

    def test_discovery_prefers_installed_app_binary_over_older_cli(self):
        service=AIService({},self.root)
        native=self.root/'package'/'app'/'resources'/'codex.exe';native.parent.mkdir(parents=True);native.write_bytes(b'fake')
        with patch('studio.ai.subprocess.run',return_value=types.SimpleNamespace(returncode=0,stdout=str(self.root/'package')+'\n')):
            self.assertEqual(service._command(),[str(native)])

    def test_api_structured_request_and_image_bytes_with_fake_transport(self):
        class Response:
            def __init__(self, data): self.data=data
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def geturl(self): return 'https://api.openai.com/v1/responses'
            def read(self,limit): return json.dumps(self.data).encode()
        opener=types.SimpleNamespace(open=lambda request,timeout:Response(
            {'output':[{'content':[{'type':'output_text','text':'{"description":"Desk","shotPrompt":"Wide"}'}]}]}
            if request.full_url.endswith('/responses') else {'data':[{'b64_json':base64.b64encode(PNG).decode()}]}))
        with patch('studio.ai.urllib.request.build_opener',return_value=opener):
            service=self.service(provider='api',apiKey='fake-in-memory')
            self.assertEqual(service.plan_scene({'script':'Hello'}, {})['shotPrompt'],'Wide')
            result=service.generate_image('desk',self.root/'api-outputs')
        self.assertEqual(Path(result['path']).read_bytes(),PNG)

    def test_cancel_during_running_process_reaps_owned_process(self):
        processes=[]
        def launch(command,**kwargs):
            process=self.launch(command,**kwargs);processes.append(process);return process
        cancel=threading.Event()
        timer=threading.Timer(.3,cancel.set);timer.start()
        try:
            with patch('studio.ai.subprocess.Popen',side_effect=launch):
                with self.assertRaisesRegex(AIError,'cancel'):
                    self.service().plan_scene({'script':'SLEEP'}, {},cancel=cancel)
        finally: timer.cancel()
        self.assertTrue(processes)
        self.assertTrue(all(p.poll() is not None for p in processes))

    def test_no_native_image_event_never_saves_placeholder(self):
        with patch('studio.ai.subprocess.Popen',side_effect=self.launch):
            with self.assertRaisesRegex(AIError,'No placeholder'):
                self.service().generate_image('NO_IMAGE',self.root/'outputs')
        self.assertEqual(list((self.root/'outputs').glob('*.png')),[])

    def test_native_image_limit_failure_is_visible(self):
        with patch('studio.ai.subprocess.Popen',side_effect=self.launch):
            with self.assertRaisesRegex(AIError,'usage limit'):
                self.service().generate_image('IMAGE_FAILURE',self.root/'outputs')

    def test_png_with_bad_checksum_is_rejected(self):
        corrupt=bytearray(PNG); corrupt[-1]^=1
        with self.assertRaisesRegex(AIError,'valid'):
            self.service()._image_extension(bytes(corrupt))

    def test_native_receipt_cannot_be_overridden_by_workspace_raster(self):
        with patch('studio.ai.subprocess.Popen',side_effect=self.launch):
            result=self.service().generate_image('AUTHORITATIVE',self.root/'outputs')
        self.assertEqual(Path(result['path']).read_bytes(),PNG)

    def test_jpeg_marker_only_output_is_rejected(self):
        with self.assertRaisesRegex(AIError,'valid'):
            self.service()._image_extension(b'\xff\xd8\xff'+b'x'*64+b'\xff\xd9')

    def test_webp_marker_only_output_is_rejected(self):
        with self.assertRaisesRegex(AIError,'valid'):
            self.service()._image_extension(b'RIFF'+b'\x00'*4+b'WEBP'+b'x'*64)

    def test_png_with_valid_crc_but_missing_pixel_rows_is_rejected(self):
        malformed=b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+png_chunk(b'IDAT',zlib.compress(b''))+png_chunk(b'IEND',b'')
        with patch.object(AIService,'_decode_image',side_effect=lambda data,extension:extension):
            with self.assertRaisesRegex(AIError,'valid'):
                self.service()._image_extension(malformed)

    def test_stdlib_png_validation_without_pillow(self):
        real_import=__import__
        def no_pillow(name,*args,**kwargs):
            if name=='PIL': raise ImportError('optional dependency missing')
            return real_import(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=no_pillow):
            self.assertEqual(self.service()._image_extension(PNG),'.png')

    def test_indexed_png_requires_decoder_without_pillow(self):
        indexed=b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,3,0,0,0))+png_chunk(b'IDAT',zlib.compress(b'\x00\x00'))+png_chunk(b'IEND',b'')
        real_import=__import__
        def no_pillow(name,*args,**kwargs):
            if name=='PIL': raise ImportError('optional dependency missing')
            return real_import(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=no_pillow):
            with self.assertRaisesRegex(AIError,'Install Pillow'):
                self.service()._image_extension(indexed)

if __name__=='__main__': unittest.main()
