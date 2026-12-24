"""The link between an open page and the agent, without a browser."""
from pathlib import Path
from threading import Thread
from unittest import TestCase, main
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import re
import socket
import tempfile
import time
import warnings

import codelm
import session

ROOT = Path(__file__).parent


class SessionTests(TestCase):
    def setUp(self):
        # The page server outlives the command that starts it, by design.
        warnings.simplefilter('ignore', ResourceWarning)
        self.url = session.start(str(ROOT/'demo.html'))
        self.addCleanup(session.call, self.url, 'stop', {})

    def open_page(self):
        stream = urlopen(self.url+'events', timeout=10)
        stream.readline()
        self.addCleanup(stream.close)
        return stream

    def test_page_is_linked_only_when_served(self):
        served, saved = urlopen(self.url).read().decode(), (ROOT/'demo.html').read_text(encoding='utf8')
        self.assertIn('const live=true', served)
        self.assertIn("connect-src 'self'", served)
        self.assertIn('const live=false', saved)
        self.assertNotIn('connect-src', saved)

    def test_answers_reach_a_waiting_agent_once(self):
        got = []
        waiter = Thread(target=lambda: got.append(session.wait(self.url)))
        waiter.start()
        session.call(self.url, 'answers', {'answers': [{'point': 1, 'verdict': 'wrong'}]})
        waiter.join(5)
        self.assertEqual(got[0]['answers'][0]['verdict'], 'wrong')

    def test_answers_wait_for_a_late_agent(self):
        session.call(self.url, 'answers', {'answers': []})
        self.assertEqual(session.wait(self.url), {'answers': []})

    def test_answers_survive_an_agent_that_stopped_waiting(self):
        host, port = '127.0.0.1', int(self.url.split(':')[2].split('/')[0])
        left = socket.create_connection((host, port))
        left.sendall(f"GET /{self.url.split('/')[3]}/wait HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
        time.sleep(.2)
        left.close()
        session.call(self.url, 'answers', {'answers': [1]})
        self.assertEqual(session.wait(self.url), {'answers': [1]})

    def test_quoted_code_does_not_switch_the_link(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder)/'page.html'
            text = (ROOT/'demo.html').read_text(encoding='utf8')
            page.write_text(re.sub(r'"title": "[^"]*"', '"title": "const live=false"', text, count=1), encoding='utf8')
            url = session.start(str(page))
            served = urlopen(url).read().decode()
            session.call(url, 'stop', {})
        self.assertIn('"title": "const live=false"', served)
        self.assertIn('\nconst live=true\n', served)

    def test_a_wrong_address_is_explained(self):
        with self.assertRaisesRegex(ValueError, 'is closed'):
            session.call('http://127.0.0.1:abc/x', 'state')

    def test_command_returns_the_new_position(self):
        with self.assertRaisesRegex(ValueError, 'not open'):
            session.call(self.url, 'command', {'do': 'show', 'scene': 2})
        page = self.open_page()

        def act():
            for line in page:
                if line.startswith(b'data: '):
                    scene = json.loads(line[6:])['scene']
                    session.call(self.url, 'state', {'scene': scene})
                    return
        Thread(target=act, daemon=True).start()
        self.assertEqual(session.call(self.url, 'command', {'do': 'show', 'scene': 2})['state'], {'scene': 2})

    def test_a_refused_load_keeps_the_old_page(self):
        with self.assertRaisesRegex(ValueError, 'not open'):
            session.call(self.url, 'command', {'do': 'load', 'page': str(ROOT/'README.md')})
        self.assertIn(b'<html', urlopen(self.url, timeout=5).read())

    def test_other_sites_are_refused(self):
        root = self.url.rsplit('/', 2)[0]+'/'
        for url, headers in [(root+'guess/state', {}), (self.url+'state', {'Host': 'evil.example'}),
                             (self.url+'state', {'Origin': 'https://evil.example'})]:
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(url, headers=headers))
            self.assertIn(caught.exception.code, (403, 404))
            caught.exception.close()


if __name__ == '__main__':
    main()
