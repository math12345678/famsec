"""Multi-sheet Excel workbook exporter inspired by Prof. Cukrowski's lab reports.

Generates a single ``.xlsx`` workbook containing:
- ``Summary``: System metadata, atom & pair counts, ``ΔE_IQA``, and ``80XC`` totals.
- ``Single_Atoms``: Per-atom ``ΔE_self``, ``ΔE_add``, friendliness ``ΔE_int(A,R)``, ``ΔN(A)``.
- ``2-atom_Fragments``: All unique ``C(N, 2)`` pairs sorted by ``mol-FAMSEC``.
- ``3-atom_Fragments``: All unique ``C(N, 3)`` triples (auto-included when ``N <= 25``).
- ``Interactions_XC``: Covalent vs. non-covalent pair classification at ``|V_xc| >= cutoff``.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from famsec.core.engine import FAMSECEngine
from famsec.core.interactions import classify_interactions
from famsec.core.scanner import FAMSECScanner
from famsec.models import MissingInteractionDataError
from famsec.units import HARTREE_TO_KCAL, EnergyUnit, from_hartree


def export_famsec_workbook(
    engine: FAMSECEngine,
    path: Path | str,
    *,
    unit: EnergyUnit | str = EnergyUnit.KCAL_MOL,
    xc_threshold_kcal: float = 80.0,
    include_triples: bool | None = None,
) -> Path:
    """Export a comprehensive multi-sheet FAMSEC Excel report (``.xlsx``).

    Args:
        engine: Initialized ``FAMSECEngine`` with full pairwise matrices.
        path: Output ``.xlsx`` path.
        unit: Reporting energy unit (default ``"kcal/mol"``).
        xc_threshold_kcal: ``|V_xc|`` cutoff in kcal/mol for covalent vs. non-covalent
            interaction classification (default ``80.0``).
        include_triples: Whether to include the ``3-atom_Fragments`` sheet. Defaults to
            True when ``N <= 25`` (at most 2,300 triples) and False for larger systems.

    Returns:
        Path to the written ``.xlsx`` file.
    """
    if not engine.has_full_matrices:
        raise MissingInteractionDataError(
            "Full workbook export requires complete (N, N) pairwise E_int matrices."
        )

    target_unit = EnergyUnit.parse(unit)
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    scanner = FAMSECScanner(engine)
    scan2 = scanner.scan_pairs(unit=target_unit)
    do_triples = (engine.n_atoms <= 25) if include_triples is None else include_triples
    scan3 = scanner.scan_triples(unit=target_unit) if (do_triples and engine.n_atoms >= 3) else None

    cls_report = (
        classify_interactions(engine, xc_threshold_kcal=xc_threshold_kcal, unit=target_unit)
        if engine.has_full_components
        else None
    )

    # Sheet 1: Summary
    summary_rows: list[tuple[str, str | int | float]] = [
        ("Reference State (RMS)", engine.ref.name),
        ("Final / Main State (MMS)", engine.fin.name),
        ("Reporting Unit", target_unit.value),
        ("HARTREE_TO_KCAL", HARTREE_TO_KCAL),
        ("Number of Atoms", engine.n_atoms),
        ("Unique 2-Atom Pairs", scan2.n_fragments),
        (f"ΔE_IQA ({target_unit.value})", engine.delta_e_iqa(target_unit)),
    ]
    if cls_report is not None:
        cov = cls_report.covalent_totals
        nc = cls_report.non_covalent_totals
        summary_rows.extend(
            [
                ("XC Covalent Threshold (kcal/mol)", xc_threshold_kcal),
                ("Covalent Bond Count", cov.count),
                ("Non-Covalent Interaction Count", nc.count),
                (f"ΔE_int All Covalent ({target_unit.value})", cov.delta_e_int),
                (f"ΔE_int All Non-Covalent ({target_unit.value})", nc.delta_e_int),
                (f"ΔV_cl All Covalent ({target_unit.value})", cov.delta_v_cl),
                (f"ΔV_xc All Covalent ({target_unit.value})", cov.delta_v_xc),
                (f"ΔV_cl All Non-Covalent ({target_unit.value})", nc.delta_v_cl),
                (f"ΔV_xc All Non-Covalent ({target_unit.value})", nc.delta_v_xc),
            ]
        )
    df_summary = pd.DataFrame(summary_rows, columns=["Property", "Value"])

    # Sheet 2: Single Atoms
    d_self = from_hartree(engine.delta_e_self, target_unit)
    d_add = from_hartree(engine.delta_e_add, target_unit)
    d_friend = from_hartree(engine.delta_e_int_r, target_unit)
    d_pop = engine.delta_population
    atom_rows = []
    for i, atom in enumerate(engine.ref.atoms):
        fin_atom = engine.fin.atoms[i]
        d_q = (
            fin_atom.charge - atom.charge
            if (atom.charge is not None and fin_atom.charge is not None)
            else None
        )
        d_l = (
            fin_atom.lagrangian - atom.lagrangian
            if (atom.lagrangian is not None and fin_atom.lagrangian is not None)
            else None
        )
        d_kscaled = (
            from_hartree(fin_atom.k_scaled - atom.k_scaled, target_unit)
            if (atom.k_scaled is not None and fin_atom.k_scaled is not None)
            else None
        )
        atom_rows.append(
            {
                "Atom": atom.label,
                "Element": atom.element,
                f"ΔE_self ({target_unit.value})": float(d_self[i]),
                f"ΔE_add ({target_unit.value})": float(d_add[i]),
                f"ΔE_int(A,R) Friendliness ({target_unit.value})": float(d_friend[i]),
                "ΔN(A) (e)": float(d_pop[i]) if d_pop is not None else None,
                "Δq(A) (e)": float(d_q) if d_q is not None else None,
                "ΔL(A) (a.u.)": float(d_l) if d_l is not None else None,
                f"ΔK_Scaled(A) ({target_unit.value})": (
                    float(d_kscaled) if d_kscaled is not None else None
                ),
            }
        )
    df_atoms = pd.DataFrame(atom_rows).sort_values(
        f"ΔE_int(A,R) Friendliness ({target_unit.value})", ascending=True
    )

    # Sheet 3: 2-atom Fragments
    df_pairs = scan2.to_dataframe().sort_values("mol_famsec", ascending=True)

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_summary.to_excel(writer, sheet_name="Summary", index=False)
        df_atoms.to_excel(writer, sheet_name="Single_Atoms", index=False)
        df_pairs.to_excel(writer, sheet_name="2-atom_Fragments", index=False)
        if scan3 is not None:
            df_triples = scan3.to_dataframe().sort_values("mol_famsec", ascending=True)
            df_triples.to_excel(writer, sheet_name="3-atom_Fragments", index=False)
        if cls_report is not None:
            df_cls = cls_report.to_dataframe().sort_values(
                ["interaction_class", "delta_e_int"], ascending=[True, True]
            )
            df_cls.to_excel(writer, sheet_name="Interactions_XC", index=False)

    return out_path
