import sys
from core import *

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

BG = "#0d131d"
SIDE = "#101926"
PANEL = "#162231"
EDGE = "#27384b"
WHITE = "#eef5fc"
DIM = "#a6b7ca"
MINT = "#5fe3c2"
BLUE = "#7facff"
GOLD = "#ffc375"
RED = "#ff8f92"
PINK = "#c2a3ff"


def box(parent, color=BG, **kw):
    return tk.Frame(parent, bg=color, **kw)


def label(parent, text="", size=10, fg=WHITE, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        bg=parent["bg"],
        fg=fg,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        anchor="w",
        bd=0,
        **kw,
    )


def btn(parent, text, action, color=EDGE, fg=WHITE):
    b = tk.Button(
        parent,
        text=text,
        bg=color,
        fg=fg,
        activebackground=BLUE,
        activeforeground=BG,
        bd=0,
        relief="flat",
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        command=action,
        padx=14,
        pady=8,
    )
    b.bind(
        "<Enter>",
        lambda e: b.configure(bg="#35495e" if b["fg"] == WHITE else "#a3f4de"),
    )
    b.bind("<Leave>", lambda e: b.configure(bg=getattr(b, "base", color)))
    return b


def pack(w, side="top", **kw):
    w.pack(side=side, **kw)
    return w


def line(parent):
    return pack(box(parent, parent["bg"]), fill="x")


def tree(parent, cols, height=6):
    f = pack(box(parent, PANEL), fill="both", expand=True)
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
    pack(bar, "right", fill="y")
    pack(t, fill="both", expand=True)
    for i, col in enumerate((RED, GOLD, BLUE)):
        t.tag_configure(str(i), foreground=col)
    return t


def draw(c, points, color, top=100, markers=()):
    c.series = (points, color, top, markers)
    c.delete("all")
    w = max(c.winfo_width(), 10)
    h = c.winfo_height() - 5
    for tick in (0, 0.5, 1):
        c.create_line(0, 2 + h * tick, w, 2 + h * tick, fill=EDGE, dash=(2, 4))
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
            round(int(color[j : j + 2], 16) * 0.17 + int(PANEL[j : j + 2], 16) * 0.83)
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
        c.create_line(w * frac, 0, w * frac, h, fill=RED, dash=(3, 2))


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


class Window:
    def __init__(self, app):
        self.app = app
        app.title("FreezeScope   /   Диагностика Windows")
        app.configure(bg=BG)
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
        app.geometry(
            f"{min(round(1190*self.zoom),sw-28)}x{min(round(795*self.zoom),sh-59)}"
        )
        app.minsize(min(590, sw - 28), min(410, sh - 59))
        app.iconbitmap(str(Path(__file__).with_name("scope.ico")))
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            fieldbackground=PANEL,
            background=PANEL,
            foreground=WHITE,
            borderwidth=0,
            rowheight=round(32 * self.zoom),
            font=("Segoe UI", 10),
            bordercolor=PANEL,
        )
        style.configure(
            "Treeview.Heading",
            background=EDGE,
            foreground=DIM,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            borderwidth=0,
            padding=5,
        )
        style.map(
            "Treeview",
            background=[("selected", "#21483f")],
            foreground=[("selected", MINT)],
        )
        style.configure(
            "Vertical.TScrollbar",
            troughcolor=SIDE,
            background=EDGE,
            arrowcolor=DIM,
            borderwidth=0,
        )
        style.configure(
            "Horizontal.TScrollbar",
            troughcolor=SIDE,
            background=EDGE,
            arrowcolor=DIM,
            bordercolor=SIDE,
            lightcolor=EDGE,
            darkcolor=EDGE,
        )
        style.configure(
            "Vertical.TScrollbar", bordercolor=SIDE, lightcolor=EDGE, darkcolor=EDGE
        )
        style.configure("Treeview", lightcolor=PANEL, darkcolor=PANEL, relief="flat")
        style.configure(
            "Treeview.Heading", bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE
        )
        style.map("Treeview.Heading", background=[("active", "#304961")])
        style.map("TScrollbar", background=[("active", "#415a76")])
        style.configure(
            "TCombobox",
            bordercolor=EDGE,
            lightcolor=EDGE,
            darkcolor=EDGE,
            padding=5,
            fieldbackground=EDGE,
            foreground=WHITE,
            background=EDGE,
            arrowcolor=MINT,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", EDGE)],
            foreground=[("readonly", WHITE)],
        )
        app.option_add("*TCombobox*Listbox.background", PANEL)
        app.option_add("*TCombobox*Listbox.foreground", WHITE)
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
        rail = pack(box(app, SIDE, width=round(214 * self.zoom)), "left", fill="y")
        rail.pack_propagate(False)
        logo = pack(
            tk.Canvas(
                rail,
                height=round(72 * self.zoom),
                width=round(198 * self.zoom),
                bg=SIDE,
                highlightthickness=0,
            )
        )
        logo.create_line(
            16, 39, 23, 39, 27, 28, 33, 49, 38, 35, 42, 39, 48, 39, fill=MINT, width=3
        )
        logo.create_text(
            55,
            38,
            text="FreezeScope",
            fill=WHITE,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        )
        pack(
            label(rail, "РАБОЧАЯ ОБЛАСТЬ", 8, DIM, True),
            padx=17,
            anchor="w",
            pady=(17, 9),
        )
        logo.scale("all", 0, 0, self.zoom, self.zoom)
        for i, text in enumerate(
            ("Обзор", "Архив и анализ", "Журналы", "Настройки", "Видеокарты", "Дампы")
        ):
            b = btn(
                rail, "0" + str(i + 1) + "     " + text, lambda i=i: self.page(i), SIDE
            )
            b.config(anchor="w")
            pack(b, fill="x", padx=9, pady=3)
            self.nav.append(b)
        pack(
            label(rail, "v1.2.0    /    Windows x64", 9, DIM),
            "bottom",
            padx=16,
            pady=19,
            anchor="w",
        )
        pack(
            label(rail, "●   Данные на этом ПК", 9, MINT), "bottom", padx=16, anchor="w"
        )
        main = pack(box(app), fill="both", expand=True, padx=23, pady=18)
        top = line(main)
        self.heading = pack(label(top, "", 18, WHITE, True), "left")
        self.switch = pack(btn(top, "Начать запись", self.toggle, MINT, BG), "right")
        self.status = pack(label(top, "", 10, DIM), "right", padx=14)
        pack(box(main, EDGE, height=1), fill="x", pady=15)
        self.rail = rail
        self.main = main
        self.top = top
        self.menu = ttk.Combobox(
            main,
            state="readonly",
            values=[
                "Обзор",
                "Архив и анализ",
                "Журналы",
                "Настройки",
                "Видеокарты",
                "Дампы",
            ],
            font=("Segoe UI", 11),
        )
        self.menu.bind("<<ComboboxSelected>>", lambda e: self.page(self.menu.current()))
        self.compact = None
        viewport = pack(box(main), expand=True, fill="both")
        self.canvas = tk.Canvas(
            viewport, bg=BG, highlightthickness=0, width=1, height=1
        )
        self.vbar = ttk.Scrollbar(viewport, command=self.canvas.yview)
        self.hbar = ttk.Scrollbar(
            viewport, orient="horizontal", command=self.canvas.xview
        )
        self.canvas.configure(
            yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set
        )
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
        self.page(0)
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

    def resize(self):
        self.pending = None
        width = self.app.winfo_width()
        height = self.app.winfo_height()
        if width < 10:
            return
        z = self.zoom
        small = width < 1070 * z or height < 585 * z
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
        area = self.canvas.master
        aw = area.winfo_width()
        ah = area.winfo_height()
        if aw < 5:
            return
        narrow = aw < 745 * z
        if self.panes:
            host, left, right = self.panes
            wide = aw >= 1175 * z
            if getattr(host, "wide", None) != wide:
                host.wide = wide
                left.grid(row=0, column=0, sticky="nsew")
                right.grid(
                    row=0 if wide else 1,
                    column=1 if wide else 0,
                    sticky="nsew",
                    padx=(12 if wide else 0, 0),
                    pady=(0 if wide else 10, 0),
                )
                host.grid_columnconfigure(0, weight=58, uniform="split")
                host.grid_columnconfigure(
                    1, weight=42 if wide else 0, uniform="split" if wide else ""
                )
                host.grid_rowconfigure(0, weight=1)
                host.grid_rowconfigure(1, weight=0)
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
                b for b in widgets if isinstance(b, (tk.Button, ttk.Combobox, tk.Entry))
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
        self.status.config(text="●   " + text, fg=MINT if live else GOLD if on else DIM)
        self.switch.base = RED if on else MINT
        self.switch.config(
            text="Остановить" if on else "Начать запись",
            bg=self.switch.base,
            state=(
                "disabled"
                if (not on and running()) or time.monotonic() < self.busy
                else "normal"
            ),
        )
        if self.view == 3:
            self.autovar.set(auto())

    def tick(self):
        try:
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
        self.menu.current(num)
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        self.layout()
        self.generation += 1
        self.scanid += 1
        for w in self.body.winfo_children():
            w.destroy()
        for i, b in enumerate(self.nav):
            b.base = "#193937" if i == num else SIDE
            b.configure(bg=b.base, fg=MINT if i == num else WHITE)
        self.heading.config(
            text=[
                "Обзор",
                "Архив и анализ",
                "Журналы",
                "Настройки",
                "Видеокарты",
                "Дампы",
            ][num]
        )
        [
            self.overview,
            self.results,
            self.logs,
            self.settings,
            self.cards_page,
            self.dump_page,
        ][num]()

    def overview(self):
        self.preview = None
        self.note = pack(label(self.body, "", 10, DIM), fill="x", pady=(0, 12))
        row = line(self.body)
        self.cards = []
        for i, (text, col) in enumerate(
            zip(
                ["ПРОЦЕССОР", "ПАМЯТЬ", "ВИДЕОКАРТА", "ТЕМП. GPU"],
                [MINT, BLUE, PINK, GOLD],
            )
        ):
            row.columnconfigure(i, weight=1, uniform="cards")
            f = box(row, PANEL, padx=13, pady=12)
            f.grid(row=0, column=i, sticky="nsew", padx=(0, 8 if i < 3 else 0))
            pack(label(f, text, 9, DIM, True), fill="x")
            v = pack(label(f, "—", 19, col, True), fill="x", pady=4)
            c = pack(
                tk.Canvas(f, width=1, height=46, bg=PANEL, highlightthickness=0),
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
        pack(label(row, "Процессы", 13, WHITE, True), "left", pady=13)
        pack(label(row, "Выборка каждые 5 с   ·   CPU за интервал", 9, DIM), "right")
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
        bottom = pack(box(self.body, PANEL, padx=14, pady=12), fill="x", pady=(13, 0))
        pack(btn(bottom, "К анализу   →", lambda: self.page(1)), "right")
        self.hint = pack(
            label(bottom, "", 10, DIM, wraplength=490, justify="left"), "left", fill="x"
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
                DIM,
            ),
            fill="x",
            pady=(6, 10),
        )
        if not keys:
            pack(
                label(self.body, "Здесь пока нет сеансов", 16, WHITE, True),
                pady=(60, 8),
            )
            pack(
                label(
                    self.body,
                    "Начните запись или выберите папку со старыми журналами.",
                    11,
                    DIM,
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
        popup.configure(bg=BG, padx=16, pady=16)
        popup.geometry(
            f"{min(round(850*self.zoom),self.area[0]-35)}x{min(round(510*self.zoom),self.area[1]-70)}"
        )
        state = pack(
            label(popup, "Читаю архив…", 12, WHITE, True), fill="x", pady=(0, 10)
        )
        tab = tree(popup, [("Дата", 126), ("Время", 100), ("Наблюдение", 460)])
        items = {}
        folder = self.folder

        def choose(*_):
            if tab.selection():
                self.folder = folder
                self.key = items[tab.selection()[0]]
                popup.destroy()
                self.page(1)

        pack(
            btn(popup, "Открыть выбранный час", choose, MINT, BG),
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
                    items[item] = key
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
        left = box(host)
        right = box(host, PANEL)
        self.panes = (host, left, right)
        left.grid(row=0, column=0, sticky="nsew")
        right.grid(row=1, column=0, sticky="nsew", pady=(9, 0))
        return left, right

    def results(self):
        if not self.chooser():
            return
        files = self.groups[self.key]
        row = line(self.body)
        self.summary = pack(label(row, "Анализирую час…", 11, WHITE, True), "left")
        pack(btn(row, "Весь архив", self.scan), "right", padx=(7, 0))
        self.save = pack(btn(row, "Отчёт TXT", self.export), "right")
        self.save.config(state="disabled")
        self.metric = pack(
            ttk.Combobox(row, width=16, state="readonly"), "right", padx=9
        )
        self.metric.bind("<<ComboboxSelected>>", self.chart)
        self.graph = pack(
            tk.Canvas(self.body, bg=PANEL, height=93, highlightthickness=0),
            fill="x",
            pady=(9, 2),
        )
        self.graph.bind("<Configure>", self.chart)
        self.caption = pack(label(self.body, "", 9, DIM), fill="x", pady=(0, 8))
        left, right = self.panels()
        self.table = tree(left, [("Время", 100), ("Тип", 132), ("Наблюдение", 400)], 3)
        self.table.bind("<<TreeviewSelect>>", self.explain)
        self.detail = pack(
            tk.Text(
                right,
                width=1,
                height=7,
                bg=PANEL,
                fg=WHITE,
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
            "name", foreground=WHITE, font=("Segoe UI", 11, "bold")
        )
        self.detail.tag_configure("tip", foreground=MINT)
        self.curves = {}
        self.issues = []
        self.async_load(lambda: analyze(files), self.show_analysis)

    def show_analysis(self, data):
        self.issues, self.curves = data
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
        if self.issues:
            self.table.selection_set("0")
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
        span = max(1, a[-1][0] - start)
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
                markers.append((3600 * h + 60 * m + s - start) / span)
        draw(
            self.graph,
            [v for t, v in a],
            MINT,
            max(1, peak) if unit not in ("%", "°C") else max(100, peak),
            markers,
        )
        self.caption.config(
            text=f"{clock(start)}  —  {clock(a[-1][0])}     /     Пик {peak:.2f} {unit}     /     Красные метки — тайм-ауты окна"
        )

    def explain(self, *_):
        if not self.table.selection():
            return
        lev, t, n, why, tip = self.issues[int(self.table.selection()[0])]
        self.detail.config(state="normal")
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
            "FreezeScope 1.2.0   /   " + title(self.key),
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
                bg=PANEL,
                fg=WHITE,
                insertbackground=MINT,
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
        self.count = pack(label(row, "", 9, DIM), "right", padx=6)
        pack(btn(row, "←", lambda: self.move(-1)), "right")
        self.help = pack(label(self.body, "", 9, DIM), fill="x", pady=7)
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
                bg=PANEL,
                fg=WHITE,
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
        self.data.tag_configure("brief", font=("Segoe UI", 10, "bold"), foreground=MINT)
        self.data.insert(
            "end", t + "    " + describe_record(self.channel, obj) + "\n\n", "brief"
        )
        self.data.insert("end", json.dumps(obj, indent=2, ensure_ascii=False))
        self.data.config(state="disabled")

    def cards_page(self):
        self.gnote = pack(
            label(self.body, "", 10, DIM, wraplength=700, justify="left"),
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
        plot.configure(bg=PANEL, padx=14, pady=10)
        self.gtitle = pack(label(plot, "Загрузка GPU", 12, MINT, True), fill="x")
        self.gplot = pack(
            tk.Canvas(
                plot,
                height=round(118 * self.zoom),
                width=1,
                bg=PANEL,
                highlightthickness=0,
            ),
            fill="both",
            expand=True,
            pady=8,
        )
        self.gplot.bind("<Configure>", self.gchart)
        self.gcaption = pack(label(plot, "", 10, DIM), fill="x")
        self.gtable.bind("<<TreeviewSelect>>", self.gdetail)
        self.gtext = pack(
            tk.Text(
                details,
                width=1,
                height=10,
                bg=PANEL,
                fg=WHITE,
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
            "title", foreground=MINT, font=("Segoe UI", 11, "bold")
        )
        pack(
            label(
                self.body,
                "Показаны доступные датчики. При выключенной записи опрос идёт только на открытой вкладке, без сохранения. История графика сбрасывается при выходе с вкладки.",
                10,
                DIM,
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
        draw(self.gplot, data, MINT)
        if len(data) == 1:
            y = 2 + (self.gplot.winfo_height() - 5) * (
                1 - min(100, max(0, data[0])) / 100
            )
            self.gplot.create_oval(1, y - 4, 9, y + 4, fill=MINT, outline="")
            self.gplot.create_text(
                self.gplot.winfo_width() / 2,
                self.gplot.winfo_height() / 2,
                text="Ожидание следующего замера",
                fill=DIM,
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
            label(self.body, "", 9, DIM, wraplength=680, justify="left"),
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
                fg=WHITE,
                bg=PANEL,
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
                    "head", font=("Segoe UI", 11, "bold"), foreground=MINT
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
        left, right = self.panels()
        left.master.pack_configure(expand=False, fill="x", pady=(0, 12))
        f = pack(box(left, PANEL, padx=19, pady=16), fill="both", expand=True)
        self.setting_rows = [f]
        pack(label(f, "Управление записью", 13, WHITE, True), anchor="w")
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
                fg=MINT,
                bg=PANEL,
                activebackground=PANEL,
                activeforeground=WHITE,
                selectcolor=BG,
            ),
            anchor="w",
            pady=8,
        )
        pack(
            label(
                f,
                "Закрытие окна не завершает запись. Кнопка «Остановить» отключает и автозапуск. Если перенесёте программу, включите его заново.",
                10,
                DIM,
                wraplength=635,
                justify="left",
            ),
            fill="x",
        )
        f = pack(box(right, PANEL, padx=19, pady=16), fill="both", expand=True)
        self.setting_rows.append(f)
        pack(label(f, "Хранение на компьютере", 13, WHITE, True), anchor="w")
        pack(label(f, str(root), 10, MINT), fill="x", pady=6)
        pack(
            label(
                f,
                "До 14 дней или около 1 ГиБ. При нехватке места запись приостанавливается. Внешние архивы открываются только для чтения. Журналы могут содержать имена приложений, пути и сообщения Windows. Не публикуйте их без проверки.",
                10,
                DIM,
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
                DIM,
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
