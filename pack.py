"""Build dist/explain.zip for apps that accept an uploaded skill, such as ChatGPT and claude.ai."""
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent


def pack(out=root/"dist/explain.zip"):
    skill = root/"skills/explain"
    out = Path(out)
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(skill.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and not path.name.startswith("."):
                archive.write(path, Path("explain")/path.relative_to(skill))
    return out


if __name__ == "__main__":
    print(pack())
