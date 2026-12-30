"""Count the tokens an agent spent on a walkthrough, from the log its own tool keeps on this computer.

Only numbers leave this file. In each turn of the chat, work counts from the first to the last call
that names the story or its folder. Of each reply only what is new counts: what the agent wrote, and
what it read since the reply before. The chat that is sent along with every reply, and the instructions
a helper starts with, are kept apart, because they depend on the chat and not on the page.
Without a log the page says that the tokens were not measured.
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
            # A finished background command reports in the same place as the user, but it continues the turn.
            if not row.get("isMeta") and not row.get("isCompactSummary") and not text.startswith("<task-notification>"):
                yield time, "turn", ""
            if SKILL.search(text):
                yield time, "skill", text       # The user's own words are no work on the story, even when they name its folder.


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


def turns(events, names, kinds=("call", "start"), whole=False):
    """Spans of time in which this log worked on the story: in each turn from the first to the last call that names it.

    The first span starts when the skill was read, because the code is read before the story is written.
    The last turn is still running while the page is made, so it has no end. A helper works on one thing: its span is whole.
    """
    spans, skill, named = [], None, []
    for time, kind, body in events:
        if kind == "turn":
            if named:
                spans.append((skill if skill and not spans else named[0], named[-1]))
            skill, named = None, []
        elif kind == "skill" or kind in kinds:
            skill = skill or (time if SKILL.search(body) else None)
            if kind != "skill" and names.search(body):
                named.append(time)
    if named:
        spans.append((skill if skill and not spans else named[0], "~"))
    return [("", spans[-1][1])] if whole and spans else spans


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


def steps(found):
    """Replies of one log in order: [first time, last time, written, fresh, again]. A reply is logged in several parts that repeat its numbers."""
    seen = {}
    for time, kind, body in found:
        if kind == "use":
            name, *numbers = body
            old = seen.get(name, [time, time, 0, 0, 0])
            seen[name] = [old[0], time, *(max(x, y) for x, y in zip(numbers, old[2:]))]
    return [step for step in seen.values() if step[3]+step[4]]       # An error message is logged as a reply without input.


def spent(story, root=None, env=os.environ):
    """Tokens spent on this story so far, or None when this tool keeps no log that can be read."""
    read, files = logs(env)
    names, total = called(story, root), None
    events = {path: sorted(read(path), key=lambda e: e[0]) for path in files}
    busy = {path: turns(found, names, whole=path != files[0]) for path, found in events.items()}
    # A chat that only handed the story to a helper did not make it.
    if any(busy[path] for path in files[1:]):
        busy[files[0]] = turns(events[files[0]], names, ("call",))
    for path, found in events.items():
        spans = busy[path]
        if path != files[0] and not spans and found:
            # A helper that read code for the story counts when the chat started it while working on the story.
            spans = [(a, b) for a, b in busy[files[0]] if a <= found[0][0] <= b]
        for a, b in spans:
            before = None
            for first, last, written, fresh, again in steps(found):
                if last < a or first > b:
                    continue
                # The first step of a span brings the chat as it was. After that, growth is what this work read.
                new = max(0, fresh+again-before) if before is not None else 0
                before = fresh+again+written
                total = total or dict(written=0, read=0, chat=0, again=0)
                for key, n in dict(written=written, read=new, chat=max(0, fresh-new), again=again).items():
                    total[key] += n
    return total


def short(n):
    """1234567 becomes 1.2M, the same way as in player.html."""
    return f"{n/1e6:.1f}M" if n >= 999500 else f"{n/1e3:.0f}k" if n >= 1000 else str(n)


def words(use):
    """The headline is the work on this page: what the agent wrote, and what it read for the first time."""
    if not use:
        return "tokens not measured"
    # Pages from before this rule also counted the chat around them.
    return f"{short(use['written']+use['read'])} tokens" + ("" if "chat" in use else " with the chat")
