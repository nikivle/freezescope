"""Bounded offline reader for Windows user and kernel crash reports."""

import os, datetime as dt, struct
from pathlib import Path


def folders():
    local = Path(os.environ["LOCALAPPDATA"])
    win = Path(os.environ["SystemRoot"])
    extra = local / "FreezeScope" / "dump-folders.txt"
    additions = (
        [
            Path(s)
            for s in extra.read_text(encoding="utf-8-sig").splitlines()
            if s and Path(s).is_absolute()
        ]
        if extra.is_file()
        else []
    )
    return [
        win / "Minidump",
        win / "LiveKernelReports",
        win / "MEMORY.DMP",
        local / "CrashDumps",
        local / "Google/Chrome/User Data/Crashpad/reports",
        local / "Microsoft/Edge/User Data/Crashpad/reports",
        Path(os.environ["APPDATA"]) / "Mozilla/Firefox/Crash Reports/pending",
    ] + additions


def discover(paths):
    found = {}
    blocked = []
    for folder in paths:
        try:
            if folder.suffix.lower() == ".dmp":
                files = [folder]
            else:
                entries = list(folder.iterdir())
                files = [f for f in entries if f.suffix.lower() == ".dmp"]
                for sub in entries:
                    if sub.is_dir() and not sub.lstat().st_file_attributes & 1024:
                        try:
                            files.extend(sub.glob("*.dmp"))
                        except OSError:
                            blocked.append(sub.name)
            for f in files:
                try:
                    stat = f.stat()
                    if f.is_file():
                        found[f] = (stat.st_mtime, stat.st_size)
                except FileNotFoundError:
                    pass
                except OSError:
                    blocked.append(f.name)
        except FileNotFoundError:
            pass
        except OSError:
            blocked.append(folder.name)
    return sorted(found.items(), key=lambda x: x[1], reverse=True), blocked


def parse(path):
    with Path(path).open("rb") as f:
        length = os.fstat(f.fileno()).st_size

        def get(off, n):
            if off < 0 or n < 0 or n > 65536 or off + n > length:
                raise ValueError("Неполный файл или неверные границы данных")
            f.seek(off)
            b = f.read(n)
            if len(b) != n:
                raise ValueError("Файл ещё записывается")
            return b

        def u(off):
            return int.from_bytes(get(off, 4), "little")

        def q(off):
            return int.from_bytes(get(off, 8), "little")

        sig = get(0, 8)
        if sig in (b"PAGEDU64", b"PAGEDUMP"):
            wide = sig == b"PAGEDU64"
            pos = 56 if wide else 40
            code = u(pos)
            if length < (8192 if wide else 4096):
                raise ValueError("Неполный заголовок Windows")
            args = [q(64 + i * 8) if wide else u(44 + i * 4) for i in range(4)]
            return dict(
                kind="Ядро Windows",
                code=code,
                args=args,
                build=u(12),
                width=64 if wide else 32,
                stamp=(q(4008) / 1e7 - 11644473600) if wide else 0,
            )
        if sig[:4] != b"MDMP":
            raise ValueError("Неизвестный формат дампа")
        count, base = u(8), u(12)
        if count > 512:
            raise ValueError("Некорректный каталог потоков")
        streams = {}
        for i in range(count):
            kind, size, off = struct.unpack("<III", get(base + 12 * i, 12))
            if off + size > length:
                raise ValueError("Поток выходит за пределы файла")
            streams[kind] = (off, size)
        d = dict(kind="Приложение", code=None, args=[], stamp=u(20))
        if 6 in streams:
            p, size = streams[6]
            if size < 160:
                raise ValueError("Обрезанная запись исключения")
            d.update(
                code=u(p + 8),
                thread=u(p),
                address=q(p + 24),
                args=[q(p + 40 + i * 8) for i in range(min(15, u(p + 32)))],
            )
        if 4 in streams:
            p, size = streams[4]
            num = u(p)
            if num > 8192 or 4 + 108 * num > size:
                raise ValueError("Некорректная таблица модулей")
            for i in range(num):
                b = p + 4 + 108 * i
                start = q(b)
                hit = start <= d.get("address", -1) < start + u(b + 8)
                if i != 0 and not hit:
                    continue
                off = u(b + 20)
                module = (
                    get(off + 4, min(2048, u(off)))
                    .decode("utf-16le", "replace")
                    .split("\\")[-1][:150]
                )
                if not i:
                    d["process"] = module
                if hit:
                    d.update(module=module, offset=d["address"] - start)
        if 15 in streams:
            p, size = streams[15]
            if size >= 12 and u(p + 4) & 1:
                d["pid"] = u(p + 8)
        return d


HINTS = {
    0x1CC: (
        "Долгое ожидание ресурса ядра",
        "Возможна конкуренция потоков. В WinDbg проверьте !locks по первому параметру и !thread по второму.",
    ),
    0x9F: (
        "Тайм-аут смены состояния питания",
        "Проверьте драйверы устройств и переходы в сон. В WinDbg начните с !analyze -v.",
    ),
    0x116: (
        "Не удалось восстановить видеодрайвер",
        "Сверьте с событиями Display и датчиками GPU. Проверьте стабильность на штатных частотах.",
    ),
    0x117: (
        "Тайм-аут видеоадаптера",
        "Сопоставьте с перезапусками драйвера и графиками GPU.",
    ),
    0x141: (
        "Тайм-аут графического движка",
        "Сравните активные приложения, события Display и загрузку GPU.",
    ),
    0x1A8: (
        "Графический диагностический отчёт",
        "Сам отчёт не доказывает неисправность видеокарты. Проверьте соседние события Display.",
    ),
    0x1B8: ("Диагностика экрана", "Сверьте с потерей изображения и отчётами драйвера."),
    0x124: (
        "Аппаратная ошибка WHEA",
        "Проверьте журнал WHEA-Logger и !errrec по второму параметру.",
    ),
    0x133: (
        "Превышено время DPC",
        "Проверьте задержки драйверов, график DPC и прерывания.",
    ),
    0x7A: ("Ошибка чтения страницы ядра", "Сверьте код ввода-вывода и события дисков."),
    0x1A: (
        "Ошибка управления памятью",
        "Проверьте параметры ошибки и стабильность памяти.",
    ),
    0x50: (
        "Обращение к недоступной памяти ядра",
        "Нужен стек вызовов. Проверьте драйверы и оперативную память.",
    ),
}
APPS = {
    0xC0000005: (
        "Нарушение доступа к памяти",
        "Проверьте стек вызовов приложения и обновления модулей. Сам код не доказывает поломку ОЗУ.",
    ),
    0xC0000017: (
        "Не удалось выделить память",
        "Проверьте потребление процесса, память и лимит Commit.",
    ),
    0xC00000FD: ("Переполнение стека", "Проверьте повторяющиеся вызовы в отладчике."),
    0xC0000409: (
        "Аварийное завершение FAST_FAIL",
        "Проверьте первый параметр исключения и стек.",
    ),
    0x80000003: (
        "Точка останова",
        "Возможна намеренная остановка при внутренней проверке приложения.",
    ),
    0xE06D7363: ("Исключение C++", "Проверьте журналы приложения и стек вызовов."),
}


def describe(d):
    code = d["code"]
    a = d["args"]
    kernel = d["kind"] == "Ядро Windows"
    title, tip = (HINTS if kernel else APPS).get(
        code,
        (
            "Код без готовой расшифровки",
            "Откройте файл в WinDbg и выполните !analyze -v.",
        ),
    )
    extra = []
    if code is None:
        title = "Снимок без записи исключения"
    if code == 0xE0000008 and d.get("process", "").lower() in (
        "chrome.exe",
        "msedge.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
        "chromium.exe",
    ):
        title = "Chromium · сбой выделения памяти"
        tip = "Проверьте рост рабочего набора браузера и лимит Commit. Этот код не определяет вкладку и не доказывает нехватку физической ОЗУ."
        if a and a[0]:
            extra.append(f"Запрос памяти: {a[0]:,} байт")
    if code == 0xC0000005 and len(a) > 1:
        extra.append(
            "Операция: "
            + {0: "чтение", 1: "запись", 8: "исполнение"}.get(a[0], "не определена")
        )
    if kernel and code == 0x1CC and len(a) >= 4:
        extra.append(f"Конкуренция за ресурс: {a[2]} • порог ожидания: {a[3]} с")
    if kernel and code == 0x9F and a and a[0] == 4:
        extra.append(f"Ожидание синхронизации Plug and Play. Порог {a[1]} с.")
    if d.get("module"):
        extra.append(
            f"Адрес исключения: {d['module']} + 0x{d['offset']:X}. Модуль может только сообщать о сбое."
        )
    if d.get("build"):
        extra.append(f"Сборка Windows {d['build']} · {d['width']} бит")
    if d.get("pid"):
        extra.append(f"PID {d['pid']}")
    if d.get("thread"):
        extra.append(f"Поток {d['thread']}")
    if a:
        extra.append("Параметры: " + "  ".join(hex(v) for v in a))
    return title, tip, extra


def summarize(path, mtime):
    try:
        d = parse(path)
        title, tip, parts = describe(d)
        stamp = d.get("stamp", 0)
        when = dt.datetime.fromtimestamp(
            stamp if 315532800 < stamp < 4102444800 else mtime
        )
        code = "—" if d["code"] is None else f"0x{d['code']:X}"
        return (
            (
                when.strftime("%d.%m.%Y %H:%M:%S"),
                d.get("process", d["kind"]),
                code,
                title,
            ),
            "\n".join([path.name, title, *parts, "", "Куда смотреть", tip]),
            when,
        )
    except (OSError, ValueError, OverflowError) as e:
        return (
            (
                dt.datetime.fromtimestamp(mtime).strftime("%d.%m.%Y %H:%M:%S"),
                "Недоступно",
                "—",
                path.name,
            ),
            str(e),
            None,
        )


def debugger(config, path):
    """Run a fixed set of debugger commands only on explicit user request."""
    import subprocess as sp, re

    exe = Path(config["exe"])
    if exe.name.lower() != "cdb.exe" or not exe.is_absolute() or not exe.is_file():
        raise ValueError(
            "Выберите cdb.exe из Microsoft Debugging Tools for Windows x64."
        )
    d = parse(path)
    command = "!analyze -v"
    if d["kind"] == "Ядро Windows" and d["code"] == 0x1CC and len(d["args"]) >= 2:
        command += "; !locks %x; !thread %x" % tuple(d["args"][:2])
    elif d["kind"] == "Приложение":
        command += "; .ecxr; k 14"
    symbols = ";".join(
        str(p)
        for p in config.get("symbols", [])
        if Path(p).is_absolute() and Path(p).is_dir()
    ) or str(exe.parent / "symbols")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("_NT_", "_NO_DEBUG", "DBGHELP", "_NTDBG"))
    }

    def query(command):
        proc = sp.run(
            [
                str(exe),
                "-noshell",
                "-sins",
                "-y",
                symbols,
                "-z",
                str(path.resolve()),
                "-c",
                command + "; q",
            ],
            cwd=exe.parent,
            env=env,
            creationflags=sp.CREATE_NO_WINDOW,
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            timeout=90,
        )
        text = proc.stdout.decode("utf8", "replace")
        if proc.returncode:
            raise ValueError(
                "CDB не смог открыть дамп. Проверьте версию и доступ к файлу."
            )
        return text

    raw = query(command)
    keys = {
        "PROCESS_NAME": "Контекст анализа",
        "MODULE_NAME": "Модуль",
        "IMAGE_NAME": "Образ",
        "FAILURE_BUCKET_ID": "Группа сбоя",
        "SYMBOL_NAME": "Символ",
        "EXCEPTION_CODE_STR": "Исключение",
        "BUGCHECK_CODE": "Код ядра",
    }
    out = ["Microsoft CDB · локальные символы"]
    for key, label in keys.items():
        hit = re.search("(?m)^" + key + r":\s*([^\r\n]+)", raw)
        if hit:
            out.append(label + " — " + hit[1][:200])
    if "!locks" in command:
        wait = re.search(r"Owning Process[^\n]*Image:\s+(\S+)", raw)
        if wait:
            out.append("Ожидающий поток — " + wait[1])
        owner = re.search(r"Threads:\s+([0-9a-fA-F]{8,16})-\w+<\*>", raw)
        if owner:
            other = query("!thread " + owner[1])
            process = re.search(r"Owning Process[^\n]*Image:\s+(\S+)", other)
            if process:
                out.append("Владелец ресурса — " + process[1])
            raw = other + "\n" + raw
    stack = list(
        dict.fromkeys(
            re.findall(
                r"(?m)^.*?\s([a-zA-Z0-9_.]+![a-zA-Z0-9_:$<>]+)\+0x[0-9a-fA-F]+", raw
            )
        )
    )
    if stack:
        out.extend(["Фрагменты стека", *stack[:20]])
    if len(out) == 1:
        out.append("Не удалось получить стек. Проверьте наличие подходящих PDB.")
    out.append(
        "Имя модуля в стеке само по себе не указывает на виновника. Без совпадающих символов результат ограничен."
    )
    return "\n".join(out)
