import sys
import incident
import guide, flight
from core import *
from version import VERSION

if (
    __name__ == "__main__"
    and len(sys.argv) > 1
    and sys.argv[1] in ("run", "collect", "resume")
):
    if sys.argv[1] == "resume":
        sys.argv[1] = "run"
    import collector

    sys.exit()
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from report import *
from collections import deque
import queue
import tkinter.font as tf

import skin
from skin import colors, Card, btn


def box(parent, color=None, **kw):
    return tk.Frame(parent, bg=color or colors.BG, **kw)


def label(parent, text="", size=10, fg=None, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=fg or colors.WHITE,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        anchor="w",
        bd=0,
        **kw,
    )


def pack(w, side="top", **kw):
    w.pack(side=side, **kw)
    return w


def line(parent):
    return pack(box(parent, parent["bg"]), fill="x")


def tree(parent, cols, height=6):
    f = pack(
        Card(parent) if parent["bg"] == colors.BG else box(parent, colors.PANEL),
        fill="both",
        expand=True,
    )
    t = ttk.Treeview(
        f,
        columns=list(range(len(cols))),
        show="headings",
        height=height,
        selectmode="browse",
    )
    for i, (s, w) in enumerate(cols):
        t.heading(i, text="  " + s, anchor="w")
        scale = max(1, float(t.tk.call("tk", "scaling")) * 0.75)
        t.column(
            i,
            width=int(w * scale),
            minwidth=int(min(145, w) * scale),
            stretch=(i == len(cols) - 1),
            anchor="w",
        )
    font = tf.Font(family="Segoe UI", size=10)
    header = tf.Font(family="Segoe UI", size=9, weight="bold")
    base = [max(header.measure("  " + name) + 28, round(w * scale)) for name, w in cols]
    t.measured = base[:]
    t.scheduled = None

    def fit(*_):
        t.scheduled = None
        if not t.winfo_exists():
            return
        available = max(1, t.winfo_width() - 5)
        widths = t.measured.copy()
        weights = [1 if w < 130 else 3 for _, w in cols]
        delta = available - sum(widths)
        if delta > 0:
            widths = [
                w + int(delta * a / sum(weights)) for w, a in zip(widths, weights)
            ]
        for i, width in enumerate(widths):
            t.column(i, width=width, stretch=False, minwidth=width)

    def schedule(*_):
        if t.scheduled is None:
            t.scheduled = t.after_idle(fit)

    old_insert = t.insert

    def insert(*args, **kw):
        vals = kw.get("values", ())
        if vals:
            for i, v in enumerate(vals):
                text = str(v)
                if len(text) > 4:
                    t.measured[i] = max(t.measured[i], font.measure(text[:512]) + 24)
        schedule()
        return old_insert(*args, **kw)

    t.insert = insert
    t.bind("<Configure>", schedule)
    t.bind("<Destroy>", lambda e: t.after_cancel(t.scheduled) if t.scheduled else None)
    bar = ttk.Scrollbar(f, command=t.yview)
    t.configure(yscrollcommand=bar.set)
    side = ttk.Scrollbar(f, orient="horizontal", command=t.xview)

    def scroll(first, last):
        if float(first) > 0 or float(last) < 0.9999:
            if not side.winfo_manager():
                side.pack(side="bottom", fill="x", before=t)
                t.event_generate("<<TableSizeChanged>>", when="tail")
        elif side.winfo_manager():
            side.pack_forget()
            t.event_generate("<<TableSizeChanged>>", when="tail")
        side.set(first, last)

    t.configure(xscrollcommand=scroll)

    def vertical(first, last):
        if float(first) > 0 or float(last) < 0.9999:
            if not bar.winfo_manager():
                bar.pack(side="right", fill="y", before=t)
        elif bar.winfo_manager():
            bar.pack_forget()
        bar.set(first, last)

    t.configure(yscrollcommand=vertical)
    pack(t, fill="both", expand=True)
    for i, col in enumerate((colors.RED, colors.GOLD, colors.BLUE)):
        t.tag_configure(str(i), foreground=col)
    return t


def draw(c, points, color, top=100, markers=()):
    c.series = (points, color, top, markers)
    c.delete("all")
    w = max(c.winfo_width(), 10)
    h = c.winfo_height() - 5
    for tick in (0, 0.5, 1):
        c.create_line(0, 2 + h * tick, w, 2 + h * tick, fill=colors.EDGE, dash=(2, 4))
    if not points:
        return
    step = max(1, len(points) // max(w, 1))
    coords = []
    for i in range(0, len(points), step):
        v = max(points[i : i + step])
        coords.extend(
            (i * w / max(1, len(points) - 1), 2 + h * (1 - min(1, max(0, v / top))))
        )
    if len(coords) >= 4:
        rgb = [
            round(
                int(color[j : j + 2], 16) * 0.17
                + int(colors.PANEL[j : j + 2], 16) * 0.83
            )
            for j in (1, 3, 5)
        ]
        c.create_polygon(
            0, h + 3, *coords, coords[-2], h + 3, fill="#%02x%02x%02x" % tuple(rgb)
        )
        c.create_line(*coords, fill=color, width=2)
        c.create_oval(
            coords[-2] - 3,
            coords[-1] - 3,
            coords[-2] + 3,
            coords[-1] + 3,
            fill=color,
            outline="",
        )
    for frac in markers:
        c.create_line(w * frac, 0, w * frac, h, fill=colors.RED, dash=(3, 2))


def fmt(v):
    return "—" if v is None else f"{float(v):.1f}"


def describe_record(key, x):
    try:
        if key == "ui":

            def response(name):
                if name not in x:
                    return "нет данных"
                pid, ok, delay = x[name]
                return (
                    (str(delay) + " мс")
                    if ok
                    else ("нет ответа" if delay >= 600 else "недоступно")
                )

            return f"Окно   {response('foreground')}     /     Панель задач   {response('taskbar')}"
        if key == "process":
            return f"{x[1]}    ·    PID {x[0]}    ·    {x[3]/2**20:.1f} МиБ"
        if key == "system":
            return f"CPU   {x['cpu']} %     /     Доступно   {x['avail']*x['page']/2**30:.1f} ГиБ"
        if key == "gpu":
            return f"{x.get('name','GPU')}    ·    {x.get('utilization.gpu','—')} %    ·    {x.get('temperature.gpu','—')} °C"
        if key == "events":
            return f"{x[3]}    ·    ID {x[4]}    ·    {x[2]}"
        if key == "disk":
            return "    /    ".join(
                f'{d} · очередь {v.get("queue","—")}' for d, v in x.items()
            )
        if key == "pulse":
            return "Контрольная отметка"
        if key == "net":
            return "Активных интерфейсов    " + str(sum(bool(a[0]) for a in x.values()))
        if key == "perf":
            return "Системные счётчики    ·    " + str(len(x))
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        pass
    return json.dumps(x, ensure_ascii=False)


def timeline(c, series, start, end, top, color, markers=(), focus=None):
    """Place samples by timestamp. Leave collection gaps empty."""
    w = max(c.winfo_width() - 2, 1)
    h = max(c.winfo_height() - 8, 1)

    def xpos(t):
        return 1 + w * (t - start) / max(0.001, end - start)

    c.delete("all")
    for y in (4, 4 + h / 2, h + 4):
        c.create_line(0, y, w, y, fill=colors.EDGE, dash=(3, 5))
    parts = []
    last = None
    for t, v in series:
        if t < start or t > end:
            continue
        if last is None or t - last > 5:
            parts.append([])
        last = t
        parts[-1].extend((xpos(t), 4 + h * (1 - max(0, min(v / top, 1)))))
    for coords in parts:
        if len(coords) > 2:
            c.create_polygon(
                coords[0],
                h + 4,
                *coords,
                coords[-2],
                h + 4,
                fill=colors.TEAL_FILL if color == colors.MINT else colors.BLUE_FILL,
            )
            c.create_line(*coords, fill=color, width=2)
        else:
            x, y = coords
            c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline="")
    for t in markers:
        if start <= t <= end:
            c.create_line(
                xpos(t), 0, xpos(t), h + 7, fill=colors.RED, dash=(3, 2), width=4
            )
    if focus is not None and start <= focus <= end:
        c.create_line(xpos(focus), 0, xpos(focus), h + 7, fill=colors.GOLD, width=2)


class Window:
    def __init__(self, app):
        self.app = app
        app.title("FreezeScope   /   Диагностика Windows")
        import tkinter.font as fonts

        self.zoom = max(
            1.0,
            round(fonts.Font(family="Segoe UI", size=10).metrics("linespace") / 17, 2),
        )
        work = (c.c_long * 4)()
        u.SystemParametersInfoW(48, 0, work, 0)
        self.area = (
            work[2] - work[0] or app.winfo_screenwidth(),
            work[3] - work[1] or app.winfo_screenheight(),
        )
        sw, sh = self.area
        self.origin = work[0], work[1]
        self.center(app, 1260, 835)
        app.minsize(min(590, sw - 28), min(410, sh - 59))
        app.iconbitmap(str(Path(__file__).with_name("scope.ico")))
        self.theme_path = home / "theme.txt"
        self.theme_mode = skin.read_mode(self.theme_path)
        self.theme = skin.resolve(self.theme_mode)
        skin.apply_theme(app, self.theme, self.zoom)
        app.bind(
            "<Map>",
            lambda e: (
                skin.titlebar(e.widget)
                if isinstance(e.widget, (tk.Tk, tk.Toplevel))
                else None
            ),
            add="+",
        )
        self.folder = root
        self.archive = home / "archive.txt"
        if self.archive.exists():
            path = Path(self.archive.read_text(encoding="utf8"))
            if path.is_dir():
                self.folder = path
        self.key = None
        self.cache = {}
        self.jobs = queue.Queue()
        self.generation = 0
        self.scanid = 0
        self.history = [deque(maxlen=60) for _ in range(4)]
        self.nav = []
        rail = pack(
            box(app, colors.SIDE, width=round(223 * self.zoom)), "left", fill="y"
        )
        rail.pack_propagate(False)
        skin.logo(rail, self.zoom)
        self.pages = {
            6: "Диагностика",
            0: "Показатели",
            1: "Архив и анализ",
            2: "Журналы",
            4: "Видеокарты",
            5: "Дампы",
            3: "Настройки",
        }
        self.order = list(self.pages)
        for pos, (i, text) in enumerate(self.pages.items()):
            if pos in (0, 3, 6):
                title = {0: "ОБЗОР", 3: "ИНСТРУМЕНТЫ", 6: "ПРИЛОЖЕНИЕ"}[pos]
                pack(
                    label(rail, title, 8, "#92a2c2", True),
                    anchor="w",
                    padx=24,
                    pady=(8 if pos == 0 else 17, 6),
                )
            glyph = (
                "\ue9d9",
                "\ue9f9",
                "\ue81c",
                "\ue8fd",
                "\ue7f4",
                "\ue7ba",
                "\ue713",
            )[pos]
            b = skin.Nav(rail, text, glyph, lambda i=i: self.page(i), self.zoom)
            pack(b, fill="x", padx=11, pady=2)
            self.nav.append(b)
        pack(
            label(rail, f"FreezeScope  {VERSION}", 9, "#9fb0ce"),
            "bottom",
            padx=22,
            pady=(6, 18),
            anchor="w",
        )
        pack(
            label(rail, "●   Локальные данные", 9, "#8ce0ca"),
            "bottom",
            padx=22,
            anchor="w",
        )
        main = pack(box(app), fill="both", expand=True, padx=23, pady=18)
        top = line(main)
        self.heading = pack(label(top, "", 20, colors.WHITE, True), "left")
        self.switch = pack(
            btn(top, "Начать запись", self.toggle, colors.MINT, colors.BG), "right"
        )
        self.status = pack(label(top, "", 10, colors.DIM), "right", padx=14)
        self.help_button = pack(btn(top, "Как читать?", self.explain_page), "right")
        app.bind("<F1>", lambda e: self.explain_page())
        pack(box(main, colors.BG, height=1), fill="x", pady=8)
        self.rail = rail
        self.main = main
        self.top = top
        self.now_label = label(main, "", 11, colors.MINT, True)
        self.clock_inline = None
        self.update_clock()
        self.menu = ttk.Combobox(
            main,
            state="readonly",
            values=list(self.pages.values()),
            font=("Segoe UI", 11),
        )
        self.menu.bind(
            "<<ComboboxSelected>>", lambda e: self.page(self.order[self.menu.current()])
        )
        self.compact = None
        viewport = pack(box(main), expand=True, fill="both")
        self.canvas = tk.Canvas(
            viewport, bg=colors.BG, highlightthickness=0, width=1, height=1
        )
        self.vbar = ttk.Scrollbar(viewport, command=self.canvas.yview)
        self.hbar = ttk.Scrollbar(
            viewport, orient="horizontal", command=self.canvas.xview
        )
        self.canvas.configure(
            yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set
        )
        viewport.grid_propagate(False)
        viewport.columnconfigure(0, weight=1)
        viewport.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.body = box(self.canvas)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.settle = None
        self.pending = None
        self.canvas.bind("<Configure>", self.layout)
        self.body.bind("<Configure>", self.layout)
        app.bind("<<TableSizeChanged>>", self.layout)
        app.bind(
            "<Configure>",
            lambda e: (
                self.layout()
                if getattr(e.widget, "master", None) is self.body
                else None
            ),
            add="+",
        )
        app.bind(
            "<Configure>", lambda e: self.layout() if e.widget == app else None, add="+"
        )
        app.bind_all("<MouseWheel>", self.wheel, add="+")
        self.layout()
        self.busy = 0
        self.launch_last = "--last-hang" in sys.argv
        self.page(6)
        self.app.after(400, self.after_boot)
        self.poll()
        self.tick()

    def wheel(self, e):
        if e.widget.winfo_toplevel() != self.app:
            return
        if isinstance(e.widget, (tk.Text, ttk.Treeview, ttk.Combobox)):
            return
        if self.vbar.winfo_ismapped():
            self.canvas.yview_scroll(-int(e.delta / 120), "units")

    def layout(self, *args):
        if self.settle is not None:
            self.app.after_cancel(self.settle)
        self.settle = self.app.after(90, self.settle_layout)
        if self.pending is None:
            self.pending = self.app.after_idle(self.resize)

    def settle_layout(self):
        self.settle = None
        if self.pending is None:
            self.resize()

    def update_clock(self):
        now = dt.datetime.now()
        self.now_label.configure(text=now.strftime("Сейчас   %d.%m.%Y   ·   %H:%M:%S"))
        self.app.after(1000 - now.microsecond // 1000, self.update_clock)

    def arrange_clock(self, small):
        # Keep the clock outside the scrolling page, even on compact displays.
        needed = sum(
            w.winfo_reqwidth()
            for w in (self.help_button, self.status, self.switch, self.now_label)
        )
        if not small:
            needed += self.heading.winfo_reqwidth()
        inline = self.main.winfo_width() >= needed + 80
        mode = (inline, small)
        if self.clock_inline == mode:
            return
        self.clock_inline = mode
        self.now_label.pack_forget()
        if inline:
            self.now_label.pack(
                in_=self.top, side="left", padx=(0 if small else 24, 10)
            )
        else:
            self.now_label.pack(before=self.top, anchor="w", pady=(0, 5))

    def resize(self):
        self.pending = None
        width = self.app.winfo_width()
        height = self.app.winfo_height()
        if width < 10:
            return
        z = self.zoom
        small = width < 1070 * z or height < 639 * z
        help_text = "?" if width < 560 * z else "Как читать?"
        if self.help_button["text"] != help_text:
            self.help_button.configure(text=help_text)
        if self.compact != small:
            self.compact = small
            if small:
                self.rail.pack_forget()
                self.menu.pack(before=self.top, fill="x", pady=(0, 6))
                self.heading.pack_forget()
            else:
                self.menu.pack_forget()
                self.rail.pack(side="left", before=self.main, fill="y")
                self.heading.pack(side="left")
            self.main.pack_configure(padx=10 if small else 23, pady=8 if small else 18)
        margin = max(
            10 if small else 24,
            round(
                (width - (0 if small else self.rail.winfo_reqwidth()) - 1780 * z) / 2
            ),
        )
        if int(self.main.pack_info()["padx"]) != margin:
            self.main.pack_configure(padx=margin)
        self.arrange_clock(small)
        area = self.canvas.master
        aw = area.winfo_width()
        ah = area.winfo_height()
        if aw < 5:
            return
        narrow = aw < 745 * z
        if self.panes:
            host, left, right = self.panes
            wide = aw >= (870 if self.view == 6 else 1175) * z
            if getattr(host, "wide", None) != wide:
                host.wide = wide
                invert = self.view == 6 and not wide
                left.grid(
                    row=1 if invert else 0,
                    column=0,
                    sticky="nsew",
                    pady=(9 if invert else 0, 0),
                )
                right.grid(
                    row=0 if wide or invert else 1,
                    column=1 if wide else 0,
                    sticky="nsew",
                    padx=(12 if wide else 0, 0),
                    pady=(0 if wide or invert else 10, 0),
                )
                host.grid_columnconfigure(
                    0, weight=39 if self.view == 6 else 58, uniform="split"
                )
                host.grid_columnconfigure(
                    1,
                    weight=(61 if self.view == 6 else 42) if wide else 0,
                    uniform="split" if wide else "",
                )
                host.grid_rowconfigure(0, weight=1)
                host.grid_rowconfigure(1, weight=0)
        if self.view == 6 and self.days:
            compact = aw < 760 * z
            for cell in self.stats.winfo_children():
                mark = cell.winfo_children()[0]
                if compact and mark.winfo_manager():
                    mark.pack_forget()
                elif not compact and not mark.winfo_manager():
                    mark.pack(
                        side="left", before=cell.winfo_children()[1], padx=(1, 11)
                    )
                cell.winfo_children()[1].config(
                    wraplength=max(
                        120, int(aw / 3) - round((50 if compact else 92) * z)
                    )
                )
        if self.view == 1 and hasattr(self, "graph") and self.graph.winfo_exists():
            self.graph.config(height=round(max(92 * z, min(ah * 0.31, 320 * z))))
        if self.view == 3:
            for card in self.setting_rows:
                for widget in card.winfo_children():
                    if isinstance(widget, (tk.Label, tk.Checkbutton)):
                        widget.config(
                            wraplength=max(300, card.winfo_width() - 64), justify="left"
                        )

        if self.view == 0:
            cols = 2 if narrow else 4
            for i, (v, canvas, _) in enumerate(self.cards):
                cell = v.master
                cell.master.columnconfigure(
                    i, weight=int(i < cols), uniform="cards" if i < cols else ""
                )
                cell.grid_configure(
                    column=i % cols,
                    row=i // cols,
                    padx=(0, 7 if (i + 1) % cols else 0),
                    pady=3,
                )
                canvas.configure(
                    height=round(
                        34 * z if narrow else max(52 * z, min(ah * 0.115, 135 * z))
                    )
                )
        if self.view == 0 and not narrow:
            self.hint.configure(
                wraplength=max(160, min(round(560 * z), aw - round(190 * z)))
            )
        for widget in self.body.winfo_children():
            if isinstance(widget, tk.Label):
                widget.config(wraplength=max(320, aw - 32))
        for row in self.body.winfo_children():
            if not isinstance(row, tk.Frame):
                continue
            widgets = row.winfo_children()
            buttons = [
                b
                for b in widgets
                if isinstance(b, (ttk.Button, ttk.Combobox, tk.Entry))
            ]
            if len(buttons) < 2:
                continue
            # Flow toolbar controls onto more rows when the available width shrinks.
            if not hasattr(row, "flow"):
                row.flow = [
                    (w, dict(w.pack_info()))
                    for w in widgets
                    if w.winfo_manager() == "pack"
                ]
            wrap = sum(w.winfo_reqwidth() + 14 for w, opt in row.flow) > aw - 20
            mode = (
                wrap,
                aw if wrap else 0,
                tuple(w.winfo_reqwidth() for w, _ in row.flow),
            )
            if getattr(row, "mode", None) == mode:
                continue
            row.mode = mode
            for w, _ in row.flow:
                w.pack_forget()
                w.place_forget()
            if wrap:
                y = used = tall = 0
                for w, _ in row.flow:
                    need = w.winfo_reqwidth() + 8
                    if used and used + need > aw - 22:
                        y += tall + 5
                        used = tall = 0
                    w.place(x=used, y=y)
                    used += need
                    tall = max(tall, w.winfo_reqheight())
                row.configure(height=y + tall + 2)
            else:
                for w, opt in row.flow:
                    w.pack(**opt)
        mh = self.body.winfo_reqheight()
        mw = int((525 if self.view in (0, 4, 5) else 560) * z)
        vert = mh > ah
        hor = mw > aw - (18 if vert else 0)
        vert = mh > ah - (18 if hor else 0)
        if vert:
            self.vbar.grid(row=0, column=1, sticky="ns")
        else:
            self.vbar.grid_remove()
        if hor:
            self.hbar.grid(row=1, column=0, sticky="ew")
        else:
            self.hbar.grid_remove()
        w = max(mw, aw - (self.vbar.winfo_reqwidth() if vert else 0))
        h = max(mh, ah - (self.hbar.winfo_reqheight() if hor else 0))
        if self.view == 0:
            row = self.hint.master
            if narrow:
                row.winfo_children()[0].pack_configure(
                    side="top", anchor="w", pady=(0, 6)
                )
                self.hint.configure(wraplength=max(300, w - 50))
            else:
                row.winfo_children()[0].pack_configure(side="right", pady=0)
        self.canvas.itemconfigure(self.window, width=w, height=h)
        self.canvas.configure(scrollregion=(0, 0, w, h))
        if getattr(self, "checked_size", None) != (self.view, aw, ah, mh, w, h):
            self.checked_size = (self.view, aw, ah, mh, w, h)
            self.app.after(45, self.verify_height)

    def verify_height(self):
        if (
            self.body.winfo_reqheight() > self.body.winfo_height() + 1
            and self.pending is None
        ):
            self.pending = self.app.after(30, self.resize)

    def toggle(self):
        try:
            if time.monotonic() < self.busy:
                return
            toggle()
            if flag.exists():
                self.folder = root
                self.key = None
                self.archive.write_text(str(root), encoding="utf8")
                self.page(0)
            self.busy = time.monotonic() + 2
            self.update_status()
        except Exception as e:
            messagebox.showerror("Запись", str(e))

    def update_status(self):
        on = flag.exists()
        live = active()
        text = (
            "Идёт запись"
            if live
            else (
                "Нет данных"
                if on and running()
                else (
                    "Пауза после выхода"
                    if on
                    else "Остановка" if running() else "Выключено"
                )
            )
        )
        self.status.config(
            text="●   " + text,
            fg=colors.MINT if live else colors.GOLD if on else colors.DIM,
        )

        self.switch.config(
            text="■   Остановить" if on else "●   Начать запись",
            style=skin.action_style(self.top, "Stop" if on else "Primary"),
            state=(
                "disabled"
                if (not on and running()) or time.monotonic() < self.busy
                else "normal"
            ),
        )
        if self.view == 6:
            self.update_banner()
            if not self.days and live and self.folder == root:
                self.page(6)
        if self.view == 3:
            self.autovar.set(auto())

    def sync_theme(self):
        theme = skin.resolve(self.theme_mode)
        if theme != self.theme:
            replace = skin.apply_theme(self.app, theme, self.zoom)
            self.theme = theme
            if self.view == 0:
                self.cards = [
                    (v, canvas, replace.get(col, col)) for v, canvas, col in self.cards
                ]
            for canvas in [getattr(self, "gplot", None)] + [
                c for _, c, _ in getattr(self, "cards", [])
            ]:
                if canvas and canvas.winfo_exists() and hasattr(canvas, "series"):
                    pts, col, top, marks = canvas.series
                    draw(canvas, pts, replace.get(col, col), top, marks)
            self.layout()
        if self.view == 3:
            active = skin.MODES[theme].lower()
            info = (
                f"Сейчас в Windows выбрана {active} тема приложений. FreezeScope будет следовать её изменениям."
                if self.theme_mode == "system"
                else "Тема закреплена для FreezeScope. Настройки Windows на неё не влияют."
            )
            if self.theme_info["text"] != info:
                self.theme_info.configure(text=info)

    def select_theme(self, event=None):
        mode = list(skin.MODES)[self.theme_picker.current()]
        try:
            self.theme_path.write_text(mode, encoding="utf-8")
        except OSError as error:
            self.theme_picker.set(skin.MODES[self.theme_mode])
            messagebox.showerror(
                "Тема оформления", f"Не удалось сохранить выбор.\n{error}"
            )
            return
        self.theme_mode = mode
        self.sync_theme()

    def tick(self):
        try:
            if self.theme_mode == "system":
                self.sync_theme()
            self.update_status()
            if self.view == 0:
                self.refresh()
            if self.view == 4:
                self.grefresh()
        finally:
            if (
                abs(
                    self.body.winfo_height()
                    - max(self.body.winfo_reqheight(), self.canvas.winfo_height())
                )
                > 1
            ):
                self.layout()
            self.app.after(2000, self.tick)

    def page(self, num):
        self.checked_size = None
        self.panes = None
        self.view = num
        if getattr(self, "home_stop", None):
            self.home_stop.set()
        if getattr(self, "delay_task", None):
            self.app.after_cancel(self.delay_task)
            self.delay_task = None
        self.menu.current(self.order.index(num))
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        self.layout()
        if num != 1:
            self.jump_time = None
            self.requested = None
        self.generation += 1
        self.scanid += 1
        for w in self.body.winfo_children():
            w.destroy()
        for i, b in zip(self.order, self.nav):
            b.selected = i == num
            b.draw()
        self.heading.config(text=self.pages[num])
        [
            self.overview,
            self.results,
            self.logs,
            self.settings,
            self.cards_page,
            self.dump_page,
            self.diagnosis,
        ][num]()

    def center(self, window, width, height):
        sw, sh = self.area
        width = min(round(width * self.zoom), sw - 28)
        height = min(round(height * self.zoom), sh - 64)
        x = self.origin[0] + max(0, (sw - width - 16) // 2)
        y = self.origin[1] + max(0, (sh - height - 40) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")

    def after_boot(self):
        if not (root.parent / "episodes.db").exists():
            return

        def work():
            try:
                flight.recover(root, running)
                row = flight.unread(root)
                if row:
                    self.app.after(0, lambda: self.episodes(row[0]))
            except flight.ERRORS:
                pass

        threading.Thread(target=work, daemon=True).start()

    def mark_lag(self):
        try:
            if not running():
                raise ValueError("Сначала начните запись.")
            flight.mark(root)
            self.episodes()
        except flight.ERRORS as exc:
            messagebox.showinfo("Отметить лаг", str(exc))

    def episodes(self, key=None):
        try:
            book = flight.Browser(root, key)
        except flight.ERRORS as exc:
            messagebox.showerror("Эпизоды", str(exc))
            return
        old = getattr(self, "case_window", None)
        if old and old.winfo_exists():
            old.destroy()
        win = self.case_window = tk.Toplevel(self.app, bg=colors.BG)
        win.title("FreezeScope   /   Чёрный ящик")
        sw, sh = self.area
        self.center(win, 870, 740)
        win.bind("<Escape>", lambda e: win.destroy())
        bar = pack(box(win, padx=14, pady=12), fill="x")
        pack(label(bar, "Эпизоды", 15, colors.WHITE, True), "left")
        pack(btn(bar, "Закрыть", win.destroy), "right")
        select = pack(ttk.Combobox(win, state="readonly"), fill="x", padx=14, pady=4)
        actions = pack(box(win, padx=14, pady=8), fill="x")

        def export():
            if not book.shared:
                return
            f = filedialog.asksaveasfilename(
                parent=win,
                defaultextension=".txt",
                initialfile="FreezeScope-summary.txt",
            )
            if f:
                try:
                    Path(f).write_text(book.shared, encoding="utf-8-sig")
                except OSError as e:
                    messagebox.showerror("Экспорт", str(e), parent=win)

        def pin():
            try:
                book.toggle()
            except flight.ERRORS as e:
                messagebox.showerror("Эпизоды", str(e), parent=win)
            else:
                draw_case()

        toggle = pack(btn(actions, "Закрепить", pin), "left")
        save = pack(btn(actions, "Сводка без имён", export), "left", padx=8)
        pack(
            label(
                win,
                "Храним 100 последних разборов и все закреплённые. Имена процессов остаются в локальной базе.",
                9,
                colors.DIM,
                wraplength=460,
                justify="left",
            ),
            anchor="w",
            padx=14,
            pady=(0, 8),
        )
        text = self.readable(win, 10)

        def draw_case():
            select.configure(values=book.labels)
            if book.rows:
                select.current(book.index)
            else:
                select.set("Пока нет эпизодов")
            toggle.configure(
                text="Открепить" if book.pinned else "Закрепить",
                state="normal" if book.key else "disabled",
            )
            save.configure(state="normal" if book.shared else "disabled")
            text.configure(state="normal")
            text.delete("1.0", "end")
            for n, s in enumerate(book.body.splitlines()):
                text.insert(
                    "end",
                    s + "\n",
                    (
                        "check"
                        if n == 0
                        else "sub" if s.isupper() or s.startswith("ЛЕНТА") else "body"
                    ),
                )
            text.configure(state="disabled")
            text.yview_moveto(0)

        def choose(e):
            book.select(select.current())
            draw_case()

        def refresh():
            try:
                if book.reload():
                    draw_case()
            except flight.ERRORS:
                pass
            win.after(2500, refresh)

        select.bind("<<ComboboxSelected>>", choose)
        draw_case()
        win.after(2500, refresh)

    def preferences(self, parent):
        row = pack(box(parent, colors.PANEL), fill="x", pady=6)
        d, m = flight.current_limits(root)

        def field(name, items, value):
            pack(label(row, name, 10, colors.DIM), "left", padx=(0, 5))
            w = pack(
                ttk.Combobox(row, values=items, width=6, state="readonly"),
                "left",
                padx=(0, 12),
            )
            w.set(value)
            return w

        days = field("Дней", flight.DAYS, d)
        mib = field("МиБ", flight.MIB, m)

        def apply():
            try:
                flight.limits(root, (int(days.get()), int(mib.get())))
            except flight.ERRORS as e:
                messagebox.showerror("Хранение", str(e))
            else:
                save.configure(text="Сохранено")

        save = pack(btn(row, "Применить", apply), "left")
        for w in [days, mib]:
            w.bind("<<ComboboxSelected>>", lambda e: save.configure(text="Применить"))

    def diagnosis(self):
        self.home_data = None
        self.home_info = None
        self.home_stop = threading.Event()
        self.home_groups = dict(index(self.folder))
        self.days = []
        for day in sorted({k[19:27] for k in self.home_groups}, reverse=True):
            try:
                dt.datetime.strptime(day, "%Y%m%d")
            except ValueError:
                continue
            self.days.append(day)
        banner = pack(box(self.body, colors.BG, padx=0, pady=0), fill="x", pady=(0, 12))
        self.guide_title = pack(
            label(banner, "", 13, colors.WHITE, True, justify="left", wraplength=470),
            fill="x",
        )
        self.guide_note = pack(
            label(banner, "", 10, colors.DIM, justify="left", wraplength=470),
            fill="x",
            pady=(4, 0),
        )
        banner.bind(
            "<Configure>",
            lambda e: [
                w.configure(wraplength=max(260, e.width - 44))
                for w in (self.guide_title, self.guide_note)
            ],
        )
        if self.days:
            self.guide_title.pack_forget()
            self.guide_note.pack_configure(pady=0)
        self.update_banner()
        tools = line(self.body)
        tools.pack_configure(pady=(0, 10))
        pack(btn(tools, "Отметить лаг", self.mark_lag, colors.MINT), "left")
        pack(btn(tools, "Эпизоды", self.episodes), "left", padx=8)
        pack(label(tools, "Ctrl+Shift+F8", 9, colors.DIM), "left")
        if not self.days:
            self.guide_intro()
            return
        row = line(self.body)
        pack(label(row, "Дата поиска", 10, colors.DIM), "left", padx=(0, 7))
        self.day_pick = pack(
            ttk.Combobox(
                row,
                state="readonly",
                width=13,
                values=[
                    dt.datetime.strptime(d, "%Y%m%d").strftime("%d.%m.%Y")
                    for d in self.days
                ],
            ),
            "left",
        )
        self.day_pick.current(
            self.days.index(self.last_day)
            if getattr(self, "last_day", None) in self.days
            else 0
        )
        self.day_pick.bind("<<ComboboxSelected>>", lambda e: self.load_day())
        pack(label(row, "Время поиска", 10, colors.DIM), "left", padx=(14, 6))
        self.time_pick = pack(
            tk.Entry(
                row,
                width=9,
                font=("Segoe UI", 11),
                bg=colors.PANEL,
                fg=colors.WHITE,
                insertbackground=colors.BLUE,
                highlightcolor=colors.BRAND,
                highlightthickness=1,
                highlightbackground=colors.EDGE,
                relief="flat",
                justify="center",
            ),
            "left",
            ipady=6,
        )
        self.time_pick.bind("<Return>", lambda e: self.by_time())
        pack(btn(row, "Найти", self.by_time), "left", padx=6)
        self.find_hang = pack(
            btn(row, "Последнее зависание", self.last_hang, colors.MINT, colors.BG),
            "left",
            padx=3,
        )
        pack(btn(row, "Обновить", lambda: self.page(6)), "right")
        pack(
            btn(
                row,
                "Свои записи" if self.folder != root else "Из папки",
                lambda: (
                    self.select_folder(root)
                    if self.folder != root
                    else self.select_folder()
                ),
            ),
            "right",
            padx=6,
        )
        self.stats = pack(box(self.body), fill="x", pady=(14, 12))
        self.stat_values = []
        for i, (title, icon, fg, bg) in enumerate(
            [
                ("Без ответа", "\ue7ba", colors.RED, colors.RED_FILL),
                ("Высокая нагрузка", "\ue9f9", colors.GOLD, colors.GOLD_FILL),
                ("Сеансы записи", "\ue81c", colors.BLUE, colors.SOFT),
            ]
        ):
            self.stats.columnconfigure(i, weight=1, uniform="stats")
            cell = Card(self.stats, padx=12, pady=11)
            cell.grid(column=i, row=0, sticky="nsew", padx=(0, 10 if i < 2 else 0))
            mark = pack(
                tk.Canvas(
                    cell,
                    width=round(38 * self.zoom),
                    height=round(38 * self.zoom),
                    highlightthickness=0,
                    bg=colors.PANEL,
                ),
                "left",
                padx=(1, 11),
            )
            mark.create_oval(
                0, 0, round(37 * self.zoom), round(37 * self.zoom), fill=bg, outline=""
            )
            mark.create_text(
                round(18.5 * self.zoom),
                round(18.5 * self.zoom),
                text=icon,
                font=("Segoe MDL2 Assets", 14),
                fill=fg,
            )
            pack(label(cell, title, 10, colors.DIM), fill="x")
            self.stat_values.append(
                pack(label(cell, "—", 16, colors.WHITE, True), fill="x")
            )
        self.progress = label(self.body, "", 10, colors.DIM, justify="left")

        left, right = self.panels()

        pack(
            label(left, "События дня", 13, colors.WHITE, True),
            fill="x",
            padx=13,
            pady=(13, 4),
        )
        self.count_note = pack(
            label(
                left,
                "",
                9,
                colors.DIM,
                wraplength=round(245 * self.zoom),
                justify="left",
            ),
            fill="x",
            padx=13,
            pady=(0, 10),
        )
        self.moments = tree(left, [("Время", 82), ("Наблюдение", 222)], 4)
        self.moments.bind("<<TreeviewSelect>>", self.pick_moment)
        self.moments.bind("<Double-1>", lambda e: self.more_info())
        self.moments.tag_configure("end", foreground=colors.BLUE)
        pack(
            btn(left, "Поиск по всему архиву", self.search_archive),
            "bottom",
            fill="x",
            padx=10,
            pady=10,
        )
        self.guide_tools = pack(
            box(right, colors.PANEL, padx=12, pady=10), "bottom", fill="x"
        )
        self.more_btn = pack(
            btn(
                self.guide_tools, "Подробности", self.more_info, colors.MINT, colors.BG
            ),
            "left",
        )
        self.hour_btn = pack(
            btn(self.guide_tools, "График за час", self.hour_view), "left", padx=6
        )
        self.response = pack(
            tk.Canvas(
                right,
                width=1,
                height=round(97 * self.zoom),
                bg=colors.PANEL,
                highlightthickness=0,
            ),
            "bottom",
            fill="x",
            padx=14,
        )
        self.response.bind("<Configure>", self.paint_response)
        self.event_time = pack(
            label(right, "Событие не выбрано", 11, colors.BLUE, True, justify="left"),
            fill="x",
            padx=17,
            pady=(10, 0),
        )
        self.event_time.bind(
            "<Configure>",
            lambda e: self.event_time.config(wraplength=max(180, e.width - 4)),
        )
        self.guide_text = self.readable(right, 10)
        self.more_btn.config(state="disabled")
        self.hour_btn.config(state="disabled")
        if getattr(self, "launch_last", False):
            self.launch_last = False
            self.last_hang()
        else:
            self.load_day()

    def update_banner(self):
        external = self.folder != root
        if flag.exists():
            title = (
                "Запись идёт в фоне" if active() else "Проверяем, поступают ли данные"
            )
            note = (
                "После задержки отметьте лаг. Чёрный ящик работает и при закрытом окне."
            )
        elif self.days:
            title = "Что происходило во время зависания?"
            note = "Выберите время сбоя или найдите последнее зависание автоматически."
        else:
            title = "Как поймать зависание?"
            note = "Сейчас нет записей. Начните запись до следующего сбоя, чтобы сохранить то, что происходило перед ним."
        if external:
            note += "  Открыт внешний архив."
        if self.guide_title.cget("text") != title:
            self.guide_title.config(text=title)
        if self.guide_note.cget("text") != note:
            self.guide_note.config(text=note)

    def readable(self, parent, height):
        area = pack(box(parent, colors.PANEL), fill="both", expand=True)
        text = tk.Text(
            area,
            bg=colors.PANEL,
            fg=colors.WHITE,
            wrap="word",
            height=height,
            width=1,
            padx=17,
            pady=13,
            spacing3=5,
            relief="flat",
            font=("Segoe UI", 11),
            selectbackground=colors.EDGE,
        )
        bar = pack(ttk.Scrollbar(area, command=text.yview), "right", fill="y")

        def scroll(first, last):
            if float(first) > 0 or float(last) < 0.9999:
                if not bar.winfo_manager():
                    bar.pack(side="right", fill="y", before=text)
            elif bar.winfo_manager():
                bar.pack_forget()
            bar.set(first, last)

        text.config(yscrollcommand=scroll)
        for name, color, size in (
            ("hang", colors.WHITE, 16),
            ("check", colors.WHITE, 16),
            ("clear", colors.MINT, 15),
            ("unknown", colors.WHITE, 15),
            ("tag", colors.BLUE, 10),
            ("sub", colors.BLUE, 9),
            ("hint", colors.DIM, 9),
        ):
            text.tag_configure(
                name,
                foreground=color,
                font=("Segoe UI", size, "normal" if name == "hint" else "bold"),
                spacing1=9 if name == "sub" else 2,
            )
        pack(text, fill="both", expand=True)
        return text

    def put_answer(self, lines):
        txt = self.guide_text
        txt.config(state="normal")
        txt.delete("1.0", "end")
        for message, tag in lines:
            txt.insert("end", message + "\n", tag)
        txt.config(state="disabled")
        txt.yview_moveto(0)
        self.layout()

    def guide_intro(self):
        row = line(self.body)
        pack(btn(row, "Обновить", lambda: self.page(6)), "left")
        pack(btn(row, "Открыть архив", self.select_folder), "left", padx=8)
        if self.folder != root:
            pack(btn(row, "Свои записи", lambda: self.select_folder(root)), "left")
        pack(box(self.body, height=12), fill="x")
        self.guide_text = self.readable(
            pack(Card(self.body), fill="both", expand=True), 17
        )
        self.put_answer(
            [
                ("ПЕРВЫЙ ЗАПУСК", "tag"),
                ("1    Нажмите «Начать запись»", "unknown"),
                (
                    "Дождитесь статуса «Идёт запись». Можно закрыть окно и работать как обычно. Чтобы завершить запись, откройте программу и нажмите «Остановить».",
                    "body",
                ),
                ("2    Запомните примерное время", "unknown"),
                (
                    "Когда всё снова заработает, вернитесь на эту страницу и нажмите «Обновить». Если компьютер пришлось перезапустить, найдите последний замер предыдущего сеанса.",
                    "body",
                ),
                ("3    Прочитайте вывод и проверьте одну версию", "unknown"),
                (
                    "Например, если браузер молчал, а панель задач отвечала, сначала стоит повторить действия без тяжёлой вкладки. Результаты появятся здесь.",
                    "body",
                ),
                (
                    "Журналы остаются на этом ПК. Нужны 2 ГиБ свободного места. Настройки хранения и автозапуска доступны в разделе «Настройки».",
                    "hint",
                ),
            ]
        )

    def show_progress(self, text):
        self.progress.config(text=text)
        if text:
            self.progress.pack(before=self.panes[0], fill="x", pady=(0, 8))
        else:
            self.progress.pack_forget()
        self.layout()

    def load_day(self):
        if getattr(self, "delay_task", None):
            self.app.after_cancel(self.delay_task)
            self.delay_task = None
        self.home_stop.set()
        self.home_stop = threading.Event()
        self.generation += 1
        self.home_info = self.home_data = None
        self.paint_response()
        self.home_choice = None
        self.event_time.config(text="Событие не выбрано")
        self.last_day = self.days[self.day_pick.current()]
        day = self.last_day
        self.time_pick.delete(0, "end")
        self.moments.delete(*self.moments.get_children())
        self.more_btn.config(state="disabled")
        self.hour_btn.config(state="disabled")
        self.count_note.config(text="Читаю записи за день…")
        self.find_hang.config(state="disabled", text="Последнее зависание")
        self.show_progress(
            text="Ищу задержки окон, перерывы записи и длительную нагрузку…"
        )
        self.put_answer([("Проверяю записи…", "unknown")])
        blocks = self.home_groups
        stop = self.home_stop

        def ready(data):
            if data is None:
                return
            self.home_data = data
            self.find_hang.config(state="normal")
            self.choices = data.findings + data.ends
            self.count_note.config(text="Выберите событие для разбора")
            for widget, num in zip(
                self.stat_values,
                (
                    sum(m.hang for m in data.findings),
                    sum(
                        not m.hang and m.kind != "Пауза в записи" for m in data.findings
                    ),
                    len(data.ends),
                ),
            ):
                widget.config(text=str(num))
            self.show_progress(f"Ошибок чтения   {data.errors}" if data.errors else "")
            for idx, moment in enumerate(self.choices):
                tag = (
                    "end"
                    if moment in data.ends
                    else ("0" if moment.kind.startswith("Окно") else "1")
                )
                self.moments.insert(
                    "",
                    "end",
                    iid=str(idx),
                    values=(clock(moment.at), moment.description),
                    tags=(tag,),
                )
            if self.choices:
                self.moments.selection_set("0")
            else:
                self.put_answer(
                    [
                        ("Нет подходящих замеров", "unknown"),
                        (
                            "Выберите другую дату или откройте «Архив и анализ» для проверки остальных журналов.",
                            "body",
                        ),
                    ]
                )

        self.async_load(lambda: guide.scan(blocks, day, stop.is_set), ready)

    def search_archive(self):
        self.groups = self.home_groups
        self.scan()

    def pick_moment(self, *_):
        sel = self.moments.selection()
        if not sel or not self.home_data:
            return
        self.open_moment(self.choices[int(sel[0])])

    def by_time(self):
        if not self.home_data:
            return
        try:
            m = self.home_data.locate(self.time_pick.get())
        except ValueError as exc:
            messagebox.showinfo("Поиск по времени", str(exc))
            return
        if m in self.choices:
            item = str(self.choices.index(m))
            self.moments.see(item)
            if self.moments.selection() != (item,):
                self.moments.selection_set(item)
                return
        else:
            self.moments.selection_remove(*self.moments.selection())
        self.open_moment(m)

    def open_moment(self, moment):
        self.home_info = None
        self.paint_response()
        self.home_choice = moment
        date = dt.datetime.strptime(moment.key[-11:], "%Y%m%d-%H").strftime("%d.%m.%Y")
        self.event_time.config(
            text=f"Выбранное событие   ·   {date}   ·   {clock(moment.at)}"
        )
        self.more_btn.config(state="disabled")
        self.hour_btn.config(state="normal")
        self.time_pick.delete(0, "end")
        self.time_pick.insert(0, clock(moment.at))
        self.put_answer([("Сопоставляю замеры…", "tag")])
        blocks = self.home_groups
        if getattr(self, "delay_task", None):
            self.app.after_cancel(self.delay_task)

        def ready(info):
            if self.home_choice is not moment:
                return
            self.home_info = info
            self.paint_response()
            self.more_btn.config(state="normal")
            self.put_answer(guide.explanation(info, moment, include_stamp=False))

        def run():
            self.delay_task = None
            self.async_load(
                lambda: incident.inspect(blocks, moment.key, moment.at), ready
            )

        self.delay_task = self.app.after(100, run)

    def more_info(self):
        if self.home_info:
            self.show_incident(self.home_info)

    def hour_view(self):
        self.key = self.home_choice.key
        self.jump_time = self.home_choice.at
        self.page(1)

    def last_hang(self):
        self.home_stop.set()
        self.home_stop = threading.Event()
        stop = self.home_stop
        blocks, days = self.home_groups, self.days
        self.find_hang.config(text="Поиск…", state="disabled")
        self.show_progress(
            text="Проверяю отклик окна и панели задач за все дни, начиная с последнего…"
        )

        def done(result):
            if stop.is_set():
                return
            day, incomplete = result
            self.find_hang.config(text="Последнее зависание", state="normal")
            if day:
                self.day_pick.current(days.index(day))
                self.load_day()
            else:
                if self.home_data is None:
                    self.load_day()
                self.show_progress(
                    text="Повторных пропусков ответа в доступных записях нет. Короткая задержка могла пройти между проверками."
                )
            if incomplete:
                messagebox.showwarning(
                    "Не все записи доступны",
                    "Часть данных не удалось прочитать. Поиск учитывает доступные проверки.",
                )

        self.async_load(lambda: guide.latest_hang(blocks, days, stop.is_set), done)

    def paint_response(self, *_):
        c = self.response
        c.delete("all")
        if not self.home_info:
            return
        checks = self.home_info["checks"]
        w = c.winfo_width()
        z = self.zoom
        if w < 60:
            return

        def note(x, y, text, color=colors.DIM, anchor="w", size=9):
            c.create_text(
                x,
                round(y * z),
                text=text,
                anchor=anchor,
                font=("Segoe UI", size),
                fill=color,
            )

        c.create_line(0, 1, w, 1, fill=colors.EDGE)
        note(2, 15, "Отклик за 30 секунд", colors.WHITE)
        (
            note(w - 3, 15, "●   ответ есть", colors.MINT, "e")
            if w < 350 * z
            else note(w - 135 * z, 15, "●   ответ есть", colors.MINT, "e")
        )
        if w >= 350 * z:
            note(w - 3, 15, "●   нет ответа", colors.RED, "e")
        left = round(106 * z)
        step = (w - left - 3) / 15
        for i, text in enumerate(("Окно", "Панель задач"), 1):
            y = 17 + i * 21
            note(2, y, text)
            for index in range(15):
                states = {
                    r[i] for r in checks if min(14, int((r[0] + 10) / 2)) == index
                }
                fill = (
                    colors.FAIL
                    if "timeout" in states
                    else colors.SUCCESS if "ok" in states else colors.EDGE
                )
                c.create_rectangle(
                    left + index * step,
                    (y - 5) * z,
                    left + (index + 1) * step - 2,
                    (y + 5) * z,
                    fill=fill,
                    outline="",
                )
        note(2, 81, "Серый — нет данных", colors.DIM, size=8)
        note(w - 3, 81, "1 деление ≈ 2 с", colors.DIM, "e", 8)
        c.create_line(
            left + 5 * step - 1,
            29 * z,
            left + 5 * step - 1,
            69 * z,
            fill=colors.WHITE,
            width=1,
        )

    def explain_page(self):
        title, sections = guide.HELP[self.view]
        old = getattr(self, "help_window", None)
        if old and old.winfo_exists():
            old.destroy()
        popup = self.help_window = tk.Toplevel(self.app)
        popup.title("FreezeScope   /   Справка")
        popup.configure(bg=colors.BG, padx=14, pady=14)
        popup.iconbitmap(str(Path(__file__).with_name("scope.ico")))
        popup.geometry(
            f"{min(round(625*self.zoom),self.area[0]-35)}x{min(round(565*self.zoom),self.area[1]-65)}"
        )
        popup.bind("<Escape>", lambda e: popup.destroy())
        pack(
            btn(popup, "Понятно", popup.destroy, colors.MINT, colors.BG),
            "bottom",
            anchor="e",
            pady=(12, 0),
        )
        txt = self.readable(popup, 12)
        txt.insert("end", title + "\n", "unknown")
        for q, answer in sections:
            txt.insert("end", q + "\n", "sub")
            txt.insert("end", answer + "\n")
        txt.config(state="disabled")

    def overview(self):
        self.preview = None
        self.note = pack(label(self.body, "", 10, colors.DIM), fill="x", pady=(0, 12))
        row = line(self.body)
        self.cards = []
        for i, (text, col) in enumerate(
            zip(
                ["ПРОЦЕССОР", "ПАМЯТЬ", "ВИДЕОКАРТА", "ТЕМП. GPU"],
                [colors.MINT, colors.BLUE, colors.PINK, colors.GOLD],
            )
        ):
            row.columnconfigure(i, weight=1, uniform="cards")
            f = Card(row, padx=14, pady=13)
            f.grid(row=0, column=i, sticky="nsew", padx=(0, 8 if i < 3 else 0))
            pack(label(f, text, 9, colors.DIM, True), fill="x")
            v = pack(label(f, "—", 19, col, True), fill="x", pady=4)
            c = pack(
                tk.Canvas(f, width=1, height=46, bg=colors.PANEL, highlightthickness=0),
                fill="x",
            )
            c.bind(
                "<Configure>",
                lambda e: (
                    draw(e.widget, *e.widget.series)
                    if hasattr(e.widget, "series")
                    else None
                ),
            )
            self.cards.append((v, c, col))
        row = line(self.body)
        pack(label(row, "Процессы", 13, colors.WHITE, True), "left", pady=13)
        pack(
            label(row, "Выборка каждые 5 с   ·   CPU за интервал", 9, colors.DIM),
            "right",
        )
        self.pt = tree(
            self.body,
            [
                ("PID", 75),
                ("Приложение", 205),
                ("CPU, с", 86),
                ("RAM, МиБ", 110),
                ("Чтение, МиБ", 117),
                ("Запись, МиБ", 115),
            ],
            5,
        )
        bottom = pack(
            box(self.body, colors.PANEL, padx=14, pady=12), fill="x", pady=(13, 0)
        )
        pack(btn(bottom, "К анализу   →", lambda: self.page(1)), "right")
        self.hint = pack(
            label(bottom, "", 10, colors.DIM, wraplength=490, justify="left"),
            "left",
            fill="x",
        )
        self.app.after_idle(lambda: self.refresh() if self.view == 0 else None)

    def refresh(self):
        live = active()
        if not live and not flag.exists():
            if self.preview is None:
                self.preview = []
                for key, files in index(self.folder):
                    if "system" not in files:
                        continue

                    def tail(k):
                        if k not in files:
                            return []
                        with files[k].open("rb") as f:
                            f.seek(max(0, files[k].stat().st_size - 80000))
                            lines = f.readlines()[-60:]
                        result = []
                        for line in lines:
                            try:
                                result.append(json.loads(line))
                            except ValueError:
                                pass
                        return result

                    a = tail("system")
                    b = tail("gpu")
                    p = tail("process")
                    if not a:
                        continue
                    self.preview = [a, b, p]
                    break
            if self.preview:
                a, b, p = self.preview
                stamp = dt.datetime.fromisoformat(a[-1][0]).strftime(
                    "%d.%m.%Y   /   %H:%M:%S"
                )
                self.note.config(
                    text="Последняя запись   /   "
                    + stamp
                    + "     ·     до 60 последних замеров"
                )
                for i, values in enumerate(
                    (
                        [r.get("cpu") for _, r in a],
                        [100 * (1 - r["avail"] / r["total"]) for _, r in a],
                        [r.get("utilization.gpu") for _, r in b],
                        [r.get("temperature.gpu") for _, r in b],
                    )
                ):
                    v, c, col = self.cards[i]
                    try:
                        vals = [float(z) for z in values if z is not None]
                    except ValueError:
                        vals = []
                    v.config(
                        text=(
                            (fmt(vals[-1]) + (" °C" if i == 3 else " %"))
                            if vals
                            else "—"
                        )
                    )
                    draw(c, vals, col)
                self.populate(p[-1] if p else None)
                self.hint.config(
                    text="Архивный снимок. Для поиска зависаний выберите «К анализу», затем «Весь архив»."
                )
                return
        else:
            self.preview = None
        s = latest("system")
        g = latest("gpu")
        p = latest("process")
        self.note.config(
            text=(
                "Текущие показатели   /   " + dt.datetime.now().strftime("%H:%M:%S")
                if live
                else "Начните запись, чтобы видеть показатели. Предыдущие сеансы доступны в архиве."
            )
        )
        x = s[1] if live and s else {}
        y = (
            g[1]
            if live
            and g
            and time.time() - dt.datetime.fromisoformat(g[0]).timestamp() < 12
            else {}
        )
        for i, val in enumerate(
            [
                x.get("cpu"),
                100 * (1 - x["avail"] / x["total"]) if x else None,
                y.get("utilization.gpu"),
                y.get("temperature.gpu"),
            ]
        ):
            v, c, col = self.cards[i]
            try:
                val = float(val)
                self.history[i].append(val)
                v.config(text=fmt(val) + (" °C" if i == 3 else " %"))
            except (ValueError, TypeError):
                v.config(text="—")
                self.history[i].clear()
            draw(c, list(self.history[i]), col)
        self.populate(p if live else None)
        self.hint.config(
            text=(
                "Запись продолжится после закрытия окна. Для завершения нажмите «Остановить»."
                if live
                else "После зависания откройте нужный час в архиве. Программа покажет время, признаки и возможные причины."
            )
        )

    def populate(self, p):
        if p:
            if getattr(self, "lastproc", None) != p[0] or not self.pt.get_children():
                self.lastproc = p[0]
                self.pt.delete(*self.pt.get_children())
                for pid, n, cpu, mem, r, w, _ in sorted(p[1], key=lambda r: -r[3]):
                    self.pt.insert(
                        "",
                        "end",
                        values=(
                            pid,
                            n,
                            fmt(cpu),
                            fmt(mem / 2**20),
                            fmt(r / 2**20),
                            fmt(w / 2**20),
                        ),
                    )
        else:
            self.pt.delete(*self.pt.get_children())

    def select_folder(self, path=None):
        if not path:
            path = filedialog.askdirectory(title="Папка с файлами FL-*.jsonl")
        if not path:
            return
        path = Path(path)
        if path != root and not index(path):
            messagebox.showinfo("Архив", "Журналы FL-*.jsonl не найдены.")
            return
        self.folder = path
        self.archive.write_text(str(path), encoding="utf8")
        self.key = None
        self.cache.clear()
        self.page(self.view)

    def chooser(self):
        row = line(self.body)
        self.groups = dict(index(self.folder))
        keys = list(self.groups)
        if self.key not in keys:
            self.key = keys[0] if keys else None
        sel = pack(
            ttk.Combobox(
                row,
                state="readonly",
                width=34,
                values=[
                    title(k)
                    + "  ·  старт "
                    + k[12:14]
                    + ":"
                    + k[14:16]
                    + ":"
                    + k[16:18]
                    for k in keys
                ],
            ),
            "left",
        )
        if keys:
            sel.current(keys.index(self.key))

        def choose(e):
            self.key = keys[sel.current()]
            self.page(self.view)

        sel.bind("<<ComboboxSelected>>", choose)
        pack(btn(row, "Обновить", lambda: self.page(self.view)), "left", padx=6)
        pack(btn(row, "Другая папка", self.select_folder), "right")
        if self.folder != root:
            pack(
                btn(row, "Свои записи", lambda: self.select_folder(root)),
                "right",
                padx=5,
            )
        pack(
            label(
                self.body,
                str(self.folder) + "   ·   блоков по часам: " + str(len(keys)),
                9,
                colors.DIM,
            ),
            fill="x",
            pady=(6, 10),
        )
        if not keys:
            pack(
                label(self.body, "Здесь пока нет сеансов", 16, colors.WHITE, True),
                pady=(60, 8),
            )
            pack(
                label(
                    self.body,
                    "Начните запись или выберите папку со старыми журналами.",
                    11,
                    colors.DIM,
                )
            )
        return bool(keys)

    def async_load(self, task, done):
        gen = self.generation

        def run():
            try:
                self.jobs.put((gen, done, task(), None))
            except Exception as e:
                self.jobs.put((gen, done, None, str(e)))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            for _ in range(10):
                if self.jobs.empty():
                    break
                gen, fn, result, error = self.jobs.get()
                if gen != self.generation:
                    continue
                if error:
                    messagebox.showerror("Не удалось прочитать данные", error)
                else:
                    fn(result)
        finally:
            self.app.after(125, self.poll)

    def scan(self):
        if getattr(self, "scanner", None) and self.scanner.winfo_exists():
            self.scanner.lift()
            return
        popup = self.scanner = tk.Toplevel(self.app)
        popup.title("FreezeScope  /  Поиск по архиву")
        popup.configure(bg=colors.BG, padx=16, pady=16)
        popup.geometry(
            f"{min(round(850*self.zoom),self.area[0]-35)}x{min(round(510*self.zoom),self.area[1]-70)}"
        )
        state = pack(
            label(popup, "Читаю архив…", 12, colors.WHITE, True), fill="x", pady=(0, 10)
        )
        tab = tree(popup, [("Дата", 126), ("Время", 100), ("Наблюдение", 460)])
        items = {}
        folder = self.folder

        def choose(*_):
            if tab.selection():
                self.folder = folder
                self.key, self.requested = items[tab.selection()[0]]
                popup.destroy()
                self.page(1)

        pack(
            btn(popup, "Перейти к эпизоду", choose, colors.MINT, colors.BG),
            pady=(12, 0),
            anchor="e",
        )
        tab.bind("<Double-1>", choose)
        tab.bind("<Return>", choose)
        cancel = threading.Event()
        popup.bind("<Destroy>", lambda e: cancel.set() if e.widget == popup else None)
        q = queue.Queue()
        entries = list(self.groups.items())

        def walk():
            for i, (key, files) in enumerate(entries):
                if cancel.is_set():
                    return
                try:
                    found = analyze(files)[0]
                except Exception as e:
                    found = [(2, "—", "Ошибка чтения · " + str(e)[:100], "", "")]
                q.put((i + 1, key, found))

        def poll():
            while not q.empty():
                pos, key, found = q.get()
                for lvl, t, n, *_ in found:
                    item = tab.insert(
                        "",
                        "end",
                        values=(title(key).split()[0], t, n),
                        tags=(str(lvl),),
                    )
                    items[item] = (key, (lvl, t, n))
                state.config(
                    text=f"Проверено блоков   {pos} / {len(entries)}      •      Эпизодов   {len(items)}"
                )
                if pos == len(entries):
                    return
            popup.after(150, poll)

        threading.Thread(target=walk, daemon=True).start()
        poll()

    def panels(self):
        host = pack(box(self.body), fill="both", expand=True)
        left = Card(host)
        right = Card(host)
        self.panes = (host, left, right)
        left.grid(row=0, column=0, sticky="nsew")
        right.grid(row=1, column=0, sticky="nsew", pady=(9, 0))
        return left, right

    def results(self):
        if not self.chooser():
            return
        files = self.groups[self.key]
        row = line(self.body)
        self.summary = pack(
            label(row, "Анализирую час…", 11, colors.WHITE, True), "left"
        )
        pack(btn(row, "Весь архив", self.scan), "right", padx=(7, 0))
        self.save = pack(btn(row, "Отчёт TXT", self.export), "right")
        self.save.config(state="disabled")
        self.metric = pack(
            ttk.Combobox(row, width=16, state="readonly"), "right", padx=9
        )
        self.metric.bind("<<ComboboxSelected>>", self.chart)
        self.graph = pack(
            tk.Canvas(self.body, bg=colors.PANEL, height=93, highlightthickness=0),
            fill="x",
            pady=(9, 2),
        )
        self.span = None
        self.focus_second = None
        self.graph.configure(cursor="crosshair")
        self.graph.bind("<Configure>", self.chart)
        self.graph.bind("<Motion>", self.cursor_time)
        self.graph.bind("<Leave>", lambda e: e.widget.delete("cursor"))
        self.graph.bind(
            "<Button-1>",
            lambda e: (
                self.investigate(self.point_time(e))
                if self.span and self.inspect_button.instate(["!disabled"])
                else None
            ),
        )
        self.caption = pack(label(self.body, "", 9, colors.DIM), fill="x", pady=(0, 8))
        toolbar = line(self.body)
        toolbar.pack_configure(pady=(0, 9))
        self.when = tk.StringVar(value=self.key[-2:] + ":00:00")
        pack(label(toolbar, "Время", 10, colors.DIM), "left", padx=(0, 8))
        entry = pack(
            tk.Entry(
                toolbar,
                textvariable=self.when,
                width=10,
                bg=colors.PANEL,
                fg=colors.WHITE,
                insertbackground=colors.BLUE,
                highlightcolor=colors.BRAND,
                highlightthickness=1,
                highlightbackground=colors.EDGE,
                font=("Segoe UI", 11),
                relief="flat",
                justify="center",
            ),
            "left",
            ipady=6,
        )
        entry.bind("<Return>", lambda e: self.investigate())
        self.inspect_button = pack(
            btn(toolbar, "Разбор эпизода", self.investigate, colors.MINT, colors.BG),
            "left",
            padx=8,
        )
        self.end_button = pack(
            btn(toolbar, "Конец записи", lambda: self.investigate(self.last_sample)),
            "left",
        )
        self.end_button.config(state="disabled")
        left, right = self.panels()
        self.table = tree(left, [("Время", 100), ("Тип", 132), ("Наблюдение", 400)], 3)
        self.table.bind("<<TreeviewSelect>>", self.explain)
        self.table.bind("<Return>", lambda e: self.investigate())
        self.table.bind(
            "<Double-1>",
            lambda e: self.investigate() if self.table.identify_row(e.y) else None,
        )
        self.detail = pack(
            tk.Text(
                right,
                width=1,
                height=7,
                bg=colors.PANEL,
                fg=colors.WHITE,
                font=("Segoe UI", 10),
                wrap="word",
                padx=12,
                pady=8,
                relief="flat",
                state="disabled",
            ),
            side="left",
            fill="both",
            expand=True,
        )
        bar = pack(ttk.Scrollbar(right, command=self.detail.yview), "right", fill="y")
        self.detail.config(yscrollcommand=bar.set)
        self.detail.tag_configure(
            "name", foreground=colors.WHITE, font=("Segoe UI", 11, "bold")
        )
        self.detail.tag_configure("tip", foreground=colors.MINT)
        self.curves = {}
        self.issues = []

        def load():
            results = analyze(files)
            last = max((t for t, _ in rows(files.get("pulse"))), default=None)
            if last is None:
                last = max((t for a in results[1].values() for t, _ in a), default=None)
            return results, last

        self.async_load(load, self.show_analysis)

    def show_analysis(self, data):
        (self.issues, self.curves), last = data
        if last is not None:
            self.last_sample = int(last)
            self.end_button.config(state="normal")
            self.when.set(clock(last))
        requested = getattr(self, "requested", None)
        self.requested = None
        self.save.configure(state="normal")
        self.summary.config(text="Эпизодов для проверки  ·  " + str(len(self.issues)))
        self.metric.config(values=list(self.curves))
        if self.curves:
            self.metric.current(0)
            self.chart()
        for i, (lev, t, n, why, tip) in enumerate(self.issues):
            self.table.insert(
                "",
                "end",
                iid=str(i),
                values=(t, ["Нет ответа", "Проверить", "Сбор данных"][lev], n),
                tags=(str(lev),),
            )
        jump = getattr(self, "jump_time", None)
        self.jump_time = None
        if jump is not None:
            self.when.set(clock(jump))
            self.focus_second = jump
            self.chart()
            self.detail.config(state="normal")
            self.detail.insert(
                "end",
                f"Выбрано {clock(jump)}. Жёлтая линия отмечает время на графике. Нажмите «Разбор эпизода», чтобы посмотреть объяснение.",
            )
            self.detail.config(state="disabled")
        elif self.issues:
            idx = next(
                (i for i, item in enumerate(self.issues) if item[:3] == requested), 0
            )
            self.table.selection_set(str(idx))
            self.table.see(str(idx))
        else:
            self.detail.config(state="normal")
            self.detail.insert(
                "end",
                "По доступным данным пороги не превышены. Это не исключает пропущенные события. Каналы в этом блоке\n"
                + ", ".join(channels.get(k, k) for k in self.groups[self.key]),
            )
            self.detail.config(state="disabled")

    def chart(self, *_):
        k = self.metric.get()
        a = self.curves.get(k)
        if not a:
            return
        start = a[0][0]
        self.span = (start, a[-1][0])
        unit = (
            "°C"
            if k == "°C"
            else "%" if k in ["CPU", "GPU", "RAM", "Commit", "DPC"] else "мс"
        )
        unit = GPU_UNITS.get(k.split(" #")[0], unit)
        peak = max(v for t, v in a)
        markers = []
        for lev, t, *_ in self.issues:
            if lev == 0:
                h, m, s = map(int, t.split(":"))
                markers.append(3600 * h + 60 * m + s)
        timeline(
            self.graph,
            a,
            start,
            a[-1][0],
            max(1, peak) if unit not in ("%", "°C") else max(100, peak),
            colors.MINT,
            markers,
            self.focus_second,
        )
        self.caption.config(
            text=f"{clock(start)}  —  {clock(a[-1][0])}     /     Пик {peak:.2f} {unit}     /     Красный — тайм-аут   ·   Нажмите на график для разбора"
        )

    def point_time(self, e):
        start, end = self.span
        return int(
            start
            + (end - start) * max(0, min(1, e.x / max(1, e.widget.winfo_width() - 1)))
        )

    def cursor_time(self, e):
        if not self.span:
            return
        c = self.graph
        c.delete("cursor")
        x = e.x
        t = self.point_time(e)
        c.create_line(
            x, 0, x, c.winfo_height(), fill=colors.WHITE, tags="cursor", dash=(2, 2)
        )
        item = c.create_text(
            x + 6 if x < c.winfo_width() / 2 else x - 6,
            9,
            text=clock(t),
            anchor="nw" if x < c.winfo_width() / 2 else "ne",
            fill=colors.WHITE,
            font=("Segoe UI", 10, "bold"),
            tags="cursor",
        )
        bg = c.create_rectangle(
            *c.bbox(item), fill=colors.BG, outline="", tags="cursor"
        )
        c.tag_lower(bg, item)

    def investigate(self, at=None):
        if (
            self.view != 1
            or not self.groups
            or self.inspect_button.instate(["disabled"])
        ):
            return
        if at is None:
            try:
                at = incident.seconds(self.when.get().strip())
            except ValueError:
                messagebox.showinfo(
                    "Время", "Введите местное время в формате ЧЧ:ММ:СС."
                )
                return
        if at // 3600 != int(self.key[-2:]):
            messagebox.showinfo(
                "Время", "Выберите в списке час, к которому относится это время."
            )
            return
        self.when.set(clock(at))
        self.focus_second = at
        self.chart()
        self.inspect_button.config(state="disabled")
        groups, key = self.groups, self.key
        self.ticket = getattr(self, "ticket", 0) + 1
        ticket = self.ticket

        def ready(info):
            if ticket != self.ticket:
                return
            self.inspect_button.config(state="normal", text="Разбор эпизода")
            if isinstance(info, Exception):
                messagebox.showerror("Разбор эпизода", str(info))
                return
            self.show_incident(info)

        def work():
            try:
                return incident.inspect(groups, key, at)
            except Exception as exc:
                return exc

        self.async_load(work, ready)

    def show_incident(self, info):
        old = getattr(self, "incident_window", None)
        if old and old.winfo_exists():
            old.destroy()
        win = self.incident_window = tk.Toplevel(self.app)
        win.title("FreezeScope   /   Разбор эпизода")
        win.configure(bg=colors.BG, padx=14, pady=12)
        win.iconbitmap(str(Path(__file__).with_name("scope.ico")))
        z = self.zoom
        sw, sh = self.area
        self.center(win, 910, 790)
        win.minsize(min(round(530 * z), sw - 30), min(round(360 * z), sh - 65))
        win.bind("<Escape>", lambda e: win.destroy())
        head = line(win)
        pack(label(head, "Разбор эпизода", 14, colors.WHITE, True), "left")
        pack(
            label(
                head,
                info["center"].strftime("%d.%m.%Y   /   %H:%M:%S"),
                11,
                colors.MINT,
                True,
            ),
            "right",
        )
        foot = line(win)
        foot.pack_configure(side="bottom", pady=(10, 0))

        def save():
            filename = filedialog.asksaveasfilename(
                parent=win,
                initialfile="FreezeScope-summary.txt",
                defaultextension=".txt",
                filetypes=[("Текст", "*.txt")],
                title="Сводка без имён, PID, путей и абсолютного времени",
            )
            if filename:
                try:
                    Path(filename).write_text(
                        incident.share(info), encoding="utf-8-sig"
                    )
                except OSError as exc:
                    messagebox.showerror("Экспорт", str(exc), parent=win)

        pack(btn(foot, "Сводка без имён • TXT", save, colors.MINT, colors.BG), "left")

        def keep():
            try:
                flight.keep(root, info)
                win.destroy()
                self.episodes()
            except flight.ERRORS as e:
                messagebox.showerror("Эпизоды", str(e))

        pack(btn(foot, "Закрепить", keep), "left", padx=6)
        pack(btn(foot, "Закрыть", win.destroy), "right")
        metrics = info["metrics"]
        if metrics:
            strip = line(win)
            strip.pack_configure(pady=(10, 4))
            metric = pack(
                ttk.Combobox(strip, values=list(metrics), state="readonly", width=21),
                "left",
            )
            metric.current(0)
            note = pack(label(strip, "", 10, colors.DIM), "right")
            plot = pack(
                tk.Canvas(
                    win, bg=colors.PANEL, height=round(108 * z), highlightthickness=0
                ),
                fill="x",
            )

            def render(*_):
                name = metric.get()
                values = metrics[name]
                peak = max(v for t, v in values)
                unit = {"Диск": "мс", "Температура GPU": "°C"}.get(name, "%")
                note.config(text=f"Пик   {peak:.1f} {unit}    /    −60…+20 с")
                timeline(
                    plot,
                    values,
                    -60,
                    20,
                    max(1 if unit == "мс" else 100, peak),
                    colors.MINT,
                    [t for t, f, b, _ in info["checks"] if "timeout" in (f, b)],
                    0,
                )

            plot.bind("<Configure>", render)
            metric.bind("<<ComboboxSelected>>", render)
            pack(
                label(
                    win,
                    "Красный — тайм-аут окна или панели    /    Жёлтый — выбранное время",
                    9,
                    colors.DIM,
                    wraplength=round(470 * z),
                    justify="left",
                ),
                fill="x",
                pady=(4, 0),
            )
        content = pack(box(win, colors.PANEL), fill="both", expand=True, pady=(9, 0))
        txt = tk.Text(
            content,
            bg=colors.PANEL,
            fg=colors.WHITE,
            width=1,
            height=2,
            padx=16,
            pady=12,
            wrap="word",
            relief="flat",
            font=("Segoe UI", 11),
            spacing3=5,
        )
        scroll = pack(ttk.Scrollbar(content, command=txt.yview), "right", fill="y")
        txt.config(yscrollcommand=scroll.set)
        pack(txt, fill="both", expand=True)
        txt.tag_configure(
            "lead", foreground=colors.WHITE, font=("Segoe UI", 13, "bold")
        )
        txt.tag_configure(
            "section",
            foreground=colors.MINT,
            font=("Segoe UI", 12, "bold"),
            spacing1=10,
        )
        txt.tag_configure("warning", foreground=colors.GOLD)
        txt.tag_configure("muted", foreground=colors.DIM, font=("Segoe UI", 10))
        txt.insert("end", flight.timeline(info) + "\n\n")
        for value, style in incident.summary(info):
            txt.insert("end", value + "\n", style)
        txt.configure(state="disabled")

    def explain(self, *_):
        if not self.table.selection():
            return
        lev, t, n, why, tip = self.issues[int(self.table.selection()[0])]
        self.detail.config(state="normal")
        if t[:2] == self.key[-2:]:
            self.when.set(t)
            self.focus_second = incident.seconds(t)
            self.chart()
        else:
            self.when.set(self.key[-2:] + ":00:00")
            self.focus_second = None
            self.chart()
        self.detail.delete("1.0", "end")
        self.detail.insert("end", t + "    " + n + "\n", "name")
        self.detail.insert("end", why + "\n\n")
        self.detail.insert("end", "Куда смотреть   ", "tip")
        self.detail.insert("end", tip)
        self.detail.config(state="disabled")

    def export(self):
        dst = filedialog.asksaveasfilename(
            title="Отчёт содержит имена процессов и выдержки из событий. Проверьте перед публикацией.",
            initialfile=self.key + ".txt",
            defaultextension=".txt",
            filetypes=[("Текст", "*.txt")],
        )
        if not dst:
            return
        text = [
            f"FreezeScope {VERSION}   /   " + title(self.key),
            "Автоматический разбор одного часа. Совпадение по времени не доказывает причину.",
            "Каналы: " + ", ".join(self.groups[self.key]),
        ]
        for k, v in self.curves.items():
            text.append(f"{k} · максимум {max(x for t,x in v):.2f}")
        if not self.issues:
            text.append("Превышений по правилам не обнаружено.")
        for _, t, n, why, tip in self.issues:
            text.extend(["", t + "   " + n, why, tip])
        Path(dst).write_text("\n".join(text), encoding="utf-8-sig")

    def logs(self):
        if not self.chooser():
            return
        files = self.groups[self.key]
        row = line(self.body)
        keys = sorted(files)
        sel = pack(
            ttk.Combobox(
                row,
                state="readonly",
                width=21,
                values=[channels.get(k, k) for k in keys],
            ),
            "left",
        )
        sel.current(keys.index("ui") if "ui" in keys else 0)
        self.search = pack(
            tk.Entry(
                row,
                bg=colors.PANEL,
                fg=colors.WHITE,
                insertbackground=colors.BLUE,
                highlightcolor=colors.BRAND,
                highlightthickness=1,
                highlightbackground=colors.EDGE,
                relief="flat",
                font=("Segoe UI", 11),
                width=18,
            ),
            "left",
            padx=7,
            ipady=6,
        )
        pack(btn(row, "Найти", lambda: self.filter()), "left")
        pack(btn(row, "→", lambda: self.move(1)), "right")
        self.count = pack(label(row, "", 9, colors.DIM), "right", padx=6)
        pack(btn(row, "←", lambda: self.move(-1)), "right")
        self.help = pack(label(self.body, "", 9, colors.DIM), fill="x", pady=7)
        left, right = self.panels()
        self.raw = tree(
            left,
            [("Время", 115), ("Данные  /  выберите строку для подробностей", 480)],
            4,
        )
        self.raw.bind("<<TreeviewSelect>>", self.inspect)
        f = right
        self.data = pack(
            tk.Text(
                f,
                height=8,
                width=1,
                bg=colors.PANEL,
                fg=colors.WHITE,
                wrap="word",
                font=("Consolas", 10),
                relief="flat",
                padx=10,
                pady=6,
                state="disabled",
            ),
            "left",
            expand=True,
            fill="both",
        )
        bar = pack(ttk.Scrollbar(f, command=self.data.yview), "right", fill="y")
        self.data.configure(yscrollcommand=bar.set)
        self.search.bind("<Return>", lambda e: self.filter())
        self.records = []
        self.filtered = []
        self.pos = 0

        def pick(*_):
            self.generation += 1
            key = keys[sel.current()]
            self.channel = key
            self.count.config(text="Чтение…")
            self.help.config(
                text={
                    "ui": "Время ответа активного окна и панели задач. Выберите строку для подробностей.",
                    "process": "PID, имя, CPU за интервал (с), RAM (байты), чтение, запись, потоки",
                    "net": "Состояние, байты и пакеты (отпр. / получ.), ошибки и потери (вх. / исх.)",
                    "events": "Канал, ID записи, время события, источник, код, сообщение. Возможны повторы.",
                }.get(
                    key,
                    "Поиск по времени или тексту. Время местное. Самые новые записи сверху.",
                )
            )

            def ready(a):
                self.records = a
                self.filter()

            def read():
                out = []
                for t, x in rows(files[key]):
                    for obj in (x if key in ("events", "process") else [x]):
                        out.append((clock(t), json.dumps(obj, ensure_ascii=False)))
                return out[::-1]

            self.async_load(read, ready)

        sel.bind("<<ComboboxSelected>>", pick)
        pick()

    def filter(self):
        q = self.search.get().strip().lower()
        self.filtered = [
            r for r in self.records if not q or q in r[0] or q in r[1].lower()
        ]
        self.pos = 0
        self.move(0)

    def move(self, d):
        n = len(self.filtered)
        self.pos = max(0, min(self.pos + d, (n - 1) // 100))
        self.count.config(text=f"{self.pos+1 if n else 0}/{(n+99)//100} · {n}")
        self.raw.delete(*self.raw.get_children())
        self.data.config(state="normal")
        self.data.delete("1.0", "end")
        self.data.config(state="disabled")
        for i, (t, v) in enumerate(
            self.filtered[self.pos * 100 : self.pos * 100 + 100]
        ):
            obj = json.loads(v)
            text = describe_record(self.channel, obj)
            self.raw.insert("", "end", iid=str(i), values=(t, text[:150]))
        self.raw.yview_moveto(0)
        if n:
            self.raw.selection_set("0")

    def inspect(self, *_):
        if not self.raw.selection():
            return
        t, v = self.filtered[100 * self.pos + int(self.raw.selection()[0])]
        self.data.config(state="normal")
        self.data.delete("1.0", "end")
        obj = json.loads(v)
        self.data.tag_configure(
            "brief", font=("Segoe UI", 10, "bold"), foreground=colors.MINT
        )
        self.data.insert(
            "end", t + "    " + describe_record(self.channel, obj) + "\n\n", "brief"
        )
        self.data.insert("end", json.dumps(obj, indent=2, ensure_ascii=False))
        self.data.config(state="disabled")

    def cards_page(self):
        self.gnote = pack(
            label(self.body, "", 10, colors.DIM, wraplength=700, justify="left"),
            fill="x",
            pady=(0, 10),
        )
        self.gtable = tree(
            self.body,
            [
                ("Адаптер", 260),
                ("Тип", 90),
                ("GPU, %", 82),
                ("°C", 70),
                ("VRAM, МиБ", 150),
            ],
            4,
        )
        self.gtable.configure(height=2)
        self.gtable.master.pack_configure(expand=False, fill="x", pady=(0, 10))
        self.gsamples = {}
        plot, details = self.panels()
        plot.configure(padding=(14, 10))
        self.gtitle = pack(label(plot, "Загрузка GPU", 12, colors.MINT, True), fill="x")
        self.gplot = pack(
            tk.Canvas(
                plot,
                height=round(118 * self.zoom),
                width=1,
                bg=colors.PANEL,
                highlightthickness=0,
            ),
            fill="both",
            expand=True,
            pady=8,
        )
        self.gplot.bind("<Configure>", self.gchart)
        self.gcaption = pack(label(plot, "", 10, colors.DIM), fill="x")
        self.gtable.bind("<<TreeviewSelect>>", self.gdetail)
        self.gtext = pack(
            tk.Text(
                details,
                width=1,
                height=10,
                bg=colors.PANEL,
                fg=colors.WHITE,
                font=("Segoe UI", 11),
                wrap="word",
                padx=14,
                pady=10,
                relief="flat",
                state="disabled",
            ),
            fill="both",
            expand=True,
        )
        self.gtext.tag_configure(
            "title", foreground=colors.MINT, font=("Segoe UI", 11, "bold")
        )
        pack(
            label(
                self.body,
                "Показаны доступные датчики. При выключенной записи опрос идёт только на открытой вкладке, без сохранения. История графика сбрасывается при выходе с вкладки.",
                10,
                colors.DIM,
                wraplength=670,
                justify="left",
            ),
            fill="x",
        )
        self.glast = None
        self.gpending = False
        self.gcards = []
        self.grefresh()

    def grefresh(self):
        if self.gpending:
            return
        x = latest("gpu") if active() else None
        if x and time.time() - dt.datetime.fromisoformat(x[0]).timestamp() < 9:
            if self.glast != x[0]:
                self.glast = x[0]
                self.render_gpu(
                    x[1].get("adapters", [x[1]]), "Запись   /   " + x[0][11:19]
                )
            return
        if self.app.state() == "iconic":
            return
        self.gpending = True
        if not self.gcards:
            self.gnote.config(text="Запрос датчиков видеокарты…")

        def sample():
            import gpu_win

            try:
                return gpu_win.preview(), None
            except Exception as exc:
                return [], str(exc)

        def ready(res):
            self.gpending = False
            cards, error = res
            if error:
                self.gnote.config(text="Ошибка получения показаний: " + error[:130])
                return
            self.render_gpu(
                cards,
                "Просмотр   /   "
                + dt.datetime.now().strftime("%H:%M:%S")
                + "     •     Текущие данные",
            )

        self.async_load(sample, ready)

    def render_gpu(self, cards, note):
        if not cards:
            self.gsamples.clear()
            self.gplot.delete("all")
            self.gtitle.configure(text="Загрузка GPU")
            self.gcaption.configure(text="Нет данных")
            self.gtext.configure(state="normal")
            self.gtext.delete("1.0", "end")
            self.gtext.configure(state="disabled")
        self.gcards = cards
        self.gnote.config(text=note)
        old = self.gtable.selection()
        self.gtable.delete(*self.gtable.get_children())
        for i, d in enumerate(self.gcards):
            samples = self.gsamples.setdefault((i, d.get("name")), [])
            try:
                samples.append(float(d.get("utilization.gpu")))
                del samples[:-60]
            except (ValueError, TypeError):
                samples.clear()
            self.gtable.insert(
                "",
                "end",
                iid=str(i),
                values=(
                    d.get("name", "GPU"),
                    d.get("vendor", "—"),
                    d.get("utilization.gpu", "—"),
                    d.get("temperature.gpu", "—"),
                    str(d.get("memory.used", "—"))
                    + " / "
                    + str(d.get("vram_mib", "—")),
                ),
            )
        if self.gcards:
            self.gtable.selection_set(
                old[0] if old and int(old[0]) < len(self.gcards) else "0"
            )
        else:
            self.gnote.config(
                text="Windows не вернула аппаратных адаптеров. Проверьте драйвер."
            )

    def gchart(self, *_):
        sel = self.gtable.selection()
        if not sel:
            return
        idx = int(sel[0])
        data = self.gsamples.get((idx, self.gcards[idx].get("name")), [])
        self.gtitle.configure(
            text="Загрузка GPU   " + (f"{data[-1]:.1f} %" if data else "")
        )
        self.gcaption.configure(
            text=(
                f"Замеров   {len(data)}     /     Пик   {max(data):.1f} %     /     Шкала   0–100 %"
                if data
                else "Нет данных о загрузке"
            )
        )
        draw(self.gplot, data, colors.MINT)
        if len(data) == 1:
            y = 2 + (self.gplot.winfo_height() - 5) * (
                1 - min(100, max(0, data[0])) / 100
            )
            self.gplot.create_oval(1, y - 4, 9, y + 4, fill=colors.MINT, outline="")
            self.gplot.create_text(
                self.gplot.winfo_width() / 2,
                self.gplot.winfo_height() / 2,
                text="Ожидание следующего замера",
                fill=colors.DIM,
                font=("Segoe UI", 10),
            )

    def gdetail(self, *_):
        sel = self.gtable.selection()
        if not sel:
            return
        d = self.gcards[int(sel[0])]

        self.gchart()
        info = [d.get("name", "GPU"), ""]
        for fields in [
            [("clocks.gr", "Ядро", "МГц"), ("clocks.mem", "Память", "МГц")],
            [("shared.mib", "Общая память", "МиБ"), ("voltage.mv", "Напряжение", "мВ")],
            [
                ("power.draw", "Мощность", "Вт"),
                ("power.percent", "Относительная мощность", "%"),
            ],
            [("fan.rpm", "Вентилятор", "об/мин"), ("fan.speed", "Скорость", "%")],
        ]:
            parts = [
                f"{title}   {d[key]} {unit}"
                for key, title, unit in fields
                if d.get(key) is not None
            ]
            if parts:
                info.append("     /     ".join(parts))
        if len(info) == 2:
            info.append("Дополнительные датчики недоступны.")
        if "engines" in d:
            info.extend(
                [
                    "",
                    "Активные движки     "
                    + (
                        "    ".join(
                            k.split("_engtype_")[-1] + " " + str(val) + "%"
                            for k, val in d["engines"].items()
                        )
                        or "нет нагрузки"
                    ),
                ]
            )
        self.gtext.config(state="normal", height=max(9, len(info) + 2))
        self.gtext.delete("1.0", "end")
        self.gtext.insert("end", "\n".join(info))
        self.gtext.tag_add("title", "1.0", "1.end")
        self.gtext.config(state="disabled")

    def dump_page(self):
        import dumps

        row = line(self.body)

        def pick():
            paths = filedialog.askopenfilenames(
                title="Дампы Windows", filetypes=[("Дампы", "*.dmp *.mdmp")]
            )
            if paths:
                load([Path(x) for x in paths], True)

        def folder():
            path = filedialog.askdirectory()
            if path:
                load([Path(path)], False)

        self.dlist = []
        left, right = self.panels()
        self.dtable = tree(
            left,
            [("Дата и время", 165), ("Процесс", 150), ("Код", 112), ("Результат", 240)],
            5,
        )
        self.dnote = pack(
            label(self.body, "", 9, colors.DIM, wraplength=680, justify="left"),
            fill="x",
            pady=6,
        )
        f = right
        self.dtext = pack(
            tk.Text(
                f,
                height=10,
                width=1,
                wrap="word",
                font=("Segoe UI", 10),
                fg=colors.WHITE,
                bg=colors.PANEL,
                relief="flat",
                padx=10,
                pady=8,
                state="disabled",
            ),
            "left",
            fill="both",
            expand=True,
        )
        bar = pack(ttk.Scrollbar(f, command=self.dtext.yview), "right", fill="y")
        self.dtext.config(yscrollcommand=bar.set)

        def selected():
            sel = self.dtable.selection()
            if sel:
                return self.dlist[int(sel[0])]

        def detail(*_):
            self.dtext.config(state="normal")
            self.dtext.delete("1.0", "end")
            if selected():
                value = selected()[1].split("\n", 1)
                self.dtext.tag_configure(
                    "head", font=("Segoe UI", 11, "bold"), foreground=colors.MINT
                )
                self.dtext.insert("end", value[0] + "\n\n", "head")
                self.dtext.insert("end", value[1] if len(value) > 1 else "")
            self.dtext.config(state="disabled")

        self.dtable.bind("<<TreeviewSelect>>", detail)

        def archive():
            r = selected()
            if not r or not r[2]:
                return
            stamp = r[2]
            for path in dict.fromkeys([self.folder, root]):
                for key, files in index(path):
                    if key.endswith(stamp.strftime("%Y%m%d-%H")) and key[
                        3:18
                    ] <= stamp.strftime("%Y%m%d-%H%M%S"):
                        self.folder = path
                        self.key = key
                        self.page(1)
                        return
            messagebox.showinfo(
                "Архив",
                "Нет подходящего часа. Выберите папку с нужным архивом в разделе анализа.",
            )

        def save():
            r = selected()
            if not r:
                return
            path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("Текст", "*.txt")],
                initialfile="FreezeScope-dump.txt",
            )
            if path:
                Path(path).write_text(
                    " · ".join(r[0]) + "\n" + r[1], encoding="utf-8-sig"
                )

        def deep():
            current = selected()
            if not current or current[2] is None:
                return
            i = int(self.dtable.selection()[0])
            path = self.dpaths[i]
            conf = home / "debugger.json"
            sdk = (
                Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                / "Windows Kits/10/Debuggers/x64/cdb.exe"
            )
            cfg = (
                json.loads(conf.read_text(encoding="utf8"))
                if conf.exists()
                else {"exe": str(sdk), "symbols": [str(home / "Symbols")]}
            )
            if not Path(cfg["exe"]).is_file():
                exe = filedialog.askopenfilename(
                    title="Выберите Microsoft CDB x64 из Debugging Tools for Windows",
                    filetypes=[("Microsoft CDB", "cdb.exe")],
                )
                if not exe:
                    return
                cfg["exe"] = exe
                conf.write_text(json.dumps(cfg), encoding="utf8")
            self.dnote.config(text="CDB анализирует стек с локальными символами…")

            def show(text):
                self.dlist[i] = (
                    current[0],
                    current[1].split("\n\nMicrosoft CDB")[0] + "\n\n" + text,
                    current[2],
                )
                self.dnote.config(
                    text="Стек обработан. Результат добавлен в подробности и TXT."
                )
                detail()
                if self.dtable.selection() and int(self.dtable.selection()[0]) == i:
                    self.dtext.yview_moveto(0.35)

            def run_debug():
                try:
                    return dumps.debugger(cfg, path)
                except Exception as err:
                    return "Microsoft CDB · анализ не завершён. " + str(err)[:240]

            self.async_load(run_debug, show)

        def load(paths, manual=False):
            self.generation += 1
            self.dnote.config(text="Читаю заголовки дампов локально…")

            def scan():
                files, blocked = (
                    dumps.discover(paths)
                    if not manual
                    else ([(p, (p.stat().st_mtime, 0)) for p in paths], [])
                )
                return (
                    [dumps.summarize(p, m) for p, (m, _) in files],
                    blocked,
                    [p for p, _ in files],
                )

            def done(result):
                self.dlist, blocked, self.dpaths = result
                self.dtable.delete(*self.dtable.get_children())
                for i, (vals, _, _) in enumerate(self.dlist):
                    self.dtable.insert("", "end", iid=str(i), values=vals)
                if self.dlist:
                    self.dtable.selection_set("0")
                detail()
                self.dnote.config(
                    text=f"Файлов: {len(self.dlist)}. Разбор заголовков без отправки данных. "
                    + (
                        "Нет доступа: "
                        + ", ".join(blocked[:4])
                        + ". Откройте доступную копию."
                        if blocked
                        else "Точный виновник может потребовать проверки стека в WinDbg."
                    )
                )

            self.async_load(scan, done)

        for text, fn in [
            ("Обновить", lambda: load(dumps.folders())),
            ("Открыть дамп", pick),
            ("Из папки", folder),
            ("Стек CDB", deep),
            ("К записи", archive),
            ("Отчёт TXT", save),
        ]:
            pack(btn(row, text, fn), "left", padx=(0, 5), pady=(0, 10))
        load(dumps.folders())

    def settings(self):
        theme_card = pack(Card(self.body, padx=27, pady=21), fill="x", pady=(0, 12))
        pack(label(theme_card, "Тема оформления", 13, colors.WHITE, True), anchor="w")
        self.theme_picker = pack(
            ttk.Combobox(
                theme_card,
                state="readonly",
                values=list(skin.MODES.values()),
                width=23,
                font=("Segoe UI", 11),
            ),
            anchor="w",
            pady=(10, 8),
        )
        self.theme_picker.set(skin.MODES[self.theme_mode])
        self.theme_picker.bind("<<ComboboxSelected>>", self.select_theme)
        self.theme_info = pack(
            label(theme_card, "", 10, colors.DIM, wraplength=460, justify="left"),
            fill="x",
        )
        self.sync_theme()
        left, right = self.panels()
        left.master.pack_configure(expand=False, fill="x", pady=(0, 12))
        f = pack(box(left, colors.PANEL, padx=19, pady=16), fill="both", expand=True)
        self.setting_rows = [theme_card, f]
        pack(label(f, "Управление записью", 13, colors.WHITE, True), anchor="w")
        self.autovar = tk.BooleanVar(value=auto())

        def change():
            if self.autovar.get() and not flag.exists():
                self.autovar.set(False)
                messagebox.showinfo("Автозапуск", "Сначала начните запись.")
                return
            auto(self.autovar.get())

        pack(
            tk.Checkbutton(
                f,
                variable=self.autovar,
                command=change,
                text=" Возобновлять запись при входе в Windows",
                font=("Segoe UI", 11),
                fg=colors.MINT,
                bg=colors.PANEL,
                activebackground=colors.PANEL,
                activeforeground=colors.WHITE,
                selectcolor=colors.BG,
            ),
            anchor="w",
            pady=8,
        )
        pack(
            label(
                f,
                "Закрытие окна не завершает запись. Кнопка «Остановить» отключает и автозапуск. Если перенесёте программу, включите его заново.",
                10,
                colors.DIM,
                wraplength=635,
                justify="left",
            ),
            fill="x",
        )
        f = pack(box(right, colors.PANEL, padx=19, pady=16), fill="both", expand=True)
        self.setting_rows.append(f)
        pack(label(f, "Хранение на компьютере", 13, colors.WHITE, True), anchor="w")
        self.preferences(f)
        pack(label(f, str(root), 10, colors.MINT), fill="x", pady=6)
        pack(
            label(
                f,
                "Старые журналы удаляются по первому из двух лимитов. Закреплённые разборы хранятся отдельно. При нехватке места запись приостанавливается. Внешние архивы открываются только для чтения. Журналы могут содержать имена приложений, пути и сообщения Windows. Не публикуйте их без проверки.",
                10,
                colors.DIM,
                wraplength=640,
                justify="left",
            ),
            fill="x",
        )
        pack(
            btn(f, "Открыть папку журналов", lambda: os.startfile(root)),
            anchor="w",
            pady=(10, 0),
        )
        pack(
            label(
                self.body,
                "GPU через Windows WDDM и NVIDIA SMI при наличии. Программа не отправляет телеметрию и не записывает экран, ввод с клавиатуры или содержимое вкладок.",
                10,
                colors.DIM,
                wraplength=660,
                justify="left",
            ),
            fill="x",
        )


if __name__ == "__main__":
    if flag.exists() and not running():
        sp.Popen(cmd + ["run"], creationflags=sp.CREATE_NO_WINDOW)
    u.SetProcessDPIAware()
    app = tk.Tk()

    def show_error(exc, msg, tb):
        messagebox.showerror("FreezeScope", str(msg))

    app.report_callback_exception = show_error
    ui = Window(app)
    if "--gpu" in sys.argv:
        ui.page(4)
    app.mainloop()
