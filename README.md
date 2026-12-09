# `famsec` — Fragment Attributed Molecular System Energy Change

Standalone Python package, CLI, and PySide6 desktop application for **FAMSEC** (*Fragment Attributed Molecular System Energy Change*) and **REP-FAMSEC** analysis based on Interacting Quantum Atoms (IQA) / Quantum Chemical Topology (QCT), developed for Prof. Ignacy Cukrowski's group (University of Pretoria).

## References
1. Cukrowski, I., *Comput. Theor. Chem.* **2015**, *1066*, 62–75 (+ SI).
2. Mitoraj, M. P.; Michalak, A.; Cukrowski, I. et al., *ChemPhysChem* **2020**, *21*, 494–502 (+ SI).
3. Cukrowski, I., *WIREs Comput. Mol. Sci.* **2022**, *12*(3), e1579.

## Quickstart

### Option A — Standalone App (No Python Required)
- **Windows:** Download **`FAMSEC.exe`** from the [Releases page](https://github.com/math12345678/famsec/releases/latest) and double-click to launch.
  *(If Windows SmartScreen prompts on first launch, click **More info → Run anyway**.)*
- **macOS:** Download **`FAMSEC-macOS.dmg`** from the [Releases page](https://github.com/math12345678/famsec/releases/latest), open the `.dmg`, and drag **FAMSEC** into **Applications**.
  *(On first launch for an unsigned app, right-click **FAMSEC** → **Open**.)*

### Option B — Windows from Source (`C:\famsec`)
1. Install Python 3.11+ from https://www.python.org/downloads/ (check **"Add Python to PATH"**).
2. Extract the repository to `C:\famsec` and double-click **`install_and_run_windows.bat`**, **or** open Command Prompt:
   ```cmd
   cd C:\famsec
   python -m venv .venv
   .venv\Scripts\activate
   pip install ".[gui]"
   famsec-gui
   ```

### Option C — macOS / Linux from Source
```bash
cd famsec
python3 -m venv .venv && source .venv/bin/activate
pip install ".[gui,dev]"
famsec-gui
```

*(With `uv`: `uv venv && uv pip install ".[gui,dev]"`.)*

## Formula-Driven Excel Workbooks (`Classic`, `REP`, `Full`)

Every derived cell in generated `.xlsx` workbooks contains a **live Excel formula** referencing `$A$1` (`627.5095`) and the raw Hartree cells in `SUM(a.u.)`, matching Prof. Cukrowski's exact row/column coordinates (verified with **0 discrepancies** against Trimethylene Glycol and Water Hexamer reference workbooks).

```bash
# Classic FAMSEC workbook (exact Cukrowski layout: Molecular Systems, SUM(a.u.), SUM(kcal),
# Change in E-terms, 2-atom Fragments, 3-atom Fragments + ascending-sorted live blocks)
famsec excel rms.sum mms.sum --mode classic --output classic.xlsx

# Full FAMSEC (Classic + REP in one workbook) with 6x stacked monomer RMS
famsec excel 1H2O.sum:6 hexamer.sum --mode full --xc-threshold 80 --output hexamer_full.xlsx

# Include user-specified custom fragments and a separate 4-atom fragment workbook
famsec excel rms.sum mms.sum --mode full --custom O1,H2,C3 --higher-order 4 --higher-order-out 4atom.xlsx --output full.xlsx

# Cell-by-cell audit against a reference workbook (values + live formulas)
famsec verify-xlsx reference.xlsx generated.xlsx --check-formulas --diff-out diff.xlsx
```

## CLI Usage

```bash
# Validate alignment, QTAIM Lagrangian QC, and IQA matrix completeness
famsec validate ref.sum fin.sum

# Analyze any n-atom fragment G (auto-selects Full Matrix Eq. 7 or Fast Eq. 11/12)
famsec analyze ref.sum fin.sum --fragment O1,H2 --unit kcal/mol --output frag.csv --plot frag.png

# Bi-directional check (fin -> ref)
famsec analyze ref.sum fin.sum --fragment O1,H2 --swap

# Exhaustive combinatorial scan over all unique pairs C(N,2) or triples C(N,3)
famsec scan ref.sum fin.sum --size 2 --top 10 --output pairs.xlsx --plot top.png --heatmap heatmap.png

# Multi-sheet summary report (Pairs, Triples, 80XC classification, Atom Friendliness)
famsec report ref.sum fin.sum --output report.xlsx
```

## Desktop GUI

```bash
famsec-gui
```

- **6 Native Qt Tabs:** Fragment Analysis (with atom filter & Select All/Clear), Combinatorial Scanner, Pairwise ΔE_int Heatmap (with outlier clipping & live hover readout), 80XC Interactions, Pathway (REP-FAMSEC), and Atom Friendliness / QTAIM QC.
- **Formula Excel Generator Dialog:** Select `Classic`, `REP`, or `Full` mode, add multiple RMS `.sum` files with repeat multipliers (`× 6`), attach RMS/MMS molecular graph PNGs, specify custom fragments, and optionally export separate `k = 4, 5, 6` workbooks.

## Standalone Executable (PyInstaller)

```bash
pip install pyinstaller
pyinstaller packaging/famsec.spec
```

## Architecture
- `famsec.units` — Exact unit conversions (`HARTREE_TO_KCAL = 627.5095`, `HARTREE_TO_KJ = 2625.4996`).
- `famsec.models` — Typed `AtomIQA` (full QTAIM + IQA components), `MoleculeIQA`, `FragmentResult`, `DiagnosticReport`, `ScanResult`.
- `famsec.core` — Pure NumPy engine (`FAMSECEngine`, vectorized `FAMSECScanner`, `classify_interactions`, `partition_molecules`, `stack_reference_systems`, `analyze_pathway`).
- `famsec.io` — AIMAll 17.x–19.x `.sum` (full atomic/diatomic IQA + `(Bonded)` density bridges) and `*_atomicfiles/*.int` parser, plus JSON/CSV loaders.
- `famsec.export` — Formula-driven Excel generator (`formula_workbook.py`), cell-by-cell verifier (`verify.py`), multi-sheet summary workbook, CSV/JSON/Markdown exporters.
- `famsec.viz` — Publication-grade Matplotlib diverging bar charts, symmetric heatmaps, 80XC breakdowns, and pathway profiles.
- `famsec.gui` — Native PySide6 desktop frontend calling `famsec.core` and `famsec.export` directly.

## Running Tests & Linter

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
.venv/bin/ruff check src tests
```
