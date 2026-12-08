"""Regression tests against Prof. Cukrowski's real Trimethylene Glycol AIMAll .sum & Excel files.

Verifies exact reproduction (< 1e-5 kcal/mol) of all 78 2-atom fragments and all 286
3-atom fragments from ``3M-Gly_LRC-vs-Lin_classic-FAMSEC-80XC.xlsx``, plus full
``E_int``, ``V_cl``, and ``V_xc`` matrix extraction from the AIMAll 19.10.12 ``.sum`` files.
"""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from famsec.core.engine import FAMSECEngine
from famsec.core.interactions import classify_interactions
from famsec.export.formula_workbook import generate_formula_workbook
from famsec.io.aimall import parse_aimall_sum

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "cukrowski_samples"
REF_SUM = SAMPLES_DIR / "Lin_Trimethylene-Glycol_Opt.sum"
FIN_SUM = SAMPLES_DIR / "LEC_Trimethylene_Glycol_opt.sum"
CLASSIC_XLSX = SAMPLES_DIR / "3M-Gly_LRC-vs-Lin_classic-FAMSEC-80XC.xlsx"

_HAS_SAMPLES = REF_SUM.is_file() and FIN_SUM.is_file() and CLASSIC_XLSX.is_file()


@pytest.mark.skipif(not _HAS_SAMPLES, reason="Cukrowski Trimethylene Glycol sample files not found")
def test_cukrowski_trimethylene_glycol_all_78_pairs_and_286_triples() -> None:
    """All 78 pairs and 286 triples match Cukrowski's classic-FAMSEC Excel to < 1e-5 kcal/mol."""
    ref = parse_aimall_sum(REF_SUM, name="3M-Gly_Lin")
    fin = parse_aimall_sum(FIN_SUM, name="3M-Gly_LEC")

    assert ref.n_atoms == 13
    assert fin.n_atoms == 13
    assert ref.has_full_e_int_matrix()
    assert fin.has_full_e_int_matrix()
    assert ref.has_full_components()
    assert fin.has_full_components()

    eng = FAMSECEngine(ref, fin)
    wb = openpyxl.load_workbook(CLASSIC_XLSX, read_only=True, data_only=True)
    try:
        ws2 = wb["2-atom Fragments"]
        checked_2 = 0
        for row in ws2.iter_rows(min_row=28, max_row=105, max_col=9, values_only=True):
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
            checked_2 += 1
        assert checked_2 == 78

        ws3 = wb["3-atom Fragments"]
        checked_3 = 0
        for row in ws3.iter_rows(min_row=28, max_row=313, max_col=10, values_only=True):
            if row[0] is None:
                continue
            frag = [
                str(row[1]).split()[0],
                str(row[2]).split()[0],
                str(row[3]).split()[0],
            ]
            res = eng.analyze_fragment(frag, mode="fast_eq12")
            assert res.delta_e_int_intra == pytest.approx(float(row[4]), abs=1e-5)
            assert res.delta_e_self == pytest.approx(float(row[5]), abs=1e-5)
            assert res.loc_famsec == pytest.approx(float(row[6]), abs=1e-5)
            assert res.delta_e_int_inter == pytest.approx(float(row[7]), abs=1e-5)
            assert res.mol_famsec == pytest.approx(float(row[8]), abs=1e-5)
            assert res.delta_e_add == pytest.approx(float(row[9]), abs=1e-5)
            checked_3 += 1
        assert checked_3 == 286
    finally:
        wb.close()


@pytest.mark.skipif(not _HAS_SAMPLES, reason="Cukrowski Trimethylene Glycol sample files not found")
def test_cukrowski_trimethylene_glycol_80xc_classification() -> None:
    """80XC cutoff classifies Trimethylene Glycol into exactly 12 covalent and 66 non-covalent."""
    ref = parse_aimall_sum(REF_SUM, name="3M-Gly_Lin")
    fin = parse_aimall_sum(FIN_SUM, name="3M-Gly_LEC")
    eng = FAMSECEngine(ref, fin)

    rep = classify_interactions(eng, xc_threshold_kcal=80.0)
    assert rep.covalent_totals.count == 12
    assert rep.non_covalent_totals.count == 66
    assert len(rep.pairs) == 78
    # Verify total E_int = V_cl + V_xc across both groups
    assert rep.covalent_totals.delta_v_cl + rep.covalent_totals.delta_v_xc == pytest.approx(
        rep.covalent_totals.delta_e_int, abs=1e-6
    )
    assert rep.non_covalent_totals.delta_v_cl + rep.non_covalent_totals.delta_v_xc == pytest.approx(
        rep.non_covalent_totals.delta_e_int, abs=1e-6
    )


@pytest.mark.skipif(not _HAS_SAMPLES, reason="Cukrowski Trimethylene Glycol sample files not found")
def test_cukrowski_trimethylene_glycol_qtaim_atomic_changes() -> None:
    """QTAIM Δq(A), ΔL(A), and ΔK_Scaled(A) match Cukrowski's 'Change in E-terms' sheet."""
    from famsec.units import EnergyUnit, from_hartree

    ref = parse_aimall_sum(REF_SUM, name="3M-Gly_Lin")
    fin = parse_aimall_sum(FIN_SUM, name="3M-Gly_LEC")

    wb = openpyxl.load_workbook(CLASSIC_XLSX, read_only=True, data_only=True)
    try:
        ws = wb["Change in E-terms"]
        checked = 0
        for idx, row in enumerate(
            ws.iter_rows(min_row=29, max_row=41, max_col=6, values_only=True)
        ):
            ref_a = ref.atoms[idx]
            fin_a = fin.atoms[idx]
            assert ref_a.charge is not None and fin_a.charge is not None
            assert ref_a.lagrangian is not None and fin_a.lagrangian is not None
            assert ref_a.k_scaled is not None and fin_a.k_scaled is not None
            assert fin_a.charge - ref_a.charge == pytest.approx(float(row[3]), abs=1e-6)
            assert fin_a.lagrangian - ref_a.lagrangian == pytest.approx(float(row[4]), abs=1e-7)
            dk = from_hartree(fin_a.k_scaled - ref_a.k_scaled, EnergyUnit.KCAL_MOL)
            assert dk == pytest.approx(float(row[5]), abs=1e-5)
            checked += 1
        assert checked == 13
    finally:
        wb.close()


@pytest.mark.skipif(not _HAS_SAMPLES, reason="Cukrowski Trimethylene Glycol sample files not found")
def test_formula_workbook_exact_cell_parity_against_cukrowski_classic(tmp_path: Path) -> None:
    """Generated Classic workbook matches Cukrowski's Excel cell-for-cell with 0 discrepancies.

    Checks:
      - All 3,902 raw numeric Hartree cells in ``SUM(a.u.)`` (< 1e-6 Ha).
      - All 5,708 live Excel conversion formulas in ``SUM(kcal)`` (exact string match).
      - All 468 live Eq. 12 formulas in ``2-atom Fragments`` (exact string match).
      - All 1,716 live Eq. 12 formulas in ``3-atom Fragments`` (exact string match).
    """
    ref = parse_aimall_sum(REF_SUM, name="3M-Gly_Lin")
    mms = parse_aimall_sum(FIN_SUM, name="3M-Gly_LEC")
    gen_xlsx = tmp_path / "gen_classic.xlsx"
    generate_formula_workbook(ref, mms, gen_xlsx, mode="classic", xc_threshold_kcal=80.0)

    wb_ref = openpyxl.load_workbook(CLASSIC_XLSX, data_only=False)
    wb_gen = openpyxl.load_workbook(gen_xlsx, data_only=False)
    try:
        assert wb_gen.sheetnames == wb_ref.sheetnames

        # 1. SUM(a.u.) raw numeric values across all 6 blocks
        ws_r, ws_g = wb_ref["SUM(a.u.)"], wb_gen["SUM(a.u.)"]
        checked_au = 0
        for r in range(29, 430):
            for c in list(range(4, 13)) + list(range(16, 25)):
                vr, vg = ws_r.cell(r, c).value, ws_g.cell(r, c).value
                if isinstance(vr, (int, float)) and isinstance(vg, (int, float)):
                    checked_au += 1
                    assert abs(vr - vg) < 1e-6, f"SUM(a.u.) R{r}C{c}: {vg} != {vr}"
        assert checked_au == 3902

        # 2. SUM(kcal) exact live Excel formulas
        ws_kr, ws_kg = wb_ref["SUM(kcal)"], wb_gen["SUM(kcal)"]
        checked_kcal = 0
        for r in range(29, 431):
            for c in list(range(3, 13)) + list(range(15, 25)):
                fr, fg = ws_kr.cell(r, c).value, ws_kg.cell(r, c).value
                if isinstance(fr, str) and fr.startswith("="):
                    checked_kcal += 1
                    assert fg == fr, f"SUM(kcal) R{r}C{c}: {fg!r} != {fr!r}"
        assert checked_kcal == 5708

        # 3. 2-atom & 3-atom Fragments exact live Eq. 12 formulas
        for sname, r_end, c_start, c_end, expected_cnt in [
            ("2-atom Fragments", 106, 4, 10, 468),
            ("3-atom Fragments", 314, 5, 11, 1716),
        ]:
            wr, wg = wb_ref[sname], wb_gen[sname]
            cnt = 0
            for r in range(28, r_end):
                for c in range(c_start, c_end):
                    cnt += 1
                    assert wg.cell(r, c).value == wr.cell(r, c).value, (
                        f"{sname} R{r}C{c}: {wg.cell(r, c).value!r} != {wr.cell(r, c).value!r}"
                    )
            assert cnt == expected_cnt
    finally:
        wb_ref.close()
        wb_gen.close()
