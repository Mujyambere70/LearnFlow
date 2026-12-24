"""Export reviewed, tracked sources only. Run at the release commit."""

from pathlib import Path, PurePosixPath
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def eligible(name):
    p = PurePosixPath(name.lower())
    if (
        not p.parts
        or p.is_absolute()
        or any(
            part.startswith(".env")
            or part
            in {
                "..",
                "instance",
                "__pycache__",
                "node_modules",
                ".venv",
                ".git",
                "output",
                "secrets",
                "credentials",
                "release-files",
                ".pytest_cache",
            }
            for part in p.parts
        )
    ):
        return False
    if re.search(
        r"\.(db|sqlite3?|pem|p12|key|pyc|log|bak|dump)([.-]|$)|credential|private_key|^id_rsa",
        p.name,
    ):
        return False
    if p.parts[:2] == ("docs", "v151"):
        return p.suffix in {".md", ".txt", ".py", ".dot"}
    if p.parts[0] == "docs":
        return p.suffix in {".md", ".txt"}
    return p.parts[0] in {
        "tools",
        "templates",
        "tests",
        "static",
        "translations",
        ".github",
    } or (
        len(p.parts) == 1
        and (
            p.suffix in {".py", ".md"}
            or name
            in {
                "Dockerfile",
                "requirements.txt",
                "requirements.lock",
                "fly.toml",
                ".dockerignore",
                ".gitignore",
                ".gitattributes",
                "study_words.json",
            }
        )
    )


def build(folder):
    folder.mkdir(exist_ok=True, parents=True)
    target = folder / "LearnFlow_v1.5.1_source.zip"
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=ROOT, text=True
    ).splitlines()
    paths = [name for name in names if eligible(name)]
    subprocess.run(
        [
            "git",
            "archive",
            "--prefix=learnflow/",
            "--format=zip",
            "-o",
            str(target.resolve()),
            "HEAD",
            "--",
            *paths,
        ],
        check=True,
        cwd=ROOT,
    )
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() or {
            i.filename[10:] for i in archive.infolist() if not i.is_dir()
        } != set(paths):
            raise ValueError("Unexpected archive contents")
    print(len(paths), "files verified")


if __name__ == "__main__":
    build(ROOT.parent / "output" / "v1.5.1")
