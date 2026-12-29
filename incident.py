"""Local incident reconstruction. No external lookups or writes."""

from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median
from math import isfinite
from report import rows


def seconds(text):
    t = datetime.strptime(text, "%H:%M:%S")
    return t.hour * 3600 + t.minute * 60 + t.second


def number(x):
    try:
        f = float(x)
        return f if isfinite(f) else None
    except (ValueError, TypeError, OverflowError):
        return None


def inspect(groups, key, at):
    start = datetime.strptime(key[-11:], "%Y%m%d-%H")
    center = start + timedelta(seconds=at % 3600)
    data = defaultdict(list)
    errors = []
    events = {}
    has_events = False
    linux = False
    # A Windows event may arrive in a later poll. Use occurrence time.
    for delta in (-1, 0, 1):
        try:
            block = start + timedelta(hours=delta)
        except OverflowError:
            continue
        files = groups.get(key[:19] + block.strftime("%Y%m%d-%H"), {})
        linux = linux or "diskspace" in files or "network" in files
        offset = (block.replace(hour=0) - center).total_seconds()
        for channel in (
            "pulse",
            "system",
            "ui",
            "process",
            "gpu",
            "perf",
            "disk",
            "events",
        ):
            if channel not in files:
                continue
            shift = (block - center).total_seconds()
            if shift > (60 if channel == "events" else 20) or shift + 3600 < -65:
                continue
            try:
                for stamp, x in rows(files[channel], errors):
                    t = stamp + offset
                    if channel == "events":
                        if isinstance(x, list):
                            has_events = True
                            for event in x:
                                try:
                                    ch, seq, date, source, code, _ = event
                                    delay = (
                                        datetime.fromisoformat(date).replace(
                                            tzinfo=None
                                        )
                                        - center
                                    ).total_seconds()
                                    if -60 <= delay <= 20:
                                        events[str(ch), str(seq)] = (
                                            delay,
                                            str(source),
                                            int(code),
                                        )
                                except (ValueError, TypeError, OverflowError):
                                    errors.append(channel)
                    elif -65 <= t <= 20:
                        data[channel].append((t, x))
            except OSError:
                errors.append(channel)
    for series in data.values():
        series.sort(key=lambda pair: pair[0])
    metrics = defaultdict(list)

    def add(name, t, v):
        v = number(v)
        if v is not None and -60 <= t <= 20 and v >= 0:
            metrics[name].append((t, v))

    for t, x in data["system"]:
        if not isinstance(x, dict):
            continue
        add("CPU", t, x.get("cpu"))
        for label, part, total in (
            ("RAM", "avail", "total"),
            ("Commit", "commit", "limit"),
        ):
            n, d = number(x.get(part)), number(x.get(total))
            if n is not None and d and d > 0:
                add(label, t, 100 * (1 - n / d if label == "RAM" else n / d))
    for t, x in data["gpu"]:
        if not isinstance(x, dict):
            continue
        adapters = x.get("adapters", [x])
        if not isinstance(adapters, list):
            continue
        for k, n in (
            ("GPU", "utilization.gpu"),
            ("Температура GPU", "temperature.gpu"),
        ):
            add(
                k,
                t,
                max(
                    (
                        v
                        for a in adapters
                        if isinstance(a, dict) and (v := number(a.get(n))) is not None
                    ),
                    default=None,
                ),
            )
    for t, x in data["perf"]:
        if isinstance(x, dict):
            for path, val in x.items():
                if "% DPC Time" in path:
                    add("DPC", t, val)
    last = {}
    for t, x in data["disk"]:
        if not isinstance(x, dict):
            continue
        latencies = []
        for drive, d in x.items():
            if not isinstance(d, dict):
                continue
            pt, prev = last.get(drive, (t, {}))
            last[drive] = (t, d)
            if not 0 < t - pt <= 5:
                continue
            for op in ("read", "write"):
                n, ms = op + "_count", op + "_time_ms"
                vals = [number(o.get(k)) for o in (d, prev) for k in (n, ms)]
                if None not in vals:
                    a, b, c, e = vals
                    if a > c and b >= e:
                        latencies.append((b - e) / (a - c))
        add("Диск", t, max(latencies, default=None))
    checks = []
    for t, x in data["ui"]:
        if not -10 <= t <= 20 or not isinstance(x, dict):
            continue

        def status(k):
            val = x.get(k)
            if not isinstance(val, list) or len(val) != 3:
                return None
            if val[1] is True:
                return "ok"
            if val[1] is False and (number(val[2]) or 0) >= 600:
                return "timeout"
            return None

        fg, bar = status("foreground"), status("taskbar")
        checks.append((t, fg, bar, str(x["foreground"][0]) if fg else None))
    procs = defaultdict(list)
    memory_peaks = []
    for t, items in data["process"]:
        if -60 <= t <= 20 and isinstance(items, list):
            peak = max(
                (
                    (float(row[3]) / 2**20, str(row[1]).replace("\n", " ")[:45])
                    for row in items
                    if isinstance(row, list)
                    and len(row) >= 4
                    and number(row[3]) is not None
                ),
                default=None,
            )
            if peak:
                memory_peaks.append((t, *peak))
        if not -10 <= t <= 20 or not isinstance(items, list):
            continue
        for row in items:
            if not isinstance(row, list) or len(row) < 4:
                continue
            pid, name, cpu, rss = row[:4]
            r, w = row[4:6] if len(row) >= 6 else (0, 0)
            if any(number(v) is None for v in [cpu, rss, r, w]):
                continue
            procs[str(pid), str(name)].append(
                (float(cpu), float(rss) / 2**20, (float(r) + float(w)) / 2**20)
            )
    return dict(
        center=center,
        linux=linux,
        memory_peaks=memory_peaks,
        metrics=dict(metrics),
        checks=checks,
        procs=dict(procs),
        events=sorted(events.values()),
        has_events=has_events,
        pulse=[t for t, _ in data["pulse"] if t >= -60],
        errors=len(errors),
    )


def summary(info, private=False):
    """Return styled lines. Private output uses only fixed labels and numbers."""
    out = []

    def emit(text, style="body"):
        out.append((text, style))

    checks = info["checks"]
    missed = [c for c in checks if c[1] == "timeout"]
    bar = sum(c[2] == "timeout" for c in checks)
    together = sum(c[2] == "timeout" for c in missed)
    responsive = sum(c[2] == "ok" for c in missed)
    counts = defaultdict(int)
    for _, _, _, pid in missed:
        counts[pid] += 1
    pulses = info["pulse"]
    gap = max((b - a for a, b in zip(pulses, pulses[1:])), default=0)
    if together >= 2:
        headline = "Окно и панель задач не отвечали одновременно"
        tip = "Сверьте задержки диска, лимит памяти и события драйверов. Две остановившиеся проверки ещё не доказывают зависание ядра."
    elif max(counts.values(), default=0) >= 2 and responsive == len(missed) and not bar:
        headline = "Панель задач отвечала во время тайм-аутов окна"
        tip = "Начните с приложения. Сравните повторный запуск без расширений и проверьте события Application Hang."
    elif bar >= 2:
        headline = "Панель задач пропускала проверки"
        tip = "Проверьте события оболочки Windows и нагрузку фоновых программ."
    elif missed or bar:
        headline = "Есть пропущенные ответы"
        tip = "Сравните соседние проверки. Защищённые окна могут ограничивать доступ."
    elif gap > 5:
        headline = "Обнаружена пауза в записи"
        tip = "Сопоставьте паузу со сном ПК, перезапуском сборщика и событиями питания."
    elif info.get("linux"):
        headline = "Системная нагрузка в Linux"
        tip = "Сравните замеры до задержки и после неё. Данные об отклике других окон в Linux недоступны."
    elif not any(c[1] and c[2] for c in checks):
        headline = "Недостаточно данных об отклике"
        tip = "Проверьте границы сеанса и канал контроля записи. При выключении питания последние замеры могут потеряться."
    else:
        headline = "В доступных проверках нет тайм-аутов"
        tip = "Короткая задержка могла попасть между замерами. Посмотрите пики и события рядом с выбранным временем."
    emit(headline, "lead")
    if not info.get("linux"):
        emit(
            f"Тайм-ауты   ·   окно {len(missed)} из {sum(bool(c[1]) for c in checks)}     /     панель {bar} из {sum(bool(c[2]) for c in checks)}     /     вместе {together}"
        )
    emit(tip)
    for msg in signals(info):
        emit(msg, "warning")
    if pulses and pulses[-1] < -5:
        emit("Контрольные отметки заканчиваются раньше выбранного времени.", "warning")
    if len(pulses) < 2:
        emit(
            "Нет достаточных контрольных отметок для оценки непрерывности записи.",
            "warning",
        )
    else:
        emit(
            f"Контроль записи   {pulses[0]:+.0f}…{pulses[-1]:+.0f} с    ·    наибольший интервал {gap:.1f} с",
            "warning" if gap > 5 or pulses[0] > -55 or pulses[-1] < 15 else "muted",
        )
    if info["errors"]:
        emit(f"Ошибок чтения или формата   {info['errors']}", "warning")
    emit("Нагрузка   /   до и во время эпизода", "section")
    emit(
        "Слева медиана от −60 до −10 с. Справа пик от −10 до +20 с. В скобках число замеров.",
        "muted",
    )
    for k, series in info["metrics"].items():
        before = [v for t, v in series if t < -10]
        during = [(t, v) for t, v in series if t >= -10]
        unit = {"Диск": "мс", "Температура GPU": "°C"}.get(k, "%")
        base = (
            f"{median(before):.1f} {unit} ({len(before)})" if before else "нет данных"
        )
        peak = "нет данных"
        if during:
            t, v = max(during, key=lambda p: p[1])
            peak = f"{v:.1f} {unit} ({len(during)})    ·    {t:+.1f} с"
        emit(f"{k}     {base}     →     {peak}")
    if not info["metrics"]:
        emit("Нет замеров нагрузки.")
    if "Диск" in info["metrics"]:
        emit(
            "Диск — худшее среднее время чтения или записи за интервал среди накопителей.",
            "muted",
        )
    if "GPU" in info["metrics"]:
        emit(
            "Показатели GPU — максимум по доступным адаптерам для каждой метрики.",
            "muted",
        )
    emit("Процессы рядом с эпизодом", "section")
    procs = info["procs"]
    if not procs:
        emit("Нет выборки процессов за этот интервал.")
    else:
        labels = {
            key: f"Процесс {i}" if private else f"{key[1]}  ·  PID {key[0]}"
            for i, key in enumerate(procs, 1)
        }
        for pid, n in counts.items():
            match = [key for key in procs if key[0] == pid]
            emit(
                f"Окно без ответа   ·   {labels[match[0]] if len(match)==1 else 'имя не установлено'}   ·   проверок {n}",
                "warning",
            )
            if len(match) == 1:
                sizes = [x[1] for x in procs[match[0]]]
                emit(
                    f"Память процесса   ·   {sizes[0]:.1f} → {sizes[-1]:.1f} МиБ    /    пик {max(sizes):.1f} МиБ    /    замеров {len(sizes)}"
                )
        for i, (title, unit) in enumerate(
            [("Доля CPU", "%"), ("Память", "МиБ")]
            if info.get("linux")
            else [("Время CPU", "с"), ("Рабочий набор", "МиБ"), ("Ввод-вывод", "МиБ")]
        ):
            key = max(procs, key=lambda k: max(x[i] for x in procs[k]))
            val = max(x[i] for x in procs[key])
            if val > 0:
                emit(f"{title}   ·   {val:.1f} {unit}    /    {labels[key]}")
        emit(
            (
                "Пики среди записанных процессов пользователя. Доля CPU рассчитана по всем ядрам."
                if info.get("linux")
                else "Пики среди попавших в выборку процессов. CPU и ввод-вывод указаны за один интервал. Имя по PID приблизительное."
            ),
            "muted",
        )
    if info.get("linux"):
        emit("Совпадение по времени не устанавливает причину сбоя.", "muted")
        return out
    emit("События Windows", "section")
    if not info["has_events"]:
        emit("Записи канала событий Windows недоступны для этого блока.")
    elif not info["events"]:
        emit("В доступных журналах за этот интервал событий нет.")
    for t, src, code in info["events"][:15]:
        name = "Событие" if private else src.replace("\n", " ")[:120]
        emit(f"{t:+.1f} с     {name}   ·   ID {code}")
    if len(info["events"]) > 15:
        emit(f"Ещё событий в журналах   {len(info['events'])-15}")
    if any(
        src.lower().endswith("kernel-power") and code == 41
        for _, src, code in info["events"]
    ):
        emit(
            "Kernel-Power 41 фиксирует некорректное завершение работы. Причину по нему установить нельзя.",
            "warning",
        )
    emit("Совпадение по времени не устанавливает причину сбоя.", "muted")
    return out


def share(info):
    return (
        "FreezeScope   /   Сводка эпизода\nВремя указано в секундах относительно выбранной точки.\n\n"
        + "\n".join(text for text, _ in summary(info, private=True))
        + "\n"
    )


def sustained(info):
    """Require consecutive high samples and reject gaps and isolated peaks."""
    for key, limit, unit, advice in [
        ("Commit", 95, "%", "Проверьте лимит выделения и файл подкачки."),
        ("RAM", 95, "%", "Проверьте рабочие наборы процессов и активность подкачки."),
        ("Диск", 100, "мс", "Сверьте операции ввода-вывода и события накопителя."),
        ("DPC", 15, "%", "Сопоставьте с событиями драйверов сети, звука и дисков."),
        ("CPU", 95, "%", "Сравните время CPU фоновых процессов."),
        ("Температура GPU", 85, "°C", "Сверьте с температурным пределом адаптера."),
    ]:
        first = prev = None
        for t, v in info["metrics"].get(key, []):
            if t < -10 or v < limit:
                first = prev = None
                continue
            if prev is None or t - prev > 3.5:
                first = t
            prev = t
            if t - first >= 7:
                yield key, limit, unit, t - first, advice
                break


def signals(info):
    for key, limit, unit, elapsed, advice in sustained(info):
        yield f"{key}   ≥ {limit} {unit} по замерам за {elapsed:.0f} с. {advice}"
