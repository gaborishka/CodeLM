"""Quote files from the repository and record what a real run printed.

The author of a story points at lines. Everything the viewer reads as proof is copied from here.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MARKER = "@@codelm "
AT = re.compile(r"(?:(base):)?([^:]+):(\d+)(?:-(\d+))?")
# Only shapes that are almost never test data. This is a safety net, not a scanner.
SECRETS = [
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    ("an AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,})"),
    ("an API key", r"\bsk-(?:[a-z]+-)*[A-Za-z0-9_-]{20,}"),
    ("a Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("a Google key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("a signed token", r"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}"),
]


def refuse_secrets(where, text):
    for n, line in enumerate(text.split("\n"), 1):
        for name, pattern in SECRETS:
            if re.search(pattern, line):
                raise ValueError(f"{where}, line {n} looks like {name}. Use test data")


def git(root, *args, check=True):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode:
        if check:
            raise ValueError("git " + " ".join(args[:2]) + ": " + done.stderr.decode(errors="replace").strip())
        return None
    return done.stdout.decode("utf8", errors="replace")


def short(path):
    """The last folder and the file name are enough to recognize a file on screen."""
    return "/".join(path.split("/")[-2:])


def span(first, last):
    return f"{first}–{last}" if last > first else str(first)


class Repo:
    """The working tree, or one commit when the story compares two branches."""

    def __init__(self, folder=".", compare=None):
        top = git(folder, "rev-parse", "--show-toplevel", check=False)
        if top is None:
            raise ValueError("Run this inside the Git repository that the walkthrough explains")
        self.root = Path(top.strip())
        self.base = self.head = None
        self.compare = compare
        if compare:
            left, _, right = compare.partition("..")
            right = right.strip(".")
            for name in filter(None, (left, right)):
                if name.startswith("-") or git(self.root, "rev-parse", "--verify", name + "^{commit}", check=False) is None:
                    raise ValueError(f"compare: there is no branch or commit named {name}")
            if right:
                self.head = git(self.root, "rev-parse", right + "^{commit}").strip()
            merge = git(self.root, "merge-base", left, self.head or "HEAD", check=False)
            if merge is None:
                raise ValueError(f"compare: {left} shares no history with {right or 'HEAD'}")
            self.base = merge.strip()
        commit = git(self.root, "rev-parse", "HEAD", check=False)
        self.commit = self.head or (commit.strip() if commit else None)
        self._files = None
        self._texts = {}

    @property
    def files(self):
        if self._files is None:
            listed = (git(self.root, "ls-tree", "-r", "-z", "--name-only", self.head) if self.head else
                      git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"))
            self._files = set(filter(None, listed.split("\0")))
        return self._files

    def read(self, path, base=False):
        key = path, base
        if key in self._texts:
            return self._texts[key]
        commit = self.base if base else self.head
        if commit:
            text = git(self.root, "show", f"{commit}:{path}", check=False)
            if text is None:
                raise ValueError(f"{path} does not exist " + ("before this change" if base else "in " + commit[:7]))
        else:
            if path not in self.files:
                if git(self.root, "check-ignore", "-q", "--", path, check=False) is not None:
                    raise ValueError(f"{path} is ignored by Git and cannot be quoted")
                close = difflib.get_close_matches(path, self.files, 1, .3) or \
                    [f for f in sorted(self.files) if f.rsplit("/", 1)[-1] == path.rsplit("/", 1)[-1]]
                raise ValueError(f"{path} is not in this repository" + (f". Closest: {close[0]}" if close else ""))
            real = (self.root/path).resolve()
            if self.root.resolve() not in real.parents or not real.is_file():
                raise ValueError(f"{path} is not a file inside this repository")
            text = real.read_text(encoding="utf8", errors="replace")
        self._texts[key] = text
        return text

    def quote(self, at, limit):
        """Turn path:first-last into the exact lines and a label for the screen."""
        found = AT.fullmatch(at) if isinstance(at, str) else None
        if not found:
            raise ValueError(f"at should look like src/app.py:12-15, not {at!r}")
        base, path, first, last = found[1], found[2], int(found[3]), int(found[4] or found[3])
        if base and not self.base:
            raise ValueError("base: needs compare in the story, for example \"compare\": \"main\"")
        lines = self.read(path, bool(base)).split("\n")
        if lines and not lines[-1]:
            lines.pop()
        if not 1 <= first <= last or last > len(lines):
            raise ValueError(f"{path} has {len(lines)} lines, but at asks for {first}-{last}")
        if last - first + 1 > limit:
            raise ValueError(f"{path}:{first}-{last} is {last-first+1} lines. Show up to {limit}")
        code = "\n".join(line.rstrip("\r").expandtabs(4) for line in lines[first-1:last])
        if not code.strip():
            raise ValueError(f"{path}:{first}-{last} is blank")
        refuse_secrets(at, code)
        label = f"{short(path)} · {span(first, last)}" + (" · before" if base else "")
        return dict(at=at, source=label, code=code)

    def fill(self, item, limit):
        """Replace at with quoted code inside a scene, pane or check."""
        if "at" not in item:
            return item
        if "code" in item or "source" in item:
            raise ValueError("use either at, or source with code")
        quoted = self.quote(item["at"], limit)
        target = item.get("target")
        if isinstance(target, str) and "\n" not in target:
            count = quoted["code"].count(target)
            if count != 1:
                raise ValueError(explain_count(target, item["at"], quoted["code"]))
        return {**item, **quoted}

    def changed(self):
        """Paths this change touches, including new files that are not committed yet."""
        if not self.base:
            return []
        names = git(self.root, "diff", "--name-only", "-z", self.base, *([self.head] if self.head else []))
        found = set(filter(None, names.split("\0")))
        if not self.head:
            found |= set(filter(None, git(self.root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")))
        return sorted(found)

    def dirty(self):
        """Digests of every file that differs from the commit."""
        if self.head:
            return {}
        names = git(self.root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
        if self.commit:
            names += git(self.root, "diff", "--name-only", "-z", "HEAD").split("\0")
        else:
            names += git(self.root, "ls-files", "-z", "--cached").split("\0")
        return {name: self.digest(name) for name in sorted(set(filter(None, names)))}

    def digest(self, path):
        if self.head:
            found = git(self.root, "rev-parse", f"{self.head}:{path}", check=False)
            return found.strip() if found else None
        real = self.root/path
        if not real.is_file():
            return None
        return git(self.root, "hash-object", "--", path).strip()

    def revision(self):
        head = (self.commit or "no commits")[:7] if self.commit else "no commits yet"
        dirty = self.dirty()
        edits = ""
        if dirty:
            edits = " + local edits " + hashlib.sha256(json.dumps(dirty).encode()).hexdigest()[:7]
        if self.base:
            return f"{self.name} · {self.base[:7]} → {head}{edits}"
        branch = (git(self.root, "branch", "--show-current", check=False) or "").strip()
        return " · ".join(filter(None, [self.name, branch, head])) + edits

    @property
    def common(self):
        """The main checkout, so that worktrees of one project count as one project."""
        found = Path(git(self.root, "rev-parse", "--git-common-dir").strip())
        found = (found if found.is_absolute() else self.root/found).resolve()
        return found.parent if found.name == ".git" else found

    @property
    def name(self):
        return self.common.name


def explain_count(target, at, code):
    count = code.count(target)
    if not count:
        return f"{target!r} is not in {at}"
    line = next(x for x in code.split("\n") if target in x).strip()
    longer = line if line != target and code.count(line) == 1 and len(line) <= 60 else None
    return f"{target!r} appears {count} times in {at}. Use a longer piece" + (f", for example {longer!r}" if longer else "")


def capture(out, command, probe=None, repo=None):
    """Run a command and keep what it printed under each marker line."""
    repo = repo or Repo()
    if not command:
        raise ValueError("Say what to run after --, for example: capture run.json -- python3 probe.py")
    if probe is None:
        # The probe is usually one of the arguments.
        probe = next((x for x in command if Path(x).is_file() and Path(x).suffix), None)
    before = repo.dirty()
    done = subprocess.run(command, stdout=subprocess.PIPE, cwd=os.getcwd())
    if done.returncode:
        raise ValueError(f"The command ended with exit code {done.returncode}. No capture was written")
    text = done.stdout.decode("utf8", errors="replace").replace("\r\n", "\n")
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).expandtabs(4)
    states = {}
    for part in ("\n" + text).split("\n" + MARKER)[1:]:
        name, _, body = part.partition("\n")
        if name.strip() in states:
            raise ValueError(f"The run printed the state {name.strip()!r} twice. Give each state its own name")
        states[name.strip()] = tidy(body.rstrip(), repo)
        if not body.strip():
            raise ValueError(f"The state {name.strip()!r} is empty")
    if not states:
        raise ValueError(f"The run printed no states. Before each one print a line such as: {MARKER}Parse")
    # Reading a file while it changes would mix two versions.
    if {k: v for k, v in repo.dirty().items() if k != rel(out, repo)} != {k: v for k, v in before.items() if k != rel(out, repo)}:
        print("Note: the run changed files in the repository", file=sys.stderr)
    record = dict(command=tidy(" ".join(command), repo), exit=0, commit=repo.commit, dirty=repo.dirty(), states=states)
    if probe:
        record["probe"] = dict(name=Path(probe).name, text=tidy(Path(probe).read_text(encoding="utf8"), repo))
        refuse_secrets(Path(probe).name, record["probe"]["text"])
    refuse_secrets("The command", record["command"])
    for name, body in states.items():
        refuse_secrets(f"State {name}", body)
    Path(out).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    return record


def rel(path, repo):
    try:
        return Path(path).resolve().relative_to(repo.root.resolve()).as_posix()
    except ValueError:
        return None


def tidy(text, repo):
    """Leave the machine's own folders out of what is shared."""
    for folder, name in [(str(repo.root.resolve()), "."), (str(repo.root), "."), (str(Path.home().resolve()), "~"), (str(Path.home()), "~")]:
        text = text.replace(folder, name)
    return text


def stale(record, paths, repo):
    """Files that changed after the run was recorded."""
    found = []
    for path in sorted(paths):
        then = record["dirty"][path] if path in record["dirty"] else \
            (git(repo.root, "rev-parse", f"{record['commit']}:{path}", check=False) or "").strip()
        if then != repo.digest(path):
            found.append(path)
    return found


def path_of(at):
    found = AT.fullmatch(at)
    return found[2] if found else None


def drift(item, repo):
    """Compare an excerpt in a finished page with the files as they are now."""
    path, first = path_of(item["at"]), int(AT.fullmatch(item["at"])[3])
    if item["at"].startswith("base:"):
        return "same"
    try:
        text = repo.read(path)
    except ValueError:
        return "missing"
    lines = [x.rstrip("\r").expandtabs(4) for x in text.split("\n")]
    wanted = item["code"].split("\n")
    places = [n for n in range(len(lines)-len(wanted)+1) if lines[n:n+len(wanted)] == wanted]
    if first-1 in places:
        return "same"
    return f"moved to {span(places[0]+1, places[0]+len(wanted))}" if places else "changed"
