"""Local model assets and a paid ElevenLabs account are unnecessary for these tests."""
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
import io
import json
import os
import tempfile

import codelm
import evidence
import narration
import render

ROOT = Path(__file__).parent


class VoiceTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        for name, value in [('HOME', home), ('CONFIG', home/'config.json')]:
            change = patch.object(narration, name, value)
            change.start()
            self.addCleanup(change.stop)
        source = json.loads((ROOT/'examples/bonus.json').read_text(encoding='utf8'))
        self.story = render.compile_story(source, ROOT/'examples', evidence.Repo(ROOT))

    def test_defaults_and_remembered_profiles(self):
        self.assertEqual(narration.settings(),dict(provider='kokoro',voice='am_michael',speed=1.2))
        narration.settings('kokoro', 'Heart', .95, save=True)
        narration.settings('system', 'Samantha', 1.1, save=True)
        self.assertEqual(narration.settings('kokoro')['voice'],'af_heart')
        self.assertEqual(narration.settings('kokoro')['speed'],.95)
        self.assertEqual(narration.settings()['voice'],'Samantha')
        with self.assertRaises(ValueError):
            narration.settings('kokoro','../escape')
        with self.assertRaises(ValueError):
            narration.settings('kokoro','Michael',5)

    def test_system_is_local(self):
        with patch.object(narration,'urlopen') as network:
            profile=narration.settings('system','auto')
            self.assertEqual(narration.narration(self.story,profile),profile)
            network.assert_not_called()

    def test_cloud_requires_credentials(self):
        with patch.dict(os.environ,{'ELEVENLABS_API_KEY':''}),patch.object(narration,'urlopen') as network:
            with self.assertRaises(ValueError):
                narration.elevenlabs(narration.settings('elevenlabs','test-voice'))
            network.assert_not_called()

    def test_cloud_request_and_embedded_audio(self):
        calls=[]
        @contextmanager
        def fake(req,timeout):
            self.assertEqual(req.get_header('Xi-api-key'),'fake-test-secret')
            self.assertEqual(req.full_url,'https://api.elevenlabs.io/v1/text-to-speech/test-voice?output_format=pcm_24000')
            body=json.loads(req.data)
            self.assertEqual(set(body),{'text','voice_settings','model_id'})
            self.assertEqual(body['voice_settings']['speed'],.95)
            calls.append(body['text'])
            audio=io.BytesIO(b'\x00\x01'*12000)
            audio.headers={'Content-Type':'audio/pcm'}
            yield audio
        with patch.dict(os.environ,{'ELEVENLABS_API_KEY':'fake-test-secret'}),patch.object(narration,'urlopen',fake):
            profile=narration.settings('elevenlabs','test-voice',.95,save=True)
            track=narration.narration(self.story,profile)
        self.assertEqual(len(calls),12)
        self.assertIn('B forty-two',calls[1])
        self.assertEqual(len(track['times']),13)
        self.assertTrue(track['src'].startswith('data:audio/'))
        for obj in [render.assemble(self.story,track),narration.CONFIG.read_text()]:
            self.assertNotIn('fake-test-secret',obj)

    def test_demo(self):
        text=(ROOT/'demo.html').read_text(encoding='utf8')
        payload=json.loads(text.split('const data=',1)[1].splitlines()[0])
        track=payload.pop('narration')
        self.assertEqual(payload,json.loads(json.dumps(self.story)))
        self.assertEqual(track['provider'],'kokoro')
        self.assertEqual(len(track['times']),13)
        self.assertTrue(all(t1<t2 for t1,t2 in zip(track['times'],track['times'][1:])))
        self.assertEqual(render.assemble(self.story,track),text)


if __name__=='__main__':
    main()
