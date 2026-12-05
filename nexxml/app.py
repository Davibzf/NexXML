"""Janela do NexXML: monta o lote, acompanha o andamento e gera o relatório."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import __version__
from .keys import KeyFileError, KeyList, load_keys, parse_text
from .portal import Event, JobOptions, PortalDownloader
from .report import export_report
from .settings import Settings
from .state import DOWNLOADED, FAILED, PENDING, REJECTED, OutputError, RunLock, StateStore, validate_output_directory

# Paleta Bezra
CREAM_50 = "#FAF9F5"
CREAM_100 = "#F5F0E8"
CREAM_200 = "#EFE9DE"
CREAM_400 = "#E6DFD8"
CREAM_500 = "#D6CCBC"
CHARCOAL_900 = "#141413"
CHARCOAL_850 = "#181715"
CHARCOAL_600 = "#3D3D3A"
STONE_500 = "#625F59"
STONE_300 = "#A09D96"
CORAL_500 = "#CC785C"
CORAL_600 = "#9C5038"
CORAL_700 = "#8E4630"
CORAL_50 = "#FAEEE8"
SUCCESS = "#3E8E55"
WARNING = "#9A7410"
ERROR = "#B03C3C"

BROWSER_LABELS = {"auto": "Automático (Chrome ou Edge)", "chrome": "Google Chrome", "msedge": "Microsoft Edge"}
FONT_FILES = ("Sora-SemiBold.ttf", "Onest-Regular.ttf", "Onest-SemiBold.ttf")


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    candidate = base / "nexxml" / relative
    return candidate if candidate.exists() else Path(__file__).resolve().parent / relative


def register_private_fonts() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        add_font = ctypes.windll.gdi32.AddFontResourceExW
        for name in FONT_FILES:
            path = resource_path(f"assets/fonts/{name}")
            if path.exists():
                add_font(str(path), 0x10, 0)  # FR_PRIVATE: só este processo vê a fonte
    except Exception:
        pass


def open_in_explorer(path: Path) -> None:
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class App(tk.Tk):
    def __init__(self) -> None:
        register_private_fonts()
        super().__init__()
        self.title("NexXML · XML de NFC-e")
        self.geometry("1100x820")
        self.minsize(960, 680)
        self.configure(bg=CREAM_50)
        self._set_icon()

        self.settings = Settings.load()
        self.events: queue.Queue[Event] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.downloader: PortalDownloader | None = None
        self.store: StateStore | None = None
        self.key_list: KeyList | None = None
        self.counts = {DOWNLOADED: 0, REJECTED: 0, FAILED: 0, PENDING: 0}
        self.closing = False

        self.source_var = tk.StringVar()
        self.output_var = tk.StringVar(value=self.settings.output_dir)
        self.normal_wait_var = tk.StringVar(value=str(self.settings.normal_wait_seconds))
        self.ip_wait_var = tk.StringVar(value=str(self.settings.ip_wait_seconds))
        self.retries_var = tk.StringVar(value=str(self.settings.query_retries))
        self.browser_var = tk.StringVar(value=BROWSER_LABELS.get(self.settings.browser, BROWSER_LABELS["auto"]))
        self.keys_info_var = tk.StringVar(value="Nenhuma lista carregada.")
        self.status_var = tk.StringVar(value="Pronto para um novo lote.")
        self.progress_text_var = tk.StringVar(value="0 de 0")

        self._fonts()
        self._theme()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.request_close)
        self.after(150, self._poll)

    # Aparência --------------------------------------------------------------------------
    def _set_icon(self) -> None:
        try:
            if os.name == "nt":
                self.iconbitmap(default=str(resource_path("assets/nexxml.ico")))
            else:
                self._icon = tk.PhotoImage(file=str(resource_path("assets/nexxml-64.png")))
                self.iconphoto(True, self._icon)
        except tk.TclError:
            pass

    def _family(self, *names: str) -> str:
        available = {name.lower() for name in tkfont.families(self)}
        for name in names:
            if name.lower() in available:
                return name
        return "TkDefaultFont"

    def _fonts(self) -> None:
        display = self._family("Sora SemiBold", "Sora", "Segoe UI Semibold", "Segoe UI", "DejaVu Sans")
        body = self._family("Onest", "Segoe UI", "DejaVu Sans")
        body_strong = self._family("Onest SemiBold", "Segoe UI Semibold", "Segoe UI", "DejaVu Sans")
        mono = self._family("Cascadia Mono", "Consolas", "DejaVu Sans Mono")
        self.f_brand = (display, 17)
        self.f_title = (display, 15)
        self.f_eyebrow = (body_strong, 8)
        self.f_body = (body, 10)
        self.f_small = (body, 9)
        self.f_strong = (body_strong, 10)
        self.f_count = (display, 20)
        self.f_mono = (mono, 9)
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont"):
            try:
                tkfont.nametofont(name, self).configure(family=body, size=10)
            except tk.TclError:
                pass

    def _theme(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=CREAM_50, foreground=CHARCOAL_600, font=self.f_body)
        style.configure("Page.TFrame", background=CREAM_50)
        style.configure("Card.TFrame", background=CREAM_200)
        style.configure("Dark.TFrame", background=CHARCOAL_850)
        style.configure("Card.TLabel", background=CREAM_200, foreground=CHARCOAL_600)
        style.configure("CardMuted.TLabel", background=CREAM_200, foreground=STONE_500, font=self.f_small)
        style.configure("CardTitle.TLabel", background=CREAM_200, foreground=CHARCOAL_900, font=self.f_title)
        style.configure("Eyebrow.TLabel", background=CREAM_200, foreground=CORAL_600, font=self.f_eyebrow)
        style.configure("Field.TLabel", background=CREAM_200, foreground=CHARCOAL_900, font=self.f_strong)

        style.configure(
            "TEntry", fieldbackground="#FFFFFF", foreground=CHARCOAL_900, bordercolor=CREAM_500,
            lightcolor=CREAM_500, darkcolor=CREAM_500, padding=(8, 6), insertcolor=CHARCOAL_900,
        )
        style.map("TEntry", bordercolor=[("focus", CORAL_500)], lightcolor=[("focus", CORAL_500)])
        style.configure(
            "TSpinbox", fieldbackground="#FFFFFF", foreground=CHARCOAL_900, bordercolor=CREAM_500,
            lightcolor=CREAM_500, darkcolor=CREAM_500, arrowcolor=CHARCOAL_600, background=CREAM_100, padding=(8, 5),
        )
        style.configure(
            "TCombobox", fieldbackground="#FFFFFF", foreground=CHARCOAL_900, bordercolor=CREAM_500,
            lightcolor=CREAM_500, darkcolor=CREAM_500, arrowcolor=CHARCOAL_600, background=CREAM_100, padding=(8, 5),
        )
        style.map("TCombobox", fieldbackground=[("readonly", "#FFFFFF")], foreground=[("readonly", CHARCOAL_900)])

        for name, bg, fg, active, border in (
            ("Primary.TButton", CORAL_600, "#FFFFFF", CORAL_700, CORAL_600),
            ("Secondary.TButton", CREAM_50, CHARCOAL_900, CREAM_100, CREAM_500),
            ("Danger.TButton", CREAM_50, ERROR, "#FBEDED", CREAM_500),
        ):
            style.configure(
                name, background=bg, foreground=fg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                focuscolor=bg, padding=(16, 8), font=self.f_strong, relief="flat",
            )
            style.map(
                name,
                background=[("disabled", CREAM_400), ("pressed", active), ("active", active)],
                foreground=[("disabled", STONE_300)],
                bordercolor=[("disabled", CREAM_400)],
                lightcolor=[("active", active)], darkcolor=[("active", active)],
            )
        style.configure(
            "Coral.Horizontal.TProgressbar", troughcolor=CREAM_400, background=CORAL_500,
            bordercolor=CREAM_400, lightcolor=CORAL_500, darkcolor=CORAL_500, thickness=10,
        )

    # Layout -------------------------------------------------------------------------------
    def _build(self) -> None:
        header = tk.Frame(self, bg=CHARCOAL_850, height=72)
        header.pack(fill="x")
        header.pack_propagate(False)
        inner = tk.Frame(header, bg=CHARCOAL_850)
        inner.pack(fill="both", expand=True, padx=28)
        try:
            self._logo = tk.PhotoImage(file=str(resource_path("assets/nexxml-40.png")))
            tk.Label(inner, image=self._logo, bg=CHARCOAL_850).pack(side="left", pady=16)
        except tk.TclError:
            pass
        brand = tk.Frame(inner, bg=CHARCOAL_850)
        brand.pack(side="left", padx=12)
        tk.Label(brand, text="NexXML", font=self.f_brand, fg=CREAM_50, bg=CHARCOAL_850).pack(anchor="w")
        tk.Label(brand, text="XML de NFC-e pelo portal da SVRS", font=self.f_small, fg=STONE_300, bg=CHARCOAL_850).pack(anchor="w")
        badge = tk.Label(
            inner, text="●  Navegador visível · nenhuma sessão salva", font=self.f_small,
            fg=CREAM_50, bg="#252320", padx=12, pady=5,
        )
        badge.pack(side="right")

        footer = tk.Frame(self, bg=CREAM_50)
        footer.pack(side="bottom", fill="x", padx=24, pady=(0, 12))
        tk.Label(
            footer, bg=CREAM_50, fg=STONE_500, font=self.f_small, justify="left",
            text="O certificado e o PIN são escolhidos por você na janela do Windows. O NexXML não guarda senha, cookie nem sessão.",
        ).pack(side="left")
        tk.Label(footer, bg=CREAM_50, fg=STONE_500, font=self.f_small, text=f"v{__version__} · Bezratech").pack(side="right")

        page = ttk.Frame(self, style="Page.TFrame", padding=(24, 18, 24, 12))
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=5, uniform="cols")
        page.columnconfigure(1, weight=4, uniform="cols")
        page.rowconfigure(1, weight=1, minsize=170)

        self._build_form(page)
        self._build_status(page)
        self._build_activity(page)

    def _card(self, parent: tk.Misc, row: int, column: int, **grid: object) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=(22, 18))
        card.grid(row=row, column=column, sticky="nsew", **grid)
        return card

    def _path_row(self, parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, command, extra=None) -> None:
        ttk.Label(parent, text=label, style="Field.TLabel").grid(row=row, column=0, columnspan=3, sticky="w", pady=(12, 5))
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row + 1, column=0, sticky="ew")
        variable.trace_add("write", lambda *_: entry.after_idle(entry.xview_moveto, 1.0))
        ttk.Button(parent, text="Selecionar", style="Secondary.TButton", command=command).grid(row=row + 1, column=1, padx=(8, 0))
        if extra:
            ttk.Button(parent, text=extra[0], style="Secondary.TButton", command=extra[1]).grid(row=row + 1, column=2, padx=(8, 0))

    def _build_form(self, page: ttk.Frame) -> None:
        card = self._card(page, 0, 0, rowspan=1, padx=(0, 10))
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text="NOVO LOTE", style="Eyebrow.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(card, text="Chaves e destino", style="CardTitle.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))

        self._path_row(card, 2, "Lista de chaves (.xlsx, .csv ou .txt)", self.source_var, self.choose_source, ("Colar chaves", self.paste_keys))
        ttk.Label(card, textvariable=self.keys_info_var, style="CardMuted.TLabel", wraplength=470).grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._path_row(card, 5, "Pasta dos XMLs", self.output_var, self.choose_output)

        options = ttk.Frame(card, style="Card.TFrame")
        options.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        for column in range(3):
            options.columnconfigure(column, weight=1, uniform="opt")
        for column, (label, variable, low, high) in enumerate(
            (
                ("Espera entre consultas (s)", self.normal_wait_var, 0, 3600),
                ("Espera após bloqueio (s)", self.ip_wait_var, 1, 7200),
                ("Tentativas por chave", self.retries_var, 1, 10),
            )
        ):
            ttk.Label(options, text=label, style="Field.TLabel").grid(row=0, column=column, sticky="w", padx=(0 if column == 0 else 8, 0))
            ttk.Spinbox(options, from_=low, to=high, textvariable=variable, width=8).grid(
                row=1, column=column, sticky="ew", padx=(0 if column == 0 else 8, 0), pady=(6, 0)
            )
        ttk.Label(card, text="Navegador", style="Field.TLabel").grid(row=8, column=0, sticky="w", pady=(12, 5))
        ttk.Combobox(card, textvariable=self.browser_var, values=list(BROWSER_LABELS.values()), state="readonly").grid(
            row=9, column=0, columnspan=3, sticky="ew"
        )

        buttons = ttk.Frame(card, style="Card.TFrame")
        buttons.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(18, 0))
        self.start_button = ttk.Button(buttons, text="Iniciar lote", style="Primary.TButton", command=self.start)
        self.start_button.pack(side="left")
        self.pause_button = ttk.Button(buttons, text="Pausar", style="Secondary.TButton", command=self.toggle_pause, state="disabled")
        self.pause_button.pack(side="left", padx=8)
        self.stop_button = ttk.Button(buttons, text="Encerrar", style="Danger.TButton", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")

    def _build_status(self, page: ttk.Frame) -> None:
        card = self._card(page, 0, 1, padx=(10, 0))
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text="ANDAMENTO", style="Eyebrow.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(card, text="Status do lote", style="CardTitle.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(card, textvariable=self.status_var, style="Card.TLabel", wraplength=380).grid(row=2, column=0, sticky="w", pady=(12, 10))
        self.progress = ttk.Progressbar(card, style="Coral.Horizontal.TProgressbar", mode="determinate")
        self.progress.grid(row=3, column=0, sticky="ew")
        ttk.Label(card, textvariable=self.progress_text_var, style="CardMuted.TLabel").grid(row=4, column=0, sticky="e", pady=(6, 0))

        grid = tk.Frame(card, bg=CREAM_200)
        grid.grid(row=5, column=0, sticky="ew", pady=(14, 0))
        self.count_labels: dict[str, tk.Label] = {}
        for index, (status, label, color) in enumerate(
            ((DOWNLOADED, "Baixados", SUCCESS), (PENDING, "Pendentes", CHARCOAL_600), (REJECTED, "Recusados", WARNING), (FAILED, "Falhas", ERROR))
        ):
            grid.columnconfigure(index % 2, weight=1, uniform="count")
            cell = tk.Frame(grid, bg=CREAM_50, padx=14, pady=10, highlightthickness=1, highlightbackground=CREAM_400)
            cell.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0 if index % 2 == 0 else 5, 0 if index % 2 else 5), pady=4)
            tk.Label(cell, text=label, bg=CREAM_50, fg=STONE_500, font=self.f_small).pack(anchor="w")
            value = tk.Label(cell, text="0", bg=CREAM_50, fg=color, font=self.f_count)
            value.pack(anchor="w")
            self.count_labels[status] = value

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=6, column=0, sticky="ew", pady=(16, 0))
        ttk.Button(actions, text="Abrir pasta", style="Secondary.TButton", command=self.open_output).pack(side="left")
        self.report_button = ttk.Button(actions, text="Gerar relatório", style="Secondary.TButton", command=self.make_report)
        self.report_button.pack(side="left", padx=8)

    def _build_activity(self, page: ttk.Frame) -> None:
        card = self._card(page, 1, 0, columnspan=2, pady=(16, 0))
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        ttk.Label(card, text="ATIVIDADE", style="Eyebrow.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        frame = tk.Frame(card, bg="#FFFFFF", highlightthickness=1, highlightbackground=CREAM_400)
        frame.grid(row=1, column=0, sticky="nsew")
        self.log = tk.Text(
            frame, height=8, wrap="word", bd=0, padx=12, pady=10, bg="#FFFFFF", fg=CHARCOAL_600,
            font=self.f_mono, state="disabled", highlightthickness=0, selectbackground=CORAL_50,
        )
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for status, color in ((DOWNLOADED, SUCCESS), (REJECTED, WARNING), (FAILED, ERROR), ("fatal", ERROR)):
            self.log.tag_configure(status, foreground=color)
        self.write("Escolha a lista de chaves e a pasta dos XMLs para começar.")

    # Ações --------------------------------------------------------------------------------
    def write(self, message: str, tag: str | None = None) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n", (tag,) if tag else ())
        line_count = int(self.log.index("end-1c").split(".")[0])
        if line_count > 2000:
            self.log.delete("1.0", f"{line_count - 2000}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_key_list(self, key_list: KeyList, origin: str) -> None:
        self.key_list = key_list
        self.keys_info_var.set(key_list.summary())
        self.progress.configure(maximum=max(len(key_list.keys), 1), value=0)
        self.progress_text_var.set(f"0 de {len(key_list.keys)}")
        self.write(f"{origin}: {key_list.summary()}")
        self._refresh_counts()

    def choose_source(self) -> None:
        path = filedialog.askopenfilename(
            title="Selecionar a lista de chaves",
            filetypes=[("Planilhas e listas", "*.xlsx *.xlsm *.csv *.txt"), ("Todos os arquivos", "*.*")],
        )
        if not path:
            return
        self.source_var.set(path)
        try:
            key_list = load_keys(Path(path))
        except KeyFileError as exc:
            self.key_list = None
            self.keys_info_var.set(str(exc))
            self.write(str(exc), "fatal")
            return
        self._set_key_list(key_list, Path(path).name)

    def paste_keys(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Colar chaves")
        dialog.configure(bg=CREAM_50, padx=20, pady=18)
        dialog.transient(self)
        dialog.grab_set()
        tk.Label(dialog, text="Cole as chaves de acesso, uma por linha.", bg=CREAM_50, fg=CHARCOAL_900, font=self.f_strong).pack(anchor="w")
        tk.Label(dialog, text="Espaços e pontos entre os blocos são aceitos.", bg=CREAM_50, fg=STONE_500, font=self.f_small).pack(anchor="w", pady=(2, 10))
        box = tk.Text(dialog, width=64, height=14, font=self.f_mono, bd=0, highlightthickness=1, highlightbackground=CREAM_500, padx=8, pady=8)
        box.pack(fill="both", expand=True)

        def confirm() -> None:
            key_list = parse_text(box.get("1.0", "end"))
            if not key_list.keys and not key_list.ignored:
                messagebox.showwarning("Colar chaves", "Não encontrei nenhuma chave de 44 dígitos.", parent=dialog)
                return
            self.source_var.set("Chaves coladas")
            dialog.destroy()
            self._set_key_list(key_list, "Chaves coladas")

        row = tk.Frame(dialog, bg=CREAM_50)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Usar estas chaves", style="Primary.TButton", command=confirm).pack(side="right")
        ttk.Button(row, text="Cancelar", style="Secondary.TButton", command=dialog.destroy).pack(side="right", padx=8)
        box.focus_set()

    def choose_output(self) -> None:
        path = filedialog.askdirectory(title="Selecionar a pasta dos XMLs")
        if path:
            self.output_var.set(path)
            self._refresh_counts()

    def open_output(self) -> None:
        try:
            directory = validate_output_directory(self.output_var.get())
        except OutputError as exc:
            messagebox.showinfo("Pasta dos XMLs", str(exc), parent=self)
            return
        open_in_explorer(directory)

    def _job_options(self) -> JobOptions:
        try:
            normal = int(self.normal_wait_var.get())
            ip_wait = int(self.ip_wait_var.get())
            retries = int(self.retries_var.get())
        except ValueError as exc:
            raise ValueError("Use números inteiros nos tempos e nas tentativas.") from exc
        browser = next((code for code, label in BROWSER_LABELS.items() if label == self.browser_var.get()), "auto")
        output_dir = validate_output_directory(self.output_var.get())
        return JobOptions(output_dir, normal, ip_wait, retries, browser).validated()

    def start(self) -> None:
        if self.downloader and self.downloader.paused:
            self.toggle_pause()
            return
        if self.worker and self.worker.is_alive():
            return
        if not self.key_list or not self.key_list.keys:
            messagebox.showinfo("Lista de chaves", "Carregue uma lista com pelo menos uma chave de NFC-e válida.", parent=self)
            return
        try:
            options = self._job_options()
        except (ValueError, OutputError) as exc:
            messagebox.showwarning("Confira os dados", str(exc), parent=self)
            return

        self.settings = Settings(str(options.output_dir), options.normal_wait_seconds, options.ip_wait_seconds, options.query_retries, options.browser)
        self.settings.save()
        self.store = StateStore(options.output_dir)
        if self.store.recovered_from:
            self.write(f"O arquivo de status estava corrompido e foi guardado como {self.store.recovered_from.name}.", FAILED)
        keys = list(self.key_list.keys)
        self.downloader = PortalDownloader(keys, options, self.store, self.events.put)
        self.status_var.set("Preparando o navegador.")
        self._refresh_counts()
        self._running_buttons(True)

        downloader = self.downloader

        def run() -> None:
            try:
                with RunLock(options.output_dir):
                    downloader.run()
            except OutputError as exc:
                self.events.put(Event("fatal", str(exc)))
            except Exception as exc:  # erro inesperado não pode travar a janela
                self.events.put(Event("fatal", f"Erro inesperado: {type(exc).__name__}: {exc}"))

        self.worker = threading.Thread(target=run, name="nexxml-lote", daemon=True)
        self.worker.start()

    def toggle_pause(self) -> None:
        if not self.downloader:
            return
        if self.downloader.paused:
            self.downloader.resume()
            self.pause_button.configure(text="Pausar")
            self.status_var.set("Retomado.")
        else:
            self.downloader.pause()
            self.pause_button.configure(text="Retomar")
            self.status_var.set("Pausado. Clique em Retomar para continuar.")

    def stop(self) -> None:
        if self.downloader:
            self.downloader.stop()
            self.status_var.set("Encerrando após a etapa atual.")
            self.stop_button.configure(state="disabled")

    def make_report(self) -> None:
        keys = self.key_list.keys if self.key_list else []
        try:
            directory = validate_output_directory(self.output_var.get())
        except OutputError as exc:
            messagebox.showinfo("Relatório", str(exc), parent=self)
            return
        store = StateStore(directory)
        if not keys:
            keys = sorted(store.items)
        if not keys:
            messagebox.showinfo("Relatório", "Ainda não há chaves processadas nesta pasta.", parent=self)
            return
        try:
            xlsx, _csv = export_report(store, keys)
        except OSError as exc:
            messagebox.showerror("Relatório", f"Não foi possível salvar o relatório: {exc}", parent=self)
            return
        self.write(f"Relatório salvo: {xlsx.name} (e a versão .csv).")
        open_in_explorer(xlsx)

    def _running_buttons(self, running: bool) -> None:
        self.start_button.configure(state="disabled" if running else "normal")
        self.pause_button.configure(state="normal" if running else "disabled", text="Pausar")
        self.stop_button.configure(state="normal" if running else "disabled")

    def _refresh_counts(self) -> None:
        keys = self.key_list.keys if self.key_list else []
        store = self.store
        if store is None and self.output_var.get().strip() and Path(self.output_var.get()).is_dir():
            try:
                store = StateStore(Path(self.output_var.get()))
            except OSError:
                store = None
        counts = store.counts(keys) if store and keys else {DOWNLOADED: 0, REJECTED: 0, FAILED: 0, PENDING: len(keys)}
        for status, label in self.count_labels.items():
            label.configure(text=str(counts.get(status, 0)))
        done = counts.get(DOWNLOADED, 0) + counts.get(REJECTED, 0) + counts.get(FAILED, 0)
        self.progress.configure(maximum=max(len(keys), 1), value=done)
        self.progress_text_var.set(f"{done} de {len(keys)}")

    def _poll(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                self._handle(event)
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _handle(self, event: Event) -> None:
        if event.kind == "log":
            self.write(event.message)
            if not (self.downloader and self.downloader.paused):
                self.status_var.set(event.message.split(": ", 1)[-1])
        elif event.kind == "item":
            self.write(event.message, event.status)
            self._refresh_counts()
        elif event.kind in ("finished", "fatal"):
            self.write(event.message, "fatal" if event.kind == "fatal" else None)
            self.status_var.set(event.message)
            self._running_buttons(False)
            self._refresh_counts()
            if self.closing:
                self.destroy()

    def request_close(self) -> None:
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("Encerrar", "Há um lote em andamento. Encerrar após a etapa atual e fechar?", parent=self):
                return
            self.closing = True
            self.stop()
            self.after(15000, self.destroy)
            return
        self.destroy()


def main() -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Bezratech.NexXML")
        except Exception:
            pass
    App().mainloop()
