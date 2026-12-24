"""Count the tokens an agent spent on a walkthrough, from the log its own tool keeps on this computer.

Only numbers leave this file. A turn counts when it touches the folder of the story, so other work
in the same chat stays out. Without a log the page says that the tokens were not measured.
"""
from pathlib import Path
import json
import os
import re
import tempfile

STARTS = ("Agent", "Task", "Workflow", "SendMessage")     # These tools hand work to a helper.
SKILL = re.compile(r"skills/explain/SKILL\.md|\"skill\": ?\"(?:codelm:)?explain\"|<command-name>/(?:codelm:)?explain<")


def rows(path):
    with open(path, encoding="utf8", errors="replace") as lines:
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue            # The last line may still be on its way to the disk.
            if isinstance(row, dict):
                yield row


def claude(path):
    """Events of one Claude Code log: (time, kind, text or usage)."""
    for row in rows(path):
        time, message = row.get("timestamp") or "", row.get("message")
        if not isinstance(message, dict) or not time:
            continue
        content = message.get("content")
        parts = content if isinstance(content, list) else [dict(type="text", text=content)]
        parts = [p for p in parts if isinstance(p, dict)]
        if row.get("type") == "assistant":
            for p in parts:
                if p.get("type") == "tool_use":
                    yield time, "start" if p.get("name") in STARTS else "call", json.dumps(p.get("input"), ensure_ascii=False)
            use = message.get("usage")
            if isinstance(use, dict):
                yield time, "use", (message.get("id") or row.get("uuid"), use.get("output_tokens") or 0,
                                    (use.get("input_tokens") or 0)+(use.get("cache_creation_input_tokens") or 0), use.get("cache_read_input_tokens") or 0)
        elif row.get("type") == "user" and not any(p.get("type") == "tool_result" for p in parts):
            text = " ".join(str(p.get("text")) for p in parts)
            if not row.get("isMeta") and not row.get("isCompactSummary"):
                yield time, "turn", ""
            if SKILL.search(text):
                yield time, "call", text


def codex(path):
    """Events of one Codex log, in the same form."""
    for n, row in enumerate(rows(path)):
        time, body = row.get("timestamp") or "", row.get("payload")
        if not isinstance(body, dict):
            continue
        kind = body.get("type")
        if kind in ("task_started", "user_message"):
            yield time, "turn", ""
        elif kind in ("function_call", "custom_tool_call", "local_shell_call"):
            yield time, "call", json.dumps([body.get("arguments"), body.get("input"), body.get("action")], ensure_ascii=False)
        elif kind == "token_count" and isinstance(body.get("info"), dict):
            use = body["info"].get("last_token_usage") or {}
            kept = use.get("cached_input_tokens") or 0
            yield time, "use", (json.dumps(body["info"].get("total_token_usage")) or n, use.get("output_tokens") or 0, (use.get("input_tokens") or 0)-kept, kept)


def logs(env):
    """The log of the running chat first, then those of its helpers."""
    session = env.get("CLAUDE_CODE_SESSION_ID") or ""
    if re.fullmatch(r"[\w-]{8,}", session):
        home = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home()/".claude")
        for main in home.glob(f"projects/*/{session}.jsonl"):
            helpers = sorted(main.with_suffix("").glob("subagents/**/agent-*.jsonl"))
            return claude, [main, *helpers]
    thread = env.get("CODEX_THREAD_ID") or ""
    if re.fullmatch(r"[\w-]{8,}", thread):
        home = Path(env.get("CODEX_HOME") or Path.home()/".codex")
        found = sorted(home.glob(f"sessions/*/*/*/rollout-*{thread}.jsonl"))
        if found:
            return codex, found[-1:]
    return None, []


def turns(events, names, kinds=("call", "start")):
    """Spans of time in which this log worked on the story.

    The first span starts when the skill was read, because the code may have been written in the same turn.
    """
    spans, start, skill, named = [], "", None, 0
    for time, kind, body in [*events, ("~", "turn", "")]:
        if kind == "turn":
            if named:
                spans.append((skill if skill and not spans else start, time))
            start, skill, named = time, None, 0
        elif kind in kinds:
            skill = skill or (time if SKILL.search(body) else None)
            named += bool(names.search(body))
    return spans


def called(story, root=None):
    """How a command may name the story or its folder."""
    story = Path(story).resolve()
    folder = story.parent
    shared = {Path.home(), Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve(), Path(folder.anchor)}
    if folder == root:
        names = {story.name}
    elif folder in shared or folder.parent in (Path.home(), Path(folder.anchor)):
        names = {str(story), str(story).removeprefix("/private")}       # Other stories may lie beside this one.
    else:
        names = {f"{folder.name}/{story.name}", str(folder), str(folder).removeprefix("/private"), "/".join(folder.parts[-2:])}
    # "refund" is not "refund-v2".
    return re.compile(r"(?<![\w-])(?:"+"|".join(map(re.escape, sorted(names)))+r")(?![\w-]|\.\w)")


def spent(story, root=None, env=os.environ):
    """Tokens spent on this story so far, or None when this tool keeps no log that can be read."""
    read, files = logs(env)
    names, seen = called(story, root), {}
    events = {path: sorted(read(path), key=lambda e: e[0]) for path in files}
    busy = {path: turns(found, names) for path, found in events.items()}
    # A chat that only handed the story to a helper did not make it.
    if any(busy[path] for path in files[1:]):
        busy[files[0]] = turns(events[files[0]], names, ("call",))
    for path, found in events.items():
        spans = busy[path]
        if path != files[0] and not spans and found:
            # A helper that read code for the story counts when the chat started it while working on the story.
            spans = [(a, b) for a, b in busy[files[0]] if a <= found[0][0] < b]
        for time, kind, body in found:
            if kind == "use" and any(a <= time < b for a, b in spans):
                name, *numbers = body       # One reply is logged in several parts that repeat its numbers.
                seen[name] = [max(x, y) for x, y in zip(numbers, seen.get(name, (0, 0, 0)))]
    if not seen:
        return None
    written, fresh, again = (sum(column) for column in zip(*seen.values()))
    return dict(written=written, read=fresh, again=again)


def short(n):
    """1234567 becomes 1.2M, the same way as in player.html."""
    return f"{n/1e6:.1f}M" if n >= 999500 else f"{n/1e3:.0f}k" if n >= 1000 else str(n)


def words(use):
    """New tokens are the headline. Re-reading a cached chat depends on its length, not on the page."""
    return f"{short(use['written']+use['read'])} tokens" if use else "tokens not measured"
