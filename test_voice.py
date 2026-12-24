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
        source = json.loads((ROOT/'test_story.json').read_text(encoding='utf8'))
        self.story = render.compile_story(source, ROOT, evidence.Repo(ROOT))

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

    def test_finished_pages_match_their_stories(self):
        """The published pages show what their stories, their runs and the code say today."""
        for page, folder in ((ROOT/'demo.html', ROOT/'examples/double-credit'), (ROOT/'examples/how-it-works/page.html', ROOT/'examples/how-it-works')):
            with self.subTest(page=page.name):
                text = page.read_text(encoding='utf8')
                payload = json.loads(text.split('const data=', 1)[1].splitlines()[0])
                again = dict(payload)
                track, spent = again.pop('narration'), again.pop('usage')
                self.assertLess(spent['written']+spent['read'], 1_000_000)
                self.assertEqual(track['provider'], 'kokoro')
                self.assertTrue(all(a < b for a, b in zip(track['times'], track['times'][1:])))
                self.assertEqual(render.assemble(dict(again, usage=spent), track), text)
                source = json.loads((folder/'story.json').read_text(encoding='utf8'))
                story = json.loads(json.dumps(render.compile_story(source, folder, evidence.Repo(ROOT))))
                # The commit and the links to it depend on when the page was made.
                plain = lambda x: {k: plain(v) for k, v in x.items() if k not in ('url', 'revision', 'scope')} if isinstance(x, dict) else [plain(v) for v in x] if isinstance(x, list) else x
                self.assertEqual(plain(again), plain(story))


if __name__=='__main__':
    main()
