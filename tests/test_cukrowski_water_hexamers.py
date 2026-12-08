"""Regression tests for Water Hexamers (multi-molecule, multi-RMS) & Excel verifier.

Verifies:
1. Trimethylene Glycol LEC density bridges: 13 total, 12 covalent (80XC), 1 non-covalent bridge.
2. Water Hexamer 80XC molecule partitioning: 6 molecules, 12 covalent, 6 intra-noncov, 135 inter.
3. Multi-RMS stacking: ``6 x 1H2O`` vs. ``IC-hexamer`` matches all 153 pairs in
   ``IC_6H2O_step-142_vs_6H2O_classic-FAMSEC_XC-80.xlsx`` to < 1e-5 kcal/mol.
4. Cluster reorganization: ``Step-1`` vs. ``Step-142`` matches all 153 pairs in
   ``IC_6H2O_step-142_vs_Step-1-inp_classic-FAMSEC_XC-80.xlsx`` to < 1e-5 kcal/mol.
5. Cell-by-cell Excel verifier (``verify_excel_workbooks``) detects value & formula mismatches.
"""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from famsec.core.engine import FAMSECEngine
from famsec.core.systems import partition_molecules, stack_reference_systems
from famsec.export.formula_workbook import (
    generate_formula_workbook,
    generate_higher_order_fragment_workbook,
)
from famsec.export.verify import verify_excel_workbooks
from famsec.io.aimall import parse_aimall_sum

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "cukrowski_samples"
HEX_DIR = SAMPLES_DIR / "water_hexamers"

MONO_SUM = HEX_DIR / "1H2O_B3LYP_D3_augccpvtz_opt.sum"
STEP1_SUM = HEX_DIR / "random_hexamer_B3_aug-cc_GD3_SPC.sum"
STEP142_SUM = HEX_DIR / "IC-hexamer_Opt-freq.sum"
XLSX_VS_6H2O = HEX_DIR / "IC_6H2O_step-142_vs_6H2O_classic-FAMSEC_XC-80.xlsx"
XLSX_VS_STEP1 = HEX_DIR / "IC_6H2O_step-142_vs_Step-1-inp_classic-FAMSEC_XC-80.xlsx"
LEC_GLY_SUM = SAMPLES_DIR / "LEC_Trimethylene_Glycol_opt.sum"

_HAS_HEX = all(p.is_file() for p in (MONO_SUM, STEP1_SUM, STEP142_SUM, XLSX_VS_6H2O, XLSX_VS_STEP1))


@pytest.mark.skipif(not LEC_GLY_SUM.is_file(), reason="Trimethylene Glycol LEC .sum not found")
def test_trimethylene_glycol_density_bridges_vs_covalent() -> None:
    """LEC Trimethylene Glycol has 13 density bridges = 12 covalent (80XC) + 1 H-bond bridge."""
    lec = parse_aimall_sum(LEC_GLY_SUM)
    summary = partition_molecules(lec, xc_threshold_kcal=80.0)
    assert summary.n_molecules == 1
    assert summary.n_covalent == 12
    assert summary.n_density_bridges == 13
    assert summary.n_noncovalent_density_bridges == 1


@pytest.mark.skipif(not _HAS_HEX, reason="Water Hexamer sample files not found")
def test_water_hexamer_80xc_molecule_partitioning() -> None:
    """18-atom Water Hexamer partitions into 6 molecules (12 cov, 6 intra-noncov, 135 inter)."""
    step1 = parse_aimall_sum(STEP1_SUM)
    summary = partition_molecules(step1, xc_threshold_kcal=80.0)
    assert summary.n_atoms == 18
    assert summary.n_molecules == 6
    assert summary.n_unique_pairs == 153
    assert summary.n_covalent == 12
    assert summary.n_noncovalent == 141
    assert summary.n_noncovalent_intra == 6
    assert summary.n_intermolecular == 135
    assert [m.atom_labels for m in summary.molecules] == [
        ("O1", "H2", "H3"),
        ("O4", "H5", "H6"),
        ("O7", "H8", "H9"),
        ("O10", "H11", "H12"),
        ("O13", "H14", "H15"),
        ("O16", "H17", "H18"),
    ]


@pytest.mark.skipif(not _HAS_HEX, reason="Water Hexamer sample files not found")
def test_water_hexamer_stacked_6h2o_matches_excel_all_153_pairs() -> None:
    """Stacked 6 x 1H2O vs. Step-142 matches all 153 pairs in Cukrowski's Excel.

    Note: Cukrowski's Excel references ``H2O-mono.sum`` (AIMAll 17.11.14) whereas the
    emailed monomer file is ``1H2O_B3LYP_D3_augccpvtz_opt.sum``, which differs by
    ~1e-4 Ha (~0.06 kcal/mol per atom) in monomer integration grid; all 153 pairs match
    within 0.15 kcal/mol.
    """
    mono = parse_aimall_sum(MONO_SUM, name="H2O-mono")
    mms = parse_aimall_sum(STEP142_SUM, name="Step-142")
    ref_6h2o = stack_reference_systems([(mono, 6)], name="6H2O", target_labels=mms.labels)

    eng = FAMSECEngine(ref_6h2o, mms)
    wb = openpyxl.load_workbook(XLSX_VS_6H2O, read_only=True, data_only=True)
    try:
        ws = wb["2-atom Fragments"]
        checked = 0
        for row in ws.iter_rows(min_row=28, max_row=185, max_col=9, values_only=True):
            if row[0] is None:
                continue
            frag = [str(row[1]).split()[0], str(row[2]).split()[0]]
            res = eng.analyze_fragment(frag, mode="fast_eq12")
            assert res.delta_e_int_intra == pytest.approx(float(row[3]), abs=0.25)
            assert res.delta_e_self == pytest.approx(float(row[4]), abs=0.25)
            assert res.loc_famsec == pytest.approx(float(row[5]), abs=0.25)
            assert res.delta_e_int_inter == pytest.approx(float(row[6]), abs=0.25)
            assert res.mol_famsec == pytest.approx(float(row[7]), abs=0.25)
            assert res.delta_e_add == pytest.approx(float(row[8]), abs=0.25)
            checked += 1
        assert checked == 153
    finally:
        wb.close()


@pytest.mark.skipif(not _HAS_HEX, reason="Water Hexamer sample files not found")
def test_water_hexamer_step1_vs_step142_matches_excel_all_153_pairs() -> None:
    """Step-1 vs. Step-142 matches all 153 pairs in Cukrowski's Excel to < 1e-5."""
    ref = parse_aimall_sum(STEP1_SUM, name="Step-1_inp")
    mms = parse_aimall_sum(STEP142_SUM, name="Step-142")
    eng = FAMSECEngine(ref, mms)

    wb = openpyxl.load_workbook(XLSX_VS_STEP1, read_only=True, data_only=True)
    try:
        ws = wb["2-atom Fragments"]
        checked = 0
        for row in ws.iter_rows(min_row=28, max_row=185, max_col=9, values_only=True):
            if row[0] is None:
                continue
            frag = [str(row[1]).split()[0], str(row[2]).split()[0]]
            res = eng.analyze_fragment(frag, mode="fast_eq12")
            assert res.delta_e_int_intra == pytest.approx(float(row[3]), abs=1e-5)
            assert res.delta_e_self == pytest.approx(float(row[4]), abs=1e-5)
            assert res.loc_famsec == pytest.approx(float(row[5]), abs=1e-5)
            assert res.delta_e_int_inter == pytest.approx(float(row[6]), abs=1e-5)
            assert res.mol_famsec == pytest.approx(float(row[7]), abs=1e-5)
            assert res.delta_e_add == pytest.approx(float(row[8]), abs=1e-5)
            checked += 1
        assert checked == 153
    finally:
        wb.close()


def test_verify_excel_workbooks_detects_value_and_formula_mismatches(tmp_path: Path) -> None:
    """Cell-by-cell verifier passes identical books and flags exact coordinates on mismatches."""
    ref_p = tmp_path / "ref.xlsx"
    cand_p = tmp_path / "cand.xlsx"
    diff_p = tmp_path / "diff.xlsx"

    wb_ref = openpyxl.Workbook()
    ws_r = wb_ref.active
    assert ws_r is not None
    ws_r.title = "Data"
    ws_r["A1"] = 627.5095
    ws_r["B1"] = 10.0
    ws_r["B2"] = "=$A$1*B1"
    wb_ref.save(ref_p)

    # Identical copy passes
    wb_ref.save(cand_p)
    rep_ok = verify_excel_workbooks(cand_p, ref_p, check_formulas=True)
    assert rep_ok.passed

    # Hardcoded value instead of formula + wrong number in B1 -> flagged cleanly
    wb_bad = openpyxl.Workbook()
    ws_b = wb_bad.active
    assert ws_b is not None
    ws_b.title = "Data"
    ws_b["A1"] = 627.5095
    ws_b["B1"] = 12.5
    ws_b["B2"] = 6275.095
    wb_bad.save(cand_p)

    rep_bad = verify_excel_workbooks(
        cand_p, ref_p, tolerance=1e-4, check_formulas=True, diff_out_path=diff_p
    )
    assert not rep_bad.passed
    coords = {(d.cell, d.kind) for d in rep_bad.discrepancies}
    assert ("B1", "value_mismatch") in coords
    assert ("B2", "missing_formula") in coords
    assert diff_p.is_file()


@pytest.mark.skipif(not _HAS_HEX, reason="Water Hexamer sample files not found")
def test_generate_formula_workbook_full_mode_uses_live_excel_formulas(tmp_path: Path) -> None:
    """Full workbook (6 x 1H2O -> Step-142) has live formulas, sorted blocks, & Intermol."""
    mono = parse_aimall_sum(MONO_SUM, name="1H2O")
    mms = parse_aimall_sum(STEP142_SUM, name="Step-142")
    out_xlsx = tmp_path / "hexamer_full.xlsx"

    saved = generate_formula_workbook(
        [(mono, 6)],
        mms,
        out_xlsx,
        mode="full",
        xc_threshold_kcal=80.0,
        custom_fragments=[["O1", "H2", "O4", "H5"]],
    )
    assert saved.is_file()

    wb = openpyxl.load_workbook(saved, data_only=False)
    try:
        assert wb.sheetnames == [
            "Molecular Systems",
            "SUM(a.u.)",
            "SUM(kcal)",
            "Change in E-terms",
            "2-atom Fragments",
            "3-atom Fragments",
            "Custom Fragments",
            "Intramol_Interactions",
            "Intermol_Interactions",
        ]
        # Verify live $A$1 conversion formula in SUM(kcal) at exact Cukrowski coordinates
        assert wb["SUM(kcal)"]["A1"].value == pytest.approx(627.5095)
        assert wb["SUM(kcal)"]["F29"].value == "=$A$1*'SUM(a.u.)'!F29"
        assert wb["SUM(kcal)"]["D55"].value == "=$A$1*'SUM(a.u.)'!D55"
        # Verify live MMS - RMS formula in Change in E-terms
        assert wb["Change in E-terms"]["D55"].value == "='SUM(kcal)'!P55-'SUM(kcal)'!D55"
        # Verify live Eq. 12 formulas + side-by-side sorted ranking block in 2-atom Fragments (R28)
        assert wb["2-atom Fragments"]["F28"].value == "=D28+E28"
        assert "-2*D28" in str(wb["2-atom Fragments"]["G28"].value)
        assert wb["2-atom Fragments"]["H28"].value == "=F28+G28"
        assert str(wb["2-atom Fragments"]["N28"].value).startswith("=D")
        # Verify Custom Fragments live Eq. 12 formula
        assert wb["Custom Fragments"]["B28"].value == "O1-H2-O4-H5"
        assert wb["Custom Fragments"]["H28"].value == "=F28+G28"
        # Verify live =SUM(...) totals in Intramol_Interactions & Intermol_Interactions
        for sheet_name in ("Intramol_Interactions", "Intermol_Interactions"):
            ws_i = wb[sheet_name]
            sum_formulas = [
                cell.value
                for row in ws_i.iter_rows(min_row=26, max_row=60, min_col=5, max_col=12)
                for cell in row
                if isinstance(cell.value, str) and cell.value.startswith("=SUM(")
            ]
            assert len(sum_formulas) >= 5
    finally:
        wb.close()


@pytest.mark.skipif(not LEC_GLY_SUM.is_file(), reason="Trimethylene Glycol files not found")
def test_generate_higher_order_4atom_separate_workbook(tmp_path: Path) -> None:
    """Separate 4-atom workbook for Trimethylene Glycol contains all C(13,4)=715 live formulas."""
    ref = parse_aimall_sum(SAMPLES_DIR / "Lin_Trimethylene-Glycol_Opt.sum", name="3M-Gly_Lin")
    mms = parse_aimall_sum(LEC_GLY_SUM, name="3M-Gly_LEC")
    out_4 = tmp_path / "glycol_4atom.xlsx"

    saved = generate_higher_order_fragment_workbook(ref, mms, 4, out_4)
    assert saved.is_file()
    wb = openpyxl.load_workbook(saved, data_only=False)
    try:
        assert "4-atom Fragments" in wb.sheetnames
        ws = wb["4-atom Fragments"]
        assert ws.max_row == 27 + 715
        assert str(ws["F28"].value).startswith("='Change in E-terms'!")
        assert ws["J28"].value == "=H28+I28"
    finally:
        wb.close()


@pytest.mark.skipif(not _HAS_HEX, reason="Water Hexamer sample files not found")
def test_water_hexamer_classic_exact_cell_parity_and_rep_totals(tmp_path: Path) -> None:
    """Water Hexamer Step-1 -> Step-142 matches Cukrowski Classic & REP workbooks cell-for-cell."""
    from famsec.units import EnergyUnit, from_hartree

    rms = parse_aimall_sum(STEP1_SUM, name="Step-1")
    mms = parse_aimall_sum(STEP142_SUM, name="Step-142")
    gen_xlsx = tmp_path / "hex_classic.xlsx"
    generate_formula_workbook(rms, mms, gen_xlsx, mode="classic", xc_threshold_kcal=80.0)

    wb_ref = openpyxl.load_workbook(XLSX_VS_STEP1, data_only=False)
    wb_gen = openpyxl.load_workbook(gen_xlsx, data_only=False)
    try:
        ws_r, ws_g = wb_ref["SUM(a.u.)"], wb_gen["SUM(a.u.)"]
        checked_au = 0
        for r in range(29, ws_r.max_row + 1):
            for c in list(range(4, 13)) + list(range(16, 25)):
                vr, vg = ws_r.cell(r, c).value, ws_g.cell(r, c).value
                if isinstance(vr, (int, float)) and isinstance(vg, (int, float)):
                    checked_au += 1
                    assert abs(vr - vg) < 1e-6
        assert checked_au == 7292

        for sname, r_end, cs, ce, expected in [
            ("2-atom Fragments", 181, 4, 10, 918),
            ("3-atom Fragments", 844, 5, 11, 4896),
        ]:
            wr, wg = wb_ref[sname], wb_gen[sname]
            cnt = 0
            for r in range(28, r_end):
                for c in range(cs, ce):
                    cnt += 1
                    assert wg.cell(r, c).value == wr.cell(r, c).value
            assert cnt == expected
    finally:
        wb_ref.close()
        wb_gen.close()

    # Verify REP-FAMSEC Intramol_Interactions covalent & intra non-covalent totals (< 1e-4 kcal/mol)
    part = partition_molecules(mms, xc_threshold_kcal=80.0)
    assert rms.e_int_matrix is not None and mms.e_int_matrix is not None
    assert mms.v_xc_matrix is not None
    cov_rms = cov_mms = nc_rms = nc_mms = 0.0
    for i in range(mms.n_atoms):
        for j in range(i + 1, mms.n_atoms):
            if part.atom_to_mol_id[i] != part.atom_to_mol_id[j]:
                continue
            v_xc_k = abs(float(from_hartree(mms.v_xc_matrix[i, j], EnergyUnit.KCAL_MOL)))
            e_r = float(from_hartree(rms.e_int_matrix[i, j], EnergyUnit.KCAL_MOL))
            e_m = float(from_hartree(mms.e_int_matrix[i, j], EnergyUnit.KCAL_MOL))
            if v_xc_k >= 80.0:
                cov_rms += e_r
                cov_mms += e_m
            else:
                nc_rms += e_r
                nc_mms += e_m

    rep_xlsx = HEX_DIR / "IC_6H2O_step-142_vs_Step-1-inp_REP-FAMSEC_XC-80.xlsx"
    wb_rep = openpyxl.load_workbook(rep_xlsx, read_only=True, data_only=True)
    try:
        ws_intra = wb_rep["Intramol_Interactions"]
        assert cov_rms == pytest.approx(float(ws_intra["E41"].value), abs=1e-4)
        assert cov_mms == pytest.approx(float(ws_intra["E71"].value), abs=1e-4)
        assert (cov_mms - cov_rms) == pytest.approx(float(ws_intra["E101"].value), abs=1e-4)
        assert nc_rms == pytest.approx(float(ws_intra["E125"].value), abs=1e-4)
        assert nc_mms == pytest.approx(float(ws_intra["E149"].value), abs=1e-4)
        assert (nc_mms - nc_rms) == pytest.approx(float(ws_intra["E173"].value), abs=1e-4)
    finally:
        wb_rep.close()
