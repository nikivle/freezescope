"""FreezeScope desktop for Linux, GTK 3 on Wayland and X11."""

import sys, datetime as dt, json, subprocess
from pathlib import Path
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Gio
import linux_monitor as monitor
import guide, report, incident, dumps, flight, threading
from version import VERSION


def box(vertical=False):
    return Gtk.Box(
        orientation=(
            Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
        ),
        spacing=9,
    )


def put(parent, widget, grow=False):
    parent.pack_start(widget, grow, grow, 0)
    return widget


def label(parent, text="", style=None):
    w = put(parent, Gtk.Label(label=text, xalign=0))
    w.set_line_wrap(True)
    if style:
        w.get_style_context().add_class(style)
    return w


def button(parent, name, callback):
    b = put(parent, Gtk.Button(label=name))
    b.connect("clicked", lambda _: callback())
    return b


def select(parent, items):
    combo = put(parent, Gtk.ComboBoxText())
    for item in items:
        combo.append_text(item)
    if items:
        combo.set_active(0)
    return combo


def output(parent):
    scroll = put(parent, Gtk.ScrolledWindow(), True)
    text = Gtk.TextView(
        editable=False,
        cursor_visible=False,
        wrap_mode=Gtk.WrapMode.WORD_CHAR,
        left_margin=14,
        right_margin=14,
        top_margin=12,
        bottom_margin=12,
        pixels_below_lines=4,
    )
    scroll.add(text)

    def update(value):
        text.get_buffer().set_text(str(value).replace("\x00", "�"))
        scroll.get_vadjustment().set_value(0)

    return update


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="FreezeScope " + VERSION)
        self.set_default_size(1040, 700)
        self.set_icon_name("utilities-system-monitor")
        monitor.setup()
        self.folder = monitor.logs
        self.info = None
        self.prev = monitor.read_cpu()
        self.config = monitor.config / "theme.txt"
        self.settings = Gtk.Settings.get_default()
        self.native_dark = self.settings.get_property(
            "gtk-application-prefer-dark-theme"
        )
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        main = box(True)
        main.set_border_width(14)
        viewport = Gtk.ScrolledWindow()
        viewport.add(main)
        self.add(viewport)
        header = put(main, box())
        label(header, "FreezeScope", "brand")
        self.clock = label(header, "", "live")
        put(header, box(), True)
        self.state = label(header)
        self.record = button(header, "Начать запись", self.toggle)
        self.record.get_style_context().add_class("suggested-action")
        self.tabs = put(main, Gtk.Notebook(scrollable=True), True)
        self.tabs.set_tab_pos(Gtk.PositionType.TOP)
        page = self.page("Диагностика")
        bar = put(page, box())
        label(bar, "Дата поиска")
        self.days = select(bar, [])
        label(bar, "Время")
        self.time = put(bar, Gtk.Entry(width_chars=9, placeholder_text="ЧЧ:ММ:СС"))
        self.time.connect("activate", lambda _: self.find())
        self.search = button(bar, "Найти", self.find)
        self.refresh = button(bar, "Обновить", self.reload)
        row = put(page, box())
        button(row, "Открыть архив", lambda: self.choose(True))
        button(row, "Свои записи", lambda: self.change(monitor.logs))
        self.mark_button = button(row, "Отметить лаг", self.mark_lag)
        self.mark_button.set_tooltip_text("Ctrl+Shift+F8 в окне приложения")
        self.case_button = button(row, "Эпизоды", self.episodes)
        self.source = label(row)
        self.source.set_ellipsize(2)
        self.source.set_max_width_chars(20)
        self.event = label(page, "Событие не выбрано", "event")
        self.events = select(page, [])
        self.events.connect("changed", self.pick)
        self.answer = output(page)
        row = put(page, box())
        button(row, "Подробности", self.details)
        self.keep_button = button(row, "Закрепить", self.keep)
        button(row, "Сохранить сводку без имён", self.export)
        self.days.connect("changed", self.scan)
        self.stats = output(self.page("Показатели"))
        page = self.page("Архив и анализ")
        self.hours = select(page, [])
        self.analysis = output(page)
        self.hours.connect("changed", self.hour)
        page = self.page("Журналы")
        self.channel = select(page, [])
        self.raw = output(page)
        self.channel.connect("changed", self.read)
        self.graphics = output(self.page("Видеокарты"))
        page = self.page("Дампы")
        row = put(page, box())
        button(row, "Сбои Linux", self.crashes)
        button(row, "Открыть .dmp", lambda: self.choose(False))
        self.dump = output(page)
        self.dump(
            "Список доступных вашему пользователю сбоев из systemd-coredump или разбор дампа Windows из файла."
        )
        page = self.page("Настройки")
        label(page, "Тема оформления", "event")
        self.theme = select(page, ["Как в системе", "Светлая", "Тёмная"])
        try:
            self.theme.set_active(
                ["system", "light", "dark"].index(self.config.read_text().strip())
            )
        except (OSError, ValueError):
            pass
        self.theme.connect("changed", self.set_theme)
        self.set_theme()
        row = put(page, box())
        label(row, "Возобновлять запись при входе в Linux")
        put(row, box(), True)
        self.auto = put(row, Gtk.ToggleButton())
        self.auto.set_size_request(146, -1)
        self.auto.get_style_context().add_class("autorun")
        self.auto.connect("toggled", self.set_auto)
        self.sync_auto()
        label(
            page,
            "Закрытие окна не останавливает запись. Для автозапуска сначала начните запись. Отметить лаг в окне можно через Ctrl+Shift+F8. Для системного сочетания назначьте команду freezescope --mark.",
        )
        label(page, "Локальные записи", "event")
        self.preferences(page)
        label(
            page,
            str(monitor.logs)
            + "\nУдаляем старые журналы по первому из лимитов. Закреплённые разборы хранятся отдельно. Запись включает имена процессов текущего пользователя. Не публикуйте исходные журналы без проверки.",
        )
        button(
            page,
            "Открыть папку журналов",
            lambda: Gio.AppInfo.launch_default_for_uri(monitor.logs.as_uri(), None),
        )
        label(
            page,
            "Linux не предоставляет проверки отклика окон и панели задач Windows. Пауза в замерах и рост нагрузки сами по себе не доказывают зависание.",
        )
        self.reload()
        self.tick()
        timer = GLib.timeout_add_seconds(1, self.tick)
        self.connect("destroy", lambda _: GLib.source_remove(timer))
        from gi.repository import Gdk

        def shortcut(_, event):
            mask = Gtk.accelerator_get_default_mod_mask()
            if event.keyval == Gdk.KEY_F8 and event.state & mask == (
                Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK
            ):
                self.mark_lag()
                return True
            return False

        self.connect("key-press-event", shortcut)
        self.show_all()
        self.after_boot()

    def after_boot(self):
        def work():
            try:
                flight.recover(monitor.logs, monitor.running)
                row = flight.unread(monitor.logs)
                if row:
                    GLib.idle_add(self.episodes, row[0])
            except flight.ERRORS:
                pass

        if (monitor.home / "episodes.db").exists():
            threading.Thread(target=work, daemon=True).start()

    def mark_lag(self):
        try:
            if not monitor.running():
                raise ValueError("Сначала начните запись.")
            flight.mark(monitor.logs)
            self.episodes()
        except flight.ERRORS as e:
            self.error(e)

    def keep(self):
        if not self.info:
            self.error("Выберите событие для сохранения.")
            return
        try:
            flight.keep(monitor.logs, self.info)
            self.episodes()
        except flight.ERRORS as e:
            self.error(e)

    def episodes(self, key=None):
        if not self.get_realized():
            return
        try:
            book = flight.Browser(monitor.logs, key)
        except flight.ERRORS as e:
            self.error(e)
            return
        old = getattr(self, "case_window", None)
        if old:
            old.destroy()
        win = self.case_window = Gtk.Window(
            title="FreezeScope  ·  Эпизоды",
            transient_for=self,
            destroy_with_parent=True,
        )
        win.set_default_size(810, 600)
        main = box(True)
        main.set_border_width(14)
        win.add(main)
        bar = put(main, box())
        label(bar, "Чёрный ящик", "brand")
        put(bar, box(), True)
        button(bar, "Закрыть", win.close)
        choices = select(main, [])
        row = put(main, box())

        def pin():
            try:
                book.toggle()
            except flight.ERRORS as e:
                self.error(e)
            else:
                show()

        def export():
            if book.shared:
                path = self.dialog("Сводка без имён", Gtk.FileChooserAction.SAVE)
                if path:
                    try:
                        path.write_text(book.shared, encoding="utf-8")
                    except OSError as e:
                        self.error(e)

        toggle = button(row, "Закрепить", pin)
        save = button(row, "Сводка без имён", export)
        label(
            main,
            "Храним 100 последних разборов и все закреплённые. Имена процессов остаются в локальной базе.",
        )
        body = output(main)

        def paint():
            toggle.set_label("Открепить" if book.pinned else "Закрепить")
            toggle.set_sensitive(bool(book.key))
            save.set_sensitive(bool(book.shared))
            body(book.body)

        def choose(w):
            if w.get_active() >= 0 and book.rows:
                book.select(w.get_active())
                paint()

        def show():
            choices.remove_all()
            for s in book.labels or ["Пока нет эпизодов"]:
                choices.append_text(s)
            choices.set_active(book.index)
            paint()

        def refresh():
            try:
                if book.reload():
                    show()
            except flight.ERRORS:
                pass
            return True

        choices.connect("changed", choose)
        show()
        timer = GLib.timeout_add(2500, refresh)
        win.connect("destroy", lambda *_: GLib.source_remove(timer))
        win.show_all()
        win.present()

    def preferences(self, page):
        row = put(page, box())
        d, m = flight.current_limits(monitor.logs)
        label(row, "Хранить, дней")
        self.days_limit = select(row, list(map(str, flight.DAYS)))
        self.days_limit.set_active(flight.DAYS.index(d))
        label(row, "Объём, МиБ")
        self.size_limit = select(row, list(map(str, flight.MIB)))
        self.size_limit.set_active(flight.MIB.index(m))

        def apply():
            try:
                flight.limits(
                    monitor.logs,
                    (
                        int(self.days_limit.get_active_text()),
                        int(self.size_limit.get_active_text()),
                    ),
                )
            except flight.ERRORS as e:
                self.error(e)
            else:
                self.apply_limit.set_label("Сохранено")

        self.apply_limit = button(row, "Применить", apply)
        for w in [self.days_limit, self.size_limit]:
            w.connect("changed", lambda *_: self.apply_limit.set_label("Применить"))

    def page(self, title):
        page = box(True)
        page.set_border_width(13)
        self.tabs.append_page(page, Gtk.Label(label=title))
        return page

    def error(self, e):
        d = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            buttons=Gtk.ButtonsType.CLOSE,
            message_type=Gtk.MessageType.WARNING,
            text=str(e),
        )
        d.run()
        d.destroy()

    def set_theme(self, widget=None):
        index = self.theme.get_active()
        if widget:
            try:
                self.config.write_text(("system", "light", "dark")[index])
            except OSError as e:
                self.error(e)
        self.settings.set_property(
            "gtk-application-prefer-dark-theme",
            self.native_dark if not index else index == 2,
        )
        css = ".brand {font-size:19px;font-weight:bold;} .live,.event {font-weight:bold;font-size:15px;} .event {padding:8px;background-color:alpha(@theme_selected_bg_color,0.18);} textview {font-size:15px;}"
        # Keep foreground and background changes atomic even when the
        # compositor pauses the frame clock of an obscured window.
        css += """
            button, button *, entry, tab, tab label, menubar, menuitem {
                transition-duration: 0s;
            }
        """
        if index:
            bg, fg, card, line = (
                ("#101521", "#eaf1ff", "#1b2435", "#42536e")
                if index == 2
                else ("#f2f5fa", "#18243d", "#ffffff", "#cbd5e5")
            )
            css += f"window, notebook, header {{background:{bg};color:{fg};}} notebook stack, button, entry, textview, text, menu, menuitem {{background:{card};color:{fg};border-color:{line};}} label {{color:{fg};}} tab:checked,button:hover {{background:alpha(#5184ff,0.25);}}"
            css += """
                button.autorun:checked {background: #1456ba; border-color: #1456ba;}
                button.autorun:checked:hover {background: #104693;}
                button.autorun:checked label {color: white;}
                selection {background: #1456ba; color: white;}
            """
        self.css.load_from_data(css.encode())

    def sync_auto(self):
        active = monitor.unit.is_symlink()
        self.auto.set_active(active)
        state = "Включено" if active else "Выключено"
        self.auto.set_label(state)
        self.auto.get_accessible().set_name(
            "Возобновлять запись при входе в Linux. " + state
        )

    def set_auto(self, w):
        on = w.get_active()
        if on == monitor.unit.is_symlink():
            return
        try:
            if on and not monitor.enabled.exists():
                raise OSError("Сначала начните запись")
            monitor.autorun(on)
        except (OSError, subprocess.SubprocessError) as e:
            self.sync_auto()
            self.error(e)
        else:
            self.sync_auto()

    def toggle(self):
        try:
            monitor.toggle()
        except (OSError, subprocess.SubprocessError) as e:
            self.error(e)
        self.sync_auto()
        self.tick()
        GLib.timeout_add(1300, lambda: self.reload() if self.get_realized() else False)

    def tick(self):
        self.clock.set_text(
            dt.datetime.now().strftime("Сейчас   %d.%m.%Y   ·   %H:%M:%S")
        )
        on = monitor.enabled.exists()
        live = monitor.running()
        self.record.set_label("Остановить" if on or live else "Начать запись")
        self.state.set_text(
            "Идёт запись" if live and on else "Нет сигнала" if on else "Выключено"
        )
        prev, self.prev = self.prev, monitor.read_cpu()
        if self.tabs.get_current_page() == 1:
            data = monitor.system(prev, self.prev)
            _, procs = monitor.processes({}, 1)
            self.stats(
                f"Процессор   {data['cpu']} %\nПамять   {(data['total']-data['avail'])/2**30:.1f} из {data['total']/2**30:.1f} ГиБ\n\nПроцессы пользователя по объёму памяти\n\n"
                + "\n".join(f"{p[0]}    {p[1]}    {p[3]/2**20:.1f} МиБ" for p in procs)
            )
        if self.tabs.get_current_page() == 4:
            self.graphics(
                "\n\n".join(
                    json.dumps(g, ensure_ascii=False, indent=2) for g in monitor.gpus()
                )
                or "Ядро не предоставило метрики DRM. Датчики зависят от видеокарты и драйвера."
            )
        return True

    def change(self, path):
        self.folder = path
        self.reload()

    def reload(self):
        self.info = None
        self.day = None
        self.source.set_text(str(self.folder))
        self.blocks = dict(report.index(self.folder))
        self.days.remove_all()
        self.events.remove_all()
        self.hours.remove_all()
        self.channel.remove_all()
        self.event.set_text("Событие не выбрано")
        self.answer(
            "Начните запись, затем нажмите «Обновить». Можно открыть папку с журналами FreezeScope."
        )
        self.raw("Нет записей")
        self.analysis("Нет записей")
        for day in sorted(set(k[19:27] for k in self.blocks), reverse=True):
            self.days.append(day, f"{day[6:]}.{day[4:6]}.{day[:4]}")
        for key in self.blocks:
            self.hours.append(key, report.title(key) + "   ·   " + key[12:18])
        if self.blocks:
            self.days.set_active(0)
            self.hours.set_active(0)

    def scan(self, w):
        self.info = None
        self.events.remove_all()
        self.time.set_text("")
        self.event.set_text("Событие не выбрано")
        if not w.get_active_id():
            return
        self.day = guide.scan(self.blocks, w.get_active_id())
        self.choices = self.day.findings + self.day.ends
        for m in self.choices:
            self.events.append_text(report.clock(m.at) + "    " + m.description)
        if self.choices:
            self.events.set_active(0)
        else:
            self.answer("Нет подходящих замеров за эту дату.")

    def pick(self, w):
        if w.get_active() >= 0:
            self.show_event(self.choices[w.get_active()])

    def find(self):
        if not self.day:
            return
        try:
            m = self.day.locate(self.time.get_text())
            self.events.set_active(self.choices.index(m) if m in self.choices else -1)
            self.show_event(m)
        except ValueError as e:
            self.error(e)

    def show_event(self, m):
        try:
            self.info = incident.inspect(self.blocks, m.key, m.at)
        except (OSError, ValueError) as e:
            self.info = None
            self.event.set_text("Событие недоступно")
            self.answer(e)
            return
        self.event.set_text(
            self.info["center"].strftime(
                "Выбранное событие   ·   %d.%m.%Y   ·   %H:%M:%S"
            )
        )
        self.time.set_text(report.clock(m.at))
        self.answer(
            "\n\n".join(
                t for t, _ in guide.explanation(self.info, m, include_stamp=False)
            )
        )
        self.hours.set_active_id(m.key)

    def details(self):
        if self.info:
            self.answer(
                flight.timeline(self.info)
                + "\n\n"
                + "\n".join(t for t, _ in incident.summary(self.info))
            )

    def hour(self, w):
        self.channel.remove_all()
        if not w.get_active_id():
            return
        files = self.blocks[w.get_active_id()]
        for code in sorted(files):
            self.channel.append(code, report.channels.get(code, code))
        self.channel.set_active(0)
        try:
            issues, _ = report.analyze(files)
            self.analysis(
                "\n\n".join("    ".join(map(str, x[1:])) for x in issues)
                or "За этот час пороговые события не обнаружены."
            )
        except (OSError, TypeError, ValueError, KeyError, IndexError) as e:
            self.analysis(e)

    def read(self, w):
        if not w.get_active_id():
            return
        from collections import deque

        try:
            path = self.blocks[self.hours.get_active_id()][w.get_active_id()]
            self.raw(
                report.title(self.hours.get_active_id())
                + "    ·    последние 100 строк\n\n"
                + "\n".join(
                    report.clock(t) + "   " + json.dumps(x, ensure_ascii=False)[:1200]
                    for t, x in deque(report.rows(path), 100)
                )
            )
        except OSError as e:
            self.raw(e)

    def crashes(self):
        try:
            r = subprocess.run(
                ["coredumpctl", "--no-pager", "-n", "25", "list"],
                capture_output=True,
                text=True,
                timeout=6,
            )
            self.dump(r.stdout or r.stderr or "Нет доступных дампов")
        except (OSError, subprocess.SubprocessError) as e:
            self.dump(e)

    def dialog(self, title, action):
        d = Gtk.FileChooserDialog(title=title, transient_for=self, action=action)
        d.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Выбрать", Gtk.ResponseType.OK)
        d.set_do_overwrite_confirmation(True)
        try:
            if d.run() == Gtk.ResponseType.OK:
                return Path(d.get_filename())
        finally:
            d.destroy()

    def choose(self, folder):
        path = self.dialog(
            "Открыть",
            (
                Gtk.FileChooserAction.SELECT_FOLDER
                if folder
                else Gtk.FileChooserAction.OPEN
            ),
        )
        if path:
            try:
                if folder:
                    self.change(path)
                elif path.is_file():
                    self.dump(dumps.summarize(path, path.stat().st_mtime)[1])
            except OSError as e:
                self.error(e)

    def export(self):
        if self.info:
            path = self.dialog("Сохранить сводку", Gtk.FileChooserAction.SAVE)
            if path:
                try:
                    path.write_text(incident.share(self.info), encoding="utf-8")
                except OSError as e:
                    self.error(e)


def main():
    if sys.argv[1:] == ["--mark"]:
        try:
            if not monitor.running():
                raise ValueError("Сначала начните запись.")
            flight.mark(monitor.logs)
            return 0
        except flight.ERRORS as exc:
            print(exc, file=sys.stderr)
            return 1
    app = Gtk.Application(application_id="io.github.nikivle.FreezeScope")

    def activate(app):
        w = app.get_active_window() or Window(app)
        w.present()

    app.connect("activate", activate)
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
