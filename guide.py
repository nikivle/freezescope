"""Find meaningful moments in local recordings and explain them in plain language."""

from dataclasses import dataclass
from collections import Counter, defaultdict


import incident
import report


@dataclass(frozen=True)
class Moment:
    key: str
    at: int
    kind: str
    duration: int = 0

    @property
    def hang(self):
        return self.kind in ("Окно не отвечало", "Окно и панель", "Панель задач")

    @property
    def description(self):
        return self.kind + (f"  ·  ≈{self.duration} с" if self.duration else "")


@dataclass
class Day:
    findings: list
    ends: list
    ranges: dict
    errors: int
    checks: int

    def locate(self, text):
        value = text.strip()
        if value.count(":") == 1:
            value += ":00"
        try:
            t = incident.seconds(value)
        except ValueError:
            raise ValueError("Введите время, например 18:05 или 18:05:12.") from None
        hits = (
            [m for m in self.findings if m.at // 60 == t // 60]
            if text.strip().count(":") == 1
            else []
        )
        if hits:
            return min(hits, key=lambda m: (not m.hang, m.at))
        for key in sorted(self.ranges, reverse=True):
            begin, end = self.ranges[key]
            if begin <= t <= end:
                return Moment(key, t, "Выбранное время")
        raise ValueError(
            "В это время запись не велась. Выберите эпизод из списка или проверьте дату."
        )


def scan(blocks, day, stop=lambda: False, only_ui=False):
    """Read only light channels; never mix distinct collector sessions."""
    findings = []
    ends = {}
    ranges = {}
    errors = []
    count = 0
    last_pulse = {}
    pending = {}

    def finish(key):
        run = pending.pop(key, None)
        if run and run[3] >= 2:
            start, first, last, n, _ = run
            findings.append(
                Moment(
                    start,
                    int(first),
                    "Панель задач" if key[1] == "taskbar" else "Окно не отвечало",
                    round(last - first + 2),
                )
            )

    for key in sorted(blocks, key=lambda k: (k[19:], k)):
        if key[19:27] != day or int(key[-2:]) >= 24:
            continue
        session = key[:18]
        bounds = []
        for channel in (("ui",) if only_ui else ("ui", "pulse", "system")):
            if stop():
                return None
            path = blocks[key].get(channel)
            if not path:
                continue
            try:
                high = {}
                for i, (t, x) in enumerate(report.rows(path, errors)):
                    if not i % 256 and stop():
                        return None
                    if int(t // 3600) != int(key[-2:]):
                        continue
                    bounds.append(t)
                    if channel == "pulse":
                        prior = last_pulse.get(session)
                        if prior and t - prior[1] > 5:
                            findings.append(
                                Moment(
                                    prior[0],
                                    int(prior[1]),
                                    "Пауза в записи",
                                    round(t - prior[1]),
                                )
                            )
                        last_pulse[session] = (key, t)
                    elif channel == "ui" and isinstance(x, dict):
                        for name in ("foreground", "taskbar"):
                            row = x.get(name)
                            k = (session, name)
                            if not isinstance(row, list) or len(row) != 3:
                                finish(k)
                                continue
                            pid, ok, delay = row
                            if ok is True:
                                count += 1
                            if ok is not False or (incident.number(delay) or 0) < 600:
                                finish(k)
                                continue
                            count += 1
                            run = pending.get(k)
                            if run and (t - run[2] > 4.5 or pid != run[4]):
                                finish(k)
                                run = None
                            pending[k] = (
                                (run[0], run[1], t, run[3] + 1, pid)
                                if run
                                else (key, t, t, 1, pid)
                            )
                    elif channel == "system" and isinstance(x, dict):
                        for name, val in (
                            ("Процессор занят", incident.number(x.get("cpu"))),
                            ("Мало памяти", used(x, "avail", "total", True)),
                            ("Лимит памяти", used(x, "commit", "limit", False)),
                        ):
                            if val is None or val < 95:
                                high.pop(name, None)
                                continue
                            a, b, shown = high.get(name, (t, t, False))
                            if t - b > 3.5:
                                a, shown = t, False
                            if not shown and t - a >= 7:
                                findings.append(Moment(key, int(a), name))
                                shown = True
                            high[name] = (a, t, shown)
            except OSError:
                errors.append(channel)
        if bounds:
            ranges[key] = (int(min(bounds)), int(max(bounds)))
            ends[session] = Moment(key, int(max(bounds)), "Последний замер")
    for k in list(pending):
        finish(k)
    findings.sort(key=lambda m: m.at, reverse=True)
    merged = []
    for m in findings:
        if (
            merged
            and m.kind in ("Окно не отвечало", "Панель задач")
            and merged[-1].kind in ("Окно не отвечало", "Панель задач")
            and merged[-1].kind != m.kind
            and merged[-1].key[:18] == m.key[:18]
            and abs(m.at - merged[-1].at) <= 2
        ):
            merged[-1] = Moment(
                m.key, m.at, "Окно и панель", max(m.duration, merged[-1].duration)
            )
        else:
            merged.append(m)
    merged.sort(key=lambda m: not m.hang)
    return Day(
        merged,
        sorted(ends.values(), key=lambda m: m.at, reverse=True),
        ranges,
        len(errors),
        count,
    )


def used(x, part, total, free):
    a, b = incident.number(x.get(part)), incident.number(x.get(total))
    if a is None or not b or b <= 0:
        return None
    return 100 * (1 - a / b if free else a / b)


def describe(info, anonymous=False):
    """Build a short answer. No arbitrary log strings in anonymous output."""
    checks = info["checks"]
    misses = [c for c in checks if c[1] == "timeout"]
    bars = sum(c[2] == "timeout" for c in checks)
    both = sum(c[2] == "timeout" for c in misses)
    responses = sum(c[2] == "ok" for c in misses)
    counts = Counter(c[3] for c in misses)
    pid, n = counts.most_common(1)[0] if counts else (None, 0)
    candidates = [p for p in info["procs"] if p[0] == pid]
    name = None
    if len(candidates) == 1 and not anonymous:
        name = (
            candidates[0][1].replace("\\", "/").split("/")[-1].replace("\n", " ")[:55]
        )
    trends = list(incident.sustained(info))
    pulses = info["pulse"]
    gap = max((b - a for a, b in zip(pulses, pulses[1:])), default=0)
    reasons = []
    state = "unknown"
    if both >= 2:
        title = "Задержка затронула и панель задач"
        reasons.append(
            f"В {both} проверках одновременно не ответили окно и панель задач. Это затронуло несколько частей интерфейса."
        )
        action = "Если зависание повторится, проверьте, продолжает ли играть звук и открывается ли Ctrl + Alt + Delete. Сравните эти наблюдения со следующим эпизодом."
        state = "hang"
    elif n >= 2 and responses == len(misses) and not bars:
        appname = {
            "chrome.exe": "Google Chrome",
            "firefox.exe": "Firefox",
            "msedge.exe": "Microsoft Edge",
            "explorer.exe": "Проводник Windows",
            "brave.exe": "Brave",
        }.get((name or "").lower(), name)
        title = "Сначала проверьте " + (appname or "зависшее приложение")
        reasons.append(
            f"Окно не ответило на {n} из {sum(c[3]==pid for c in checks)} проверок. При каждой из этих проверок панель задач отвечала."
        )
        if (name or "").lower() in (
            "chrome.exe",
            "firefox.exe",
            "msedge.exe",
            "browser.exe",
            "brave.exe",
            "demobrowser.exe",
        ):
            action = "Закройте одну тяжёлую вкладку и повторите те же действия с включённой записью. Если задержка останется, попробуйте запуск без расширений."
        else:
            action = "Сохраните работу. Перезапустите только это приложение и повторите те же действия с включённой записью. Сравните, повторилась ли задержка."
        state = "hang"
    elif bars >= 2:
        title = "Панель задач переставала отвечать"
        reasons.append(
            f"Панель задач пропустила {bars} проверок. Одновременную остановку всего компьютера запись не подтверждает."
        )
        action = "Проверьте, можно ли в момент задержки переключать окна через Alt + Tab. В журнале событий посмотрите ошибки Проводника за эту минуту."
        state = "hang"
    elif misses or bars:
        title = "Есть задержки отклика"
        reasons.append(
            f"Окно пропустило {len(misses)} проверок, панель задач — {bars}. Этого мало для уверенного вывода о причине."
        )
        action = "Сравните с соседними эпизодами. Если задержки возникают только в одной программе, попробуйте повторить их после её перезапуска."
        state = "check"
    elif gap > 5:
        title = "В записи есть перерыв"
        reasons.append(
            f"Между отметками прошло {gap:.0f} с. Такое бывает при переходе в сон, зависании или остановке сборщика."
        )
        action = "Вспомните, уходил ли ПК в сон. Если пришлось выключить питание, проверьте вкладку «Дампы» за это время."
        state = "check"
    elif info.get("linux"):
        title = (
            "Нагрузка в момент задержки"
            if info["metrics"]
            else "Мало данных о нагрузке"
        )
        reasons.append(
            "В Linux видны замеры ресурсов и процессы пользователя. Проверка отклика чужих окон недоступна."
        )
        action = "Откройте подробности и сравните пики с обычной нагрузкой до задержки. Проверьте раздел «Дампы» за это время."
    elif not any(c[1] and c[2] for c in checks):
        title = "Недостаточно проверок отклика"
        reasons.append(
            "В этом интервале нет пригодной пары ответов окна и панели задач. По одним показателям нагрузки зависание подтвердить нельзя."
        )
        action = "Включите запись до появления проблемы. После восстановления откройте «Диагностику» и выберите время задержки."
    else:
        title = "Проверки не зафиксировали зависание"
        reasons.append(
            "Окно и панель задач отвечали в доступных парных проверках. Короткая задержка могла попасть между ними."
        )
        action = "Проверьте дату и время. Если пришлось отключить питание, выберите последний замер перед перезагрузкой."
        state = "clear"
    if trends:
        first, limit, unit, elapsed, _ = trends[0]
        topic, step = {
            "CPU": (
                "Процессор был почти полностью занят",
                "Посмотрите, какой процесс потратил больше всего времени CPU в подробностях. Повторите проверку без этой фоновой задачи, если её можно безопасно закрыть.",
            ),
            "RAM": (
                "Свободной оперативной памяти почти не оставалось",
                "Сохраните работу, закройте ненужные приложения и повторите нагрузку. Проверьте, вернулась ли свободная память.",
            ),
            "Commit": (
                "Windows приблизилась к лимиту выделения памяти",
                "Закройте ненужные приложения и проверьте, уменьшается ли объём выделенной памяти.",
            ),
            "Диск": (
                "Диск отвечал медленно",
                "Проверьте, не шло ли резервное копирование или обновление. Повторите проверку после его завершения.",
            ),
            "DPC": (
                "Windows тратила много времени на обработку запросов устройств",
                "Проверьте события драйверов за эту минуту. Сам показатель не определяет конкретное устройство.",
            ),
            "Температура GPU": (
                "Видеокарта долго оставалась горячей",
                "Сравните температуру с пределом для вашей модели и проверьте работу охлаждения.",
            ),
        }[first]
        reasons.append(
            f"{topic}. Значения держались на уровне {limit} {unit} и выше минимум {elapsed:.0f} с."
        )
        if state != "hang" and gap <= 5:
            title = topic
            action = step
            state = "check"
            reasons[-1] = (
                f"По замерам за {elapsed:.0f} с показатель не опускался ниже {limit} {unit}."
            )
            if not misses and not bars and any(c[1] and c[2] for c in checks):
                reasons[0] = (
                    "Во время проверок окно и панель задач отвечали. Высокая нагрузка сама по себе не подтверждает зависание."
                )
    if trends and not anonymous:
        if first in ("CPU", "RAM") and info["procs"]:
            i = int(first == "RAM")
            pick = max(
                info["procs"], key=lambda key: max(v[i] for v in info["procs"][key])
            )
            value = max(v[i] for v in info["procs"][pick])
            amount = (
                f"{value:.1f} % CPU"
                if not i and info.get("linux")
                else (
                    f"{value:.1f} с процессорного времени за один замер"
                    if not i
                    else f"{value/1024:.1f} ГиБ памяти"
                )
            )
            if value > 0:
                reasons.append(
                    f"Среди записанных процессов наибольшее значение у {pick[1][:50]} — {amount}."
                )
    if (state == "hang" or info.get("linux")) and not trends:
        peaks = []
        for key, label in (("CPU", "процессор"), ("RAM", "оперативная память")):
            vals = [v for t, v in info["metrics"].get(key, []) if -10 <= t <= 20]
            if vals:
                peaks.append(f"{label} {max(vals):.0f}%")
        if peaks:
            reasons.append(
                "Пиковая нагрузка за эти 30 секунд — " + ", ".join(peaks) + "."
            )
    if gap > 5 and state == "hang":
        reasons.append(
            f"В записи также есть перерыв на {gap:.0f} с. Внутри него данные неполные."
        )
    if info["errors"]:
        reasons.append("Часть записей не удалось прочитать.")
    if not pulses:
        reasons.append("Непрерывность записи проверить не удалось.")
    elif pulses[-1] < 5:
        reasons.append(
            "После выбранного времени мало контрольных отметок. Восстановление могло не попасть в запись."
        )
    return state, title, reasons, action


def explanation(info, moment=None, anonymous=False, *, include_stamp=True):
    state, title, reasons, action = describe(info, anonymous)
    if moment and moment.kind == "Пауза в записи":
        state = "check"
        title = "Запись прервалась"
        reasons.insert(
            0,
            f"Между контрольными отметками прошло около {moment.duration} с. Проверьте, не переходил ли ПК в сон.",
        )
    if moment and moment.kind == "Последний замер":
        reasons.insert(
            0,
            "Это последняя точка за выбранный день в этом сеансе. Она могла появиться при обычной остановке записи.",
        )
    stamp = (
        "СВОДКА"
        if anonymous
        else info["center"].strftime("%d.%m.%Y     /     %H:%M:%S")
    )
    result = [(title, state), ("ПОЧЕМУ", "sub")]
    if include_stamp:
        result.insert(0, (stamp, "tag"))
    result.extend((r, "body") for r in reasons)
    result.extend([("ЧТО ПОПРОБОВАТЬ", "sub"), (action, "body")])
    if not anonymous:
        result.append(
            (
                (
                    "В подробностях доступны лента и показатели процессов. Разбор можно закрепить."
                    if info.get("linux")
                    else "Подробности содержат графики, список процессов и отчёт без имён."
                ),
                "hint",
            )
        )
    return result


def latest_hang(blocks, days, stop):
    incomplete = False
    for day in days:
        if stop():
            break
        result = scan(blocks, day, stop, True)
        if result is None:
            break
        incomplete |= bool(result.errors)
        if result.findings:
            return day, incomplete
    return None, incomplete


HELP = {
    6: (
        "Как найти зависание",
        [
            (
                "Если время неизвестно",
                "Нажмите «Последнее зависание». Поиск идёт от свежих записей к старым и ищет хотя бы два пропущенных ответа подряд у окна или панели задач. Краткие задержки могут пройти между проверками.",
            ),
            (
                "Если помните время",
                "Выберите день, введите 18:05 или 18:05:12 и нажмите «Найти». При поиске по минуте сначала показывается эпизод без ответа, если он был. Посмотрите точное время в карточке.",
            ),
            (
                "Если выключили ПК кнопкой",
                "Выберите день сбоя и синюю строку перед выключением. Смотрите на замеры перед остановкой. Последняя отметка может быть раньше самого зависания.",
            ),
            (
                "Как читать полосы",
                "Верхняя строка — активное окно, нижняя — панель задач. Белая линия обозначает выбранное время. Слева 10 секунд до него, справа 20 секунд после. Красный означает пропуск ответа, серый — отсутствие пригодной проверки.",
            ),
            (
                "Что можно отправить",
                "Откройте «Подробности» и сохраните «Сводку без имён». Прочитайте её перед отправкой. В обычных отчётах и на снимках экрана могут быть имена программ и пути.",
            ),
        ],
    ),
    0: (
        "Как читать показатели",
        [
            (
                "Сначала проверьте время",
                "При выключенной записи вы видите сохранённые данные. Для текущих значений начните запись. Чтобы разобраться с прошлым сбоем, откройте «Диагностику».",
            ),
            (
                "Процессор и память",
                "Загрузка процессора показывает, насколько он был занят. Процент памяти показывает занятую долю оперативной памяти. Короткий пик при запуске игры обычен. Важнее, совпало ли длительное насыщение с задержками.",
            ),
            (
                "Таблица процессов",
                "PID — номер процесса в Windows. CPU в секундах складывается по ядрам, поэтому за пять секунд бывает больше пяти секунд работы. RAM в МиБ — объём физической памяти процесса. 1024 МиБ составляют 1 ГиБ.",
            ),
            (
                "Чтение и запись",
                "Это объёмы ввода и вывода за интервал. Они могут включать обращения к другим устройствам. Самое большое значение не доказывает вину программы.",
            ),
        ],
    ),
    1: (
        "Как разбирать график",
        [
            (
                "Выбор часа",
                "Сверьте дату и начало сеанса. Для одного часа бывает несколько записей. В списке «Весь архив» дважды нажмите на интересное событие.",
            ),
            (
                "Что показывают линии",
                "Выберите показатель над графиком. Красные отметки — начало серий пропущенных ответов. Жёлтая линия указывает выбранное время. Разрывы могут означать нехватку данных. Щёлкните по линии для разбора.",
            ),
            (
                "Память и диски",
                "RAM — занятая физическая память. Commit — сколько памяти Windows обязалась предоставить относительно системного предела. У дисков время в миллисекундах показывает задержку операций. Проверяйте длительные задержки вместе с ошибками накопителя.",
            ),
            (
                "Что такое DPC",
                "Это часть времени процессора на отложенную работу драйверов. Рост рядом со сбоями звука, сети или изображения помогает сузить поиск, но конкретный драйвер не определяет.",
            ),
            (
                "Осторожно с отчётами",
                "«Отчёт TXT» содержит сведения за час, включая имена процессов. Для передачи отдельного случая используйте сводку без имён в «Разборе эпизода».",
            ),
        ],
    ),
    2: (
        "Как искать в журналах",
        [
            (
                "Начните с отклика окон",
                "Выберите запись, канал «Отклик окон», введите время, например 18:05, и нажмите Enter. Если панель задач отвечает, а окно несколько раз подряд молчит, начните с этого приложения.",
            ),
            (
                "Проверьте соседние минуты",
                "В канале «Процессы» найдите имя программы или её PID. Сравните память до и после. В канале «События Windows» посмотрите время самого события — оно может отличаться от времени сохранения.",
            ),
            (
                "Зачем данные справа",
                "Там показана исходная запись выбранной строки. Если технические поля не нужны, перейдите в «Диагностику» и выберите ту же минуту.",
            ),
        ],
    ),
    3: (
        "Как управлять записью",
        [
            (
                "Запуск и остановка",
                "Нажмите «Начать запись» и дождитесь подтверждения. Окно можно закрыть. Чтобы остановить фоновую запись, нажмите «Остановить». Эта кнопка также отменяет запуск при входе.",
            ),
            (
                "После перезагрузки",
                "Пока запись активна, можно включить её возобновление при входе. Для разбора выключения откройте день сбоя и последний замер старого сеанса.",
            ),
            (
                "Место на диске",
                "Для запуска нужны 2 ГиБ свободного места. Собственные старые журналы очищаются автоматически. Открытый внешний архив программа не очищает.",
            ),
        ],
    ),
    4: (
        "Как проверять видеокарту",
        [
            (
                "Текущие значения",
                "Выберите нужную карту. Показатели обновляются на открытой вкладке даже без записи. Для просмотра прошлых значений нужна заранее включённая запись.",
            ),
            (
                "Нагрузка и память",
                "GPU — загрузка графического процессора, VRAM — память видеокарты. В играх высокая загрузка ожидаема. Сверяйте её с зависаниями, температурой и сообщениями видеодрайвера.",
            ),
            (
                "Почему стоит прочерк",
                "Драйвер может не отдавать конкретный датчик. Прочерк не означает нулевое значение или поломку. Температурные пределы зависят от модели.",
            ),
        ],
    ),
    5: (
        "Как читать дампы",
        [
            (
                "Что это за файл",
                "Windows или приложение иногда сохраняют снимок памяти при аварии. При полном зависании или выключении кнопкой файл может не появиться.",
            ),
            (
                "Начните с даты",
                "Выберите строку рядом со временем сбоя. «К записи» ищет соответствующий час. Указанный модуль мог лишь сообщить об ошибке. Проверьте, повторяется ли код.",
            ),
            (
                "Когда нужен CDB",
                "Для углублённого разбора стека нужен отладчик Microsoft CDB. Открывайте только доверенные файлы. Дампы могут содержать личные данные. Не публикуйте их.",
            ),
        ],
    ),
}
