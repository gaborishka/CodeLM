"""Copy the canonical Codex runtime to the two portable adapters."""
from pathlib import Path
import shutil

root = Path(__file__).parent
original = root / ".agents/skills/explain"
for subdir, hint in [
    (".claude/skills/explain", "Use $ARGUMENTS for the requested review scope or narration configuration."),
    ("gpt/explain", "Use a connected pull request or uploaded patch and return the HTML as a downloadable file."),
]:
    dest = root / subdir
    for name in ["assets/player.html", "scripts/render.py", "scripts/narration.py", "scripts/session.py", "agents/openai.yaml"]:
        shutil.copyfile(original/name, dest/name)
    text = (original/"SKILL.md").read_text(encoding="utf8")
    if subdir.startswith(".claude"):
        text = text.replace("name: explain\n", 'name: explain\nargument-hint: "[PR, base ref, or configure]"\n', 1)
    (dest/"SKILL.md").write_text(text.replace("# CodeLM\n", "# CodeLM\n\n"+hint+"\n",1),encoding="utf8")
