"""FAMSEC Lite: zero-Qt (tkinter) Formula-Driven Excel Generator.

A deliberately minimal companion to the PySide6 desktop app. It loads **no**
Qt6 / shiboken6 / OpenGL / Direct3D / matplotlib DLLs, only the Python
runtime, Tcl/Tk (GDI), NumPy, pandas, pydantic, and openpyxl. It therefore
starts on locked-down Windows 11 machines (HVCI, WDAC, legacy GPU drivers) even
if Qt6 cannot.

It drives exactly the same :func:`famsec.export.formula_workbook.generate_formula_workbook`
and :func:`generate_higher_order_fragment_workbook` code as the Qt dialog, so the
generated workbooks have identical cell coordinates and live formulas:

* FAMSEC option: Full (Classic + REP), Classical, or REP-FAMSEC
* Main Molecular System (MMS) + any number of RMS files with repeat counts (× N)
* Upper limit on exchange-correlation for a covalent bond (default -80 kcal/mol)
* Optional custom fragments (``O1,H2,C6; H2,O12``)
* Optional separate k = 4 / 5 / 6-atom fragment workbook

Run ``FAMSEC_Lite.exe --smoke-test`` to generate all modes from a built-in demo
system and verify them without user interaction.
"""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from famsec import __version__
from famsec.gui.startup import (
    LITE_STARTUP_LOG_NAME,
    StartupLog,
    adopt_or_open_log,
    loaded_native_modules,
    preload_bundled_msvc_runtime,
    set_active_log,
    show_native_error,
    write_crash_log,
)

if TYPE_CHECKING:  # pragma: no cover
    from famsec.models import MoleculeIQA

APP_TITLE = "FAMSEC Lite — Formula-Driven Excel Generator"
LiteMode = Literal["full", "classic", "rep"]
MODE_CHOICES: tuple[tuple[str, LiteMode], ...] = (
    ("Full FAMSEC (Classic + REP)", "full"),
    ("Classical FAMSEC", "classic"),
    ("REP-FAMSEC", "rep"),
)
EXTRA_K_CHOICES: tuple[tuple[str, int | None], ...] = (
    ("None", None),
    ("4-atom", 4),
    ("5-atom", 5),
    ("6-atom", 6),
)
# Native libraries that must never be loaded by FAMSEC Lite.
FORBIDDEN_NATIVE_MARKERS: tuple[str, ...] = (
    "qt6",
    "shiboken6",
    "pyside6",
    "opengl32sw",
    "qwindows",
)


@dataclass(frozen=True)
class RefEntry:
    """One Reference Molecular System file and its repeat count."""

    path: Path
    name: str
    count: int = 1


def parse_custom_fragments(text: str) -> list[list[str]] | None:
    """Parse ``"O1,H2,C6; H2,O12"`` into ``[["O1", "H2", "C6"], ["H2", "O12"]]``."""
    raw = text.strip()
    if not raw:
        return None
    groups = [
        [tok.strip() for tok in grp.split(",") if tok.strip()]
        for grp in raw.split(";")
        if grp.strip()
    ]
    return groups or None


def output_paths(
    out_dir: Path,
    mms_name: str,
    ref_names: Sequence[str],
    mode: LiteMode,
    xc_value: float,
    extra_k: int | None,
) -> tuple[Path, Path | None]:
    """File names identical to the Qt ``WorkbookGeneratorDialog``."""
    xc_abs = abs(xc_value)
    ref_tag = ref_names[0] if len(ref_names) == 1 else "MultiRMS"
    main = out_dir / f"{mms_name}_vs_{ref_tag}_{mode}-FAMSEC-{int(xc_abs)}XC.xlsx"
    k_path = (
        out_dir / f"{mms_name}_vs_{ref_tag}_{extra_k}-atom-FAMSEC.xlsx" if extra_k else None
    )
    return main, k_path


def generate_from_molecules(
    mms_mol: MoleculeIQA,
    mms_name: str,
    refs: Sequence[tuple[MoleculeIQA, int, str]],
    out_dir: Path,
    *,
    mode: LiteMode = "full",
    xc_value: float = -80.0,
    custom_fragments: Sequence[Sequence[str]] | None = None,
    extra_k: int | None = None,
) -> list[Path]:
    """Generate the live-formula workbook (and optional k-atom workbook)."""
    from famsec.export.formula_workbook import (
        generate_formula_workbook,
        generate_higher_order_fragment_workbook,
    )

    if not refs:
        raise ValueError("Add at least one Reference Molecular System (RMS).")
    out_dir.mkdir(parents=True, exist_ok=True)
    xc_abs = abs(xc_value)
    main_path, k_path = output_paths(
        out_dir, mms_name, [name for _, _, name in refs], mode, xc_value, extra_k
    )
    ref_entries = [(mol, cnt) for mol, cnt, _ in refs]
    saved = [
        generate_formula_workbook(
            ref_entries,
            mms_mol,
            main_path,
            mode=mode,
            xc_threshold_kcal=xc_abs,
            custom_fragments=custom_fragments,
        )
    ]
    if extra_k is not None and k_path is not None:
        saved.append(
            generate_higher_order_fragment_workbook(
                ref_entries, mms_mol, extra_k, k_path, xc_threshold_kcal=xc_abs
            )
        )
    return saved


def generate_from_files(
    mms_path: Path,
    mms_name: str,
    refs: Sequence[RefEntry],
    out_dir: Path | None,
    *,
    mode: LiteMode = "full",
    xc_value: float = -80.0,
    custom_text: str = "",
    extra_k: int | None = None,
) -> list[Path]:
    """Load AIMAll ``.sum`` / JSON inputs and generate workbooks (used by the Tk UI)."""
    from famsec.io.base import load_molecule

    name = mms_name.strip() or mms_path.stem
    mms_mol = load_molecule(mms_path, name=name)
    loaded = [(load_molecule(r.path, name=r.name), r.count, r.name) for r in refs]
    return generate_from_molecules(
        mms_mol,
        name,
        loaded,
        out_dir or mms_path.parent,
        mode=mode,
        xc_value=xc_value,
        custom_fragments=parse_custom_fragments(custom_text),
        extra_k=extra_k,
    )


def forbidden_native_modules() -> list[str]:
    """Return any loaded Qt6/shiboken6/OpenGL DLLs (must be empty for FAMSEC Lite)."""
    hits = [
        path
        for path in loaded_native_modules()
        if any(marker in Path(path).name.lower() for marker in FORBIDDEN_NATIVE_MARKERS)
    ]
    hits.extend(m for m in sys.modules if m.split(".")[0] in {"PySide6", "shiboken6"})
    return hits


def run_smoke_test(out_dir: Path | None = None, log: StartupLog | None = None) -> list[Path]:
    """Generate Classic / REP / Full + 4-atom workbooks from the demo system and verify."""
    import openpyxl

    from famsec.demo import build_demo_states

    target = out_dir or Path(tempfile.mkdtemp(prefix="famsec_lite_smoke_"))
    ref, fin = build_demo_states()
    saved: list[Path] = []
    for _label, mode in MODE_CHOICES:
        saved += generate_from_molecules(
            fin,
            "DemoMMS",
            [(ref, 1, "DemoRMS")],
            target,
            mode=mode,
            custom_fragments=[["O1", "H5"]],
            extra_k=4 if mode == "full" else None,
        )
    for path in saved:
        wb = openpyxl.load_workbook(path)
        n_formulas = sum(
            1
            for ws in wb.worksheets
            for row in ws.iter_rows()
            for cell in row
            if isinstance(cell.value, str) and cell.value.startswith("=")
        )
        if n_formulas == 0:
            raise RuntimeError(f"No live formulas found in {path}")
        if log is not None:
            log.write(f"      verified {path.name}: {len(wb.sheetnames)} sheets, "
                      f"{n_formulas} formulas")
    leaked = forbidden_native_modules()
    if leaked:
        raise RuntimeError(f"FAMSEC Lite loaded forbidden Qt/OpenGL modules: {leaked}")
    return saved


# --------------------------------------------------------------------------------------
# Tk user interface
# --------------------------------------------------------------------------------------


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass


def build_app() -> Any:
    """Create (but do not run) the Tk window. Imported lazily so tests can skip Tk."""
    import queue
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    class FAMSECLiteApp(tk.Tk):
        def __init__(self) -> None:
            super().__init__()
            self.title(f"{APP_TITLE}  (v{__version__})")
            self.minsize(600, 520)
            self._mms_path: Path | None = None
            self._refs: list[RefEntry] = []
            self._results: queue.Queue[tuple[str, object]] = queue.Queue()

            pad: dict[str, Any] = {"padx": 8, "pady": 4}
            root = ttk.Frame(self, padding=8)
            root.pack(fill="both", expand=True)
            root.columnconfigure(0, weight=1)

            mode_row = ttk.Frame(root)
            mode_row.grid(row=0, column=0, sticky="ew", **pad)
            ttk.Label(mode_row, text="FAMSEC Option:").pack(side="left")
            self.mode_var = tk.StringVar(value=MODE_CHOICES[0][0])
            ttk.Combobox(
                mode_row,
                textvariable=self.mode_var,
                values=[label for label, _ in MODE_CHOICES],
                state="readonly",
            ).pack(side="left", fill="x", expand=True, padx=(6, 0))

            mms_box = ttk.LabelFrame(root, text="Main Molecular System (MMS)", padding=6)
            mms_box.grid(row=1, column=0, sticky="ew", **pad)
            ttk.Label(mms_box, text="Main:").pack(side="left")
            self.mms_name_var = tk.StringVar()
            ttk.Entry(mms_box, textvariable=self.mms_name_var).pack(
                side="left", fill="x", expand=True, padx=6
            )
            ttk.Button(mms_box, text="Open .sum...", command=self._pick_mms).pack(side="left")
            self.mms_file_label = ttk.Label(root, text="No Main file selected", foreground="gray")
            self.mms_file_label.grid(row=2, column=0, sticky="w", padx=16)

            ref_box = ttk.LabelFrame(
                root, text="Reference Molecular Systems (RMS-1, RMS-2, ...)", padding=6
            )
            ref_box.grid(row=3, column=0, sticky="nsew", **pad)
            root.rowconfigure(3, weight=1)
            add_row = ttk.Frame(ref_box)
            add_row.pack(fill="x")
            ttk.Label(add_row, text="Ref:").pack(side="left")
            self.ref_name_var = tk.StringVar()
            ttk.Entry(add_row, textvariable=self.ref_name_var).pack(
                side="left", fill="x", expand=True, padx=6
            )
            ttk.Label(add_row, text="×").pack(side="left")
            self.ref_count_var = tk.IntVar(value=1)
            ttk.Spinbox(
                add_row, from_=1, to=50, width=4, textvariable=self.ref_count_var
            ).pack(side="left", padx=(2, 6))
            ttk.Button(add_row, text="Add .sum...", command=self._add_ref).pack(side="left")
            self.ref_list = tk.Listbox(ref_box, height=6)
            self.ref_list.pack(fill="both", expand=True, pady=4)
            ref_btns = ttk.Frame(ref_box)
            ref_btns.pack(fill="x")
            ttk.Button(ref_btns, text="Clear", command=self._clear_refs).pack(side="right")
            ttk.Button(ref_btns, text="Delete", command=self._delete_ref).pack(
                side="right", padx=6
            )

            out_row = ttk.Frame(root)
            out_row.grid(row=4, column=0, sticky="ew", **pad)
            ttk.Label(out_row, text="Output:").pack(side="left")
            self.out_dir_var = tk.StringVar()
            ttk.Entry(out_row, textvariable=self.out_dir_var).pack(
                side="left", fill="x", expand=True, padx=6
            )
            ttk.Button(out_row, text="Set Output Dir...", command=self._pick_out_dir).pack(
                side="left"
            )

            xc_row = ttk.Frame(root)
            xc_row.grid(row=5, column=0, sticky="ew", **pad)
            ttk.Label(
                xc_row, text="Upper limit on Exchange Correlation for Covalent Bond (kcal/mol):"
            ).pack(side="left")
            self.xc_var = tk.DoubleVar(value=-80.0)
            ttk.Spinbox(
                xc_row, from_=-500.0, to=-1.0, increment=1.0, width=8, textvariable=self.xc_var
            ).pack(side="left", padx=6)

            extra_row = ttk.Frame(root)
            extra_row.grid(row=6, column=0, sticky="ew", **pad)
            ttk.Label(extra_row, text="Custom fragments:").pack(side="left")
            self.custom_var = tk.StringVar()
            ttk.Entry(extra_row, textvariable=self.custom_var).pack(
                side="left", fill="x", expand=True, padx=6
            )
            ttk.Label(extra_row, text="Separate file:").pack(side="left")
            self.extra_k_var = tk.StringVar(value=EXTRA_K_CHOICES[0][0])
            ttk.Combobox(
                extra_row,
                textvariable=self.extra_k_var,
                values=[label for label, _ in EXTRA_K_CHOICES],
                state="readonly",
                width=8,
            ).pack(side="left", padx=(6, 0))
            ttk.Label(
                root, text="Custom fragments example: O1,H2,C6; H2,O12", foreground="gray"
            ).grid(row=7, column=0, sticky="w", padx=16)

            act_row = ttk.Frame(root)
            act_row.grid(row=8, column=0, sticky="ew", **pad)
            self.status_var = tk.StringVar(value="Ready.")
            ttk.Label(act_row, textvariable=self.status_var).pack(side="left")
            ttk.Button(act_row, text="Close", command=self.destroy).pack(side="right")
            self.gen_btn = ttk.Button(act_row, text="Generate", command=self._generate)
            self.gen_btn.pack(side="right", padx=6)

        # -- callbacks ---------------------------------------------------------------
        def _pick_mms(self) -> None:
            chosen = filedialog.askopenfilename(
                parent=self,
                title="Select Main .sum / .json",
                filetypes=[("IQA Files", "*.sum *.json"), ("All Files", "*.*")],
            )
            if chosen:
                self._mms_path = Path(chosen)
                self.mms_file_label.configure(text=str(self._mms_path))
                if not self.mms_name_var.get().strip():
                    self.mms_name_var.set(self._mms_path.stem)

        def _add_ref(self) -> None:
            chosen = filedialog.askopenfilename(
                parent=self,
                title="Select Reference .sum / .json",
                filetypes=[("IQA Files", "*.sum *.json"), ("All Files", "*.*")],
            )
            if not chosen:
                return
            path = Path(chosen)
            name = self.ref_name_var.get().strip() or path.stem
            try:
                count = max(1, min(50, int(self.ref_count_var.get())))
            except (tk.TclError, ValueError):
                count = 1
            self._refs.append(RefEntry(path, name, count))
            self.ref_list.insert("end", f"{count} × {name}  ({path.name})")
            self.ref_name_var.set("")

        def _delete_ref(self) -> None:
            sel = self.ref_list.curselection()
            if sel:
                idx = int(sel[0])
                self._refs.pop(idx)
                self.ref_list.delete(idx)

        def _clear_refs(self) -> None:
            self._refs.clear()
            self.ref_list.delete(0, "end")

        def _pick_out_dir(self) -> None:
            chosen = filedialog.askdirectory(parent=self, title="Select Output Directory")
            if chosen:
                self.out_dir_var.set(chosen)

        def _generate(self) -> None:
            if self._mms_path is None or not self._refs:
                messagebox.showwarning(
                    "Missing Inputs", "Select a Main file and >= 1 Reference.", parent=self
                )
                return
            mode = dict(MODE_CHOICES)[self.mode_var.get()]
            extra_k = dict(EXTRA_K_CHOICES)[self.extra_k_var.get()]
            try:
                xc_value = float(self.xc_var.get())
            except (tk.TclError, ValueError):
                messagebox.showerror("Invalid XC limit", "Enter a number, e.g. -80.", parent=self)
                return
            out_text = self.out_dir_var.get().strip()
            kwargs: dict[str, Any] = {
                "mms_path": self._mms_path,
                "mms_name": self.mms_name_var.get(),
                "refs": list(self._refs),
                "out_dir": Path(out_text) if out_text else None,
                "mode": mode,
                "xc_value": xc_value,
                "custom_text": self.custom_var.get(),
                "extra_k": extra_k,
            }
            self.gen_btn.state(["disabled"])
            self.status_var.set("Generating workbook(s)...")

            def _worker() -> None:
                try:
                    self._results.put(("ok", generate_from_files(**kwargs)))
                except Exception as exc:  # noqa: BLE001 - surfaced in dialog
                    self._results.put(("error", exc))

            threading.Thread(target=_worker, daemon=True).start()
            self.after(150, self._poll_result)

        def _poll_result(self) -> None:
            try:
                status, payload = self._results.get_nowait()
            except queue.Empty:
                self.after(150, self._poll_result)
                return
            self.gen_btn.state(["!disabled"])
            if status == "ok":
                paths = payload if isinstance(payload, list) else []
                self.status_var.set(f"Saved {len(paths)} workbook(s).")
                messagebox.showinfo(
                    "Generated",
                    "Saved live-formula workbook(s):\n\n" + "\n".join(str(p) for p in paths),
                    parent=self,
                )
            else:
                self.status_var.set("Generation failed.")
                messagebox.showerror("Generation Error", str(payload), parent=self)

    return FAMSECLiteApp()


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    log = adopt_or_open_log(LITE_STARTUP_LOG_NAME, "FAMSEC Lite", __version__)
    exit_code = 0
    try:
        with log.stage("1:stdlib"):
            preload_bundled_msvc_runtime(log)
        with log.stage("2:numpy"):
            import numpy  # noqa: F401
        with log.stage("3:pandas"):
            import pandas  # noqa: F401
        with log.stage("5:openpyxl"):
            import openpyxl  # noqa: F401
        with log.stage("5.5:famsec-core"):
            import famsec.export.formula_workbook  # noqa: F401
            import famsec.io.base  # noqa: F401

        if "--smoke-test" in args:
            with log.stage("S:smoke-generate-all-modes"):
                saved = run_smoke_test(log=log)
            print(f"FAMSEC Lite smoke test OK: {len(saved)} workbooks in {saved[0].parent}")
            if "--no-gui" not in args:
                with log.stage("T:tkinter"):
                    _enable_windows_dpi_awareness()
                    app = build_app()
                    app.update()
                    app.destroy()
            leaked = forbidden_native_modules()
            if leaked:
                raise RuntimeError(f"Forbidden Qt/OpenGL modules loaded: {leaked}")
            log.write("EXIT  smoke-test passed (zero Qt6/shiboken6/OpenGL DLLs loaded)")
            return 0

        with log.stage("T:tkinter"):
            _enable_windows_dpi_awareness()
            app = build_app()
        log.write("BEGIN event-loop")
        app.mainloop()
        log.write("EXIT  clean")
    except SystemExit as exc:
        exit_code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:
        tb_text = traceback.format_exc()
        log.write("EXCEPTION\n" + tb_text)
        crash = write_crash_log(tb_text, name="FAMSEC_Lite_crash.log")
        last = tb_text.strip().splitlines()[-1] if tb_text.strip() else "Unknown error"
        where = f"\n\nCrash log:\n{crash}" if crash else ""
        if "--smoke-test" in args:
            if sys.stderr is not None:
                sys.stderr.write(tb_text)
        else:
            show_native_error("FAMSEC Lite Error", f"{last}{where}")
        exit_code = 1
    finally:
        set_active_log(None)
        log.close()
    return exit_code


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    raise SystemExit(main())
