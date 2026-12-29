import sys, os, time, json, threading, ctypes as c, subprocess as sp, winreg, shutil, datetime as dt, traceback
from pathlib import Path

home = Path(os.environ["LOCALAPPDATA"]) / "FreezeScope"
home.mkdir(exist_ok=True)
root = home / "Logs"
root.mkdir(exist_ok=True)
flag = home / "enabled"
runkey = r"Software\Microsoft\Windows\CurrentVersion\Run"
cmd = (
    [sys.executable]
    if getattr(sys, "frozen", False)
    else [
        str(Path(sys.executable).with_name("pythonw.exe")),
        str(Path(__file__).with_name("app.py")),
    ]
)
k = c.WinDLL("kernel32", use_last_error=True)
u = c.windll.user32
k.CreateMutexW.restype = c.c_void_p
k.OpenMutexW.restype = c.c_void_p
name = "Local\\FreezeScope_1"


def running():
    h = k.OpenMutexW(0x100000, False, name)
    if h:
        k.CloseHandle(c.c_void_p(h))
    return bool(h)


def last(channel):
    return max(
        root.glob("FL-*_" + channel + ".jsonl"),
        key=lambda p: p.stat().st_mtime,
        default=None,
    )


def latest(channel):
    try:
        path = last(channel)
        if path:
            with path.open("rb") as f:
                f.seek(max(0, path.stat().st_size - 65536))
                return json.loads(f.readlines()[-1])
    except (OSError, IndexError, ValueError):
        pass


def active():
    p = last("pulse")
    return bool(
        running() and flag.exists() and p and time.time() - p.stat().st_mtime < 10
    )


def auto(value=None):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, runkey) as key:
        if value is not None:
            if value:
                winreg.SetValueEx(
                    key,
                    "FreezeScope",
                    0,
                    winreg.REG_SZ,
                    sp.list2cmdline(cmd + ["resume"]),
                )
            else:
                try:
                    winreg.DeleteValue(key, "FreezeScope")
                except FileNotFoundError:
                    pass
        try:
            return winreg.QueryValueEx(key, "FreezeScope")[0] == sp.list2cmdline(
                cmd + ["resume"]
            )
        except FileNotFoundError:
            return False


def toggle():
    if running() or flag.exists():
        flag.unlink(missing_ok=True)
        auto(False)
        return
    if shutil.disk_usage(root).free < 2**31:
        raise OSError("Для старта освободите 2 ГиБ на диске с журналами.")
    flag.touch()
    try:
        sp.Popen(cmd + ["run"], creationflags=sp.CREATE_NO_WINDOW)
    except Exception:
        flag.unlink(missing_ok=True)
        raise
