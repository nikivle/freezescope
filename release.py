"""Prepare the same four release assets locally and on Windows runners."""

import hashlib
import os
from pathlib import Path
import re
import ast
import shutil
import subprocess
import sys
import zipfile

from version import VERSION


def check_version(version, tag=None):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Expected a stable version X.Y.Z")
    if tag is not None and tag != "v" + version:
        raise ValueError(f"Tag {tag!r} does not match v{version}")


def should_publish(event, ref, before):
    if event != "push" or ref != "refs/heads/main":
        return False
    if not before or not re.fullmatch(r"[0-9a-f]{40}", before) or not before.strip("0"):
        raise ValueError("Missing base commit")
    source = subprocess.check_output(["git", "show", before + ":version.py"], text=True)
    old = next(
        ast.literal_eval(node.value)
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets)
    )
    check_version(old)
    if old == VERSION:
        return False
    if tuple(map(int, old.split("."))) > tuple(map(int, VERSION.split("."))):
        raise ValueError("Version must increase")
    return True


def check_zip(path, required):
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() or not required.issubset(archive.namelist()):
            raise ValueError(f"Incomplete archive: {path}")
        for member in archive.namelist():
            if member.lower().endswith(
                (
                    ".dmp",
                    ".jsonl",
                    ".log",
                    "/archive.txt",
                    "/debugger.json",
                    "/dump-folders.txt",
                    "/.env",
                )
            ):
                raise ValueError(f"Unexpected local data: {member}")


def package(destination="release-files"):
    folder = Path(destination)
    folder.mkdir(exist_ok=False)
    prefix = f"FreezeScope-{VERSION}"
    win = folder / f"{prefix}-win-x64.zip"
    source = folder / f"{prefix}-source.zip"
    shutil.copyfile(Path.cwd().parent / "FreezeScope-build" / win.name, win)
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            f"--prefix={prefix}/",
            "-o",
            str(source),
            "HEAD",
        ],
        check=True,
    )
    check_zip(
        win,
        {
            "FreezeScope/FreezeScope.exe",
            "FreezeScope/LICENSE",
            "FreezeScope/README.ru.md",
        },
    )
    check_zip(
        source,
        {
            f"{prefix}/{name}"
            for name in ("LICENSE", "version.py", "app.py", "build.ps1")
        },
    )
    shutil.copyfile("LICENSE", folder / "LICENSE")
    from linux_package import build

    deb, pkg = build(folder)
    for doc in ("PLATFORMS.md", "CHANGELOG.md"):
        shutil.copyfile(doc, folder / doc)
    with (folder / "SHA256SUMS.txt").open("w", encoding="ascii", newline="\n") as sums:
        for path in (
            win,
            source,
            deb,
            pkg,
            folder / "PLATFORMS.md",
            folder / "CHANGELOG.md",
            folder / "LICENSE",
        ):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            sums.write(f"{digest}  {path.name}\n")
    shutil.copyfile(folder / "SHA256SUMS.txt", folder / "SHA256SUMS")
    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    changes = (
        changelog.split(f"## [{VERSION}]", 1)[1]
        .split("\n", 1)[1]
        .split("\n## ", 1)[0]
        .strip()
    )
    if not changes:
        raise ValueError("Missing release notes")
    url = f"https://github.com/nikivle/freezescope/releases/download/v{VERSION}/{win.name}"
    notes = f"""**[Скачать для Windows 10 и 11 x64]({url})** · [Инструкция](https://github.com/nikivle/freezescope/blob/v{VERSION}/README.ru.md)

Распакуйте весь ZIP и запустите FreezeScope.exe. Закрытие окна оставляет запись включённой. Для завершения нажмите «Остановить». Программа без цифровой подписи. Проверьте SHA-256 архива.

Linux GTK 3 · Debian/Ubuntu {deb.name} · CachyOS {pkg.name}. См. PLATFORMS.md.\n\n### Changes

{changes}

[Download Windows x64]({url}). Extract the entire ZIP and run FreezeScope.exe. Russian interface. Unsigned build. Check SHA256SUMS.txt before use.
"""
    (folder / "notes.md").write_text(notes, encoding="utf-8")


if __name__ == "__main__":
    tag = (
        os.getenv("GITHUB_REF_NAME") if os.getenv("GITHUB_REF_TYPE") == "tag" else None
    )
    check_version(VERSION, tag)
    if sys.argv[1:] == ["check"]:
        if "GITHUB_OUTPUT" in os.environ:
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                publish = should_publish(
                    os.getenv("GITHUB_EVENT_NAME"),
                    os.getenv("GITHUB_REF"),
                    os.getenv("PUSH_BASE"),
                )
                print(f"publish={str(publish).lower()}", file=output)
                print(f"version={VERSION}", file=output)
        print(f"Version {VERSION} verified")
    elif sys.argv[1:] == ["package"]:
        package()
    else:
        sys.exit("Use check or package")
