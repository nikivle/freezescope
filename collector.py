from core import *
import flight

recorder = None

mode = sys.argv[1]
if mode not in ("run", "collect") or not flag.exists():
    sys.exit()
if mode == "collect":
    name += "Collector"
mutex = k.CreateMutexW(None, False, name)
if not mutex or c.get_last_error() == 183:
    sys.exit()
session = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
stop = threading.Event()


def log(channel, data):
    stamp = dt.datetime.now().astimezone()
    path = root / (
        "FL-" + session + "-" + stamp.strftime("%Y%m%d-%H") + "_" + channel + ".jsonl"
    )
    line = (
        json.dumps(
            [stamp.isoformat(timespec="milliseconds"), data],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    with path.open("ab", buffering=0) as f:
        f.write(line.encode())
        os.fsync(f.fileno())
    flight.notify(recorder, channel, data, stamp)


def guard():
    import collections

    failures = collections.deque(maxlen=8)
    while flag.exists():
        try:
            if not root.is_dir() or shutil.disk_usage(root).free < 2**30:
                time.sleep(1)
                continue
            child = sp.Popen(cmd + ["collect"], creationflags=sp.CREATE_NO_WINDOW)
            begin = time.monotonic()
            reason = "exit"
            while child.poll() is None:
                if not flag.exists():
                    try:
                        child.wait(timeout=3)
                    except sp.TimeoutExpired:
                        child.kill()
                        child.wait()
                    return
                if (
                    time.monotonic() - begin > 40
                    and int(time.monotonic() - begin) % 5 == 0
                ):
                    last = max(
                        (f.stat().st_mtime for f in root.glob("FL-*_pulse.jsonl")),
                        default=0,
                    )
                    if time.time() - last > 35:
                        reason = "no pulse"
                        child.kill()
                        child.wait()
                        break
                time.sleep(1)
            if not flag.exists():
                return
            if time.monotonic() - begin > 300:
                failures.clear()
            code = child.returncode
        except Exception as e:
            reason = str(e)[:250]
            code = None
        failures.append(time.time())
        delay = min(120, 2 ** len(failures))
        try:
            log("guard", dict(reason=reason, exit_code=code, retry_seconds=delay))
        except OSError:
            pass
        for _ in range(delay):
            if not flag.exists():
                return
            time.sleep(1)


if mode == "run":
    guard()
    sys.exit()
# Keep all helpers inside a job owned only by this collector.
k.CreateJobObjectW.restype = c.c_void_p
job = c.c_void_p(k.CreateJobObjectW(None, None))
limits = c.create_string_buffer(144)
c.c_uint32.from_buffer(limits, 16).value = 0x2000
k.GetCurrentProcess.restype = c.c_void_p
if (
    not job
    or not k.SetInformationJobObject(job, 9, limits, 144)
    or not k.AssignProcessToJobObject(job, c.c_void_p(k.GetCurrentProcess()))
):
    log("error", ["job", c.get_last_error()])
k.SetErrorMode(0x8003)


def clean():
    try:
        flight.retain(root)
    except flight.ERRORS:
        pass


def shortcut():
    from ctypes import wintypes

    if not u.RegisterHotKey(None, 1, 0x4006, 0x77):
        log("error", ["Ctrl+Shift+F8", "Недоступно"])
        return
    msg = wintypes.MSG()
    try:
        while u.GetMessageW(c.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x312:
                try:
                    flight.mark(root)
                except flight.ERRORS:
                    pass
    finally:
        u.UnregisterHotKey(None, 1)


def loop(channel, period, fn):
    while not stop.is_set():
        start = time.monotonic()
        try:
            data = fn()
            if data is not None:
                log(channel, data)
        except Exception as e:
            try:
                log("error", [channel, str(e)[:300]])
            except Exception:
                pass
            stop.wait(10)
        stop.wait(max(0.1, period + start - time.monotonic()))


def worker(*args):
    threading.Thread(target=loop, args=args, daemon=True).start()


class Perf(c.Structure):
    _fields_ = (
        [("size", c.c_ulong)]
        + [
            (s, c.c_size_t)
            for s in "commit limit peak total avail cache kernel paged nonpaged page".split()
        ]
        + [(s, c.c_ulong) for s in ("handles", "procs", "threads")]
    )


import struct

k.GetTickCount64.restype = c.c_ulonglong


def boot():
    return time.time() - k.GetTickCount64() / 1000


def system():
    p = Perf()
    if not c.windll.psapi.GetPerformanceInfo(c.byref(p), c.sizeof(p)):
        raise c.WinError()
    a, b, d = c.c_uint64(), c.c_uint64(), c.c_uint64()
    if not k.GetSystemTimes(c.byref(a), c.byref(b), c.byref(d)):
        raise c.WinError()
    idle, total = a.value, b.value + d.value
    i, t = getattr(system, "last", (idle, total))
    system.last = idle, total
    cpu = round(100 * (1 - (idle - i) / (total - t)), 1) if total > t else None
    return dict(
        cpu=cpu,
        cpuTimes=dict(
            idle=idle / 1e7, user=d.value / 1e7, system=(b.value - idle) / 1e7
        ),
        **{s: getattr(p, s) for s, _ in p._fields_[1:]}
    )


k.CreateFileW.restype = c.c_void_p
drives = []
for number in range(64):
    if k.QueryDosDeviceW(
        "PhysicalDrive" + str(number), c.create_unicode_buffer(1024), 1024
    ):
        drives.append(number)


def disk():
    out = {}
    for n in drives:
        key = "PhysicalDrive" + str(n)
        h = k.CreateFileW("\\\\.\\" + key, 0, 3, None, 3, 0, None)
        if h == c.c_void_p(-1).value:
            continue
        try:
            data = c.create_string_buffer(128)
            size = c.c_ulong()
            if not k.DeviceIoControl(
                c.c_void_p(h), 0x70020, None, 0, data, len(data), c.byref(size), None
            ):
                continue
            rb, wb, rt, wt, it, rc, wc, q = struct.unpack_from("<5Q3I", data)
            out[key] = dict(
                read_bytes=rb,
                write_bytes=wb,
                read_count=rc,
                write_count=wc,
                read_time_ms=rt / 10000,
                write_time_ms=wt / 10000,
                queue=q,
            )
        finally:
            k.CloseHandle(c.c_void_p(h))
    if not out:
        raise OSError("Нет доступных счётчиков диска")
    return out


class Interface(c.Structure):
    _fields_ = [
        ("luid", c.c_uint64),
        ("idx", c.c_uint32),
        ("guid", c.c_byte * 16),
        ("alias", c.c_wchar * 257),
        ("desc", c.c_wchar * 257),
        ("addrlen", c.c_uint32),
        ("addresses", c.c_byte * 64),
        ("properties", c.c_uint32 * 7),
        ("flags", c.c_byte),
        ("state", c.c_uint32),
        ("admin", c.c_uint32),
        ("media", c.c_uint32),
        ("network", c.c_byte * 16),
        ("type", c.c_uint32),
        ("counters", c.c_uint64 * 20),
    ]


def net():
    table = c.c_void_p()
    ip = c.windll.iphlpapi
    err = ip.GetIfTable2(c.byref(table))
    if err:
        raise c.WinError(err)
    try:
        out = {}
        for i in range(c.c_uint32.from_address(table.value).value):
            row = Interface.from_address(table.value + 8 + i * c.sizeof(Interface))
            v = row.counters
            if not row.flags & 2 and (row.state == 1 or v[2] or v[11]):
                out[row.alias] = [
                    row.state == 1,
                    v[11],
                    v[2],
                    v[12] + v[13],
                    v[3] + v[4],
                    v[6],
                    v[15],
                    v[5],
                    v[14],
                ]
        return out
    finally:
        ip.FreeMibTable(table)


def snapshot():
    # SYSTEM_PROCESS_INFORMATION, Windows x64. Only read names within the returned buffer.
    size = 2**20
    while size <= 64 * 2**20:
        buf = c.create_string_buffer(size)
        used = c.c_ulong()
        status = c.windll.ntdll.NtQuerySystemInformation(5, buf, size, c.byref(used))
        if status == 0:
            break
        if status != -1073741820:
            raise OSError(status)
        size = max(2 * size, used.value + 65536)
    else:
        raise ValueError("process snapshot too large")
    off = 0
    while off + 256 <= used.value:
        step, threads = struct.unpack_from("<II", buf, off)
        born, user, kernel, n = struct.unpack_from("<QQQH", buf, off + 32)
        addr, pid = struct.unpack_from("<Q8xQ", buf, off + 64)
        start = addr - c.addressof(buf)
        if pid and 0 <= start <= used.value - n:
            exe = buf[start : start + n].decode("utf-16le", "replace")
            (rss,) = struct.unpack_from("<Q", buf, off + 144)
            rb, wb = struct.unpack_from("<QQ", buf, off + 232)
            yield pid, exe, born, (user + kernel) / 1e7, rss, rb, wb, threads
        if step < 256:
            break
        off += step


u.FindWindowW.restype = u.GetForegroundWindow.restype = c.c_void_p


def ui():
    result = {}
    for key, h in [
        ("taskbar", u.FindWindowW("Shell_TrayWnd", None)),
        ("foreground", u.GetForegroundWindow()),
    ]:
        if not h:
            continue
        pid = c.c_ulong()
        u.GetWindowThreadProcessId(c.c_void_p(h), c.byref(pid))
        t = time.monotonic()
        ok = u.SendMessageTimeoutW(c.c_void_p(h), 0, 0, 0, 2, 700, None)
        result[key] = [pid.value, bool(ok), round(1000 * (time.monotonic() - t))]
    return result


prev = {}


def proc():
    global prev
    new = {}
    rows = []
    for pid, exe, born, cpu, rss, rb, wb, threads in snapshot():
        x = (cpu, rb, wb)
        key = pid, born
        y = prev.get(key, x)
        new[key] = x
        rows.append(
            [pid, exe, round(cpu - y[0], 3), rss, rb - y[1], wb - y[2], threads]
        )
    prev = new
    return list(
        {
            r[0]: r
            for i in range(2, 7)
            for r in sorted(rows, key=lambda r: r[i] or 0, reverse=True)[:6]
        }.values()
    )


import gpu_win, dumps

gpu = None
smi_cache = {}
gpu_monitor = None


def graphics():
    global gpu_monitor
    if gpu_monitor is None:
        gpu_monitor = gpu_win.Monitor()
    sample = gpu_monitor.sample()
    nv = [d for d in sample["adapters"] if d["vendor"] == "NVIDIA"]
    cache = smi_cache
    for i, d in enumerate(nv):
        if i in cache and time.monotonic() - cache[i][0] < 7:
            info = cache[i][1]
            if (
                len(nv) == 1
                or info["name"].strip().lower() == d["name"].strip().lower()
            ):
                d.update(
                    {
                        k: v
                        for k, v in info.items()
                        if not v.startswith("[") and v != "N/A"
                    }
                )
    return gpu_win.ordered(sample["adapters"])


dump_cache = {}


def check_dumps():
    items, blocked = dumps.discover(dumps.folders())
    changes = []
    for path, meta in items:
        if dump_cache.get(path) == meta or not 4 <= time.time() - meta[0] <= 86400:
            continue
        result = dumps.summarize(path, meta[0])
        if result[2]:
            dump_cache[path] = meta
        if result[2] and abs(result[2].timestamp() - time.time()) < 86400:
            changes.append(list(result[0]))
    return changes or None


def smi():
    global gpu
    fields = "index,name,timestamp,temperature.gpu,power.draw,clocks.gr,clocks.mem,utilization.gpu,memory.used,fan.speed,pstate,pcie.link.gen.current,pcie.link.width.current"
    if gpu is None or gpu.poll() is not None:
        gpu = sp.Popen(
            [
                os.environ["SystemRoot"] + r"\System32\nvidia-smi.exe",
                "--query-gpu=" + fields,
                "--format=csv,noheader,nounits",
                "-l",
                "2",
            ],
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            creationflags=sp.CREATE_NO_WINDOW,
        )
    row = gpu.stdout.readline().decode(errors="replace").strip().split(", ")
    if stop.is_set():
        return
    if len(row) != 13:
        raise ValueError(str(row))
    smi_cache[int(row[0])] = time.monotonic(), dict(zip(fields.split(","), row))


def events():
    env = dict(os.environ, FL_PERIOD="86400" if not hasattr(events, "done") else "35")
    out = sp.run(
        [
            os.environ["SystemRoot"]
            + r"\System32\WindowsPowerShell\v1.0\powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            r"""
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$since=(Get-Date).AddSeconds(-[int]$env:FL_PERIOD)
foreach($channel in 'System','Application','Microsoft-Windows-Kernel-PnP/Configuration','Microsoft-Windows-WLAN-AutoConfig/Operational','Microsoft-Windows-Storage-Storport/Operational','Microsoft-Windows-Ntfs/Operational'){
Get-WinEvent -FilterHashtable @{LogName=$channel;StartTime=$since} -MaxEvents 2000 -ErrorAction SilentlyContinue | Where-Object {($_.Level -in 1,2,3) -or ($_.ProviderName -match 'Windows Error Reporting|nvlddmkm|WHEA|Storport|^disk$|Kernel-Power|WLAN-AutoConfig|Kernel-PnP|^Display$')} | Select-Object -First 150 | ForEach-Object {
$m=[string]$_.Message
@($channel,$_.RecordId,$_.TimeCreated.ToString('o'),$_.ProviderName,$_.Id,$m.Substring(0,[Math]::Min(1200,$m.Length))) | ConvertTo-Json -Compress
}}
exit 0
""",
        ],
        env=env,
        stdout=sp.PIPE,
        stderr=sp.PIPE,
        creationflags=sp.CREATE_NO_WINDOW,
        timeout=25,
    )
    if out.returncode:
        raise ValueError(out.stderr[:180])
    events.done = True
    return [
        json.loads(s) for s in out.stdout.decode("utf-8-sig").splitlines() if s.strip()
    ]


watch = {}


def track():
    global watch
    now = {
        pid: exe
        for pid, exe, *_ in snapshot()
        if exe.lower()
        in (
            "tsc.exe",
            "node.exe",
            "explorer.exe",
            "dwm.exe",
            "msmpeng.exe",
            "chrome.exe",
            "firefox.exe",
            "msedge.exe",
        )
    }
    if watch != now:
        changes = {
            "seen": {pid: v for pid, v in now.items() if pid not in watch},
            "gone": list(watch.keys() - now.keys()),
        }
        watch = now
        return changes


class Counter(c.Structure):
    _fields_ = [("status", c.c_uint32), ("val", c.c_double)]


pdh = c.windll.pdh
query = c.c_void_p()
handles = {}


def perf():
    if not query.value:
        if pdh.PdhOpenQueryW(None, 0, c.byref(query)):
            raise ValueError("PDH")
        for obj, items in [
            ("Memory", ["Pages Input/sec", "Pages Output/sec"]),
            ("Processor(_Total)", ["% DPC Time", "% Interrupt Time"]),
            (
                "System",
                ["Processor Queue Length", "Context Switches/sec", "System Calls/sec"],
            ),
            ("Processor(_Total)", ["Interrupts/sec"]),
        ]:
            for item in items:
                path = "\\" + obj + "\\" + item
                handle = c.c_void_p()
                if not pdh.PdhAddEnglishCounterW(query, path, 0, c.byref(handle)):
                    handles[path] = handle
    if pdh.PdhCollectQueryData(query):
        raise ValueError("PDH sample")
    data = {}
    for path, h in handles.items():
        value = Counter()
        if not pdh.PdhGetFormattedCounterValue(
            h, 0x200, None, c.byref(value)
        ) and value.status in (0, 1):
            data[path] = round(value.val, 6)
    return data


for i in range(90):
    if root.is_dir():
        break
    time.sleep(1)
recorder = flight.start(root, session)
threading.Thread(target=shortcut, daemon=True).start()
clean()
if (Path(os.environ["SystemRoot"]) / "System32" / "nvidia-smi.exe").is_file():
    worker("smi", 0.1, smi)
log("session", dict(boot=boot(), pid=os.getpid(), state="start"))
for args in [
    ("gpu", 2, graphics),
    ("dumps", 60, check_dumps),
    ("perf", 2, perf),
    ("track", 1, track),
    ("system", 2, system),
    ("disk", 2, disk),
    ("ui", 2, ui),
    ("net", 5, net),
    ("process", 5, proc),
    ("events", 30, events),
    ("cleanup", 180, clean),
]:
    worker(*args)
try:
    while flag.exists() and shutil.disk_usage(root).free > 2**30:
        log("pulse", time.monotonic())
        time.sleep(1)
finally:
    stop.set()
    if gpu and gpu.poll() is None:
        gpu.terminate()
    log("session", dict(state="stop"))
    flight.shutdown(recorder)
