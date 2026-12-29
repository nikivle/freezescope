"""Build architecture-independent GTK packages without a privileged build host."""

from pathlib import Path
import io, tarfile
from version import VERSION


def archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz", format=tarfile.GNU_FORMAT) as t:
        directories = set()
        for name, data in files.items():
            for parent in reversed(Path(name).parents):
                if parent == Path(".") or parent in directories:
                    continue
                directories.add(parent)
                directory = tarfile.TarInfo(parent.as_posix())
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                t.addfile(directory)
            member = tarfile.TarInfo(name)
            member.mode = 0o755 if name.startswith("usr/bin/") else 0o644
            member.size = len(data)
            t.addfile(member, io.BytesIO(data))
    return buf.getvalue()


def build(folder):
    files = {
        "usr/lib/freezescope/" + s: Path(s).read_bytes().replace(b"\r\n", b"\n")
        for s in (
            "linux_ui.py",
            "flight.py",
            "linux_monitor.py",
            "guide.py",
            "incident.py",
            "report.py",
            "dumps.py",
            "version.py",
        )
    }
    files["usr/share/licenses/freezescope/LICENSE"] = Path("LICENSE").read_bytes()
    for name in ("PLATFORMS.md", "CHANGELOG.md"):
        files["usr/share/doc/freezescope/" + name] = Path(name).read_bytes()
    files["usr/bin/freezescope"] = (
        b'#!/bin/sh\nexec /usr/bin/python3 -IB "$(dirname "$(readlink -f "$0")")/../lib/freezescope/launcher.py" "$@"\n'
    )
    files["usr/lib/freezescope/launcher.py"] = (
        b"import sys, os\nsys.path.insert(0,os.path.dirname(os.path.realpath(__file__)))\nfrom linux_ui import main\nsys.exit(main())\n"
    )
    files[
        "usr/share/applications/io.github.nikivle.FreezeScope.desktop"
    ] = b"""[Desktop Entry]
Type=Application
Name=FreezeScope
Exec=freezescope
Icon=utilities-system-monitor
Terminal=false
Categories=System;Monitor;
"""
    size = sum(map(len, files.values()))
    deb = folder / f"freezescope_{VERSION}_all.deb"
    control = f"""Package: freezescope
Version: {VERSION}
Architecture: all
Maintainer: nikivle <nikivle@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: {(size+1023)//1024}
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, systemd
Suggests: systemd-coredump
Description: Local freeze diagnostics and recording viewer
"""
    with deb.open("wb") as out:
        out.write(b"!<arch>\n")
        for name, data in (
            ("debian-binary", b"2.0\n"),
            ("control.tar.xz", archive({"control": control.encode()})),
            ("data.tar.xz", archive(files)),
        ):
            out.write(
                f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}\x60\n".encode()
                + data
            )
            if len(data) % 2:
                out.write(b"\n")
    pkg = folder / f"freezescope-{VERSION}-1-any.pkg.tar.xz"
    info = f"""pkgname = freezescope
pkgbase = freezescope
pkgver = {VERSION}-1
pkgdesc = Local freeze diagnostics and recording viewer
size = {size}
arch = any
license = MIT
depend = python>=3.10
depend = python-gobject
depend = gtk3
depend = systemd
"""
    pkg.write_bytes(archive({".PKGINFO": info.encode(), **files}))
    with tarfile.open(pkg) as t:
        assert all(t.extractfile(name).read() == data for name, data in files.items())
    return deb, pkg


if __name__ == "__main__":
    target = Path("dist")
    target.mkdir(exist_ok=True)
    print(build(target))
