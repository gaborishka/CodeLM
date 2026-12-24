"""Connect an open CodeLM page to the agent: read where the reviewer is, move the page, wait for answers."""
import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import secrets
import select
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import evidence
import render

IDLE = 3 * 3600
OFF, ON = "\nconst live=false\n", "\nconst live=true\n"    # A whole line, so quoted code never matches.


class Session:
    def __init__(self, page):
        self.page = page
        self.token = secrets.token_urlsafe(16)
        self.changed = threading.Condition()
        self.state, self.seen = None, 0  # The latest report from the page and how many arrived.
        self.answers = []                # Answers no waiting agent has taken yet.
        self.commands = []
        self.pages = 0
        self.active = time.monotonic()


def handler(session):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body, code=200, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def route(self):
            session.active = time.monotonic()
            host = "127.0.0.1:%d" % self.server.server_port
            prefix = f"/{session.token}/"
            if self.headers.get("Host") != host or not self.path.startswith(prefix):
                self.reply({"error": "Not found"}, 404)
                return None
            if self.headers.get("Origin", "http://" + host) != "http://" + host:
                self.reply({"error": "Wrong origin"}, 403)
                return None
            return self.path[len(prefix):]

        def do_GET(self):
            name = self.route()
            if name == "":
                text = session.page.read_text(encoding="utf8")
                # A saved page may not connect anywhere. A served one may reach only this session.
                text = text.replace("default-src 'none'", "default-src 'none'; connect-src 'self'", 1)
                self.reply(text.replace(OFF, ON, 1).encode(), kind="text/html")
            elif name == "state":
                with session.changed:
                    self.reply(dict(open=session.pages > 0, state=session.state))
            elif name == "wait":
                with session.changed:
                    session.changed.wait_for(lambda: session.answers, 20)
                    if self.gone():
                        return          # The agent stopped waiting. Keep the answers for its next call.
                    found, session.answers = session.answers, []
                try:
                    self.reply(found)
                except OSError:
                    with session.changed:
                        session.answers = found + session.answers
            elif name == "events":
                self.events()
            elif name is not None:
                self.reply({"error": "Not found"}, 404)

        def gone(self):
            """Has the other side hung up while this request was waiting?"""
            try:
                ready, _, _ = select.select([self.connection], [], [], 0)
                return bool(ready) and not self.connection.recv(1, socket.MSG_PEEK)
            except (OSError, ValueError):
                return True

        def events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with session.changed:
                session.pages += 1
                position = len(session.commands)
            try:
                while True:
                    self.wfile.write(b": here\n\n")
                    self.wfile.flush()
                    with session.changed:
                        session.changed.wait_for(lambda: len(session.commands) > position, 5)
                        fresh = session.commands[position:]
                        position = len(session.commands)
                    for command in fresh:
                        self.wfile.write(f"data: {json.dumps(command)}\n\n".encode())
                    self.wfile.flush()
                    session.active = time.monotonic()
            except OSError:
                pass
            finally:
                with session.changed:
                    session.pages -= 1

        def do_POST(self):
            name = self.route()
            if name is None:
                return
            size = int(self.headers.get("Content-Length") or 0)
            if size > 1_000_000:
                self.reply({"error": "Too large"}, 413)
                return
            body = json.loads(self.rfile.read(size) or b"{}")
            with session.changed:
                if name == "state":
                    session.state = body
                    session.seen += 1
                elif name == "answers":
                    session.answers.append(body)
                elif name == "command":
                    if body.get("do") == "load":
                        session.page = Path(body["page"])
                    if not session.pages:
                        self.reply({"error": "The page is not open"}, 409)
                        return
                    before = session.seen
                    session.commands.append(body)
                    session.changed.notify_all()
                    if not session.changed.wait_for(lambda: session.seen > before, 5):
                        self.reply({"error": "The page did not respond"}, 504)
                        return
                    self.reply(dict(open=True, state=session.state))
                    return
                elif name != "stop":
                    self.reply({"error": "Not found"}, 404)
                    return
                session.changed.notify_all()
            self.reply({"ok": True})
            if name == "stop":
                threading.Thread(target=self.server.shutdown, daemon=True).start()

    return Handler


def page_file(name):
    path = Path(name).resolve()
    if not path.is_file() or OFF not in path.read_text(encoding="utf8"):
        raise ValueError("Choose an HTML file made by the current CodeLM renderer")
    return path


def serve(name):
    session = Session(page_file(name))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(session))
    server.daemon_threads = True

    def expire():
        while time.monotonic() - session.active < IDLE:
            time.sleep(30)
        server.shutdown()

    threading.Thread(target=expire, daemon=True).start()
    print(f"http://127.0.0.1:{server.server_port}/{session.token}/", flush=True)
    server.serve_forever()


def start(name):
    """Leave the page server running after this command returns."""
    page_file(name)
    options = dict(creationflags=0x00000208) if os.name == "nt" else dict(start_new_session=True)
    process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "serve", name],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, **options)
    url = process.stdout.readline().strip()
    if not url:
        raise ValueError("The page server did not start")
    return url


def call(url, name, body=None):
    if not url.startswith("http://127.0.0.1:"):
        raise ValueError("Use the address printed by open")
    data = None if body is None else json.dumps(body).encode()
    try:
        with urlopen(Request(url.rstrip("/") + "/" + name, data=data), timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(json.load(exc).get("error", "Request failed")) from None
    except (URLError, HTTPException, ConnectionError):
        raise ValueError("This walkthrough is closed. Run open again") from None


def wait(url):
    while True:
        found = call(url, "wait")
        if found:
            return found[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="name", required=True)

    def command(name, about, *extra):
        item = commands.add_parser(name, help=about)
        for argument in extra:
            item.add_argument(argument)
        return item

    command("open", "Serve a walkthrough on this computer and print its address", "page")
    command("serve", "Same as open, in the foreground", "page")
    command("state", "Print where the reviewer is and what they clicked last", "url")
    command("wait", "Return once the reviewer has answered the closing questions", "url")
    item = command("show", "Move the page to a scene", "url")
    item.add_argument("--scene", type=int, required=True)
    item.add_argument("--beat", type=int, default=1)
    item.add_argument("--pane", type=int, help="Open this excerpt behind the scene")
    item.add_argument("--play", action="store_true")
    command("reveal", "Show new excerpts from a JSON file with panes and an optional why", "url", "detail")
    command("load", "Replace the walkthrough in the same tab", "url", "page")
    command("stop", "Close the session", "url")
    args = parser.parse_args()
    if args.name == "open":
        print(start(args.page))
        return
    if args.name == "serve":
        serve(args.page)
        return
    if args.name == "show":
        scenes = (call(args.url, "state")["state"] or {}).get("scenes")
        if scenes and not 1 <= args.scene <= scenes:
            raise ValueError(f"--scene goes from 1 to {scenes}")
        result = call(args.url, "command", dict(do="show", scene=args.scene, beat=args.beat,
                                                pane=args.pane, play=args.play))
    elif args.name == "reveal":
        detail = json.loads(Path(args.detail).read_text(encoding="utf8"))
        # The page knows which change it explains, so base: works here too.
        compare = (call(args.url, "state")["state"] or {}).get("compare")
        try:
            repo = evidence.Repo(compare=compare)
        except ValueError:
            repo = None
        detail = render.fill_detail(detail, repo)
        render.check_detail(detail)
        result = call(args.url, "command", dict(do="reveal", detail=detail))
    elif args.name == "load":
        result = call(args.url, "command", dict(do="load", page=str(page_file(args.page))))
    elif args.name == "wait":
        result = wait(args.url)
    elif args.name == "stop":
        result = call(args.url, "stop", {})
    else:
        result = call(args.url, "state")
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"CodeLM: {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
