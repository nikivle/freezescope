"""Local analysis of hourly JSONL segments. Never executes imported data."""

import datetime as dt, json, re
from collections import defaultdict, Counter
from pathlib import Path

channels = dict(
    ui="Отклик окон",
    process="Процессы",
    system="CPU и память",
    disk="Диски",
    gpu="Видеокарта",
    dumps="Дампы",
    net="Сеть",
    perf="Счётчики Windows",
    events="События Windows",
    pulse="Контроль записи",
    track="Запуски",
    guard="Восстановление",
    session="Сеанс",
    error="Ошибки сбора",
)


def index(folder):
    groups = defaultdict(dict)
    for p in Path(folder).glob("FL-*.jsonl"):
        m = re.fullmatch(r"(FL-\d{8}-\d{6}-\d{8}-\d\d)_([a-z]+)\.jsonl", p.name)
        if m and p.is_file():
            try:
                dt.datetime.strptime(m[1][3:18], "%Y%m%d-%H%M%S")
                dt.datetime.strptime(m[1][-11:], "%Y%m%d-%H")
            except ValueError:
                continue
            groups[m[1]][m[2]] = p
    return sorted(
        groups.items(), key=lambda item: (item[0][-11:], item[0]), reverse=True
    )


def title(key):
    return f"{key[25:27]}.{key[23:25]}.{key[19:23]}   /   {key[-2:]}:00"


def rows(path, errors=None):
    if not path:
        return
    try:
        stream = path.open("rb")
    except OSError:
        if errors is None:
            raise
        errors.append(path.name)
        return
    with stream as f:
        for line in f:
            try:
                item = json.loads(line)
                if not isinstance(item, list):
                    raise ValueError("Expected a sample")
                t, x = item
                stamp = dt.datetime.fromisoformat(t)
                yield stamp.hour * 3600 + stamp.minute * 60 + stamp.second + stamp.microsecond / 1e6, x
            except (ValueError, TypeError, OverflowError, RecursionError):
                if errors is not None:
                    errors.append(path.name)


def clock(t):
    return "%02d:%02d:%02d" % (t // 3600, t // 60 % 60, t % 60)


def groups(points, gap):
    batch = []
    for t in points:
        if batch and t - batch[-1] > gap:
            yield batch
            batch = []
        batch.append(t)
    if batch:
        yield batch


def valid_sample(channel, value):
    """Check fields used in arithmetic and tuple unpacking before analysis."""

    def numeric(v):
        return type(v) in (float, int) and -1e100 < v < 1e100

    def items(n):
        return isinstance(value, list) and all(
            isinstance(row, list) and len(row) == n for row in value
        )

    if channel == "process":
        return isinstance(value, list) and all(
            isinstance(r, list)
            and len(r) >= 4
            and isinstance(r[0], int)
            and isinstance(r[1], str)
            and numeric(r[2])
            and numeric(r[3])
            for r in value
        )
    if channel == "events":
        return items(6) and all(
            isinstance(r[0], str)
            and isinstance(r[1], (int, str))
            and all(isinstance(r[i], str) for i in (2, 3, 5))
            for r in value
        )
    if channel == "dumps":
        return items(4)
    if channel not in ("system", "gpu", "disk", "ui", "perf"):
        return True
    if not isinstance(value, dict):
        return False
    if channel == "system":
        return (value.get("cpu") is None or numeric(value["cpu"])) and all(
            not value.get(k)
            or (numeric(value[k]) and value[k] >= 1 and numeric(value.get(part)))
            for k, part in (("total", "avail"), ("limit", "commit"))
        )
    if channel == "ui":
        return all(
            isinstance(r, list)
            and len(r) == 3
            and isinstance(r[0], int)
            and numeric(r[2])
            for r in value.values()
        )
    if channel == "gpu":
        adapters = value.get("adapters", [value])
        return isinstance(adapters, list) and all(isinstance(a, dict) for a in adapters)
    if channel == "disk":
        return all(
            isinstance(d, dict)
            and all(
                op + "_time_ms" not in d
                or (numeric(d[op + "_time_ms"]) and numeric(d.get(op + "_count")))
                for op in ("read", "write")
            )
            for d in value.values()
        )
    return all(
        numeric(v) and ("Avg. Disk sec/" not in k or chr(92) in k)
        for k, v in value.items()
    )


def analyze(files):
    issues = []
    corrupt = []
    curves = defaultdict(list)
    names = {}
    procs = defaultdict(list)

    def read(k):
        path = files.get(k)
        for t, value in rows(path, corrupt):
            if valid_sample(k, value):
                yield t, value
            else:
                corrupt.append(path.name)

    def add(level, t, name, why, tip):
        issues.append((level, clock(t), name, why, tip))

    prev = None
    for t, v in read("pulse"):
        if prev is not None and t - prev > 5:
            add(
                2,
                prev,
                "Пауза записи",
                f"{t-prev:.0f} с без отметок. Возможен сон ПК или сбой сборщика.",
                "Сверьте с выходом из сна и журналом восстановления.",
            )
        prev = t
    for t, rs in read("process"):
        for pid, n, cpu, rss, *_ in rs:
            names[pid] = n
            procs[pid, n].append((t, rss / 2**30, cpu))
    for (pid, n), v in procs.items():
        if len(v) < 4:
            continue
        peak = max(v, key=lambda r: r[1])
        low = min((r for r in v if r[0] <= peak[0]), key=lambda r: r[1])
        if peak[1] - low[1] >= 2:
            add(
                1,
                peak[0],
                f"Рост памяти · {n}  /  PID {pid}",
                f"{low[1]:.2f} → {peak[1]:.2f} ГиБ с {clock(low[0])}. Рабочий набор вырос, утечка не доказана.",
                "Сравните повторный запуск без расширений и фоновых задач. Проверьте, возвращается ли память после закрытия нагрузки.",
            )
    bad = defaultdict(list)
    denied = defaultdict(list)
    for t, d in read("ui"):
        for key, (pid, ok, delay) in d.items():
            if not ok:
                (bad if delay >= 600 else denied)[key, pid].append(t)
    for (key, pid), times in denied.items():
        if len(times) >= 3:
            add(
                2,
                times[0],
                f"Отклик недоступен · PID {pid}",
                f"{len(times)} быстрых отказов до истечения тайм-аута. Зависание не подтверждено.",
                "Возможны ограничения доступа или закрытие окна. Проверьте, совпадает ли время с наблюдаемым зависанием.",
            )
    for (key, pid), times in bad.items():
        for g in groups(times, 4.5):
            if len(g) < 2:
                continue
            label = (
                "Панель задач" if key == "taskbar" else names.get(pid, "Активное окно")
            )
            other = any(
                g[0] - 2 <= t <= g[-1] + 2
                for (k, _), a in bad.items()
                if k != key
                for t in a
            )
            why = f"{len(g)} проверок без ответа, до {clock(g[-1])} (≈{g[-1]-g[0]+2:.0f} с). "
            if not other and key == "foreground":
                why += "В это время нет тайм-аутов панели задач. "
            near = [
                r[1]
                for (i, _), v in procs.items()
                if i == pid
                for r in v
                if g[0] - 5 <= r[0] <= g[-1] + 5
            ]
            if near:
                why += f"Пик процесса рядом с эпизодом {max(near):.2f} ГиБ."
            add(
                0,
                g[0],
                f"Нет ответа · {label}  /  PID {pid}",
                why,
                "Проверьте события Application Hang, отчёты приложения и дампы за эту минуту. Защищённое окно тоже может не отвечать на проверку.",
            )
    for t, x in read("system"):
        if x.get("cpu") is not None:
            curves["CPU"].append((t, x["cpu"]))
        if x.get("total"):
            curves["RAM"].append((t, 100 * (1 - x["avail"] / x["total"])))
        if x.get("limit"):
            curves["Commit"].append((t, 100 * x["commit"] / x["limit"]))
    for t, x in read("gpu"):
        for ix, adapter in enumerate(x.get("adapters", [x])):
            for col, key in [
                ("GPU", "utilization.gpu"),
                ("°C", "temperature.gpu"),
                ("VRAM", "memory.used"),
                ("Shared", "shared.mib"),
                ("MHz", "clocks.gr"),
                ("W", "power.draw"),
                ("Power", "power.percent"),
                ("RPM", "fan.rpm"),
                ("mV", "voltage.mv"),
                ("MemMHz", "clocks.mem"),
            ]:
                try:
                    curves[
                        col
                        + (
                            f" #{ix} {adapter.get('name','')}"
                            if "adapters" in x
                            else ""
                        )
                    ].append((t, float(adapter[key])))
                except (ValueError, TypeError, KeyError):
                    pass
    for t, events in read("dumps"):
        for date, process, code, reason in events:
            add(
                1,
                t,
                f"Дамп · {process} · {code}",
                f"Обнаружен отчёт от {date}. {reason}",
                "Откройте раздел «Дампы». Время обнаружения может отличаться от времени сбоя.",
            )
    previous = {}
    for t, disks in read("disk"):
        for drive, x in disks.items():
            if drive in previous:
                for op in ("read", "write"):
                    k = op + "_time_ms"
                    if k not in x or k not in previous[drive]:
                        continue
                    count = x[op + "_count"] - previous[drive][op + "_count"]
                    if count > 0:
                        curves[drive].append(
                            (t, max(0, (x[k] - previous[drive][k]) / count))
                        )
            previous[drive] = x
    for t, x in read("perf"):
        for k, v in x.items():
            if "Avg. Disk sec/" in k and not any(
                "read_time_ms" in d for d in previous.values()
            ):
                curves[k.split("\\")[1]].append((t, v * 1000))
            if "% DPC Time" in k:
                curves["DPC"].append((t, v))
    tips = {
        "CPU": (
            95,
            "Откройте процессы за эту минуту. Сопоставьте время CPU с загрузкой фоновых программ.",
        ),
        "RAM": (95, "Проверьте крупные процессы и активность файла подкачки."),
        "Commit": (
            95,
            "Память близка к системному лимиту. Проверьте выделение памяти и настройки файла подкачки.",
        ),
        "°C": (85, "Проверьте охлаждение GPU и температурный предел вашей модели."),
        "DPC": (15, "Сопоставьте с ошибками драйверов сети, звука и дисков."),
    }
    for key, a in curves.items():
        base = key.split(" #", 1)[0]
        if base in GPU_UNITS and base != "°C":
            continue
        limit, tip = tips.get(
            base,
            (
                100,
                "Сравните очередь диска с фоновыми копированиями и событиями Disk, StorPort и NTFS.",
            ),
        )
        unit = "мс" if base not in tips else ("°C" if base == "°C" else "%")
        for g in groups(sorted(set(t for t, v in a if v >= limit)), 3.5):
            if g[-1] - g[0] >= 7:
                add(
                    1,
                    g[0],
                    f"Высокие значения · {key}",
                    f"От {limit} {unit} до {clock(g[-1])}. Пик {max(v for t,v in a if g[0]<=t<=g[-1]):.1f} {unit}.",
                    tip,
                )
    seen = set()
    for t, items in read("events"):
        for ch, i, s, src, e, msg in items:
            if (
                (ch, i) in seen
                or s[:10].replace("-", "") != next(iter(files.values())).name[19:27]
                or s[11:13] != next(iter(files.values())).name[28:30]
            ):
                continue
            seen.add((ch, i))
            if (
                src
                in (
                    "Application Hang",
                    "Application Error",
                    "Microsoft-Windows-WHEA-Logger",
                    "nvlddmkm",
                    "amdkmdag",
                    "amdwddmg",
                    "igfx",
                    "igfxn",
                    "igdkmdn64",
                )
                or (
                    src
                    in (
                        "Display",
                        "disk",
                        "stornvme",
                        "storahci",
                        "Microsoft-Windows-Ntfs",
                        "Microsoft-Windows-Kernel-Power",
                        "EventLog",
                    )
                    and e in (7, 41, 51, 55, 129, 153, 4101, 6008)
                )
                or ("LiveKernelEvent" in msg)
            ):
                issues.append(
                    (
                        1,
                        s[11:19],
                        f"{src} · {e}",
                        msg[:230].replace("\n", " "),
                        "Откройте события Windows. Сверьте фактическое время сбоя с временем регистрации отчёта.",
                    )
                )
    for ch in ["error", "guard"]:
        e = list(read(ch))
        if e:
            add(
                2,
                e[0][0],
                "Сбой сбора · " + ch,
                f"Записей {len(e)}. {str(e[0][1])[:120]}",
                "Проверьте свежесть канала и доступ к датчикам.",
            )
    if corrupt:
        add(
            2,
            0,
            "Неполные строки",
            str(len(corrupt)) + " пропущено",
            "Возможен обрыв записи.",
        )
    return sorted(issues), dict(curves)


GPU_UNITS = {
    "GPU": "%",
    "°C": "°C",
    "VRAM": "МиБ",
    "Shared": "МиБ",
    "MHz": "МГц",
    "MemMHz": "МГц",
    "W": "Вт",
    "Power": "%",
    "RPM": "об/мин",
    "mV": "мВ",
}
