"""Publish a tested build via a draft bound to a specific commit and SHA256SUMS."""

from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile
import zipfile

from release import check_version, package
from version import VERSION


def run(*argv):
    return subprocess.check_output(argv, text=True).strip()


def prepare(tested, out):
    # Only the source ZIP and release metadata may change after the lab tests.
    prefix = f"FreezeScope-{VERSION}"
    with zipfile.ZipFile(tested / f"{prefix}-source.zip") as src:
        for file in Path(".").glob("*.py"):
            if file.name.startswith("test_") or file.name in {
                "publish.py",
                "release.py",
            }:
                continue
            if src.read(f"{prefix}/{file.name}").replace(
                b"\r\n", b"\n"
            ) != file.read_bytes().replace(b"\r\n", b"\n"):
                raise ValueError(f"Retest the changed file: {file}")
    package(out)
    checks = {
        name: digest
        for digest, name in (
            line.split("  ", 1)
            for line in (tested / "SHA256SUMS").read_text().splitlines()
        )
    }
    for name in (
        f"{prefix}-win-x64.zip",
        f"freezescope_{VERSION}_all.deb",
        f"freezescope-{VERSION}-1-any.pkg.tar.xz",
    ):
        for root in (tested, out):
            if hashlib.sha256((root / name).read_bytes()).hexdigest() != checks[name]:
                raise ValueError(f"Package changed since testing: {name}")


def publish(tested):
    repo = "nikivle/freezescope"
    check_version(VERSION)
    if run("git", "branch", "--show-current") != "main" or run(
        "git", "status", "--porcelain"
    ):
        sys.exit("Commit the tested changes on a clean main first")
    if run("git", "remote", "get-url", "origin") not in (
        "https://github.com/nikivle/freezescope.git",
        "git@github.com:nikivle/freezescope.git",
    ):
        sys.exit("Unexpected origin")
    head = run("git", "rev-parse", "HEAD")
    remote = run("git", "ls-remote", "origin", "refs/heads/main").split()[0]
    subprocess.run(["git", "merge-base", "--is-ancestor", remote, head], check=True)
    if head == remote or not run(
        "git", "diff", "--name-only", remote, head, "--", "version.py"
    ):
        sys.exit("No version change to publish")
    tag = f"v{VERSION}"
    latest = run(
        "gh", "release", "view", "-R", repo, "--json", "tagName", "--jq", ".tagName"
    )
    if tuple(map(int, latest.removeprefix("v").split("."))) >= tuple(
        map(int, VERSION.split("."))
    ):
        sys.exit("Version must increase")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "files"
        prepare(tested, out)
        digest = hashlib.sha256((out / "SHA256SUMS").read_bytes()).hexdigest()
        files = [str(p) for p in out.iterdir() if p.name != "notes.md"]
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                "-R",
                repo,
                "--draft",
                "--target",
                "main",
                "--title",
                f"FreezeScope stage {head} {digest}",
                "--notes-file",
                str(out / "notes.md"),
                *files,
            ],
            check=True,
        )
        subprocess.run(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "credential.helper=!gh auth git-credential",
                "push",
                "origin",
                head + ":refs/heads/main",
            ],
            check=True,
        )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Use python publish.py PATH_TO_TESTED_RELEASE")
    publish(Path(sys.argv[1]))
