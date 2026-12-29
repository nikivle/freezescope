"""Windows x64 DXGI devices, PDH counters, KMT performance data and optional SMI."""

import ctypes as c, uuid, re, math, os, subprocess as sp, csv
from pathlib import Path
from collections import defaultdict

P = c.c_void_p
U = c.c_uint32
Q = c.c_uint64
vendors = {0x1002: "AMD", 0x8086: "Intel", 0x10DE: "NVIDIA"}


class Desc(c.Structure):
    _fields_ = [
        ("label", c.c_wchar * 128),
        ("vendor", U),
        ("device", U),
        ("sub", U),
        ("revision", U),
        ("dedicated", Q),
        ("system", Q),
        ("shared", Q),
        ("luid", Q),
        ("flags", U),
    ]


def method(obj, slot, *args):
    ptr = c.cast(obj, c.POINTER(c.POINTER(P)))[0][slot]
    return c.WINFUNCTYPE(c.c_long, P, *args)(ptr)


def enumerate_gpu():
    factory = P()
    iid = uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
    if c.windll.dxgi.CreateDXGIFactory1(iid, c.byref(factory)):
        return []
    result = []
    try:
        for n in range(32):
            a = P()
            if method(factory, 12, U, P)(factory, n, c.byref(a)):
                break
            try:
                d = Desc()
                if method(a, 10, P)(a, c.byref(d)) or d.flags & 2:
                    continue
                result.append(
                    dict(
                        name=d.label,
                        vendor=vendors.get(d.vendor, "DXGI"),
                        luid=f"{d.luid:016x}",
                        vram_mib=round(d.dedicated / 2**20),
                    )
                )
            finally:
                method(a, 2)(a)
    finally:
        method(factory, 2)(factory)
    return result


class Query(c.Structure):
    _fields_ = [("handle", U), ("kind", U), ("ptr", P), ("size", U)]


class Adapter(c.Structure):
    _fields_ = [
        ("index", U),
        ("memory", Q),
        ("max", Q),
        ("oc", Q),
        ("bw", Q),
        ("pcie", Q),
        ("fan", U),
        ("power", U),
        ("temp", U),
        ("state", c.c_ubyte),
    ]


class Node(c.Structure):
    _fields_ = [
        ("node", U),
        ("index", U),
        ("hz", Q),
        ("max", Q),
        ("oc", Q),
        ("mv", U),
        ("maxmv", U),
        ("ocmv", U),
        ("latency", Q),
    ]


def telemetry(luid):
    g = c.windll.gdi32
    o = (U * 3)(luid & 0xFFFFFFFF, luid >> 32, 0)
    if g.D3DKMTOpenAdapterFromLuid(o):
        return {}
    out = {}
    try:
        for kind, st in [(62, Adapter()), (61, Node())]:
            q = Query(o[2], kind, c.addressof(st), c.sizeof(st))
            if g.D3DKMTQueryAdapterInfo(c.byref(q)):
                continue
            if kind == 62:
                if 0 < st.temp <= 1500:
                    out["temperature.gpu"] = st.temp / 10
                if 0 < st.power < 5000:
                    out["power.percent"] = st.power / 10
                if 0 < st.fan < 30000:
                    out["fan.rpm"] = st.fan
                if 0 < st.memory < 100e9:
                    out["clocks.mem"] = round(st.memory / 1e6, 1)
            else:
                if 0 < st.hz < 30e9:
                    out["clocks.gr"] = round(st.hz / 1e6, 1)
                if 0 < st.mv < 3000:
                    out["voltage.mv"] = st.mv
    finally:
        g.D3DKMTCloseAdapter(c.byref(U(o[2])))
    return out


class Item(c.Structure):
    _fields_ = [("name", c.c_wchar_p), ("status", U), ("value", c.c_double)]


def counters(pdh, h):
    size = U()
    count = U()
    for _ in range(3):
        buf = (
            c.create_string_buffer(size.value)
            if 0 < size.value < 32 * 1024**2
            else None
        )
        if size.value and buf is None:
            return
        status = pdh.PdhGetFormattedCounterArrayW(
            h, 0x200, c.byref(size), c.byref(count), buf
        )
        if (status & 0xFFFFFFFF) == 0x800007D2:
            continue
        if status or buf is None:
            return
        for row in (Item * min(count.value, len(buf) // c.sizeof(Item))).from_buffer(
            buf
        ):
            if row.status in (0, 1) and math.isfinite(row.value):
                yield row.name, row.value
        return


def aggregate(devices, samples):
    engines = defaultdict(lambda: defaultdict(float))
    for key, entries in samples.items():
        for name, value in entries:
            m = re.search(r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)", name, re.I)
            if not m:
                continue
            luid = "".join(x.lower().zfill(8) for x in m.groups())
            if luid not in devices:
                continue
            d = devices[luid]
            if key == "engine":
                engines[luid][name.split("_eng_")[-1]] += max(0, value)
            else:
                d[key] = round(d.get(key, 0) + value / 2**20, 1)
    for luid, values in engines.items():
        devices[luid]["utilization.gpu"] = min(100, round(max(values.values()), 1))
        devices[luid]["engines"] = {
            k: round(v, 1) for k, v in values.items() if v >= 0.1
        }


def ordered(devices):
    if not devices:
        return {"adapters": []}

    def load(d):
        try:
            return float(d.get("utilization.gpu", -1))
        except (ValueError, TypeError):
            return -1

    primary = max(devices, key=load)
    return {**primary, "adapters": devices}


class Monitor:
    def __init__(self):
        self.devices = enumerate_gpu()
        self.pdh = c.windll.pdh
        self.h = {}
        self.query = P()
        if not self.pdh.PdhOpenQueryW(None, 0, c.byref(self.query)):
            for key, path in [
                ("engine", r"\GPU Engine(*)\Utilization Percentage"),
                ("memory.used", r"\GPU Adapter Memory(*)\Dedicated Usage"),
                ("shared.mib", r"\GPU Adapter Memory(*)\Shared Usage"),
            ]:
                h = P()
                if not self.pdh.PdhAddEnglishCounterW(self.query, path, 0, c.byref(h)):
                    self.h[key] = h
            self.pdh.PdhCollectQueryData(self.query)
        self.smi = Path(os.environ["SystemRoot"]) / "System32" / "nvidia-smi.exe"
        self.proc = None

    def sample(self):
        ds = {d["luid"]: dict(d) for d in self.devices}
        if self.h and not self.pdh.PdhCollectQueryData(self.query):
            aggregate(ds, {k: counters(self.pdh, h) for k, h in self.h.items()})
        for luid, d in ds.items():
            try:
                d.update(telemetry(int(luid, 16)))
            except (AttributeError, OSError):
                pass
        return ordered(list(ds.values()))


def preview():
    # A bounded one-shot query, independent of disk recording and the guard.
    import time

    m = Monitor()
    try:
        start = time.monotonic()
        fields = "name,power.draw,fan.speed,temperature.gpu,clocks.gr,clocks.mem,utilization.gpu,memory.used"
        nv = {}
        if m.smi.is_file() and any(d["vendor"] == "NVIDIA" for d in m.devices):
            try:
                result = sp.run(
                    [
                        str(m.smi),
                        "--query-gpu=" + fields,
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    creationflags=sp.CREATE_NO_WINDOW,
                    timeout=3,
                )
                for row in csv.reader(
                    result.stdout.decode(errors="replace").splitlines(),
                    skipinitialspace=True,
                ):
                    if len(row) == len(fields.split(",")):
                        nv.setdefault(row[0].strip().casefold(), []).append(
                            dict(zip(fields.split(","), row))
                        )
            except (OSError, sp.TimeoutExpired):
                pass
        time.sleep(max(0, 0.35 - time.monotonic() + start))
        cards = m.sample()["adapters"]
        for d in cards:
            info = nv.get(d["name"].strip().casefold(), [])
            if len(info) == 1 and d["vendor"] == "NVIDIA":
                for key, v in info[0].items():
                    if key != "name":
                        try:
                            d[key] = float(v)
                        except ValueError:
                            pass
        return cards
    finally:
        if m.query:
            m.pdh.PdhCloseQuery(m.query)
