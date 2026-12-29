"""Local flight recorder. Preserve incident reports separately from rotating logs."""

from contextlib import contextmanager
from datetime import datetime, timedelta
import os
import json
from pathlib import Path
import sqlite3
import threading
import time

import guide
import incident
import report

DAYS = (1, 3, 7, 14, 30, 60, 90)
MIB = (256, 512, 1024, 2048, 4096, 8192)
DEFAULT = (14, 1024)
MANUAL = "Моя отметка"
BREAK = "Обрыв записи"
REBOOT = "Обрыв перед перезагрузкой"
PAUSE = "Пауза в записи"
PRESSURE = "Высокая нагрузка"
HANG = "Нет отклика окна"
ERRORS = (OSError, sqlite3.Error, ValueError)
LIMIT = 100


def boot_id():
    if os.name == "nt":
        import ctypes

        tick = ctypes.windll.kernel32.GetTickCount64
        tick.restype = ctypes.c_ulonglong
        return str(round(time.time() - tick() / 1000))
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def rebooted(a, b):
    if not a or not b:
        return False
    if a.isdigit() and b.isdigit():
        return abs(int(a) - int(b)) > 15
    return a != b


@contextmanager
def db(root):
    con = sqlite3.connect(Path(root).parent / "episodes.db", timeout=2)
    try:
        with con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS cases(id INTEGER PRIMARY KEY AUTOINCREMENT, stamp TEXT, kind TEXT, pinned INTEGER, body TEXT, shared TEXT, due REAL, session TEXT)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS run(id INTEGER PRIMARY KEY, session TEXT, boot TEXT)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS limits(id INTEGER PRIMARY KEY, days INTEGER, mib INTEGER)"
            )
            yield con
    finally:
        con.close()


def limits(root, values=None):
    with db(root) as c:
        if values is not None:
            d, m = values
            if d not in DAYS or m not in MIB:
                raise ValueError("Недопустимый лимит")
            c.execute("REPLACE INTO limits VALUES(1,?,?)", (d, m))
        d, m = c.execute("SELECT days,mib FROM limits WHERE id=1").fetchone() or DEFAULT
        return (d, m) if d in DAYS and m in MIB else DEFAULT


def current_limits(root):
    try:
        return limits(root)
    except ERRORS:
        return DEFAULT


def retain(root):
    days, mib = current_limits(root)
    now = time.time()
    size = 0
    files = []
    for p in root.glob("FL-*_*.jsonl"):
        try:
            if p.is_file() and not p.is_symlink():
                st = p.stat()
                files.append((st.st_mtime, st.st_size, p))
        except FileNotFoundError:
            continue
    for t, n, p in sorted(files, reverse=True):
        size += n
        if now - t > 120 and (now - t > days * 86400 or size > mib * 2**20):
            p.unlink(missing_ok=True)


def timeline(info):
    center = info["center"]
    lines = [
        "ЛЕНТА СОБЫТИЙ   ·   от −60 до +20 с",
        "Пики за интервал. Указан крупнейший процесс среди попавших в замеры.",
    ]
    for start, end in [(-60, -30), (-30, -10), (-10, 0), (0, 10), (10, 20)]:

        def within(t):
            return start <= t < end or t == end == 20

        parts = []
        for k, u in [
            ("CPU", "%"),
            ("RAM", "%"),
            ("Commit", "%"),
            ("Диск", " мс"),
            ("GPU", "%"),
            ("DPC", "%"),
            ("Температура GPU", " °C"),
        ]:
            vals = [v for t, v in info["metrics"].get(k, []) if within(t)]
            if vals:
                parts.append(f"{k} {max(vals):.0f}{u}")
        for pos, name in [(1, "окно"), (2, "панель")]:
            n = sum(within(c[0]) and c[pos] == "timeout" for c in info["checks"])
            if n:
                parts.append(f"{name} без ответа ×{n}")
        for t, src, code in info["events"]:
            if within(t) and len(parts) < 12:
                parts.append(f"{src[:60]} #{code}")
        peaks = [
            (rss, name) for t, rss, name in info.get("memory_peaks", []) if within(t)
        ]
        if peaks:
            rss, name = max(peaks)
            parts.append(f"{name} {rss:.0f} МиБ")
        if not any(within(t) for t in info["pulse"]):
            parts.append("нет контрольных отметок")
        label = "До" if start < 0 else "После"
        if start == 0:
            label = "Момент"
        stamp = (center + timedelta(seconds=start)).strftime("%H:%M:%S")
        lines.append(
            f"{stamp}   {label}   {start:+}…{end:+} с   ·   "
            + ("   /   ".join(parts) if parts else "—")
        )
    return "\n".join(lines)


def render(info, kind):
    _, title, reasons, action = guide.describe(info)
    caution = ""
    if kind in (REBOOT, BREAK):
        caution = "Запись закончилась без отметки остановки. Возможны штатная перезагрузка, отключение питания или сбой сборщика. Это не доказывает зависание."
    elif kind == PAUSE:
        caution = "Пауза может означать сон компьютера или задержку сборщика."
    if not info["pulse"]:
        caution += " Нет контрольных отметок. Данных для надёжного вывода мало."
    return "\n\n".join(
        filter(
            None,
            [
                title,
                caution,
                "НАБЛЮДЕНИЯ\n" + "\n".join(reasons),
                "ЧТО ПРОВЕРИТЬ\n" + action,
                timeline(info),
                "ПОДРОБНОСТИ\n" + "\n".join(t for t, _ in incident.summary(info)),
            ],
        )
    )


def insert(c, session, stamp, kind, wait=22, pin=False):
    c.execute(
        "INSERT INTO cases(stamp,kind,pinned,due,session) VALUES(?,?,?,?,?)",
        (
            stamp.isoformat(timespec="seconds"),
            kind,
            int(pin),
            time.time() + wait,
            session,
        ),
    )


def pulse(root, session=""):
    files = list(root.glob("FL-" + session + "*_pulse.jsonl"))
    if not files:
        return None
    p = max(files, key=lambda x: x.stat().st_mtime_ns)
    with p.open("rb") as f:
        f.seek(max(0, p.stat().st_size - 2048))
        for line in reversed(f.readlines()):
            try:
                return p.name[3:18], datetime.fromisoformat(
                    json.loads(line)[0]
                ).replace(tzinfo=None)
            except (ValueError, TypeError, IndexError, KeyError):
                continue


def transition(root, session=None, boot=None, active=None):
    boot = boot if boot is not None else boot_id()
    with db(root) as c:
        c.execute("BEGIN IMMEDIATE")
        if active and active():
            return
        prev = c.execute("SELECT session,boot FROM run").fetchone()
        if prev:
            last = pulse(root, prev[0])
            if last:
                insert(c, *last, REBOOT if rebooted(prev[1], boot) else BREAK, 0)
            c.execute("DELETE FROM run")
        if session:
            c.execute("INSERT INTO run VALUES(1,?,?)", (session, boot))


def finish(root, session):
    with db(root) as c:
        c.execute("DELETE FROM run WHERE session=?", (session,))


def mark(root):
    if not (root.parent / "enabled").exists():
        raise ValueError("Сначала начните запись.")
    last = pulse(root)
    if not last or abs((datetime.now() - last[1]).total_seconds()) > 120:
        raise ValueError(
            "Нет свежих замеров. Начните запись и дождитесь первых данных."
        )
    with db(root) as c:
        insert(c, last[0], datetime.now(), MANUAL, pin=True)


def cases(root):
    with db(root) as c:
        return c.execute(
            "SELECT id,stamp,kind,pinned,body IS NULL FROM cases ORDER BY id DESC"
        ).fetchall()


def caption(row):
    _, stamp, kind, pinned, pending = row
    return (
        datetime.fromisoformat(stamp).strftime("%d.%m.%Y   %H:%M:%S")
        + "   ·   "
        + kind
        + ("   ·   закреплён" if pinned else "")
        + ("   ·   сбор…" if pending else "")
    )


def read(root, key):
    with db(root) as c:
        row = c.execute("SELECT body,shared FROM cases WHERE id=?", (key,)).fetchone()
        return (
            row
            if row and row[0]
            else (
                "Собираем контекст после события. Разбор появится примерно через 25 секунд.",
                None,
            )
        )


def pin(root, key, on):
    with db(root) as c:
        c.execute("UPDATE cases SET pinned=? WHERE id=?", (int(on), key))


def keep(root, info):
    with db(root) as c:
        c.execute(
            "INSERT INTO cases(stamp,kind,pinned,body,shared) VALUES(?,?,?,?,?)",
            (
                info["center"].isoformat(timespec="seconds"),
                "Сохранённый разбор",
                1,
                render(info, ""),
                incident.share(info),
            ),
        )


def process(root, force=False):
    with db(root) as c:
        todo = c.execute(
            "SELECT id,session,stamp,kind FROM cases WHERE body IS NULL AND (due<=? OR ?) ORDER BY id DESC",
            (time.time(), force),
        ).fetchall()
    if not todo:
        return
    groups = dict(report.index(root))
    for key, session, stamp, kind in todo:
        at = datetime.fromisoformat(stamp)
        name = f"FL-{session}-{at:%Y%m%d-%H}"
        try:
            info = incident.inspect(groups, name, at.minute * 60 + at.second)
            body = render(info, kind)
            shared = incident.share(info)
        except (ValueError, TypeError, IndexError, KeyError, OverflowError, OSError):
            body = "Не удалось прочитать замеры. Проверьте исходные журналы."
            shared = None
        with db(root) as c:
            c.execute(
                "UPDATE cases SET body=?,shared=? WHERE id=? AND body IS NULL",
                (body[:64000], shared, key),
            )
            c.execute(
                "DELETE FROM cases WHERE pinned=0 AND body IS NOT NULL AND id NOT IN (SELECT id FROM cases WHERE pinned=0 AND body IS NOT NULL ORDER BY id DESC LIMIT ?)",
                (LIMIT,),
            )


def recover(root, running):
    if not running():
        transition(root, active=running)
        process(root, True)
    else:
        process(root)


class Recorder:
    def __init__(self, root, session):
        self.root = root
        self.session = session
        self.last = None
        self.starts = {}
        self.seen = {}
        self.sent = {}
        self.lock = threading.Lock()
        self.worker = None
        self.poll = time.monotonic() + 5
        transition(root, session)
        self.background(True)

    def background(self, force=False):
        if self.worker and self.worker.is_alive():
            return

        def run():
            try:
                process(self.root, force)
            except ERRORS:
                pass

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def sample(self, channel, value, now):
        if channel not in ("system", "ui", "pulse"):
            return
        with self.lock:
            if channel == "pulse":
                if self.last and (now - self.last).total_seconds() > 5:
                    self.starts.clear()
                    self.save(PAUSE, self.last)
                self.last = now
                if time.monotonic() >= self.poll:
                    self.poll = time.monotonic() + 5
                    self.background()
                return
            if channel == "ui":
                bad = any(not ok and delay >= 600 for _, ok, delay in value.values())
                kind = HANG
            else:
                bad = (value.get("cpu") or 0) >= 95 or (
                    value.get("total")
                    and value.get("avail", value["total"]) <= value["total"] * 0.05
                )
                kind = PRESSURE
            if kind in self.seen and (now - self.seen[kind]).total_seconds() > 4:
                self.starts.pop(kind, None)
            self.seen[kind] = now
            if not bad:
                self.starts.pop(kind, None)
                return
            start = self.starts.setdefault(kind, now)
            if (now - start).total_seconds() >= (3 if kind == HANG else 8):
                self.save(kind, now)

    def save(self, kind, now):
        if (now - self.sent.get(kind, now - timedelta(hours=1))).total_seconds() < 300:
            return
        with db(self.root) as c:
            insert(c, self.session, now, kind)
        self.sent[kind] = now

    def close(self):
        finish(self.root, self.session)
        if self.worker:
            self.worker.join(0.5)
        process(self.root, True)


def notify(recorder, channel, data, stamp):
    if recorder:
        try:
            recorder.sample(channel, data, stamp)
        except ERRORS:
            pass


def start(root, session):
    try:
        return Recorder(root, session)
    except ERRORS:
        return None


def shutdown(recorder):
    if recorder:
        try:
            recorder.close()
        except ERRORS:
            pass


def unread(root):
    with db(root) as c:
        c.execute("CREATE TABLE IF NOT EXISTS opened(id INTEGER PRIMARY KEY)")
        return c.execute(
            "SELECT id FROM cases WHERE kind IN (?,?) AND id>COALESCE((SELECT MAX(id) FROM opened),0) ORDER BY id DESC LIMIT 1",
            (REBOOT, BREAK),
        ).fetchone()


def acknowledge(root, key):
    with db(root) as c:
        c.execute("CREATE TABLE IF NOT EXISTS opened(id INTEGER PRIMARY KEY)")
        c.execute("DELETE FROM opened WHERE id<=?", (key,))
        c.execute("INSERT OR IGNORE INTO opened VALUES(?)", (key,))


class Browser:
    def __init__(self, root, key=None):
        self.root = root
        self.key = key
        self.rows = None
        self.reload()

    def reload(self):
        updated = cases(self.root)
        if updated == self.rows:
            return False
        self.rows = updated
        self.labels = [caption(row) for row in self.rows]
        self.select(next((n for n, r in enumerate(self.rows) if r[0] == self.key), 0))
        return True

    def select(self, n):
        self.index = n
        if not self.rows:
            self.body = "Здесь появятся автоматические разборы и ваши отметки.\n\nВключите запись. После задержки нажмите «Отметить лаг» или Ctrl+Shift+F8. Закреплённые разборы остаются после очистки журналов."
            self.shared = self.key = None
            self.pinned = False
            return
        self.key, _, kind, self.pinned, pending = self.rows[n]
        self.body, self.shared = read(self.root, self.key)
        if not pending and kind in (BREAK, REBOOT):
            acknowledge(self.root, self.key)

    def toggle(self):
        if self.key:
            pin(self.root, self.key, not self.pinned)
            self.reload()
