"""Unprivileged Linux sampling. The on-disk format is shared with Windows."""

import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

home = (
    Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    / "freezescope"
)
logs = home / "Logs"
config = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "freezescope"
)
enabled = home / "enabled"
unit = config.parent / "systemd/user/default.target.wants/freezescope.service"
service = unit.parent.parent / unit.name
script = Path(__file__).resolve()
lockfile = home / "collector.lock"


def setup():
    for path in (home, logs, config):
        path.mkdir(parents=True, exist_ok=True, mode=0o700)


def running():
    with lockfile.open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def autorun(on):
    if on:
        service.parent.mkdir(parents=True, exist_ok=True)
        unit.parent.mkdir(parents=True, exist_ok=True)
        if service.is_symlink() or (
            service.exists() and not service.read_text().startswith("# FreezeScope\n")
        ):
            raise OSError("Файл службы уже занят")
        service.write_text(
            '# FreezeScope\n[Unit]\nDescription=FreezeScope collector\n[Service]\nExecStart=/usr/bin/python3 -B "'
            + str(script).replace("%", "%%").replace('"', '\\"')
            + '"\n[Install]\nWantedBy=default.target\n'
        )
        if not unit.is_symlink():
            unit.symlink_to(service)
        elif unit.readlink() != service:
            raise OSError("Ссылка автозапуска уже занята")
    else:
        if unit.is_symlink() and unit.readlink() == service:
            unit.unlink()
        if (
            not service.is_symlink()
            and service.exists()
            and service.read_text().startswith("# FreezeScope\n")
        ):
            service.unlink()
    subprocess.run(["systemctl", "--user", "daemon-reload"], timeout=8, check=True)


def toggle():
    if enabled.exists() or running():
        enabled.unlink(missing_ok=True)
        if unit.is_symlink():
            autorun(False)
        return
    if shutil.disk_usage(logs).free < 2**31:
        raise OSError("Нужно 2 ГиБ свободного места")
    enabled.touch()
    try:
        subprocess.Popen(
            [sys.executable, "-B", str(script)],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        enabled.unlink(missing_ok=True)
        raise


def read_cpu():
    parts = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(parts), sum(parts[3:5])


def system(prev, cur):
    mem = {
        line.split(":")[0]: int(line.split()[1]) * 1024
        for line in Path("/proc/meminfo").read_text().splitlines()
    }
    pct = 100 * (1 - (cur[1] - prev[1]) / max(1, cur[0] - prev[0]))
    return dict(
        cpu=round(max(0, min(100, pct)), 1),
        total=mem["MemTotal"],
        avail=mem["MemAvailable"],
    )


def processes(prev, delta):
    result = []
    now = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if p.stat().st_uid != os.getuid():
                continue
            line = (p / "stat").read_text(errors="replace")
            fields = line.rsplit(")", 1)[1].split()
            pid = int(p.name)
            key = pid, fields[19]
            ticks = int(fields[11]) + int(fields[12])
            now[key] = ticks
            cpu = max(0, ticks - prev.get(key, ticks)) * 100 / max(1, delta)
            result.append(
                [
                    pid,
                    line[line.find("(") + 1 : line.rfind(")")],
                    round(cpu, 2),
                    int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
                ]
            )
        except (OSError, IndexError, ValueError):
            continue
    return now, sorted(result, key=lambda r: (r[2], r[3]), reverse=True)[:30]


def gpus():
    cards = []
    for device in Path("/sys/class/drm").glob("card[0-9]*/device"):
        if not device.parent.name[4:].isdigit():
            continue
        try:
            vendor = (device / "vendor").read_text().strip()
        except OSError:
            continue
        name = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel"}.get(
            vendor, vendor
        )
        card = {"vendor": name, "name": name + " " + device.parent.name}
        for key, path, scale in (
            ("utilization.gpu", "gpu_busy_percent", 1),
            ("temperature.gpu", "hwmon/hwmon*/temp1_input", 1000),
            ("memory.used", "mem_info_vram_used", 2**20),
            ("vram_mib", "mem_info_vram_total", 2**20),
        ):
            try:
                card[key] = round(int(next(device.glob(path)).read_text()) / scale, 1)
            except (StopIteration, OSError, ValueError):
                pass
        cards.append(card)
    return cards


def retain():
    size = 0
    snapshots = []
    for path in logs.glob("FL-*_*.jsonl"):
        try:
            if path.is_file() and not path.is_symlink():
                snapshots.append((path, path.stat()))
        except FileNotFoundError:
            continue
    for p, stat in sorted(snapshots, key=lambda pair: pair[1].st_mtime, reverse=True):
        size += stat.st_size
        if time.time() - stat.st_mtime > 14 * 86400 or size > 2**30:
            p.unlink(missing_ok=True)


def collect():
    setup()
    with lockfile.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        prev = read_cpu()
        proc = {}
        proc_ticks = prev[0]
        session = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        n = 0
        while enabled.exists():
            if n % 60 == 0:
                retain()
            if shutil.disk_usage(logs).free < 2**30:
                enabled.unlink(missing_ok=True)
                return
            stamp = dt.datetime.now().astimezone()

            def record(channel, row):
                path = logs / f"FL-{session}-{stamp:%Y%m%d-%H}_{channel}.jsonl"
                with path.open("a", encoding="utf-8") as out:
                    out.write(
                        json.dumps([stamp.isoformat(timespec="milliseconds"), row])
                        + "\n"
                    )
                    if channel == "pulse":
                        out.flush()
                        os.fsync(out.fileno())

            record("pulse", 1)
            cur = read_cpu()
            if n:
                record("system", system(prev, cur))
            prev = cur
            if n % 5 == 0:
                proc, rows = processes(proc, cur[0] - proc_ticks)
                proc_ticks = cur[0]
                record("process", rows)
                record("gpu", dict(adapters=gpus()))
                record("diskspace", list(shutil.disk_usage(logs)))
                try:
                    network = (
                        Path("/proc/net/dev")
                        .read_text(errors="replace")
                        .splitlines()[2:]
                    )
                except OSError as exc:
                    record("error", str(exc))
                else:
                    record("network", network)
            n += 1
            time.sleep(1)


if __name__ == "__main__":
    collect()
