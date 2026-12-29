"""Small native Tk theme. The border images stretch at the centre to fit any DPI."""

import tkinter as tk
from tkinter import ttk
import math


from types import SimpleNamespace
import ctypes
import winreg

MODES = {"system": "Как в Windows", "light": "Светлая", "dark": "Тёмная"}


def read_mode(path):
    try:
        mode = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return "system"
    return mode if mode in MODES else "system"


def resolve(mode):
    if mode in ("light", "dark"):
        return mode
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            light, kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
            if kind == winreg.REG_DWORD and light == 0:
                return "dark"
    except OSError:
        pass
    return "light"


LIGHT = dict(
    BG="#f2f5fa",
    PANEL="#ffffff",
    SIDE="#131d34",
    EDGE="#dce3ee",
    WHITE="#18243d",
    DIM="#536480",
    MINT="#08796c",
    BLUE="#3454ce",
    GOLD="#9b5509",
    RED="#c3344d",
    PINK="#7545c7",
    BRAND="#365be9",
    SOFT="#eaf0ff",
    SUCCESS="#16a789",
    FAIL="#eb586b",
    HEAD="#f3f6fb",
    SELECT="#dfe8ff",
    SCROLL="#adbcd6",
    TEAL_FILL="#dff5ef",
    BLUE_FILL="#e3eaff",
    RED_FILL="#ffe7ec",
    GOLD_FILL="#fff1d8",
    BORDER="#cbd5e5",
    HOVER="#f5f8ff",
    DISABLED="#e7edf6",
    MUTED="#657594",
)
DARK = dict(
    BG="#101521",
    PANEL="#1b2435",
    SIDE="#0b101b",
    EDGE="#334159",
    WHITE="#ecf1fc",
    DIM="#afbdd4",
    MINT="#54d9c1",
    BLUE="#99b6ff",
    GOLD="#ffc06c",
    RED="#ff899b",
    PINK="#c2a3ff",
    BRAND="#4064e5",
    SOFT="#253758",
    SUCCESS="#32b99d",
    FAIL="#f46780",
    HEAD="#222e43",
    SELECT="#2a416e",
    SCROLL="#536682",
    TEAL_FILL="#1c4043",
    BLUE_FILL="#22365d",
    RED_FILL="#452938",
    GOLD_FILL="#423527",
    BORDER="#42536e",
    HOVER="#283853",
    DISABLED="#283246",
    MUTED="#95a4bd",
)
colors = SimpleNamespace(**LIGHT)


def activate(theme):
    palette = DARK if theme == "dark" else LIGHT
    mapping = {getattr(colors, k): v for k, v in palette.items()}
    vars(colors).update(palette)
    return mapping


def titlebar(win):
    # This attribute is optional on older Windows versions.
    if not win.winfo_exists() or not win.winfo_ismapped():
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(colors.BG == DARK["BG"])
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)
        )
    except (AttributeError, OSError):
        pass


def refresh_widget(w, replace):
    """Recolour existing windows in place so selections and running jobs survive."""
    if isinstance(w, (tk.Tk, tk.Toplevel)):
        titlebar(w)
    if isinstance(w, ttk.Combobox):
        # Tk caches the drop-down list separately from the Python widget tree.
        box = f"{w}.popdown.f.l"
        if w.tk.call("winfo", "exists", box):
            w.tk.call(
                box,
                "configure",
                "-background",
                colors.PANEL,
                "-foreground",
                colors.WHITE,
                "-selectbackground",
                colors.SELECT,
                "-selectforeground",
                colors.WHITE,
            )
    if isinstance(w, (tk.Text, ttk.Treeview)):
        for tag in (
            w.tag_names()
            if isinstance(w, tk.Text)
            else w.tk.splitlist(w.tk.call(w._w, "tag", "names"))
        ):
            fg = str(
                w.tag_cget(tag, "foreground")
                if isinstance(w, tk.Text)
                else w.tag_configure(tag, "foreground")
            )
            if fg in replace:
                w.tag_configure(tag, foreground=replace[fg])
    if isinstance(w, tk.Canvas):
        for item in w.find_all():
            if w.type(item) == "window":
                continue
            for key in (
                ("fill", "outline")
                if w.type(item) in ("polygon", "oval", "rectangle")
                else ("fill",)
            ):
                old = w.itemcget(item, key)
                if old in replace:
                    w.itemconfigure(item, **{key: replace[old]})
    if not isinstance(w, ttk.Widget):
        keys = set(w.keys())
        for key in (
            "background",
            "foreground",
            "insertbackground",
            "highlightbackground",
            "highlightcolor",
            "selectcolor",
            "selectbackground",
            "selectforeground",
            "activebackground",
            "activeforeground",
        ):
            if key in keys:
                old = str(w.cget(key))
                if old in replace:
                    w.configure(**{key: replace[old]})
    for child in w.winfo_children():
        refresh_widget(child, replace)


def tile(master, fill, edge, outside, radius):
    # Nine-slice bitmap, with one antialiased pixel at the contour.
    size = radius * 2 + 66
    img = tk.PhotoImage(master=master, width=size, height=size)

    def rgb(c):
        return [int(c[i : i + 2], 16) for i in (1, 3, 5)]

    def blend(a, b, f):
        if f <= 0:
            return a
        if f >= 1:
            return b
        return "#%02x%02x%02x" % tuple(
            round(x + (y - x) * f) for x, y in zip(rgb(a), rgb(b))
        )

    def pixel(x, y):
        dx = max(0, radius - min(x, size - 1 - x))
        dy = max(0, radius - min(y, size - 1 - y))
        d = math.hypot(dx, dy) - radius
        return blend(blend(fill, edge, d + 1), outside, d)

    img.put(fill, to=(0, 0, size, size))
    if edge != fill:
        img.put(edge, to=(0, 0, size, 1))
        img.put(edge, to=(0, 0, 1, size))
        img.put(edge, to=(size - 1, 0, size, size))
        img.put(edge, to=(0, size - 1, size, size))
    for x0 in (0, size - radius - 1):
        for y0 in (0, size - radius - 1):
            img.put(
                " ".join(
                    "{"
                    + " ".join(pixel(x + x0, y + y0) for x in range(radius + 1))
                    + "}"
                    for y in range(radius + 1)
                ),
                to=(x0, y0),
            )
    return img


def install(app, style, z):
    tiles = app.theme_images.setdefault(style.theme_use(), [])

    def image(fill, edge, outer=colors.BG, r=8):
        img = tile(app, fill, edge, outer, round(r * z))
        tiles.append(img)
        return img

    for kind, bg, fg, border, hover, down in (
        (
            "Default",
            colors.PANEL,
            colors.WHITE,
            colors.BORDER,
            colors.HOVER,
            colors.SOFT,
        ),
        ("Primary", colors.BRAND, "white", colors.BRAND, "#284dd2", "#213bb1"),
        ("Stop", "#c3344d", "white", "#c3344d", "#ab2743", "#8f2234"),
    ):
        for place, outer in (("Surface", colors.PANEL), ("Page", colors.BG)):
            name = place + kind
            key = name + ".TButton"
            style.element_create(
                name + ".face",
                "image",
                image(bg, border, outer),
                ("disabled", image(colors.DISABLED, colors.DISABLED, outer)),
                ("pressed", image(down, down, outer)),
                ("focus", image(bg, "#78a0fa", outer)),
                ("active", image(hover, border, outer)),
                border=round(8 * z) + 1,
                width=1,
                height=1,
                padding=0,
                sticky="nsew",
            )
            style.layout(
                key,
                [
                    (
                        name + ".face",
                        {
                            "sticky": "nsew",
                            "children": [
                                (
                                    "Button.padding",
                                    {
                                        "sticky": "nsew",
                                        "children": [
                                            ("Button.label", {"sticky": "nsew"})
                                        ],
                                    },
                                )
                            ],
                        },
                    )
                ],
            )
            style.configure(
                key,
                font=("Segoe UI", 10, "bold"),
                width=-1,
                anchor="center",
                padding=(round(14 * z), round(9 * z)),
                foreground=fg,
            )
            style.map(key, foreground=[("disabled", colors.MUTED), ("!disabled", fg)])
    style.element_create(
        "Card.face",
        "image",
        image(colors.PANEL, colors.EDGE, r=13),
        border=round(13 * z) + 1,
        width=1,
        height=1,
        padding=0,
        sticky="nsew",
    )
    style.layout("Card.TFrame", [("Card.face", {"sticky": "nsew"})])
    style.configure("Card.TFrame", background=colors.PANEL)


def action_style(parent, kind):
    return ("Surface" if parent["bg"] == colors.PANEL else "Page") + kind + ".TButton"


def btn(parent, text, action, color=None, fg=None):
    kind = "Primary" if color == colors.MINT else "Default"
    return ttk.Button(
        parent,
        text=text,
        command=action,
        cursor="hand2",
        style=action_style(parent, kind),
    )


class Card(ttk.Frame):
    def __init__(self, parent, padx=9, pady=9):
        super().__init__(parent, style="Card.TFrame", padding=(padx, pady))

    def __getitem__(self, key):
        if key in ("bg", "background"):
            return colors.PANEL
        return super().__getitem__(key)


class Nav(tk.Canvas):
    def __init__(self, parent, text, glyph, command, z):
        super().__init__(
            parent,
            height=round(44 * z),
            width=1,
            background=colors.SIDE,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            takefocus=True,
        )
        self.z = z
        self.text = text
        self.glyph = glyph
        self.selected = self.hover = False
        self.bind("<Configure>", self.draw)
        for event in ("<ButtonRelease-1>", "<Return>", "<space>"):
            self.bind(event, lambda e: command())
        for event in ("<Enter>", "<FocusIn>", "<Leave>", "<FocusOut>"):
            self.bind(
                event,
                lambda e, ev=event: self.highlight(ev in ("<Enter>", "<FocusIn>")),
            )

    def highlight(self, on):
        self.hover = on
        self.draw()

    def draw(self, *_):
        w, h, z = self.winfo_width(), self.winfo_height(), self.z
        self.delete("all")
        ink = "white" if self.selected or self.hover else "#c7d1e7"
        if self.selected or self.hover:
            fill = "#345bef" if self.selected else "#232f4a"
            r = round(9 * z)
            self.create_polygon(
                r,
                0,
                w - r,
                0,
                w,
                0,
                w,
                r,
                w,
                h - r,
                w,
                h,
                w - r,
                h,
                r,
                h,
                0,
                h,
                0,
                h - r,
                0,
                r,
                0,
                0,
                fill=fill,
                smooth=True,
            )
        self.create_text(
            24 * z, h / 2, text=self.glyph, fill=ink, font=("Segoe MDL2 Assets", 13)
        )
        self.create_text(
            47 * z,
            h / 2,
            text=self.text,
            anchor="w",
            fill=ink,
            font=("Segoe UI", 11, "bold" if self.selected else "normal"),
        )


def logo(parent, z):
    c = tk.Canvas(
        parent,
        width=round(204 * z),
        height=round(87 * z),
        bg=colors.SIDE,
        highlightthickness=0,
    )
    c.pack()
    c.create_polygon(
        23,
        25,
        46,
        25,
        53,
        25,
        53,
        32,
        53,
        55,
        53,
        62,
        46,
        62,
        23,
        62,
        16,
        62,
        16,
        55,
        16,
        32,
        16,
        25,
        fill="#4269fc",
        smooth=True,
    )
    c.create_line(
        21,
        44,
        27,
        44,
        31,
        35,
        36,
        52,
        40,
        40,
        43,
        44,
        48,
        44,
        fill="white",
        width=round(2 * z),
        joinstyle="round",
        capstyle="round",
    )
    c.create_text(
        63,
        43,
        text="FreezeScope",
        fill="white",
        anchor="w",
        font=("Segoe UI", 15, "bold"),
    )
    c.scale("all", 0, 0, z, z)


def apply_theme(app, theme, z):
    style = ttk.Style(app)
    name = "FreezeScope-" + theme
    change = hasattr(app, "theme_images")
    if not change:
        app.theme_images = {}
    replace = activate(theme)
    if name not in style.theme_names():
        style.theme_create(name, parent="clam")
        style.theme_use(name)
        install(app, style, z)
        configure_styles(app, style, z)
    else:
        style.theme_use(name)
    app.configure(bg=colors.BG)
    for key, val in (
        ("background", colors.PANEL),
        ("foreground", colors.WHITE),
        ("selectBackground", colors.SELECT),
        ("selectForeground", colors.WHITE),
    ):
        app.option_add("*TCombobox*Listbox." + key, val)
    if change:
        refresh_widget(app, replace)
    return replace


def configure_styles(app, style, z):
    style.configure(
        "Treeview",
        fieldbackground=colors.PANEL,
        background=colors.PANEL,
        foreground=colors.WHITE,
        borderwidth=0,
        rowheight=round(38 * z),
        font=("Segoe UI", 10),
        bordercolor=colors.PANEL,
    )
    style.configure(
        "Treeview.Heading",
        background=colors.HEAD,
        foreground=colors.DIM,
        font=("Segoe UI", 9, "bold"),
        relief="flat",
        borderwidth=0,
        padding=5,
    )
    style.map(
        "Treeview",
        background=[("selected", colors.SELECT)],
        foreground=[("selected", colors.BLUE)],
    )
    style.configure(
        "Vertical.TScrollbar",
        troughcolor=colors.PANEL,
        background=colors.EDGE,
        arrowcolor=colors.DIM,
        borderwidth=0,
    )
    style.configure(
        "Horizontal.TScrollbar",
        troughcolor=colors.PANEL,
        background=colors.EDGE,
        arrowcolor=colors.DIM,
        bordercolor=colors.PANEL,
        lightcolor=colors.EDGE,
        darkcolor=colors.EDGE,
    )
    style.configure(
        "Vertical.TScrollbar",
        bordercolor=colors.PANEL,
        lightcolor=colors.EDGE,
        darkcolor=colors.EDGE,
    )
    style.configure(
        "Treeview", lightcolor=colors.PANEL, darkcolor=colors.PANEL, relief="flat"
    )
    style.configure(
        "Treeview.Heading",
        bordercolor=colors.EDGE,
        lightcolor=colors.EDGE,
        darkcolor=colors.EDGE,
    )
    style.map("Treeview.Heading", background=[("active", colors.SOFT)])
    style.map("TScrollbar", background=[("active", colors.SCROLL)])
    style.configure(
        "TCombobox",
        bordercolor=colors.EDGE,
        lightcolor=colors.EDGE,
        darkcolor=colors.EDGE,
        padding=7,
        fieldbackground=colors.PANEL,
        foreground=colors.WHITE,
        background=colors.PANEL,
        arrowcolor=colors.BLUE,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", colors.PANEL)],
        selectbackground=[("readonly", colors.PANEL)],
        selectforeground=[("readonly", colors.WHITE)],
        foreground=[("readonly", colors.WHITE)],
    )

    style.map(
        "TCombobox",
        background=[("active", colors.HOVER), ("readonly", colors.PANEL)],
        arrowcolor=[("active", colors.BLUE)],
        bordercolor=[("focus", colors.BLUE), ("active", colors.BLUE)],
    )
