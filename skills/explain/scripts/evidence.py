"""Quote files from the repository and record what a real run printed.

The author of a story points at lines. Everything the viewer reads as proof is copied from here.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from urllib.parse import quote

MARKER = "@@codelm "
SETTINGS = (".exe", ".ini", ".cfg", ".toml", ".json", ".yml", ".yaml", ".env", ".txt", ".lock", ".xml")
AT = re.compile(r"(?:(base):)?([^:]+):(\d+)(?:-(\d+))?")
# Only shapes that are almost never test data. This is a safety net, not a scanner.
SECRETS = [
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY"),
    ("an AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,})"),
    ("an API key", r"\bsk-(?=[\w-]{20})[\w-]*?(?=[A-Za-z]*\d)[A-Za-z0-9]{16,}"),
    ("a Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("a Stripe key", r"\b[sr]k_live_[A-Za-z0-9]{16,}"),
    ("a GitLab token", r"\bglpat-[\w-]{20,}"),
    ("a Google key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("a signed token", r"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}"),
    ("an address with a password", r"\b[a-z][a-z0-9+]*://[^\s/:@\"']*:(?!(?i:pass|password|postgres|root|secret|test|user|guest|admin|example)@|\$|\d{1,5}@)"
     r"[^\s/@:{}<>*\"']{4,}@(?!localhost|127\.|0\.0\.0\.0|[\w.-]*example\.)\w[\w.-]*"),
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
        if compare is not None:
            if not isinstance(compare, str) or not compare:
                raise ValueError('compare is a branch or commit, for example "main" or "main..feature"')
            left, _, right = compare.partition("..")
            right = right.strip(".")
            for name in filter(None, (left, right)):
                if name.startswith("-") or git(self.root, "rev-parse", "--verify", name + "^{commit}", check=False) is None:
                    remote = git(self.root, "rev-parse", "--verify", f"origin/{name}^{{commit}}", check=False) and not name.startswith("-")
                    raise ValueError(f"compare: there is no branch or commit named {name}" + (f". Use origin/{name}" if remote else ""))
            if right:
                self.head = git(self.root, "rev-parse", right + "^{commit}").strip()
            merge = git(self.root, "merge-base", left, self.head or "HEAD", check=False)
            if merge is None:
                raise ValueError(f"compare: {left} shares no history with {right or 'HEAD'}")
            self.base = merge.strip()
        commit = git(self.root, "rev-parse", "HEAD", check=False)
        self.commit = self.head or (commit.strip() if commit else None)
        self._files = self._web = None
        self._texts, self._sent = {}, {}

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
            # Git also prints folder listings and link targets, which are not lines of a file.
            if not (git(self.root, "ls-tree", commit, "--", path) or "").startswith("100"):
                raise ValueError(f"{path} is not a file in {commit[:7]}")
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
            text = real.read_bytes().decode("utf8", errors="replace")
        self._texts[key] = text
        return text

    def quote(self, at, limit):
        """Turn path:first-last into the exact lines and a label for the screen."""
        found = AT.fullmatch(at) if isinstance(at, str) else None
        if not found:
            raise ValueError(f"at should look like src/app.py:12-15, not {at!r}")
        base, path, first, last = found[1], found[2], int(found[3]), int(found[4] or found[3])
        if base and not self.base:
            raise ValueError('base: shows old code, so it needs compare in the story, for example "compare": "main"')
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
                found = AT.fullmatch(item["at"])
                near = [n for n, line in enumerate(self.read(found[2], bool(found[1])).split("\n"), 1) if target in line] if not count else []
                raise ValueError(explain_count(target, item["at"], quoted["code"]) + (f". It is on line {span(near[0], near[0])}" if near else ""))
        return {**item, **quoted}

    def link(self, at):
        """The address of the quoted lines on GitHub or GitLab, once the commit is there and the file has no local edits."""
        if self._web is None:
            url = (git(self.root, "remote", "get-url", "origin", check=False) or "").strip()
            found = re.fullmatch(r"(?:https://(?:[^@/]+@)?|git@|ssh://git@)(github\.com|gitlab\.com)(?::\d+(?=/))?[:/]([\w./-]+?)(?:\.git)?/?", url)
            self._web = found and f"https://{found[1]}/{found[2]}" or ""
            self._local = self.dirty() if self._web else {}
        found = AT.fullmatch(at)
        commit = self.base if found[1] else self.commit
        path = found[2] if found[1] else self.real(found[2])
        if not self._web or not commit or not found[1] and path in self._local:
            return None
        if commit not in self._sent:
            self._sent[commit] = bool((git(self.root, "branch", "-r", "--contains", commit, "--list", "origin/*", check=False) or "").strip())
        middle = "/-/blob/" if "gitlab" in self._web else "/blob/"
        return self._sent[commit] and f"{self._web}{middle}{commit}/{quote(path)}#L{found[3]}" + (f"-{'' if 'gitlab' in self._web else 'L'}{found[4]}" if found[4] else "") or None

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
        names = sorted(set(filter(None, names)))
        # One git process for all files. Git would misread these few names in a list, so they go one by one.
        plain = [n for n in names if (self.root/n).is_file() and "\n" not in n and not n.startswith('"')]
        done = subprocess.run(["git", "-C", str(self.root), "hash-object", "--stdin-paths"], capture_output=True,
                              input="".join(n+"\n" for n in plain).encode("utf8", "surrogateescape"))
        found = dict(zip(plain, done.stdout.decode().split())) if not done.returncode else {}
        return {name: found.get(name) or self.digest(name) for name in names}

    def real(self, path):
        """The file behind a symbolic link, because Git stores only the link itself."""
        return path if self.head else rel(self.root/path, self) or path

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


def dedent(text):
    """Drop the indentation every line shares."""
    lines = text.split("\n")
    margin = min((len(x)-len(x.lstrip()) for x in lines if x.strip()), default=0)
    return [x[margin:].rstrip() for x in lines]


def explain_count(target, at, code):
    count = code.count(target)
    if not count:
        return f"{target!r} is not in {at}"
    line = next(x for x in code.split("\n") if target in x).strip()
    longer = line if line != target and code.count(line) == 1 and len(line) <= 60 else None
    return f"{target!r} appears {count} times in {at}. Use a longer piece" + (f", for example {longer!r}" if longer else "")


def is_script(name):
    """The probe is usually one of the arguments. Programs, settings and python3.13 are not probes."""
    suffix = Path(name).suffix
    return (bool(re.fullmatch(r"\.[A-Za-z]\w*", suffix)) and suffix.lower() not in SETTINGS
            and os.path.isfile(name) and b"\0" not in Path(name).read_bytes())


def checkout(repo, commit, folder):
    """A clean copy of one commit beside the story, so that a merged change can run while the viewer's branch stays as it is."""
    full = None if commit.startswith("-") else git(repo.root, "rev-parse", "--verify", commit+"^{commit}", check=False)
    if not full:
        raise ValueError(f"--commit: there is no branch or commit named {commit}")
    full = full.strip()
    place = folder/f"at-{full[:7]}"
    if not place.exists():
        # The copy borrows the objects of the repository and writes nothing into it.
        git(repo.root, "clone", "--quiet", "--shared", "--no-checkout", str(repo.root), str(place))
        git(place, "checkout", "--quiet", "--detach", full)
    if (git(place, "rev-parse", "HEAD", check=False) or "").strip() != full:
        raise ValueError(f"{place} is not a copy of {full[:7]}. Choose another work folder")
    return Repo(place)


def capture(out, command, probe=None, repo=None, commit=None):
    """Run a command and keep what it printed under each marker line."""
    repo = repo or Repo()
    if not command:
        raise ValueError("Say what to run after --, for example: capture run.json -- python3 probe.py")
    out = Path(out)
    if out.is_symlink() or out.exists() and not is_run(out):
        raise ValueError(f"{out} exists and is not a capture. Choose a new output filename")
    if not out.resolve().parent.is_dir():
        raise ValueError("Output folder does not exist")
    if probe is None:
        probe = next(filter(is_script, command), None)
    home = repo
    if commit:
        repo = checkout(repo, commit, out.resolve().parent)
        # The command runs inside the copy, so a script beside the story needs its full path.
        command = [str(Path(x).resolve()) if is_script(x) and not (repo.root/x).exists() else x for x in command]
    source = Path(probe).read_text(encoding="utf8", errors="replace") if probe else None
    before, shots = repo.dirty(), images(out.resolve().parent)
    # A file instead of a pipe, so a server that the probe leaves behind cannot hold this command open.
    with tempfile.TemporaryFile() as printed:
        code = subprocess.run(command, stdout=printed, cwd=repo.root if commit else None).returncode
        if code:
            raise ValueError(f"The command ended with exit code {code}. No capture was written")
        printed.seek(0)
        text = printed.read().decode("utf8", errors="replace").replace("\r\n", "\n")
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).expandtabs(4)
    states = {}
    for part in ("\n" + text).split("\n" + MARKER)[1:]:
        name, _, body = part.partition("\n")
        if name.strip() in states:
            raise ValueError(f"The run printed the state {name.strip()!r} twice. Give each state its own name")
        states[name.strip()] = tidy(body.rstrip(), repo, home)
        if not body.strip():
            raise ValueError(f"The state {name.strip()!r} is empty")
    if not states:
        raise ValueError(f"The run printed no states. Before each one print a line such as: {MARKER}Parse")
    after = repo.dirty()
    if after != before:
        print("Note: files in the repository changed during the run", file=sys.stderr)
    # The versions from before the run, so that an edit made meanwhile also counts as a change.
    record = dict(command=tidy(shlex.join(command), repo, home), exit=0, commit=repo.commit, dirty=before, after=after, states=states)
    # A screenshot that the run itself wrote is as much a captured value as a printed line.
    made = {name: hashlib.sha256((out.resolve().parent/name).read_bytes()).hexdigest()
            for name, state in images(out.resolve().parent).items() if shots.get(name) != state}
    if made:
        record["images"] = made
    if probe:
        record["probe"] = dict(name=Path(probe).name, text=tidy(source, repo, home))
        refuse_secrets(Path(probe).name, record["probe"]["text"])
    refuse_secrets("The command", record["command"])
    for name, body in states.items():
        refuse_secrets(f"State {name}", body)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    return record


def images(folder):
    """The screenshots beside a story, and when each was written."""
    return {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in folder.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg") and p.is_file()}


def is_run(path):
    """Only an earlier capture may be replaced."""
    try:
        return valid_run(json.loads(Path(path).read_text(encoding="utf8")))
    except (ValueError, OSError):
        return False


def valid_run(run):
    kinds = dict(states=dict, dirty=dict, after=(dict, type(None)), command=str, commit=(str, type(None)), probe=(dict, type(None)), images=(dict, type(None)))
    return (isinstance(run, dict) and {"states", "dirty", "command", "commit"} <= set(run)
            and all(isinstance(run.get(key), kind) for key, kind in kinds.items())
            and all(isinstance(x, str) for x in run["states"].values())
            and isinstance((run.get("probe") or {"text": ""}).get("text"), str))


def rel(path, repo):
    try:
        return Path(path).resolve().relative_to(repo.root.resolve()).as_posix()
    except ValueError:
        return None


def tidy(text, *repos):
    """Leave the machine's own folders out of what is shared."""
    roots = [(folder, ".") for repo in repos for folder in (str(repo.root.resolve()), str(repo.root))]
    for folder, name in [*roots, (str(Path.home().resolve()), "~"), (str(Path.home()), "~")]:
        if folder != "/":
            # A sibling such as /app-old keeps its name. A folder as short as /app must also start the path.
            start = r"(?<![\w.-])" if folder.count("/") == 1 else ""
            text = re.sub(start+re.escape(folder)+r"(?![\w-]|\.\w)", lambda _: name, text)
    return text


def stale(record, paths, repo):
    """Files that changed after the run was recorded."""
    found = []
    for path in sorted(paths):
        then = version(record, repo.real(path), repo)
        now = repo.digest(repo.real(path))
        if then != now:
            found.append(path)
    return found


def rerun(record, changed, repo):
    """What to do about a stale run."""
    names = ", ".join(changed)
    if repo.head and record["commit"] != repo.head:
        return (f"{names} is different in {repo.head[:7]}, which the story explains. The run used {(record['commit'] or 'no commit')[:7]}. "
                f"Capture again with --commit {repo.head[:7]} before the --")
    return f"{names} changed after the run was captured. Run again: {record['command']}"


def version(record, path, repo):
    """The digest a file had when the run was recorded."""
    if path in record["dirty"]:
        return record["dirty"][path]
    return (git(repo.root, "rev-parse", f"{record['commit']}:{path}", check=False) or "").strip()


def touched(record, repo):
    """Every file that differs from the end of the run, quoted or not."""
    # Compared with the end, because a probe may write a log or a local database itself.
    left = record["dirty"] if record.get("after") is None else record["after"]       # An empty list also is an answer.
    start, now = blobs(record["commit"], repo), blobs(repo.commit, repo)
    if start is None or now is None:
        return []
    known = set(start) | set(now)
    then, now = {**start, **left}, {**now, **repo.dirty()}
    # A story about two commits says nothing about files that are in neither.
    return sorted(p for p in set(then) | set(now) if then.get(p) != now.get(p) and (p in known or not repo.head))


def blobs(commit, repo):
    """The digest of every file in a commit, from one git process."""
    listed = git(repo.root, "ls-tree", "-r", "-z", commit, check=False) if commit else None
    if listed is None:
        return None
    return {path: about.split()[2] for about, path in (x.split("\t", 1) for x in listed.split("\0") if x)}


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
