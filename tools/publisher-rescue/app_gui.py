"""VergeDocs Publisher Rescue — Offline Desktop GUI (Tkinter).

Styled in VergeDocs' Deep Sovereign Pine & Brushed Silver visual language:
  - Deep Sovereign Pine : #081B14
  - Deep Cypress        : #103226
  - Forest Steel        : #2E5A44
  - Emerald Signal      : #34D399
  - Brushed Silver      : #D4DCE0
  - Mineral White       : #F6F8F7

Calm, focused workspace with max 2-3 primary CTAs, honest offline LibreOffice
and DOCX/PPTX fidelity guidance, Free Trial banner, and live progress log.

Copyright (c) 2026 VergeDocs — https://vergedocs.com/tools/publisher-rescue/
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from audit_report import (
    DEFAULT_AUDIT_FILENAME,
    build_migration_audit,
    write_audit_report,
)
from converter import (
    BatchConversionResult,
    ConversionEngine,
    ConversionItemResult,
    LibreOfficeEngine,
    convert_folder,
)
from license_gate import (
    TRIAL_MAX_FILES,
    LicenseClaims,
    LicenseError,
    LicenseGate,
    is_msix_packaged,
)

THEME: dict[str, str] = {
    "bg_primary": "#081B14",       # Deep Sovereign Pine
    "bg_surface": "#103226",       # Deep Cypress
    "border": "#2E5A44",           # Forest Steel
    "accent": "#34D399",           # Emerald Signal
    "accent_text": "#081B14",      # Dark pine text on Emerald Signal button
    "text_primary": "#F6F8F7",     # Mineral White
    "text_secondary": "#D4DCE0",   # Brushed Silver
    "input_bg": "#0B241B",
    "error": "#F87171",
    "warning": "#FBBF24",
}

HONEST_FIDELITY_NOTICE = (
    "100% Offline via built-in text extractor or local LibreOffice (soffice) — zero files uploaded. "
    "Full DTP page layout uses local LibreOffice when installed; built-in fallback extracts text offline. "
    "DOCX and PPTX layout fidelity depends on source .pub file complexity."
)

TRIAL_BANNER_TEXT = (
    f"Free Trial converts the first {TRIAL_MAX_FILES} .pub files to PDF. "
    "Activate a Solo ($49), Team ($149), or Agency ($299) offline license to unlock "
    "unlimited bulk folders, DOCX/PPTX export, and CLI batch mode."
)


def build_license_banner_text(claims: LicenseClaims) -> str:
    """Return a clear, honest status banner string for the active license state."""
    if claims.tier == "store" or claims.algorithm in {"msix-store", "windows-store-context"}:
        return (
            "Microsoft Store Edition — Full offline bulk conversion to PDF, DOCX, and PPTX unlocked "
            "with zero cloud uploads."
        )
    if claims.is_licensed:
        expiry = "Perpetual" if claims.is_perpetual else f"Valid until {claims.expires_at}"
        return (
            f"Licensed · {claims.tier_label} ({claims.holder}) — "
            f"Unlimited offline bulk conversion to PDF, DOCX, and PPTX ({expiry})."
        )
    return TRIAL_BANNER_TEXT


def _open_folder_in_explorer(path: Path) -> None:
    if not path.exists():
        return
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class PublisherRescueApp:
    """Desktop Tkinter interface for VergeDocs Publisher Rescue."""

    def __init__(
        self,
        root: object,
        *,
        license_gate: LicenseGate | None = None,
        engine: ConversionEngine | None = None,
        initial_path: str | Path | None = None,
    ) -> None:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk

        self._tk = tk
        self._ttk = ttk
        self._filedialog = filedialog
        self._messagebox = messagebox
        self.root = root
        self._msix_mode = is_msix_packaged()

        self.gate = license_gate or LicenseGate(use_stored_license=True)
        self.engine: ConversionEngine = engine or LibreOfficeEngine()
        self._cancel_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._last_output_dir: Path | None = None
        self._last_batch_result: BatchConversionResult | None = None
        self._last_audit_path: Path | None = None

        self._configure_window()
        self._configure_styles()

        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.format_var = tk.StringVar(value="pdf")
        self.dry_run_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Ready · Select a .pub file or folder to begin.")

        self._build_layout()
        self._refresh_license_ui()
        if initial_path is not None:
            self._preload_initial_path(Path(initial_path))
        self._check_engine_async()

    def _preload_initial_path(self, target: Path) -> None:
        resolved = target.resolve()
        if resolved.is_file():
            self.input_var.set(str(resolved))
            self.output_var.set(str(resolved.parent / f"{resolved.stem}-migrated"))
            self.status_var.set(f"Loaded {resolved.name} · Ready to convert.")
            self._append_log(f"[INPUT] Pre-loaded Publisher file: {resolved}")
        elif resolved.is_dir():
            self.input_var.set(str(resolved))
            self.output_var.set(str(resolved.parent / f"{resolved.name}-migrated"))
            self.status_var.set(f"Loaded folder {resolved.name} · Ready to convert.")
            self._append_log(f"[INPUT] Pre-loaded archive folder: {resolved}")

    def _configure_window(self) -> None:
        self.root.title("VergeDocs Publisher Rescue — Offline Bulk .pub Converter")
        self.root.geometry("860x680")
        self.root.minsize(740, 580)
        self.root.configure(bg=THEME["bg_primary"])

    def _configure_styles(self) -> None:
        style = self._ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "VD.Horizontal.TProgressbar",
            troughcolor=THEME["input_bg"],
            background=THEME["accent"],
            bordercolor=THEME["border"],
            lightcolor=THEME["accent"],
            darkcolor=THEME["accent"],
            thickness=10,
        )

    def _build_layout(self) -> None:
        tk = self._tk
        ttk = self._ttk

        container = tk.Frame(self.root, bg=THEME["bg_primary"], padx=28, pady=22)
        container.pack(fill="both", expand=True)

        # Header
        header = tk.Frame(container, bg=THEME["bg_primary"])
        header.pack(fill="x", pady=(0, 14))

        title_col = tk.Frame(header, bg=THEME["bg_primary"])
        title_col.pack(side="left", fill="x", expand=True)

        tk.Label(
            title_col,
            text="VergeDocs Publisher Rescue",
            font=("Segoe UI", 18, "bold"),
            fg=THEME["text_primary"],
            bg=THEME["bg_primary"],
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            title_col,
            text="Oct 2026 Publisher EOL · 100% Offline Bulk Folder Migration",
            font=("Segoe UI", 10),
            fg=THEME["text_secondary"],
            bg=THEME["bg_primary"],
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        header_right = tk.Frame(header, bg=THEME["bg_primary"])
        header_right.pack(side="right", anchor="ne")

        self.badge_label = tk.Label(
            header_right,
            text="FREE TRIAL",
            font=("Segoe UI", 9, "bold"),
            fg=THEME["accent"],
            bg=THEME["bg_surface"],
            padx=12,
            pady=6,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.badge_label.pack(side="right")

        self.license_btn = tk.Button(
            header_right,
            text="Activate License",
            command=self._open_license_dialog,
            font=("Segoe UI", 9),
            fg=THEME["text_primary"],
            bg=THEME["bg_surface"],
            activebackground=THEME["border"],
            activeforeground=THEME["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=12,
            pady=5,
            cursor="hand2",
        )
        if not self._msix_mode:
            self.license_btn.pack(side="right", padx=(0, 8))

        # Honest Trial & Fidelity Banner
        banner_card = tk.Frame(
            container,
            bg=THEME["bg_surface"],
            padx=16,
            pady=12,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        banner_card.pack(fill="x", pady=(0, 16))

        self.license_banner_label = tk.Label(
            banner_card,
            text="",
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text_primary"],
            bg=THEME["bg_surface"],
            justify="left",
            wraplength=760,
            anchor="w",
        )
        self.license_banner_label.pack(fill="x")

        tk.Label(
            banner_card,
            text=HONEST_FIDELITY_NOTICE,
            font=("Segoe UI", 9),
            fg=THEME["text_secondary"],
            bg=THEME["bg_surface"],
            justify="left",
            wraplength=760,
            anchor="w",
        ).pack(fill="x", pady=(6, 0))

        # Folder & Format Card
        form_card = tk.Frame(
            container,
            bg=THEME["bg_surface"],
            padx=18,
            pady=16,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        form_card.pack(fill="x", pady=(0, 16))

        self._build_folder_row(form_card, "Source Folder (.pub archive)", self.input_var, self._browse_input)
        self._build_folder_row(form_card, "Output Folder (mirrors subfolders)", self.output_var, self._browse_output)

        options_row = tk.Frame(form_card, bg=THEME["bg_surface"])
        options_row.pack(fill="x", pady=(10, 0))

        tk.Label(
            options_row,
            text="Output Format:",
            font=("Segoe UI", 10, "bold"),
            fg=THEME["text_primary"],
            bg=THEME["bg_surface"],
        ).pack(side="left", padx=(0, 12))

        self.format_buttons: dict[str, tk.Radiobutton] = {}
        format_labels = [
            ("pdf", "PDF (Offline Extract — uses LibreOffice if installed)"),
            ("docx", "DOCX (Editable Word)"),
            ("pptx", "PPTX (Editable Slides)"),
        ]
        for fmt_key, fmt_label in format_labels:
            rb = tk.Radiobutton(
                options_row,
                text=fmt_label,
                variable=self.format_var,
                value=fmt_key,
                font=("Segoe UI", 9),
                fg=THEME["text_primary"],
                bg=THEME["bg_surface"],
                selectcolor=THEME["bg_primary"],
                activebackground=THEME["bg_surface"],
                activeforeground=THEME["accent"],
                disabledforeground="#6D8479",
            )
            rb.pack(side="left", padx=(0, 14))
            self.format_buttons[fmt_key] = rb

        tk.Checkbutton(
            options_row,
            text="Dry run",
            variable=self.dry_run_var,
            font=("Segoe UI", 9),
            fg=THEME["text_secondary"],
            bg=THEME["bg_surface"],
            selectcolor=THEME["bg_primary"],
            activebackground=THEME["bg_surface"],
            activeforeground=THEME["text_primary"],
        ).pack(side="right")

        # Primary Action Row (Calm: 3 focused controls max)
        actions = tk.Frame(container, bg=THEME["bg_primary"])
        actions.pack(fill="x", pady=(0, 14))

        self.convert_btn = tk.Button(
            actions,
            text="Convert Folder",
            command=self._start_conversion,
            font=("Segoe UI", 10, "bold"),
            fg=THEME["accent_text"],
            bg=THEME["accent"],
            activebackground="#2BC48B",
            activeforeground=THEME["accent_text"],
            relief="flat",
            padx=20,
            pady=9,
            cursor="hand2",
        )
        self.convert_btn.pack(side="left")

        self.audit_btn = tk.Button(
            actions,
            text="Generate EOL Audit Report (.html)",
            command=self._generate_audit_report,
            font=("Segoe UI", 10),
            fg=THEME["text_primary"],
            bg=THEME["bg_surface"],
            activebackground=THEME["border"],
            activeforeground=THEME["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=16,
            pady=8,
            cursor="hand2",
        )
        self.audit_btn.pack(side="left", padx=(10, 0))

        self.cancel_btn = tk.Button(
            actions,
            text="Cancel",
            command=self._cancel_conversion,
            font=("Segoe UI", 10),
            fg=THEME["text_secondary"],
            bg=THEME["bg_surface"],
            activebackground=THEME["border"],
            activeforeground=THEME["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=14,
            pady=8,
            state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(10, 0))

        self.engine_status_label = tk.Label(
            actions,
            text="Checking local LibreOffice...",
            font=("Segoe UI", 9),
            fg=THEME["text_secondary"],
            bg=THEME["bg_primary"],
        )
        self.engine_status_label.pack(side="right", anchor="e")

        # Progress & Live Log Console
        log_card = tk.Frame(
            container,
            bg=THEME["bg_surface"],
            padx=16,
            pady=14,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        log_card.pack(fill="both", expand=True)

        progress_head = tk.Frame(log_card, bg=THEME["bg_surface"])
        progress_head.pack(fill="x", pady=(0, 8))

        tk.Label(
            progress_head,
            textvariable=self.status_var,
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text_primary"],
            bg=THEME["bg_surface"],
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        self.open_output_btn = tk.Button(
            progress_head,
            text="Open Output Folder",
            command=self._open_last_output,
            font=("Segoe UI", 8, "bold"),
            fg=THEME["accent"],
            bg=THEME["bg_surface"],
            activebackground=THEME["bg_surface"],
            activeforeground=THEME["text_primary"],
            relief="flat",
            cursor="hand2",
            state="disabled",
        )
        self.open_output_btn.pack(side="right")

        self.progress = ttk.Progressbar(
            log_card,
            style="VD.Horizontal.TProgressbar",
            mode="determinate",
            maximum=100,
            value=0,
        )
        self.progress.pack(fill="x", pady=(0, 10))

        log_frame = tk.Frame(log_card, bg=THEME["input_bg"])
        log_frame.pack(fill="both", expand=True)

        self.log_text = tk.Text(
            log_frame,
            height=12,
            bg=THEME["input_bg"],
            fg=THEME["text_secondary"],
            insertbackground=THEME["accent"],
            font=("Consolas", 9),
            relief="flat",
            padx=10,
            pady=8,
            state="disabled",
            wrap="word",
        )
        scrollbar = tk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Footer
        footer = tk.Frame(container, bg=THEME["bg_primary"])
        footer.pack(fill="x", pady=(12, 0))
        footer_text = (
            "© 2026 VergeDocs  ·  support@vergedocs.com"
            if self._msix_mode
            else "© 2026 VergeDocs  ·  https://vergedocs.com/tools/publisher-rescue/  ·  support@vergedocs.com"
        )
        tk.Label(
            footer,
            text=footer_text,
            font=("Segoe UI", 8),
            fg=THEME["text_secondary"],
            bg=THEME["bg_primary"],
        ).pack(side="left")

    def _build_folder_row(
        self,
        parent: object,
        label_text: str,
        var: object,
        browse_cmd: Callable[[], None],
    ) -> None:
        tk = self._tk
        row = tk.Frame(parent, bg=THEME["bg_surface"])
        row.pack(fill="x", pady=(0, 10))

        tk.Label(
            row,
            text=label_text,
            font=("Segoe UI", 9, "bold"),
            fg=THEME["text_secondary"],
            bg=THEME["bg_surface"],
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        entry_row = tk.Frame(row, bg=THEME["bg_surface"])
        entry_row.pack(fill="x")

        entry = tk.Entry(
            entry_row,
            textvariable=var,
            font=("Segoe UI", 10),
            fg=THEME["text_primary"],
            bg=THEME["input_bg"],
            insertbackground=THEME["accent"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            highlightcolor=THEME["accent"],
        )
        entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 10))

        tk.Button(
            entry_row,
            text="Browse...",
            command=browse_cmd,
            font=("Segoe UI", 9),
            fg=THEME["text_primary"],
            bg=THEME["bg_primary"],
            activebackground=THEME["border"],
            activeforeground=THEME["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=14,
            pady=5,
            cursor="hand2",
        ).pack(side="right")

    def _browse_input(self) -> None:
        selected = self._filedialog.askdirectory(title="Select Source Folder Containing .pub Files")
        if selected:
            self.input_var.set(selected)
            if not self.output_var.get().strip():
                self.output_var.set(str(Path(selected).parent / f"{Path(selected).name}-migrated"))

    def _browse_output(self) -> None:
        selected = self._filedialog.askdirectory(title="Select Destination Output Folder")
        if selected:
            self.output_var.set(selected)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _refresh_license_ui(self) -> None:
        try:
            claims = self.gate.get_claims()
        except LicenseError as exc:
            self._append_log(f"[LICENSE] Stored license rejected ({exc.code}): {exc.message}")
            self.gate.clear_stored_license()
            claims = self.gate.get_claims()

        self.license_banner_label.configure(text=build_license_banner_text(claims))
        if claims.algorithm in {"msix-store", "windows-store-context"}:
            self.badge_label.configure(text="MICROSOFT STORE · FULL", fg=THEME["accent"])
        elif claims.is_licensed:
            self.badge_label.configure(text=f"LICENSED · {claims.tier_label.upper()}", fg=THEME["accent"])
            self.license_btn.configure(text="Manage License")
        else:
            self.badge_label.configure(text=f"FREE TRIAL ({TRIAL_MAX_FILES} PDFs)", fg=THEME["warning"])
            self.license_btn.configure(text="Activate License")
            if self.format_var.get() not in claims.allowed_formats:
                self.format_var.set("pdf")

        for fmt_key, rb in self.format_buttons.items():
            rb.configure(state="normal" if claims.can_convert_format(fmt_key) else "disabled")

    def _check_engine_async(self) -> None:
        if not isinstance(self.engine, LibreOfficeEngine):
            self.engine_status_label.configure(text=f"Engine: {self.engine.name}", fg=THEME["accent"])
            return

        def _worker() -> None:
            available, detail = self.engine.check_available()
            text = (
                "Engine: LibreOffice (Full DTP Layout)"
                if available
                else "Engine: Built-in Offline Extractor (Install LibreOffice for full DTP layout fidelity)"
            )
            color = THEME["accent"]

            def _apply() -> None:
                try:
                    self.engine_status_label.configure(text=text, fg=color)
                    self._append_log(f"[ENGINE] {detail}")
                except Exception:
                    pass

            try:
                self.root.after(0, _apply)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _open_license_dialog(self) -> None:
        tk = self._tk
        dialog = tk.Toplevel(self.root)
        dialog.title("Offline License Activation — VergeDocs Publisher Rescue")
        dialog.geometry("540x290")
        dialog.configure(bg=THEME["bg_primary"])
        dialog.transient(self.root)
        dialog.grab_set()

        frame = tk.Frame(dialog, bg=THEME["bg_primary"], padx=22, pady=20)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text="Activate Offline Ed25519 License",
            font=("Segoe UI", 13, "bold"),
            fg=THEME["text_primary"],
            bg=THEME["bg_primary"],
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            frame,
            text="Paste your vd_pub_v1 license key below. Verification is 100% offline with zero phone-home.",
            font=("Segoe UI", 9),
            fg=THEME["text_secondary"],
            bg=THEME["bg_primary"],
            wraplength=490,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(4, 12))

        key_box = tk.Text(
            frame,
            height=4,
            bg=THEME["input_bg"],
            fg=THEME["text_primary"],
            insertbackground=THEME["accent"],
            font=("Consolas", 9),
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=8,
            pady=8,
            wrap="char",
        )
        key_box.pack(fill="x", pady=(0, 14))

        btn_row = tk.Frame(frame, bg=THEME["bg_primary"])
        btn_row.pack(fill="x")

        def _activate() -> None:
            token = key_box.get("1.0", "end").strip()
            if not token:
                self._messagebox.showwarning("Missing Key", "Please paste a vd_pub_v1 license key.", parent=dialog)
                return
            try:
                claims = self.gate.activate_token(token, persist=True)
            except LicenseError as exc:
                self._messagebox.showerror("Invalid License Key", f"{exc.message} ({exc.code})", parent=dialog)
                return
            self._refresh_license_ui()
            self._append_log(f"[LICENSE] Activated {claims.tier_label} license for {claims.holder}.")
            self._messagebox.showinfo(
                "License Activated",
                f"Offline {claims.tier_label} license verified for {claims.holder}.",
                parent=dialog,
            )
            dialog.destroy()

        tk.Button(
            btn_row,
            text="Verify & Activate",
            command=_activate,
            font=("Segoe UI", 10, "bold"),
            fg=THEME["accent_text"],
            bg=THEME["accent"],
            relief="flat",
            padx=16,
            pady=7,
            cursor="hand2",
        ).pack(side="left")

        tk.Button(
            btn_row,
            text="Close",
            command=dialog.destroy,
            font=("Segoe UI", 10),
            fg=THEME["text_secondary"],
            bg=THEME["bg_surface"],
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
        ).pack(side="right")

    def _start_conversion(self) -> None:
        src = self.input_var.get().strip()
        dst = self.output_var.get().strip()
        src_path = Path(src) if src else None
        if not src_path or (not src_path.is_dir() and not src_path.is_file()):
            self._messagebox.showwarning(
                "Source Required",
                "Select an existing .pub file or folder containing .pub files.",
            )
            return
        if not dst:
            self._messagebox.showwarning("Output Folder Required", "Select a destination output folder.")
            return

        fmt = self.format_var.get().strip().lower()
        dry_run = bool(self.dry_run_var.get())

        self._cancel_event.clear()
        self.convert_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.open_output_btn.configure(state="disabled")
        self.progress.configure(value=0)
        self.status_var.set("Scanning folder for .pub files...")
        self._append_log(f"--- Starting {'DRY RUN ' if dry_run else ''}batch: {src} -> {dst} ({fmt.upper()}) ---")

        def _on_progress(item: ConversionItemResult, done: int, total: int) -> None:
            pct = int((done / total) * 100) if total > 0 else 100
            line = (
                f"[{done}/{total}] {item.status.upper():<19} {item.source_relative_path} "
                f"-> {item.target_format.upper()} ({item.duration_ms} ms) {item.message}"
            )

            def _ui_step() -> None:
                try:
                    self.progress.configure(value=pct)
                    self.status_var.set(f"Processing {done} of {total}...")
                    self._append_log(line)
                except Exception:
                    pass

            try:
                self.root.after(0, _ui_step)
            except RuntimeError:
                pass

        def _worker() -> None:
            try:
                result = convert_folder(
                    src,
                    dst,
                    formats=(fmt,),
                    license_gate=self.gate,
                    engine=self.engine,
                    dry_run=dry_run,
                    on_progress=_on_progress,
                    cancel_event=self._cancel_event,
                )
                try:
                    self.root.after(0, lambda r=result: self._finish_conversion(r))
                except RuntimeError:
                    pass
            except LicenseError as exc:
                msg = f"License required: {exc.message}"
                try:
                    self.root.after(0, lambda m=msg: self._handle_worker_error(m))
                except RuntimeError:
                    pass
            except Exception as exc:
                msg = f"Conversion error: {exc}"
                try:
                    self.root.after(0, lambda m=msg: self._handle_worker_error(m))
                except RuntimeError:
                    pass

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def _cancel_conversion(self) -> None:
        self._cancel_event.set()
        self.status_var.set("Cancelling after current file...")
        self._append_log("[INFO] Cancellation requested...")

    def _finish_conversion(self, result: BatchConversionResult) -> None:
        self.convert_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.progress.configure(value=100)
        self._last_batch_result = result
        self._last_output_dir = result.output_dir
        if result.output_dir.exists():
            self.open_output_btn.configure(state="normal")

        summary = (
            f"Done · Discovered: {result.discovered_files} | "
            f"Converted: {result.converted_count} | "
            f"Corrupt Skipped: {result.skipped_corrupt_count} | "
            f"Trial Capped: {result.skipped_trial_limit_count} | "
            f"Failed: {result.failed_count}"
        )
        if result.cancelled:
            summary = "Cancelled · " + summary
        self.status_var.set(summary)
        self._append_log(summary)
        if result.report_path:
            self._append_log(f"Audit report saved: {result.report_path}")

    def _generate_audit_report(self, *, open_in_browser: bool = True) -> Path | None:
        """Scan the selected input folder and write the HTML Oct 2026 EOL Migration Audit Report."""
        src = self.input_var.get().strip()
        src_path = Path(src) if src else None
        if not src_path or (not src_path.is_dir() and not src_path.is_file()):
            self._messagebox.showwarning(
                "Source Required",
                "Select an existing .pub file or folder before generating an EOL Audit Report.",
            )
            return None

        scan_dir = src_path if src_path.is_dir() else src_path.parent
        dst_raw = self.output_var.get().strip()
        dest_dir = Path(dst_raw) if dst_raw else scan_dir
        target_html = dest_dir / DEFAULT_AUDIT_FILENAME

        matching_batch: BatchConversionResult | None = None
        last_batch = getattr(self, "_last_batch_result", None)
        if last_batch is not None and last_batch.input_dir.resolve() == scan_dir.resolve():
            matching_batch = last_batch

        try:
            summary = build_migration_audit(scan_dir, batch_result=matching_batch)
            report_path = write_audit_report(target_html, summary)
        except Exception as exc:
            msg = f"EOL Audit Report error: {exc}"
            self.status_var.set(msg)
            self._append_log(f"[ERROR] {msg}")
            self._messagebox.showerror("VergeDocs Publisher Rescue", msg)
            return None

        self._last_audit_path = report_path
        self._last_output_dir = report_path.parent
        if report_path.parent.exists():
            self.open_output_btn.configure(state="normal")

        status_line = (
            f"EOL Audit Report saved · {summary.total_files} .pub file(s) | "
            f"{summary.total_pages} pages | {summary.total_embedded_media} media | "
            f"{len(summary.missing_font_fallbacks)} font fallback(s)"
        )
        self.status_var.set(status_line)
        self._append_log(f"[AUDIT] {status_line}")
        self._append_log(f"[AUDIT] HTML report: {report_path}")

        if open_in_browser:
            try:
                webbrowser.open(report_path.resolve().as_uri())
            except Exception:
                pass

        return report_path

    def _handle_worker_error(self, message: str) -> None:
        self.convert_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set(message)
        self._append_log(f"[ERROR] {message}")
        self._messagebox.showerror("VergeDocs Publisher Rescue", message)

    def _open_last_output(self) -> None:
        if self._last_output_dir:
            _open_folder_in_explorer(self._last_output_dir)


def launch_gui(
    *,
    engine: ConversionEngine | None = None,
    public_key: bytes | str | None = None,
    initial_path: str | Path | None = None,
) -> None:
    """Launch the VergeDocs Publisher Rescue Tkinter desktop application."""
    import tkinter as tk

    root = tk.Tk()
    gate = LicenseGate(public_key=public_key, use_stored_license=True)
    PublisherRescueApp(root, license_gate=gate, engine=engine, initial_path=initial_path)

    auto_exit_ms_raw = os.environ.get("VERGEDOCS_AUTO_EXIT_MS", "").strip()
    if auto_exit_ms_raw.isdigit() and int(auto_exit_ms_raw) > 0:
        root.after(int(auto_exit_ms_raw), root.destroy)

    root.mainloop()


if __name__ == "__main__":
    launch_gui()
