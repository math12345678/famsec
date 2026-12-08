"""Formula-driven Excel workbook generator matching Prof. Cukrowski's exact layout.

Every derived cell in the generated ``.xlsx`` contains a live Excel formula
referencing ``$A$1`` (``627.5095``) and the corresponding raw Hartree cells in
``SUM(a.u.)`` / ``SUM(kcal)`` / ``Change in E-terms`` at the exact row and column
coordinates used in Prof. Cukrowski's reference workbooks:

- ``Molecular Systems``: AIMAll version, RMS/MMS atom lists, unique/covalent/
  non-covalent/intra/inter pair counts, density bridges, and molecule partitions.
- ``SUM(a.u.)``, ``SUM(kcal)``, and ``Change in E-terms`` share identical row coordinates:
    * Row 29..28+N: QTAIM atomic properties (``Q(A)``, ``L(A)``, ``K_Scaled(A)``).
    * Row 37+N..36+2N: Additive IQA energies (``Eadd, T, Vne/2, Ven/2, Vee, Vnn/2, VeeC, VXC``).
    * Row 48+2N..47+3N: Self-atomic IQA energies (``Eself, T, Vne(A,A), Vee(A,A), VeeC, VXC``).
    * Row 56+3N..55+4N: Halved inter-atomic ``Eint(A,R)/2`` and all 7 components.
    * Row 64+4N..: Per-atom halved diatomic ``Eint(A,B)/2`` blocks (stride ``N + 5``).
    * Unique-pair TOTAL diatomic ``Eint(A,B)`` table (``N*(N-1)/2`` rows).
- ``2-atom Fragments`` and ``3-atom Fragments`` start at **Row 28** with exact
  Eq. 12 live formulas referencing ``'Change in E-terms'`` and side-by-side
  ascending-sorted live-formula blocks for all 6 metrics.
- ``Intramol_Interactions`` and ``Intermol_Interactions`` (for multi-molecule systems)
  start at **Row 29** with live references to ``SUM(kcal)`` and ``=SUM(...)`` totals.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations
from pathlib import Path
from typing import Literal

import numpy as np
import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from famsec.core.engine import FAMSECEngine
from famsec.core.scanner import FAMSECScanner
from famsec.core.systems import (
    ConstituentMolecule,
    MolecularSystemSummary,
    partition_molecules,
    stack_reference_systems,
)
from famsec.models import FragmentScanRecord, MissingInteractionDataError, MoleculeIQA
from famsec.units import HARTREE_TO_KCAL, EnergyUnit, from_hartree

WorkbookMode = Literal["classic", "rep", "full"]

_FMT_AU = "0.0000"
_FMT_KCAL = "0.00"
_HEADER_FILL = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
_SUBHEADER_FILL = PatternFill(start_color="EDF2F8", end_color="EDF2F8", fill_type="solid")
_BOLD = Font(bold=True)
_TITLE_FONT = Font(bold=True, size=11)


def _layout_rows(n: int) -> dict[str, int]:
    """Compute exact Cukrowski row coordinates for an ``n``-atom system."""
    r_qtaim = 29
    r_eadd = r_qtaim + n + 8          # 50 for N=13, 55 for N=18
    r_eself = r_eadd + n + 11         # 74 for N=13, 84 for N=18
    r_einter = r_eself + n + 8        # 95 for N=13, 110 for N=18
    r_pair_blocks = r_einter + n + 8  # 116 for N=13, 136 for N=18
    pair_stride = n + 5               # 18 for N=13, 23 for N=18
    r_unique = r_pair_blocks + n * pair_stride + 2  # 352 for N=13, 552 for N=18
    return {
        "qtaim": r_qtaim,
        "eadd": r_eadd,
        "eself": r_eself,
        "einter": r_einter,
        "pair_blocks": r_pair_blocks,
        "pair_stride": pair_stride,
        "unique": r_unique,
    }


def _pair_block_row(rows: dict[str, int], atom_i: int, atom_j: int) -> int:
    """Return the exact row of ordered pair ``(atom_i, atom_j)`` in the per-atom blocks."""
    offset = atom_j if atom_j < atom_i else atom_j - 1
    return rows["pair_blocks"] + atom_i * rows["pair_stride"] + offset


def _unique_pair_row_map(n: int, r_unique: int) -> dict[tuple[int, int], int]:
    """Map canonical ``(min(i, j), max(i, j))`` to its row in the unique-pairs table.

    Matches AIMAll/Cukrowski lower-triangular ordering:
    ``(1,0), (2,0), (2,1), (3,0), ...`` (i.e. ``H2-O1, C3-O1, C3-H2, ...``).
    """
    mapping: dict[tuple[int, int], int] = {}
    r = r_unique
    for i in range(1, n):
        for j in range(i):
            mapping[(j, i)] = r
            r += 1
    return mapping


def _set_col_widths(ws: Worksheet, min_width: float = 13.0) -> None:
    """Ensure every populated column is wide enough to avoid ``###`` overflow."""
    for col_cells in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells:
            val = cell.value
            if val is None:
                continue
            s = str(val)
            max_len = max(max_len, 12 if s.startswith("=") else min(len(s), 32))
        ws.column_dimensions[col_letter].width = max(min_width, max_len + 2.5)


def _setup_sheet_banner(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write Prof. Cukrowski's standard Row 1–4 header, ``$A$1`` constant, and optional images."""
    ws["A1"] = HARTREE_TO_KCAL
    ws["A1"].number_format = _FMT_AU
    ws["A1"].font = _BOLD
    ws["C1"] = "Name of RMS-1:"
    ws["C1"].font = _BOLD
    ws["E1"] = ref_name
    ws["J1"] = "Name of MMS:"
    ws["J1"].font = _BOLD
    ws["L1"] = mms_name

    ws["C4"] = "Insert reference structure of RMS-1 here"
    ws["J4"] = "Insert main molecular system structure here"

    if rms_image is not None and rms_image.is_file():
        img = XLImage(str(rms_image))
        img.width = min(img.width, 320)
        img.height = min(img.height, 260)
        ws.add_image(img, "C5")
    if mms_image is not None and mms_image.is_file():
        img = XLImage(str(mms_image))
        img.width = min(img.width, 320)
        img.height = min(img.height, 260)
        ws.add_image(img, "J5")


def _build_rms_atom_tags(
    expanded_refs: list[MoleculeIQA],
    xc_threshold_kcal: float,
) -> tuple[list[str], list[str]]:
    """Build Cukrowski-style ``'O1 -- R1#1'`` labels and ``'RMS-1'`` prefixes for stacked RMS."""
    tags: list[str] = []
    rms_prefixes: list[str] = []
    for r_idx, mol in enumerate(expanded_refs, start=1):
        part = partition_molecules(mol, xc_threshold_kcal=xc_threshold_kcal)
        for atom in mol.atoms:
            mol_id = part.atom_to_mol_id[atom.index]
            tags.append(f"{atom.label} -- R{r_idx}#{mol_id}")
            rms_prefixes.append(f"RMS-{r_idx}")
    return tags, rms_prefixes


def _val_or_zero(val: float | None) -> float:
    return 0.0 if val is None else float(val)


def _mat_val(mat: np.ndarray | None, i: int, j: int, scale: float = 1.0) -> float:
    if mat is None:
        return 0.0
    v = float(mat[i, j])
    return 0.0 if not np.isfinite(v) else v * scale


def _write_molecular_systems_sheet(
    ws: Worksheet,
    expanded_refs: list[MoleculeIQA],
    mms: MoleculeIQA,
    mms_part: MolecularSystemSummary,
    xc_threshold_kcal: float,
) -> None:
    """Write ``Molecular Systems`` matching Prof. Cukrowski's exact coordinates."""
    version = str(
        mms.metadata.get("aimall_version")
        or expanded_refs[0].metadata.get("aimall_version")
        or "AIMAll (parsed by famsec)"
    )
    ws["C2"] = version
    ws["C2"].font = _TITLE_FONT

    r = 4
    for r_idx, ref in enumerate(expanded_refs, start=1):
        part = partition_molecules(ref, xc_threshold_kcal=xc_threshold_kcal)
        ws.cell(r, 3, f"Reference Molecular System {r_idx} (RMS-{r_idx})").font = _TITLE_FONT
        src = Path(str(ref.metadata.get("source", f"{ref.name}.sum"))).name
        ws.cell(r, 10, src)
        r += 1

        ws.cell(r, 3, f"The name of RMS-{r_idx}: {ref.name}").font = _BOLD
        ws.cell(r, 7, "Number of atoms:").font = _BOLD
        ws.cell(r, 10, part.n_atoms)
        r_n_atoms = r
        r += 1

        ws.cell(r, 7, "Number of molecules:").font = _BOLD
        ws.cell(r, 10, part.n_molecules)
        r += 1

        for c_off, atom in enumerate(ref.atoms):
            ws.cell(r, 3 + c_off, atom.label)
        r += 1

        r_unique_pairs = r
        ws.cell(r, 3, "Number of unique atom-pairs:")
        ws.cell(r, 10, f"=(J{r_n_atoms} * (J{r_n_atoms} - 1)) / 2")
        r += 1

        r_cov_total = r
        ws.cell(r, 3, "Number of covalent bonds:")
        r += 1

        r_noncov_total = r
        ws.cell(r, 3, "Number of non-covalent interactions:")
        ws.cell(r, 10, f"=J{r_unique_pairs}-J{r_cov_total}")
        r += 1

        r_intra_noncov = r
        ws.cell(r, 3, "Number of non-covalent intra-molecular interactions:")
        r += 1

        ws.cell(r, 3, "Number of inter-molecular interactions:")
        ws.cell(r, 10, f"=J{r_noncov_total}-J{r_intra_noncov}")
        if part.n_density_bridges > 0:
            ws.cell(r, 12, "Density bridges (bonded):").font = _BOLD
            ws.cell(r, 14, part.n_density_bridges)
            ws.cell(r, 15, f"=N{r}-J{r_cov_total}")
        r += 2

        cov_cells: list[str] = []
        intra_nc_cells: list[str] = []
        for m in part.molecules:
            ws.cell(r, 3, f"Reference molecule {m.mol_id} (R{r_idx}#{m.mol_id})").font = _BOLD
            ws.cell(r, 7, "Number of atoms:").font = _BOLD
            ws.cell(r, 10, len(m.atom_indices))
            r_m_atoms = r
            r += 1

            for c_off, lbl in enumerate(m.atom_labels):
                ws.cell(r, 3 + c_off, lbl)
            r += 1

            r_m_pairs = r
            ws.cell(r, 3, f"Number of unique atom-pairs in R{r_idx}#{m.mol_id}:")
            ws.cell(r, 10, f"=(J{r_m_atoms} * (J{r_m_atoms} - 1)) / 2")
            r += 1

            r_m_cov = r
            ws.cell(r, 3, f"Number of covalent bonds in R{r_idx}#{m.mol_id}:")
            ws.cell(r, 10, m.n_covalent)
            cov_cells.append(f"J{r_m_cov}")
            r += 1

            r_m_intra_nc = r + 1
            r_m_inter = r + 2
            ws.cell(r, 3, f"Number of all R{r_idx}#{m.mol_id} non-covalent interactions:")
            ws.cell(r, 10, f"=J{r_m_intra_nc}+J{r_m_inter}")

            ws.cell(r_m_intra_nc, 3, "Number of non-covalent intra-molecular interactions:")
            ws.cell(r_m_intra_nc, 10, f"=J{r_m_pairs}-J{r_m_cov}")
            intra_nc_cells.append(f"J{r_m_intra_nc}")

            ws.cell(r_m_inter, 3, "Number of inter-molecular interactions:")
            ws.cell(r_m_inter, 10, f"=J{r_m_atoms}*(J{r_n_atoms}-J{r_m_atoms})")
            r = r_m_inter + 2

        ws.cell(r_cov_total, 10, f"=SUM({','.join(cov_cells)})")
        ws.cell(r_intra_noncov, 10, f"=SUM({','.join(intra_nc_cells)})")
        r += 1

    # Main Molecular System (MMS)
    ws.cell(r, 3, "Main Molecular System (MMS)").font = _TITLE_FONT
    mms_src = Path(str(mms.metadata.get("source", f"{mms.name}.sum"))).name
    ws.cell(r, 10, mms_src)
    r += 1

    ws.cell(r, 3, f"The name of MMS: {mms.name}").font = _BOLD
    ws.cell(r, 7, "Number of atoms:").font = _BOLD
    ws.cell(r, 10, mms_part.n_atoms)
    r_n_atoms = r
    r += 1

    ws.cell(r, 7, "Number of molecules:").font = _BOLD
    ws.cell(r, 10, mms_part.n_molecules)
    r += 1

    for c_off, atom in enumerate(mms.atoms):
        ws.cell(r, 3 + c_off, atom.label)
    r += 1

    r_unique_pairs = r
    ws.cell(r, 3, "Number of unique atom-pairs:")
    ws.cell(r, 10, f"=(J{r_n_atoms} * (J{r_n_atoms} - 1)) / 2")
    r += 1

    r_cov_total = r
    ws.cell(r, 3, "Number of covalent bonds:")
    r += 1

    r_noncov_total = r
    ws.cell(r, 3, "Number of non-covalent interactions:")
    ws.cell(r, 10, f"=J{r_unique_pairs}-J{r_cov_total}")
    r += 1

    r_intra_noncov = r
    ws.cell(r, 3, "Number of non-covalent intra-molecular interactions:")
    r += 1

    ws.cell(r, 3, "Number of inter-molecular interactions:")
    ws.cell(r, 10, f"=J{r_noncov_total}-J{r_intra_noncov}")
    if mms_part.n_density_bridges > 0:
        ws.cell(r, 12, "Density bridges (bonded):").font = _BOLD
        ws.cell(r, 14, mms_part.n_density_bridges)
        ws.cell(r, 15, f"=N{r}-J{r_cov_total}")
    r += 2

    cov_cells = []
    intra_nc_cells = []
    for m in mms_part.molecules:
        ws.cell(r, 3, f"Molecule {m.mol_id} of MMS (M#{m.mol_id})").font = _BOLD
        ws.cell(r, 7, "Number of atoms:").font = _BOLD
        ws.cell(r, 10, len(m.atom_indices))
        r_m_atoms = r
        r += 1

        for c_off, lbl in enumerate(m.atom_labels):
            ws.cell(r, 3 + c_off, lbl)
        r += 1

        r_m_pairs = r
        ws.cell(r, 3, f"Number of unique atom-pairs in M#{m.mol_id}:")
        ws.cell(r, 10, f"=(J{r_m_atoms} * (J{r_m_atoms} - 1)) / 2")
        r += 1

        r_m_cov = r
        ws.cell(r, 3, f"Number of covalent bonds in M#{m.mol_id}:")
        ws.cell(r, 10, m.n_covalent)
        cov_cells.append(f"J{r_m_cov}")
        r += 1

        r_m_intra_nc = r + 1
        r_m_inter = r + 2
        ws.cell(r, 3, f"Number of all M#{m.mol_id} non-covalent interactions:")
        ws.cell(r, 10, f"=J{r_m_intra_nc}+J{r_m_inter}")

        ws.cell(r_m_intra_nc, 3, "Number of non-covalent intra-molecular interactions:")
        ws.cell(r_m_intra_nc, 10, f"=J{r_m_pairs}-J{r_m_cov}")
        intra_nc_cells.append(f"J{r_m_intra_nc}")

        ws.cell(r_m_inter, 3, "Number of inter-molecular interactions:")
        ws.cell(r_m_inter, 10, f"=J{r_m_atoms}*(J{r_n_atoms}-J{r_m_atoms})")
        r = r_m_inter + 2

    ws.cell(r_cov_total, 10, f"=SUM({','.join(cov_cells)})")
    ws.cell(r_intra_noncov, 10, f"=SUM({','.join(intra_nc_cells)})")


def _write_sum_au_sheet(
    ws: Worksheet,
    ref: MoleculeIQA,
    mms: MoleculeIQA,
    rms_tags: list[str],
    rms_prefixes: list[str],
    mms_tags: list[str],
    rows: dict[str, int],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``SUM(a.u.)`` at Prof. Cukrowski's exact row/column coordinates."""
    _setup_sheet_banner(ws, ref.name, mms.name, rms_image=rms_image, mms_image=mms_image)
    n = mms.n_atoms

    # --- Block 1: Some QTAIM Atomic Properties (Row 29..28+N, Total at 29+N) ---
    r0 = rows["qtaim"]
    ws.cell(r0 - 4, 3, "Some QTAIM Atomic Properties").font = _TITLE_FONT
    ws.cell(r0 - 4, 15, "Some QTAIM Atomic Properties").font = _TITLE_FONT
    ws.cell(r0 - 3, 3, f"RMS-1: {ref.name}").font = _BOLD
    ws.cell(r0 - 3, 15, f"MMS: {mms.name}").font = _BOLD
    for col_base in (4, 16):
        ws.cell(r0 - 2, col_base, "(in e)")
        ws.cell(r0 - 2, col_base + 1, "(in a.u.)")
        ws.cell(r0 - 2, col_base + 2, "(in a.u.)")
    for col_base in (3, 15):
        for off, h in enumerate(["Atom A", "Q(A)", "L(A)", "K_Scaled(A)"]):
            c = ws.cell(r0 - 1, col_base + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL

    for i in range(n):
        r = r0 + i
        if i == 0 or rms_prefixes[i] != rms_prefixes[i - 1]:
            ws.cell(r, 2, rms_prefixes[i])
        ws.cell(r, 3, rms_tags[i])
        ws.cell(r, 4, _val_or_zero(ref.atoms[i].charge)).number_format = _FMT_AU
        ws.cell(r, 5, _val_or_zero(ref.atoms[i].lagrangian)).number_format = _FMT_AU
        ws.cell(r, 6, _val_or_zero(ref.atoms[i].k_scaled)).number_format = _FMT_AU
        ws.cell(r, 15, mms_tags[i])
        ws.cell(r, 16, _val_or_zero(mms.atoms[i].charge)).number_format = _FMT_AU
        ws.cell(r, 17, _val_or_zero(mms.atoms[i].lagrangian)).number_format = _FMT_AU
        ws.cell(r, 18, _val_or_zero(mms.atoms[i].k_scaled)).number_format = _FMT_AU

    r_tot = r0 + n
    for col_base in (3, 15):
        ws.cell(r_tot, col_base, "Total:").font = _BOLD
        for off in range(1, 4):
            cl = get_column_letter(col_base + off)
            c = ws.cell(r_tot, col_base + off, f"=SUM({cl}{r0}:{cl}{r_tot - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU

    # --- Block 2: Additive IQA Atomic Energies (Row r_eadd..r_eadd+N-1) ---
    r0 = rows["eadd"]
    title_eadd = "Total (additive) IQA Atomic Energies and their components"
    ws.cell(r0 - 3, 3, title_eadd).font = _TITLE_FONT
    ws.cell(r0 - 3, 15, title_eadd).font = _TITLE_FONT
    ws.cell(r0 - 2, 3, f"RMS-1: {ref.name}").font = _BOLD
    ws.cell(r0 - 2, 15, f"MMS: {mms.name}").font = _BOLD
    hdr_eadd = [
        "Atom A", "Eadd(A)", "T(A)", "Vne(A,R)/2", "Ven(A,R)/2",
        "Vee(A)", "Vnn(A,R)/2", "VeeC(A)", "VXC(A)",
    ]
    for col_base in (3, 15):
        for off, h in enumerate(hdr_eadd):
            c = ws.cell(r0 - 1, col_base + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL

    for i in range(n):
        r = r0 + i
        if i == 0 or rms_prefixes[i] != rms_prefixes[i - 1]:
            ws.cell(r, 2, rms_prefixes[i])
        for mol, col_base, tags in ((ref, 3, rms_tags), (mms, 15, mms_tags)):
            a = mol.atoms[i]
            ws.cell(r, col_base, tags[i])
            vals = [
                _val_or_zero(a.resolved_e_add),
                _val_or_zero(a.t),
                _val_or_zero(a.vne_mol_half),
                _val_or_zero(a.ven_mol_half),
                _val_or_zero(a.vee_add),
                _val_or_zero(a.vnn_mol_half),
                _val_or_zero(a.veec_add),
                _val_or_zero(a.veex_add),
            ]
            for off, v in enumerate(vals, start=1):
                ws.cell(r, col_base + off, v).number_format = _FMT_AU

    r_tot = r0 + n
    for col_base in (3, 15):
        ws.cell(r_tot, col_base, "Total:").font = _BOLD
        for off in range(1, 9):
            cl = get_column_letter(col_base + off)
            c = ws.cell(r_tot, col_base + off, f"=SUM({cl}{r0}:{cl}{r_tot - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU

    # Mol E check rows (r_tot + 2 .. r_tot + 4)
    r_mole = r_tot + 2
    for mol, col_lbl, col_val, col_unit, tot_col in (
        (ref, 3, 6, 7, "D"),
        (mms, 15, 18, 19, "P"),
    ):
        ws.cell(r_mole, col_lbl, "Mol E from sum file")
        mol_e = mol.metadata.get("molecular_energy_hartree")
        mol_e_val = (
            float(mol_e)
            if mol_e is not None
            else sum(_val_or_zero(a.resolved_e_add) for a in mol.atoms)
        )
        ws.cell(r_mole, col_val, mol_e_val).number_format = _FMT_AU
        ws.cell(r_mole, col_unit, "a.u.")

        ws.cell(r_mole + 1, col_lbl, "Sum of E_Add(A)")
        ws.cell(r_mole + 1, col_val, f"={tot_col}{r_tot}").number_format = _FMT_AU
        ws.cell(r_mole + 1, col_unit, "a.u.")

        val_cl = get_column_letter(col_val)
        ws.cell(r_mole + 2, col_lbl, "Difference")
        ws.cell(
            r_mole + 2, col_val, f"=({val_cl}{r_mole + 1}-{val_cl}{r_mole})*$A$1"
        ).number_format = _FMT_KCAL
        ws.cell(r_mole + 2, col_unit, "kcal/mol")

    # --- Block 3: Self-Atomic IQA Energies (Row r_eself..r_eself+N-1) ---
    r0 = rows["eself"]
    ws.cell(r0 - 3, 3, "IQA Self-atomic Energies and their components").font = _TITLE_FONT
    ws.cell(r0 - 3, 15, "IQA Self-atomic Energies and their components").font = _TITLE_FONT
    ws.cell(r0 - 2, 3, f"RMS-1: {ref.name}").font = _BOLD
    ws.cell(r0 - 2, 15, f"MMS: {mms.name}").font = _BOLD
    hdr_eself = ["Atom A", "Eself(A)", "T(A)", "Vne(A,A)", "Vee(A,A)", "VeeC(A)", "VXC(A)"]
    for col_base in (3, 15):
        for off, h in enumerate(hdr_eself):
            c = ws.cell(r0 - 1, col_base + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL

    for i in range(n):
        r = r0 + i
        if i == 0 or rms_prefixes[i] != rms_prefixes[i - 1]:
            ws.cell(r, 2, rms_prefixes[i])
        for mol, col_base, tags in ((ref, 3, rms_tags), (mms, 15, mms_tags)):
            a = mol.atoms[i]
            ws.cell(r, col_base, tags[i])
            vals = [
                float(a.e_self),
                _val_or_zero(a.t),
                _val_or_zero(a.v_ne),
                _val_or_zero(a.v_ee),
                _val_or_zero(a.veec_self),
                _val_or_zero(a.veex_self),
            ]
            for off, v in enumerate(vals, start=1):
                ws.cell(r, col_base + off, v).number_format = _FMT_AU

    r_tot = r0 + n
    for col_base in (3, 15):
        ws.cell(r_tot, col_base, "Total:").font = _BOLD
        for off in range(1, 7):
            cl = get_column_letter(col_base + off)
            c = ws.cell(r_tot, col_base + off, f"=SUM({cl}{r0}:{cl}{r_tot - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU

    # --- Block 4: Halved Eint(A,R)/2 (Row r_einter..r_einter+N-1) ---
    r0 = rows["einter"]
    title_einter = "IQA halved Eint(A,R) interaction energies and their components"
    ws.cell(r0 - 3, 3, title_einter).font = _TITLE_FONT
    ws.cell(r0 - 3, 15, title_einter).font = _TITLE_FONT
    ws.cell(r0 - 2, 3, f"RMS-1: {ref.name}").font = _BOLD
    ws.cell(r0 - 2, 15, f"MMS: {mms.name}").font = _BOLD
    hdr_einter = [
        "Atom A", "Eint(A,R)/2", "Vne(A,R)/2", "Ven(A,R)/2",
        "Vee(A,R)/2", "Vnn(A,R)/2", "VeeC(A,R)/2", "VXC(A,R)/2", "Vcl(A,R)/2",
    ]
    for col_base in (3, 15):
        for off, h in enumerate(hdr_einter):
            c = ws.cell(r0 - 1, col_base + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL

    for i in range(n):
        r = r0 + i
        if i == 0 or rms_prefixes[i] != rms_prefixes[i - 1]:
            ws.cell(r, 2, rms_prefixes[i])
        for mol, col_base, tags in ((ref, 3, rms_tags), (mms, 15, mms_tags)):
            a = mol.atoms[i]
            e_half = a.e_int_half_sum
            if e_half is None and a.e_add is not None:
                e_half = a.e_add - a.e_self
            ws.cell(r, col_base, tags[i])
            vals = [
                _val_or_zero(e_half),
                _val_or_zero(a.vne_inter_half),
                _val_or_zero(a.ven_inter_half),
                _val_or_zero(a.vee_inter_half),
                _val_or_zero(a.vnn_inter_half),
                _val_or_zero(a.veec_inter_half),
                _val_or_zero(a.veex_inter_half),
            ]
            for off, v in enumerate(vals, start=1):
                ws.cell(r, col_base + off, v).number_format = _FMT_AU
            e_cl = get_column_letter(col_base + 1)
            x_cl = get_column_letter(col_base + 7)
            ws.cell(r, col_base + 8, f"={e_cl}{r}-{x_cl}{r}").number_format = _FMT_AU

    r_tot = r0 + n
    for col_base in (3, 15):
        ws.cell(r_tot, col_base, "Total:").font = _BOLD
        for off in range(1, 9):
            cl = get_column_letter(col_base + off)
            c = ws.cell(r_tot, col_base + off, f"=SUM({cl}{r0}:{cl}{r_tot - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU

    # --- Block 5: Per-atom halved diatomic Eint(A,B)/2 blocks (stride N + 5) ---
    hdr_pair_half = [
        "Atom A", "Atom B", "Eint(A,R)/2", "Vne(A,R)/2", "Ven(A,R)/2",
        "Vee(A,R)/2", "Vnn(A,R)/2", "VeeC(A,R)/2", "VXC(A,R)/2", "Vcl(A,R)/2",
    ]
    for i in range(n):
        r_blk = rows["pair_blocks"] + i * rows["pair_stride"]
        ws.cell(r_blk - 2, 3, f"IQA halved diatomic Eint({mms.atoms[i].label},B)/2").font = _BOLD
        ws.cell(r_blk - 2, 15, f"IQA halved diatomic Eint({mms.atoms[i].label},B)/2").font = _BOLD
        for col_base in (3, 15):
            for off, h in enumerate(hdr_pair_half):
                c = ws.cell(r_blk - 1, col_base + off, h)
                c.font = _BOLD
                c.fill = _HEADER_FILL

        row_cur = r_blk
        for j in range(n):
            if j == i:
                continue
            if row_cur == r_blk:
                ws.cell(row_cur, 2, f"{ref.atoms[i].label},1/{rms_prefixes[i]}")
            for mol, col_base, tags in ((ref, 3, rms_tags), (mms, 15, mms_tags)):
                ws.cell(row_cur, col_base, tags[i])
                ws.cell(row_cur, col_base + 1, tags[j])
                vals = [
                    _mat_val(mol.e_int_matrix, i, j, 0.5),
                    _mat_val(mol.vne_matrix, i, j, 0.5),
                    _mat_val(mol.ven_matrix, i, j, 0.5),
                    _mat_val(mol.vee_matrix, i, j, 0.5),
                    _mat_val(mol.vnn_matrix, i, j, 0.5),
                    _mat_val(mol.veec_matrix, i, j, 0.5),
                    _mat_val(mol.v_xc_matrix, i, j, 0.5),
                ]
                for off, v in enumerate(vals, start=2):
                    ws.cell(row_cur, col_base + off, v).number_format = _FMT_AU
                e_cl = get_column_letter(col_base + 2)
                x_cl = get_column_letter(col_base + 8)
                c_vcl = ws.cell(row_cur, col_base + 9, f"={e_cl}{row_cur}-{x_cl}{row_cur}")
                c_vcl.number_format = _FMT_AU
            row_cur += 1

        # Block total row
        for col_base in (3, 15):
            ws.cell(row_cur, col_base + 1, "Total:").font = _BOLD
            for off in range(2, 10):
                cl = get_column_letter(col_base + off)
                c = ws.cell(row_cur, col_base + off, f"=SUM({cl}{r_blk}:{cl}{row_cur - 1})")
                c.font = _BOLD
                c.number_format = _FMT_AU

    # --- Block 6: Unique atom-pairs TOTAL diatomic Eint(A,B) ---
    r_u = rows["unique"]
    ws.cell(r_u - 3, 3, "TOTAL diatomic IQA interaction energies Eint(A,B)").font = _TITLE_FONT
    ws.cell(r_u - 3, 15, "TOTAL diatomic IQA interaction energies Eint(A,B)").font = _TITLE_FONT
    hdr_pair_full = [
        "Atom A", "Atom B", "Eint(A,B)", "Vne(A,B)", "Ven(A,B)",
        "Vee(A,B)", "Vnn(A,B)", "VeeC(A,B)", "VXC(A,B)", "Vcl(A,B)",
    ]
    for col_base in (3, 15):
        for off, h in enumerate(hdr_pair_full):
            c = ws.cell(r_u - 1, col_base + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL

    row_cur = r_u
    for i in range(1, n):
        for j in range(i):
            if row_cur == r_u:
                ws.cell(row_cur, 2, f"{rms_prefixes[i]}/1")
            for mol, col_base, tags in ((ref, 3, rms_tags), (mms, 15, mms_tags)):
                ws.cell(row_cur, col_base, tags[i])
                ws.cell(row_cur, col_base + 1, tags[j])
                vals = [
                    _mat_val(mol.e_int_matrix, i, j, 1.0),
                    _mat_val(mol.vne_matrix, i, j, 1.0),
                    _mat_val(mol.ven_matrix, i, j, 1.0),
                    _mat_val(mol.vee_matrix, i, j, 1.0),
                    _mat_val(mol.vnn_matrix, i, j, 1.0),
                    _mat_val(mol.veec_matrix, i, j, 1.0),
                    _mat_val(mol.v_xc_matrix, i, j, 1.0),
                ]
                for off, v in enumerate(vals, start=2):
                    ws.cell(row_cur, col_base + off, v).number_format = _FMT_AU
                e_cl = get_column_letter(col_base + 2)
                x_cl = get_column_letter(col_base + 8)
                c_vcl = ws.cell(row_cur, col_base + 9, f"={e_cl}{row_cur}-{x_cl}{row_cur}")
                c_vcl.number_format = _FMT_AU
            row_cur += 1

    for col_base in (3, 15):
        ws.cell(row_cur, col_base + 1, "Total:").font = _BOLD
        for off in range(2, 10):
            cl = get_column_letter(col_base + off)
            c = ws.cell(row_cur, col_base + off, f"=SUM({cl}{r_u}:{cl}{row_cur - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU


def _write_sum_kcal_sheet(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    n: int,
    rows: dict[str, int],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``SUM(kcal)`` mirroring ``SUM(a.u.)`` row-for-row with live ``=$A$1*`` formulas."""
    _setup_sheet_banner(ws, ref_name, mms_name, rms_image=rms_image, mms_image=mms_image)

    def _copy_block(
        r_start: int,
        n_rows: int,
        label_cols: tuple[int, ...],
        raw_copy_cols: tuple[int, ...],
        kcal_cols: tuple[int, ...],
        headers: list[str],
        title: str,
    ) -> None:
        ws.cell(r_start - 3, 3, title).font = _TITLE_FONT
        ws.cell(r_start - 3, 15, title).font = _TITLE_FONT
        for col_base in (3, 15):
            for off, h in enumerate(headers):
                c = ws.cell(r_start - 1, col_base + off, h)
                c.font = _BOLD
                c.fill = _HEADER_FILL
        for r in range(r_start, r_start + n_rows):
            for col_base in (3, 15):
                for off in label_cols:
                    cl = get_column_letter(col_base + off)
                    ws.cell(r, col_base + off, f"='SUM(a.u.)'!{cl}{r}")
                for off in raw_copy_cols:
                    cl = get_column_letter(col_base + off)
                    ws.cell(r, col_base + off, f"='SUM(a.u.)'!{cl}{r}").number_format = _FMT_AU
                for off in kcal_cols:
                    cl = get_column_letter(col_base + off)
                    ws.cell(
                        r, col_base + off, f"=$A$1*'SUM(a.u.)'!{cl}{r}"
                    ).number_format = _FMT_KCAL
        r_tot = r_start + n_rows
        tot_lbl_off = label_cols[-1]
        for col_base in (3, 15):
            ws.cell(r_tot, col_base + tot_lbl_off, "Total:").font = _BOLD
            for off in raw_copy_cols + kcal_cols:
                cl = get_column_letter(col_base + off)
                c = ws.cell(r_tot, col_base + off, f"=SUM({cl}{r_start}:{cl}{r_tot - 1})")
                c.font = _BOLD
                c.number_format = _FMT_AU if off in raw_copy_cols else _FMT_KCAL

    _copy_block(
        rows["qtaim"],
        n,
        label_cols=(0,),
        raw_copy_cols=(1, 2),
        kcal_cols=(3,),
        headers=["Atom A", "Q(A)", "L(A)", "K_Scaled(A)"],
        title="Some QTAIM Atomic Properties (kcal/mol)",
    )
    _copy_block(
        rows["eadd"],
        n,
        label_cols=(0,),
        raw_copy_cols=(),
        kcal_cols=tuple(range(1, 9)),
        headers=[
            "Atom A", "Eadd(A)", "T(A)", "Vne(A,R)/2", "Ven(A,R)/2",
            "Vee(A)", "Vnn(A,R)/2", "VeeC(A)", "VXC(A)",
        ],
        title="Total (additive) IQA Atomic Energies (kcal/mol)",
    )
    _copy_block(
        rows["eself"],
        n,
        label_cols=(0,),
        raw_copy_cols=(),
        kcal_cols=tuple(range(1, 7)),
        headers=["Atom A", "Eself(A)", "T(A)", "Vne(A,A)", "Vee(A,A)", "VeeC(A)", "VXC(A)"],
        title="IQA Self-atomic Energies (kcal/mol)",
    )
    _copy_block(
        rows["einter"],
        n,
        label_cols=(0,),
        raw_copy_cols=(),
        kcal_cols=tuple(range(1, 9)),
        headers=[
            "Atom A", "Eint(A,R)/2", "Vne(A,R)/2", "Ven(A,R)/2",
            "Vee(A,R)/2", "Vnn(A,R)/2", "VeeC(A,R)/2", "VXC(A,R)/2", "Vcl(A,R)/2",
        ],
        title="IQA halved Eint(A,R) interaction energies (kcal/mol)",
    )
    for i in range(n):
        r_blk = rows["pair_blocks"] + i * rows["pair_stride"]
        _copy_block(
            r_blk,
            n - 1,
            label_cols=(0, 1),
            raw_copy_cols=(),
            kcal_cols=tuple(range(2, 10)),
            headers=[
                "Atom A", "Atom B", "Eint(A,R)/2", "Vne(A,R)/2", "Ven(A,R)/2",
                "Vee(A,R)/2", "Vnn(A,R)/2", "VeeC(A,R)/2", "VXC(A,R)/2", "Vcl(A,R)/2",
            ],
            title=f"Halved diatomic block {i + 1} (kcal/mol)",
        )
    n_unique = n * (n - 1) // 2
    _copy_block(
        rows["unique"],
        n_unique,
        label_cols=(0, 1),
        raw_copy_cols=(),
        kcal_cols=tuple(range(2, 10)),
        headers=[
            "Atom A", "Atom B", "Eint(A,B)", "Vne(A,B)", "Ven(A,B)",
            "Vee(A,B)", "Vnn(A,B)", "VeeC(A,B)", "VXC(A,B)", "Vcl(A,B)",
        ],
        title="TOTAL diatomic IQA interaction energies (kcal/mol)",
    )


def _write_change_sheet(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    n: int,
    rows: dict[str, int],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``Change in E-terms`` at Prof. Cukrowski's exact row/column coordinates."""
    _setup_sheet_banner(ws, ref_name, mms_name, rms_image=rms_image, mms_image=mms_image)

    def _diff_block(
        r_start: int,
        n_rows: int,
        label_cols: tuple[int, ...],
        val_cols: tuple[int, ...],
        headers: list[str],
        title: str,
        *,
        factor: int = 1,
        au_cols: tuple[int, ...] = (),
    ) -> None:
        ws.cell(r_start - 3, 3, title).font = _TITLE_FONT
        ws.cell(r_start - 2, 3, "Main minus Reference molecular system").font = _BOLD
        for off, h in enumerate(headers):
            c = ws.cell(r_start - 1, 3 + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL
        for r in range(r_start, r_start + n_rows):
            for off in label_cols:
                mms_cl = get_column_letter(15 + off)
                ws.cell(r, 3 + off, f"='SUM(kcal)'!{mms_cl}{r}")
            for off in val_cols:
                rms_cl = get_column_letter(3 + off)
                mms_cl = get_column_letter(15 + off)
                if factor == 1:
                    fml = f"='SUM(kcal)'!{mms_cl}{r}-'SUM(kcal)'!{rms_cl}{r}"
                else:
                    fml = f"={factor}*('SUM(kcal)'!{mms_cl}{r}-'SUM(kcal)'!{rms_cl}{r})"
                c = ws.cell(r, 3 + off, fml)
                c.number_format = _FMT_AU if off in au_cols else _FMT_KCAL
        r_tot = r_start + n_rows
        ws.cell(r_tot, 3 + label_cols[-1], "Total:").font = _BOLD
        for off in val_cols:
            cl = get_column_letter(3 + off)
            c = ws.cell(r_tot, 3 + off, f"=SUM({cl}{r_start}:{cl}{r_tot - 1})")
            c.font = _BOLD
            c.number_format = _FMT_AU if off in au_cols else _FMT_KCAL

    _diff_block(
        rows["qtaim"],
        n,
        label_cols=(0,),
        val_cols=(1, 2, 3),
        headers=["Atom A", "ΔQ(A)", "ΔL(A)", "ΔK_Scaled(A)"],
        title="Change in QTAIM Atomic Properties",
        au_cols=(1, 2),
    )
    _diff_block(
        rows["eadd"],
        n,
        label_cols=(0,),
        val_cols=tuple(range(1, 9)),
        headers=[
            "Atom A", "ΔEadd(A)", "ΔT(A)", "ΔVne(A,R)/2", "ΔVen(A,R)/2",
            "ΔVee(A)", "ΔVnn(A,R)/2", "ΔVeeC(A)", "ΔVXC(A)",
        ],
        title="Change in Total (additive) IQA Atomic Energies (kcal/mol)",
    )
    _diff_block(
        rows["eself"],
        n,
        label_cols=(0,),
        val_cols=tuple(range(1, 7)),
        headers=["Atom A", "ΔEself(A)", "ΔT(A)", "ΔVne(A,A)", "ΔVee(A,A)", "ΔVeeC(A)", "ΔVXC(A)"],
        title="Change in IQA Self-atomic Energies (kcal/mol)",
    )
    _diff_block(
        rows["einter"],
        n,
        label_cols=(0,),
        val_cols=tuple(range(1, 9)),
        headers=[
            "Atom A", "ΔEint(A,R)", "ΔVne(A,R)", "ΔVen(A,R)",
            "ΔVee(A,R)", "ΔVnn(A,R)", "ΔVeeC(A,R)", "ΔVXC(A,R)", "ΔVcl(A,R)",
        ],
        title="Change in Total Eint(A,R) interaction energies (kcal/mol)",
        factor=2,
    )
    for i in range(n):
        r_blk = rows["pair_blocks"] + i * rows["pair_stride"]
        _diff_block(
            r_blk,
            n - 1,
            label_cols=(0, 1),
            val_cols=tuple(range(2, 10)),
            headers=[
                "Atom A", "Atom B", "ΔEint(A,B)", "ΔVne(A,B)", "ΔVen(A,B)",
                "ΔVee(A,B)", "ΔVnn(A,B)", "ΔVeeC(A,B)", "ΔVXC(A,B)", "ΔVcl(A,B)",
            ],
            title=f"Change in the total Eint(A,B) for atom {i + 1} (kcal/mol)",
            factor=2,
        )
    n_unique = n * (n - 1) // 2
    _diff_block(
        rows["unique"],
        n_unique,
        label_cols=(0, 1),
        val_cols=tuple(range(2, 10)),
        headers=[
            "Atom A", "Atom B", "ΔEint(A,B)", "ΔVne(A,B)", "ΔVen(A,B)",
            "ΔVee(A,B)", "ΔVnn(A,B)", "ΔVeeC(A,B)", "ΔVXC(A,B)", "ΔVcl(A,B)",
        ],
        title="Change in the TOTAL diatomic interaction energies (kcal/mol)",
        factor=1,
    )


def _write_sorted_blocks(
    ws: Worksheet,
    row_records: list[tuple[int, dict[str, float]]],
    *,
    atom_cols: int,
    start_col: int,
    data_start_row: int,
    metrics: list[tuple[str, str]],
) -> None:
    """Write side-by-side ascending-sorted ranking blocks using live cell references."""
    col = start_col
    for label, src_col in metrics:
        sorted_rows = sorted(row_records, key=lambda item: item[1][label])
        ws.cell(data_start_row - 2, col, f"In ascending order: {label}").font = _BOLD
        for a_i in range(atom_cols):
            c = ws.cell(data_start_row - 1, col + a_i, f"Atom {chr(65 + a_i)}")
            c.font = _BOLD
            c.fill = _SUBHEADER_FILL
        c_val = ws.cell(data_start_row - 1, col + atom_cols, label)
        c_val.font = _BOLD
        c_val.fill = _SUBHEADER_FILL

        for out_offset, (src_row, _vals) in enumerate(sorted_rows):
            r = data_start_row + out_offset
            for a_i in range(atom_cols):
                src_atom_col = get_column_letter(2 + a_i)
                ws.cell(r, col + a_i, f"={src_atom_col}{src_row}")
            val_cell = ws.cell(r, col + atom_cols, f"={src_col}{src_row}")
            val_cell.number_format = _FMT_KCAL
        col += atom_cols + 2


def _write_2atom_sheet(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    n: int,
    mms_tags: list[str],
    rows: dict[str, int],
    scan_records: Sequence[FragmentScanRecord],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``2-atom Fragments`` starting at Row 28 with exact Cukrowski coordinates."""
    _setup_sheet_banner(ws, ref_name, mms_name, rms_image=rms_image, mms_image=mms_image)
    ws["B25"] = "Classical FAMSEC energy terms for 2-atom fragments G (in kcal/mol)"
    ws["B25"].font = _TITLE_FONT
    hdrs = [
        "Atom A", "Atom B", "ΔEint(G)", "ΔEself(G)",
        "loc-FAM", "ΔEint(G,R)", "mol-FAM", "ΔEadd(G)",
    ]
    for off, h in enumerate(hdrs):
        c = ws.cell(27, 2 + off, h)
        c.font = _BOLD
        c.fill = _HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    rec_by_idx = {rec.fragment_indices: rec for rec in scan_records}
    row_records: list[tuple[int, dict[str, float]]] = []

    row = 28
    idx_num = 1
    for i in range(n):
        for j in range(i + 1, n):
            rp = _pair_block_row(rows, i, j)
            r_self_i, r_self_j = rows["eself"] + i, rows["eself"] + j
            r_int_i, r_int_j = rows["einter"] + i, rows["einter"] + j
            r_add_i, r_add_j = rows["eadd"] + i, rows["eadd"] + j

            ws.cell(row, 1, idx_num)
            ws.cell(row, 2, mms_tags[i])
            ws.cell(row, 3, mms_tags[j])
            ws.cell(row, 4, f"='Change in E-terms'!E{rp}").number_format = _FMT_KCAL
            ws.cell(
                row, 5, f"='Change in E-terms'!D{r_self_i}+'Change in E-terms'!D{r_self_j}"
            ).number_format = _FMT_KCAL
            ws.cell(row, 6, f"=D{row}+E{row}").number_format = _FMT_KCAL
            ws.cell(
                row, 7, f"='Change in E-terms'!D{r_int_i}+'Change in E-terms'!D{r_int_j}-2*D{row}"
            ).number_format = _FMT_KCAL
            ws.cell(row, 8, f"=F{row}+G{row}").number_format = _FMT_KCAL
            ws.cell(
                row, 9, f"='Change in E-terms'!D{r_add_i}+'Change in E-terms'!D{r_add_j}"
            ).number_format = _FMT_KCAL

            rec = rec_by_idx.get((i, j))
            if rec is not None:
                row_records.append(
                    (
                        row,
                        {
                            "ΔEint(G)": float(rec.delta_e_int_intra),
                            "ΔEself(G)": float(rec.delta_e_self),
                            "loc-FAM": float(rec.loc_famsec),
                            "ΔEint(G,R)": float(rec.delta_e_int_inter),
                            "mol-FAM": float(rec.mol_famsec),
                            "ΔEadd(G)": float(rec.delta_e_add),
                        },
                    )
                )
            row += 1
            idx_num += 1

    if row_records:
        _write_sorted_blocks(
            ws,
            row_records,
            atom_cols=2,
            start_col=12,  # Column L
            data_start_row=28,
            metrics=[
                ("ΔEint(G)", "D"),
                ("ΔEself(G)", "E"),
                ("loc-FAM", "F"),
                ("ΔEint(G,R)", "G"),
                ("mol-FAM", "H"),
                ("ΔEadd(G)", "I"),
            ],
        )


def _write_3atom_sheet(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    n: int,
    mms_tags: list[str],
    rows: dict[str, int],
    scan_records: Sequence[FragmentScanRecord],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``3-atom Fragments`` starting at Row 28 with exact Cukrowski coordinates."""
    _setup_sheet_banner(ws, ref_name, mms_name, rms_image=rms_image, mms_image=mms_image)
    ws["B25"] = "Classical FAMSEC energy terms for 3-atom fragments G (in kcal/mol)"
    ws["B25"].font = _TITLE_FONT
    hdrs = [
        "Atom A", "Atom B", "Atom C", "ΔEint(G)", "ΔEself(G)",
        "loc-FAM", "ΔEint(G,R)", "mol-FAM", "ΔEadd(G)",
    ]
    for off, h in enumerate(hdrs):
        c = ws.cell(27, 2 + off, h)
        c.font = _BOLD
        c.fill = _HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    rec_by_idx = {rec.fragment_indices: rec for rec in scan_records}
    row_records: list[tuple[int, dict[str, float]]] = []

    row = 28
    idx_num = 1
    for i, j, k in combinations(range(n), 3):
        p_ij = _pair_block_row(rows, i, j)
        p_jk = _pair_block_row(rows, j, k)
        p_ik = _pair_block_row(rows, i, k)
        rs_i, rs_j, rs_k = rows["eself"] + i, rows["eself"] + j, rows["eself"] + k
        ri_i, ri_j, ri_k = rows["einter"] + i, rows["einter"] + j, rows["einter"] + k
        ra_i, ra_j, ra_k = rows["eadd"] + i, rows["eadd"] + j, rows["eadd"] + k

        ws.cell(row, 1, idx_num)
        ws.cell(row, 2, mms_tags[i])
        ws.cell(row, 3, mms_tags[j])
        ws.cell(row, 4, mms_tags[k])
        ws.cell(
            row,
            5,
            f"='Change in E-terms'!E{p_ij}+'Change in E-terms'!E{p_jk}+'Change in E-terms'!E{p_ik}",
        ).number_format = _FMT_KCAL
        ws.cell(
            row,
            6,
            f"='Change in E-terms'!D{rs_i}+'Change in E-terms'!D{rs_j}+'Change in E-terms'!D{rs_k}",
        ).number_format = _FMT_KCAL
        ws.cell(row, 7, f"=E{row}+F{row}").number_format = _FMT_KCAL
        inter3_fml = (
            f"='Change in E-terms'!D{ri_i}+'Change in E-terms'!D{ri_j}"
            f"+'Change in E-terms'!D{ri_k}-2*E{row}"
        )
        ws.cell(row, 8, inter3_fml).number_format = _FMT_KCAL
        ws.cell(row, 9, f"=G{row}+H{row}").number_format = _FMT_KCAL
        ws.cell(
            row,
            10,
            f"='Change in E-terms'!D{ra_i}+'Change in E-terms'!D{ra_j}+'Change in E-terms'!D{ra_k}",
        ).number_format = _FMT_KCAL

        rec = rec_by_idx.get((i, j, k))
        if rec is not None:
            row_records.append(
                (
                    row,
                    {
                        "ΔEint(G)": float(rec.delta_e_int_intra),
                        "ΔEself(G)": float(rec.delta_e_self),
                        "loc-FAM": float(rec.loc_famsec),
                        "ΔEint(G,R)": float(rec.delta_e_int_inter),
                        "mol-FAM": float(rec.mol_famsec),
                        "ΔEadd(G)": float(rec.delta_e_add),
                    },
                )
            )
        row += 1
        idx_num += 1

    if row_records:
        _write_sorted_blocks(
            ws,
            row_records,
            atom_cols=3,
            start_col=13,  # Column M
            data_start_row=28,
            metrics=[
                ("ΔEint(G)", "E"),
                ("ΔEself(G)", "F"),
                ("loc-FAM", "G"),
                ("ΔEint(G,R)", "H"),
                ("mol-FAM", "I"),
                ("ΔEadd(G)", "J"),
            ],
        )


def _write_custom_fragments_sheet(
    ws: Worksheet,
    ref_name: str,
    mms: MoleculeIQA,
    mms_tags: list[str],
    rows: dict[str, int],
    custom_fragments: Sequence[Sequence[int | str]],
) -> None:
    """Write ``Custom Fragments`` using live Eq. 12 formulas referencing ``Change in E-terms``."""
    _setup_sheet_banner(ws, ref_name, mms.name)
    ws["B25"] = "User-Specified Custom Fragments G — Classical FAMSEC (in kcal/mol)"
    ws["B25"].font = _TITLE_FONT
    hdrs = [
        "#", "Fragment G", "Atoms", "ΔEint(G)", "ΔEself(G)",
        "loc-FAM", "ΔEint(G,R)", "mol-FAM", "ΔEadd(G)",
    ]
    for col_i, h in enumerate(hdrs, start=1):
        c = ws.cell(27, col_i, h)
        c.font = _BOLD
        c.fill = _HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    row = 28
    for idx_n, raw_frag in enumerate(custom_fragments, start=1):
        g_idx = mms.resolve_fragment(raw_frag)
        ws.cell(row, 1, idx_n)
        ws.cell(row, 2, "-".join(mms_tags[i].split()[0] for i in g_idx))
        ws.cell(row, 3, len(g_idx))

        if len(g_idx) <= 1:
            intra_fml = "=0"
        else:
            p_terms = [
                f"'Change in E-terms'!E{_pair_block_row(rows, a, b)}"
                for a, b in combinations(g_idx, 2)
            ]
            intra_fml = "=" + "+".join(p_terms)
        self_fml = "=" + "+".join(f"'Change in E-terms'!D{rows['eself'] + i}" for i in g_idx)
        r_fml = "=" + "+".join(f"'Change in E-terms'!D{rows['einter'] + i}" for i in g_idx)
        add_fml = "=" + "+".join(f"'Change in E-terms'!D{rows['eadd'] + i}" for i in g_idx)

        ws.cell(row, 4, intra_fml).number_format = _FMT_KCAL
        ws.cell(row, 5, self_fml).number_format = _FMT_KCAL
        ws.cell(row, 6, f"=D{row}+E{row}").number_format = _FMT_KCAL
        ws.cell(row, 7, f"{r_fml}-2*D{row}").number_format = _FMT_KCAL
        ws.cell(row, 8, f"=F{row}+G{row}").number_format = _FMT_KCAL
        ws.cell(row, 9, add_fml).number_format = _FMT_KCAL
        row += 1


def _write_intramol_interactions_sheet(
    ws: Worksheet,
    ref_name: str,
    mms: MoleculeIQA,
    mms_part: MolecularSystemSummary,
    unique_map: dict[tuple[int, int], int],
    xc_threshold_kcal: float,
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``Intramol_Interactions`` (80XC covalent vs. non-covalent) with live formulas."""
    _setup_sheet_banner(ws, ref_name, mms.name, rms_image=rms_image, mms_image=mms_image)
    if mms.v_xc_matrix is None:
        raise MissingInteractionDataError("REP-FAMSEC workbook requires V_xc matrix.")

    cov_pairs: list[tuple[int, int]] = []
    noncov_intra_pairs: list[tuple[int, int]] = []
    n = mms.n_atoms
    for i in range(n):
        for j in range(i + 1, n):
            if mms_part.atom_to_mol_id[i] != mms_part.atom_to_mol_id[j]:
                continue
            v_xc_kcal = abs(float(from_hartree(mms.v_xc_matrix[i, j], EnergyUnit.KCAL_MOL)))
            if v_xc_kcal >= xc_threshold_kcal:
                cov_pairs.append((i, j))
            else:
                noncov_intra_pairs.append((i, j))

    hdrs = [
        "Atom A", "Atom B", "Eint(A,B)", "Vne(A,B)", "Ven(A,B)",
        "Vee(A,B)", "Vnn(A,B)", "VeeC(A,B)", "VXC(A,B)", "Vcl(A,B)",
    ]

    def _write_group(start_row: int, title: str, pair_list: list[tuple[int, int]]) -> int:
        r = start_row
        # RMS block
        ws.cell(r, 3, f"Intramolecular diatomic interactions — {title} (RMS)").font = _TITLE_FONT
        r += 1
        ws.cell(r, 3, f"RMS-1: {ref_name}").font = _BOLD
        r += 1
        for off, h in enumerate(hdrs):
            c = ws.cell(r, 3 + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL
        r += 1
        rms_first = r
        for idx_n, (i, j) in enumerate(pair_list, start=1):
            ru = unique_map[(i, j)]
            ws.cell(r, 2, idx_n)
            for off in range(10):
                cl = get_column_letter(3 + off)
                cell = ws.cell(r, 3 + off, f"='SUM(kcal)'!{cl}{ru}")
                if off >= 2:
                    cell.number_format = _FMT_KCAL
            r += 1
        rms_tot = r
        ws.cell(r, 4, "Total:").font = _BOLD
        ws.cell(r, 4).fill = _SUBHEADER_FILL
        for off in range(2, 10):
            cl = get_column_letter(3 + off)
            c = ws.cell(
                r, 3 + off, f"=SUM({cl}{rms_first}:{cl}{r - 1})" if pair_list else "=0"
            )
            c.font = _BOLD
            c.fill = _SUBHEADER_FILL
            c.number_format = _FMT_KCAL
        r += 2

        # MMS block
        ws.cell(r, 3, f"Intramolecular diatomic interactions — {title} (MMS)").font = _TITLE_FONT
        r += 1
        ws.cell(r, 3, f"MMS: {mms.name}").font = _BOLD
        r += 1
        for off, h in enumerate(hdrs):
            c = ws.cell(r, 3 + off, h)
            c.font = _BOLD
            c.fill = _HEADER_FILL
        r += 1
        mms_first = r
        for idx_n, (i, j) in enumerate(pair_list, start=1):
            ru = unique_map[(i, j)]
            ws.cell(r, 2, idx_n)
            for off in range(10):
                cl = get_column_letter(15 + off)
                cell = ws.cell(r, 3 + off, f"='SUM(kcal)'!{cl}{ru}")
                if off >= 2:
                    cell.number_format = _FMT_KCAL
            r += 1
        mms_tot = r
        ws.cell(r, 4, "Total:").font = _BOLD
        ws.cell(r, 4).fill = _SUBHEADER_FILL
        for off in range(2, 10):
            cl = get_column_letter(3 + off)
            c = ws.cell(
                r, 3 + off, f"=SUM({cl}{mms_first}:{cl}{r - 1})" if pair_list else "=0"
            )
            c.font = _BOLD
            c.fill = _SUBHEADER_FILL
            c.number_format = _FMT_KCAL
        r += 2

        # Change (MMS - RMS) total row
        ws.cell(r, 4, f"Change Δ ({title}):").font = _BOLD
        ws.cell(r, 4).fill = _HEADER_FILL
        for off in range(2, 10):
            cl = get_column_letter(3 + off)
            c = ws.cell(r, 3 + off, f"={cl}{mms_tot}-{cl}{rms_tot}")
            c.font = _BOLD
            c.fill = _HEADER_FILL
            c.number_format = _FMT_KCAL
        return r + 3

    next_r = _write_group(26, f"Covalent (|V_xc| >= {xc_threshold_kcal:g} kcal/mol)", cov_pairs)
    _write_group(
        next_r,
        f"Non-Covalent Intra (|V_xc| < {xc_threshold_kcal:g} kcal/mol)",
        noncov_intra_pairs,
    )


def _write_intermol_interactions_sheet(
    ws: Worksheet,
    ref_name: str,
    mms_name: str,
    molecules: Sequence[ConstituentMolecule],
    unique_map: dict[tuple[int, int], int],
    *,
    rms_image: Path | None = None,
    mms_image: Path | None = None,
) -> None:
    """Write ``Intermol_Interactions`` molecule-pair tables with live ``=SUM(...)`` totals."""
    _setup_sheet_banner(ws, ref_name, mms_name, rms_image=rms_image, mms_image=mms_image)
    ws["C25"] = "Intermolecular Diatomic Interactions by Molecule Pair (kcal/mol)"
    ws["C25"].font = _TITLE_FONT

    hdrs = [
        "Atom A", "Atom B", "Eint(RMS)", "Eint(MMS)",
        "ΔEint(A,B)", "ΔVne(A,B)", "ΔVen(A,B)", "ΔVee(A,B)",
        "ΔVnn(A,B)", "ΔVeeC(A,B)", "ΔVXC(A,B)", "ΔVcl(A,B)",
    ]
    r = 27
    for idx_a in range(len(molecules)):
        mol_a = molecules[idx_a]
        for idx_b in range(idx_a + 1, len(molecules)):
            mol_b = molecules[idx_b]
            ws.cell(r, 3, f"Intermolecular: M#{mol_a.mol_id} ↔ M#{mol_b.mol_id}").font = _BOLD
            r += 1
            for off, h in enumerate(hdrs):
                c = ws.cell(r, 3 + off, h)
                c.font = _BOLD
                c.fill = _HEADER_FILL
            r += 1
            first_data = r
            cnt = 1
            for ia in mol_a.atom_indices:
                for ib in mol_b.atom_indices:
                    lo, hi = (ia, ib) if ia < ib else (ib, ia)
                    ru = unique_map[(lo, hi)]
                    ws.cell(r, 2, cnt)
                    ws.cell(r, 3, f"='SUM(kcal)'!O{ru}")
                    ws.cell(r, 4, f"='SUM(kcal)'!P{ru}")
                    ws.cell(r, 5, f"='SUM(kcal)'!E{ru}").number_format = _FMT_KCAL
                    ws.cell(r, 6, f"='SUM(kcal)'!Q{ru}").number_format = _FMT_KCAL
                    for d_off, src_col in enumerate(
                        ("E", "F", "G", "H", "I", "J", "K", "L"), start=7
                    ):
                        ws.cell(
                            r, d_off, f"='Change in E-terms'!{src_col}{ru}"
                        ).number_format = _FMT_KCAL
                    r += 1
                    cnt += 1
            ws.cell(r, 4, f"Total M#{mol_a.mol_id}↔M#{mol_b.mol_id}:").font = _BOLD
            ws.cell(r, 4).fill = _SUBHEADER_FILL
            for c_i in range(5, 15):
                cl = get_column_letter(c_i)
                tot = ws.cell(r, c_i, f"=SUM({cl}{first_data}:{cl}{r - 1})")
                tot.font = _BOLD
                tot.fill = _SUBHEADER_FILL
                tot.number_format = _FMT_KCAL
            r += 2


def generate_formula_workbook(
    ref_systems: MoleculeIQA | Sequence[MoleculeIQA | tuple[MoleculeIQA, int]],
    mms: MoleculeIQA,
    output_path: Path | str,
    *,
    mode: WorkbookMode = "classic",
    xc_threshold_kcal: float = 80.0,
    ref_name: str | None = None,
    custom_fragments: Sequence[Sequence[int | str]] | None = None,
    rms_image: Path | str | None = None,
    mms_image: Path | str | None = None,
) -> Path:
    """Generate a live-formula Excel workbook matching Prof. Cukrowski's exact layout."""
    if isinstance(ref_systems, MoleculeIQA):
        expanded_refs = [ref_systems]
        stacked_ref = ref_systems
    else:
        expanded_refs = []
        for entry in ref_systems:
            if isinstance(entry, tuple):
                mol, cnt = entry
                expanded_refs.extend([mol] * cnt)
            else:
                expanded_refs.append(entry)
        stacked_ref = stack_reference_systems(
            ref_systems,
            name=ref_name,
            target_labels=mms.labels,
        )

    engine = FAMSECEngine(stacked_ref, mms)
    if not stacked_ref.has_full_e_int_matrix() or not mms.has_full_e_int_matrix():
        raise MissingInteractionDataError(
            "Formula workbook generation requires full pairwise E_int matrices in RMS and MMS."
        )

    mms_part = partition_molecules(mms, xc_threshold_kcal=xc_threshold_kcal)
    mms_tags = [f"{a.label} -- M#{mms_part.atom_to_mol_id[a.index]}" for a in mms.atoms]
    rms_tags, rms_prefixes = _build_rms_atom_tags(expanded_refs, xc_threshold_kcal)
    rows = _layout_rows(mms.n_atoms)
    unique_map = _unique_pair_row_map(mms.n_atoms, rows["unique"])

    rms_img_path = Path(rms_image) if rms_image else None
    mms_img_path = Path(mms_image) if mms_image else None

    wb = openpyxl.Workbook()
    ws_sys = wb.active
    assert ws_sys is not None
    ws_sys.title = "Molecular Systems"
    _write_molecular_systems_sheet(ws_sys, expanded_refs, mms, mms_part, xc_threshold_kcal)
    _set_col_widths(ws_sys)

    ws_au = wb.create_sheet("SUM(a.u.)")
    _write_sum_au_sheet(
        ws_au,
        stacked_ref,
        mms,
        rms_tags,
        rms_prefixes,
        mms_tags,
        rows,
        rms_image=rms_img_path,
        mms_image=mms_img_path,
    )
    _set_col_widths(ws_au)

    ws_kcal = wb.create_sheet("SUM(kcal)")
    _write_sum_kcal_sheet(
        ws_kcal,
        stacked_ref.name,
        mms.name,
        mms.n_atoms,
        rows,
        rms_image=rms_img_path,
        mms_image=mms_img_path,
    )
    _set_col_widths(ws_kcal)

    ws_chg = wb.create_sheet("Change in E-terms")
    _write_change_sheet(
        ws_chg,
        stacked_ref.name,
        mms.name,
        mms.n_atoms,
        rows,
        rms_image=rms_img_path,
        mms_image=mms_img_path,
    )
    _set_col_widths(ws_chg)

    if mode in ("classic", "full"):
        scanner = FAMSECScanner(engine)
        scan2 = scanner.scan_pairs(unit=EnergyUnit.KCAL_MOL)
        ws_2 = wb.create_sheet("2-atom Fragments")
        _write_2atom_sheet(
            ws_2,
            stacked_ref.name,
            mms.name,
            mms.n_atoms,
            mms_tags,
            rows,
            scan2.records,
            rms_image=rms_img_path,
            mms_image=mms_img_path,
        )
        _set_col_widths(ws_2)

        if mms.n_atoms >= 3:
            scan3 = scanner.scan_triples(unit=EnergyUnit.KCAL_MOL)
            ws_3 = wb.create_sheet("3-atom Fragments")
            _write_3atom_sheet(
                ws_3,
                stacked_ref.name,
                mms.name,
                mms.n_atoms,
                mms_tags,
                rows,
                scan3.records,
                rms_image=rms_img_path,
                mms_image=mms_img_path,
            )
            _set_col_widths(ws_3)

        if custom_fragments:
            ws_cust = wb.create_sheet("Custom Fragments")
            _write_custom_fragments_sheet(
                ws_cust,
                stacked_ref.name,
                mms,
                mms_tags,
                rows,
                custom_fragments,
            )
            _set_col_widths(ws_cust)

    if mode in ("rep", "full"):
        ws_rep = wb.create_sheet("Intramol_Interactions")
        _write_intramol_interactions_sheet(
            ws_rep,
            stacked_ref.name,
            mms,
            mms_part,
            unique_map,
            xc_threshold_kcal,
            rms_image=rms_img_path,
            mms_image=mms_img_path,
        )
        _set_col_widths(ws_rep)

        if mms_part.n_molecules > 1:
            ws_inter = wb.create_sheet("Intermol_Interactions")
            _write_intermol_interactions_sheet(
                ws_inter,
                stacked_ref.name,
                mms.name,
                mms_part.molecules,
                unique_map,
                rms_image=rms_img_path,
                mms_image=mms_img_path,
            )
            _set_col_widths(ws_inter)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def generate_higher_order_fragment_workbook(
    ref_systems: MoleculeIQA | Sequence[MoleculeIQA | tuple[MoleculeIQA, int]],
    mms: MoleculeIQA,
    fragment_size: int,
    output_path: Path | str,
    *,
    xc_threshold_kcal: float = 80.0,
    ref_name: str | None = None,
) -> Path:
    """Export a dedicated live-formula workbook for higher-order k-atom fragments (k=4, 5, 6)."""
    if fragment_size < 4 or fragment_size > mms.n_atoms:
        raise ValueError(
            f"fragment_size must be between 4 and {mms.n_atoms}, got {fragment_size}."
        )

    if isinstance(ref_systems, MoleculeIQA):
        expanded_refs = [ref_systems]
        stacked_ref = ref_systems
    else:
        expanded_refs = []
        for entry in ref_systems:
            if isinstance(entry, tuple):
                mol, cnt = entry
                expanded_refs.extend([mol] * cnt)
            else:
                expanded_refs.append(entry)
        stacked_ref = stack_reference_systems(
            ref_systems,
            name=ref_name,
            target_labels=mms.labels,
        )

    engine = FAMSECEngine(stacked_ref, mms)
    if not stacked_ref.has_full_e_int_matrix() or not mms.has_full_e_int_matrix():
        raise MissingInteractionDataError(
            "Higher-order fragment workbook requires full pairwise E_int matrices."
        )

    mms_part = partition_molecules(mms, xc_threshold_kcal=xc_threshold_kcal)
    mms_tags = [f"{a.label} -- M#{mms_part.atom_to_mol_id[a.index]}" for a in mms.atoms]
    rms_tags, rms_prefixes = _build_rms_atom_tags(expanded_refs, xc_threshold_kcal)
    rows = _layout_rows(mms.n_atoms)

    wb = openpyxl.Workbook()
    ws_au = wb.active
    assert ws_au is not None
    ws_au.title = "SUM(a.u.)"
    _write_sum_au_sheet(ws_au, stacked_ref, mms, rms_tags, rms_prefixes, mms_tags, rows)
    _set_col_widths(ws_au)

    ws_kcal = wb.create_sheet("SUM(kcal)")
    _write_sum_kcal_sheet(ws_kcal, stacked_ref.name, mms.name, mms.n_atoms, rows)
    _set_col_widths(ws_kcal)

    ws_chg = wb.create_sheet("Change in E-terms")
    _write_change_sheet(ws_chg, stacked_ref.name, mms.name, mms.n_atoms, rows)
    _set_col_widths(ws_chg)

    scanner = FAMSECScanner(engine)
    scan_k = scanner.scan_combinations(fragment_size, unit=EnergyUnit.KCAL_MOL)
    rec_by_idx = {r.fragment_indices: r for r in scan_k.records}

    ws_k = wb.create_sheet(f"{fragment_size}-atom Fragments")
    _setup_sheet_banner(ws_k, stacked_ref.name, mms.name)
    ws_k["B25"] = (
        f"Classical FAMSEC energy terms for {fragment_size}-atom fragments G (in kcal/mol)"
    )
    ws_k["B25"].font = _TITLE_FONT

    atom_hdrs = [f"Atom {chr(65 + a_i)}" for a_i in range(fragment_size)]
    hdrs = atom_hdrs + ["ΔEint(G)", "ΔEself(G)", "loc-FAM", "ΔEint(G,R)", "mol-FAM", "ΔEadd(G)"]
    for off, h in enumerate(hdrs):
        c = ws_k.cell(27, 2 + off, h)
        c.font = _BOLD
        c.fill = _HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    c_intra = 2 + fragment_size
    c_self = c_intra + 1
    c_loc = c_intra + 2
    c_inter = c_intra + 3
    c_mol = c_intra + 4
    c_add = c_intra + 5
    l_intra = get_column_letter(c_intra)
    l_self = get_column_letter(c_self)
    l_loc = get_column_letter(c_loc)
    l_inter = get_column_letter(c_inter)
    l_mol = get_column_letter(c_mol)
    l_add = get_column_letter(c_add)

    row_records: list[tuple[int, dict[str, float]]] = []
    row = 28
    for idx_n, combo in enumerate(combinations(range(mms.n_atoms), fragment_size), start=1):
        ws_k.cell(row, 1, idx_n)
        for a_i, atom_idx in enumerate(combo):
            ws_k.cell(row, 2 + a_i, mms_tags[atom_idx])

        p_terms = [
            f"'Change in E-terms'!E{_pair_block_row(rows, a, b)}"
            for a, b in combinations(combo, 2)
        ]
        s_terms = [f"'Change in E-terms'!D{rows['eself'] + i}" for i in combo]
        r_terms = [f"'Change in E-terms'!D{rows['einter'] + i}" for i in combo]
        a_terms = [f"'Change in E-terms'!D{rows['eadd'] + i}" for i in combo]

        ws_k.cell(row, c_intra, "=" + "+".join(p_terms)).number_format = _FMT_KCAL
        ws_k.cell(row, c_self, "=" + "+".join(s_terms)).number_format = _FMT_KCAL
        ws_k.cell(row, c_loc, f"={l_intra}{row}+{l_self}{row}").number_format = _FMT_KCAL
        inter_k_fml = "=" + "+".join(r_terms) + f"-2*{l_intra}{row}"
        ws_k.cell(row, c_inter, inter_k_fml).number_format = _FMT_KCAL
        ws_k.cell(row, c_mol, f"={l_loc}{row}+{l_inter}{row}").number_format = _FMT_KCAL
        ws_k.cell(row, c_add, "=" + "+".join(a_terms)).number_format = _FMT_KCAL

        rec = rec_by_idx.get(combo)
        if rec is not None:
            row_records.append(
                (
                    row,
                    {
                        "ΔEint(G)": float(rec.delta_e_int_intra),
                        "ΔEself(G)": float(rec.delta_e_self),
                        "loc-FAM": float(rec.loc_famsec),
                        "ΔEint(G,R)": float(rec.delta_e_int_inter),
                        "mol-FAM": float(rec.mol_famsec),
                        "ΔEadd(G)": float(rec.delta_e_add),
                    },
                )
            )
        row += 1

    if row_records:
        _write_sorted_blocks(
            ws_k,
            row_records,
            atom_cols=fragment_size,
            start_col=c_add + 3,
            data_start_row=28,
            metrics=[
                ("ΔEint(G)", l_intra),
                ("ΔEself(G)", l_self),
                ("loc-FAM", l_loc),
                ("ΔEint(G,R)", l_inter),
                ("mol-FAM", l_mol),
                ("ΔEadd(G)", l_add),
            ],
        )
    _set_col_widths(ws_k)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
