"""Published 2015 FAMSEC numerical benchmarks from Cukrowski (2015).

Reference:
    Cukrowski, I., *Comput. Theor. Chem.* **2015**, *1066*, 62-75 (+ SI Tables S1-S4,
    Main Tables 8-9; MP2/6-311++G(d,p)).

All raw atomic energies (``E_add``, ``E_self``) are entered verbatim in Hartree from
SI Tables S1-S4; pairwise ``ΔE_int(A,B)`` and per-atom ``ΔE_int(A,R)`` are entered from
Tables 8-9 in kcal/mol and converted to Hartree via ``HARTREE_TO_KCAL = 627.5095``.
Tolerance of ±0.15 kcal/mol accounts for 4-decimal Hartree table rounding in SI.
"""

from __future__ import annotations

import numpy as np
import pytest

from famsec.core.engine import FAMSECEngine
from famsec.models import AtomIQA, MoleculeIQA
from famsec.units import EnergyUnit, to_hartree

TOL_KCAL = 0.15
# Eq. 11 computes 2 * ΔE_add(G) - loc_FAMSEC(G), which doubles the 4-decimal Hartree
# rounding uncertainty present in SI Tables S1-S4 (±0.0001 Ha -> ~±0.13 kcal/mol * 2).
TOL_EQ11_KCAL = 0.20


def _build_pair_benchmark_states(
    system_name: str,
    label_a: str,
    label_b: str,
    *,
    a_ref_add: float,
    a_ref_self: float,
    a_fin_add: float,
    a_fin_self: float,
    b_ref_add: float,
    b_ref_self: float,
    b_fin_add: float,
    b_fin_self: float,
    delta_e_int_ab_kcal: float,
    delta_e_int_ar_kcal: float,
    delta_e_int_br_kcal: float,
    delta_v_cl_ab_kcal: float | None = None,
    delta_v_xc_ab_kcal: float | None = None,
) -> tuple[MoleculeIQA, MoleculeIQA]:
    """Build partial-IQA ref/fin ``MoleculeIQA`` states for a 2-atom benchmark fragment.

    A placeholder third atom ``X`` represents the molecular complement ``H`` so
    ``len(G) < N`` while only partial-IQA terms for ``{A, B}`` are provided.
    """
    # Place 0.0 in ref and exact Δ in fin for interaction quantities (only Δ enters FAMSEC)
    d_ab_ha = to_hartree(delta_e_int_ab_kcal, EnergyUnit.KCAL_MOL)
    d_ar_ha = to_hartree(delta_e_int_ar_kcal, EnergyUnit.KCAL_MOL)
    d_br_ha = to_hartree(delta_e_int_br_kcal, EnergyUnit.KCAL_MOL)

    ref_atoms = [
        AtomIQA(index=0, label=label_a, e_self=a_ref_self, e_add=a_ref_add, e_int_half_sum=0.0),
        AtomIQA(index=1, label=label_b, e_self=b_ref_self, e_add=b_ref_add, e_int_half_sum=0.0),
        AtomIQA(index=2, label="C99", e_self=0.0, e_add=0.0, e_int_half_sum=0.0),
    ]
    fin_atoms = [
        AtomIQA(
            index=0,
            label=label_a,
            e_self=a_fin_self,
            e_add=a_fin_add,
            e_int_half_sum=0.5 * d_ar_ha,
        ),
        AtomIQA(
            index=1,
            label=label_b,
            e_self=b_fin_self,
            e_add=b_fin_add,
            e_int_half_sum=0.5 * d_br_ha,
        ),
        AtomIQA(index=2, label="C99", e_self=0.0, e_add=0.0, e_int_half_sum=0.0),
    ]

    ref_mat = np.full((3, 3), np.nan, dtype=np.float64)
    np.fill_diagonal(ref_mat, 0.0)
    ref_mat[0, 1] = ref_mat[1, 0] = 0.0

    fin_mat = np.full((3, 3), np.nan, dtype=np.float64)
    np.fill_diagonal(fin_mat, 0.0)
    fin_mat[0, 1] = fin_mat[1, 0] = d_ab_ha

    ref_vcl = fin_vcl = ref_vxc = fin_vxc = None
    if delta_v_cl_ab_kcal is not None and delta_v_xc_ab_kcal is not None:
        ref_vcl = np.full((3, 3), np.nan, dtype=np.float64)
        np.fill_diagonal(ref_vcl, 0.0)
        ref_vcl[0, 1] = ref_vcl[1, 0] = 0.0
        fin_vcl = np.full((3, 3), np.nan, dtype=np.float64)
        np.fill_diagonal(fin_vcl, 0.0)
        fin_vcl[0, 1] = fin_vcl[1, 0] = to_hartree(delta_v_cl_ab_kcal, EnergyUnit.KCAL_MOL)

        ref_vxc = np.full((3, 3), np.nan, dtype=np.float64)
        np.fill_diagonal(ref_vxc, 0.0)
        ref_vxc[0, 1] = ref_vxc[1, 0] = 0.0
        fin_vxc = np.full((3, 3), np.nan, dtype=np.float64)
        np.fill_diagonal(fin_vxc, 0.0)
        fin_vxc[0, 1] = fin_vxc[1, 0] = to_hartree(delta_v_xc_ab_kcal, EnergyUnit.KCAL_MOL)

    ref = MoleculeIQA(
        name=f"{system_name}_ref",
        atoms=ref_atoms,
        e_int_matrix=ref_mat,
        v_cl_matrix=ref_vcl,
        v_xc_matrix=ref_vxc,
    )
    fin = MoleculeIQA(
        name=f"{system_name}_fin",
        atoms=fin_atoms,
        e_int_matrix=fin_mat,
        v_cl_matrix=fin_vcl,
        v_xc_matrix=fin_vxc,
    )
    return ref, fin


def test_benchmark_hen_n7_h11() -> None:
    """Cukrowski (2015) Hen {N7, H11} benchmark (SI Table S1, Tables 8-9)."""
    ref, fin = _build_pair_benchmark_states(
        "Hen",
        "N7",
        "H11",
        a_ref_add=-54.9627,
        a_ref_self=-54.2530,
        a_fin_add=-54.9933,
        a_fin_self=-54.2318,
        b_ref_add=-0.4387,
        b_ref_self=-0.3580,
        b_fin_add=-0.4429,
        b_fin_self=-0.3443,
        delta_e_int_ab_kcal=-54.7,
        delta_e_int_ar_kcal=-65.0,
        delta_e_int_br_kcal=-22.4,
        delta_v_cl_ab_kcal=-45.2,
        delta_v_xc_ab_kcal=-9.5,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        tol_inter = TOL_EQ11_KCAL if mode == "fast_eq11" else TOL_KCAL
        res = engine.analyze_fragment(["N7", "H11"], mode=mode)
        assert res.delta_e_add == pytest.approx(-21.8, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(+21.9, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(-54.7, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(-32.9, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(+22.1, abs=tol_inter)
        assert res.mol_famsec == pytest.approx(-10.8, abs=tol_inter)
        assert res.delta_v_cl_intra == pytest.approx(-45.2, abs=1e-6)
        assert res.delta_v_xc_intra == pytest.approx(-9.5, abs=1e-6)


def test_benchmark_hea_o7_h12() -> None:
    """Cukrowski (2015) Hea {O7, H12} benchmark (SI Table S2, Tables 8-9)."""
    ref, fin = _build_pair_benchmark_states(
        "Hea",
        "O7",
        "H12",
        a_ref_add=-75.4447,
        a_ref_self=-74.7828,
        a_fin_add=-75.4644,
        a_fin_self=-74.7732,
        b_ref_add=-0.4368,
        b_ref_self=-0.3568,
        b_fin_add=-0.4413,
        b_fin_self=-0.3509,
        delta_e_int_ab_kcal=-37.8,
        delta_e_int_ar_kcal=-36.8,
        delta_e_int_br_kcal=-13.0,
        delta_v_cl_ab_kcal=-33.8,
        delta_v_xc_ab_kcal=-4.0,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        res = engine.analyze_fragment(["O7", "H12"], mode=mode)
        assert res.delta_e_add == pytest.approx(-15.2, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(+9.8, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(-37.8, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(-28.0, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(+25.8, abs=TOL_KCAL)
        assert res.mol_famsec == pytest.approx(-2.3, abs=TOL_KCAL)
        assert res.delta_v_cl_intra == pytest.approx(-33.8, abs=1e-6)
        assert res.delta_v_xc_intra == pytest.approx(-4.0, abs=1e-6)


def test_benchmark_gc_o7_o9_with_table8_erratum() -> None:
    """Cukrowski (2015) gc {O7, O9} benchmark (SI Table S3, Tables 8-9).

    Erratum note:
        Published Table 8 in Cukrowski (2015) prints ``ΔE_int(O7, H) = -8.6 kcal/mol``
        by typographical error. Given ``ΔE_int(O7, R) = +19.7 kcal/mol`` and
        ``ΔE_int(O7, O9) = +25.8 kcal/mol``, the mathematically exact value is
        ``ΔE_int(O7, H) = 19.7 - 25.8 = -6.1 kcal/mol``, which doubles by symmetry to
        ``ΔE_int(G, H) = -12.2 kcal/mol`` (matching the published Table 9 total).
    """
    ref, fin = _build_pair_benchmark_states(
        "gc",
        "O7",
        "O9",
        a_ref_add=-75.3658,
        a_ref_self=-74.7813,
        a_fin_add=-75.3504,
        a_fin_self=-74.7816,
        b_ref_add=-75.3658,
        b_ref_self=-74.7813,
        b_fin_add=-75.3506,
        b_fin_self=-74.7817,
        delta_e_int_ab_kcal=+25.8,
        delta_e_int_ar_kcal=+19.7,
        delta_e_int_br_kcal=+19.7,
        delta_v_cl_ab_kcal=+34.0,
        delta_v_xc_ab_kcal=-8.2,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        res = engine.analyze_fragment(["O7", "O9"], mode=mode)
        assert res.delta_e_add == pytest.approx(+19.2, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(-0.5, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(+25.8, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(+25.3, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(-12.2, abs=TOL_KCAL)
        assert res.mol_famsec == pytest.approx(+13.1, abs=TOL_KCAL)
        assert res.delta_v_cl_intra == pytest.approx(+34.0, abs=1e-6)
        assert res.delta_v_xc_intra == pytest.approx(-8.2, abs=1e-6)
        # Verify the exact corrected Table 8 per-atom complement interactions
        assert res.atom_inter_complement["O7"] == pytest.approx(-6.1, abs=1e-6)
        assert res.atom_inter_complement["O9"] == pytest.approx(-6.1, abs=1e-6)


def test_benchmark_bph_h9_h16() -> None:
    """Cukrowski (2015) bph {H9, H16} benchmark (SI Table S4, Tables 8-9)."""
    ref, fin = _build_pair_benchmark_states(
        "bph_H9_H16",
        "H9",
        "H16",
        a_ref_add=-0.5881,
        a_ref_self=-0.4698,
        a_fin_add=-0.5885,
        a_fin_self=-0.4671,
        b_ref_add=-0.5881,
        b_ref_self=-0.4697,
        b_fin_add=-0.5885,
        b_fin_self=-0.4671,
        delta_e_int_ab_kcal=-3.8,
        delta_e_int_ar_kcal=-3.9,
        delta_e_int_br_kcal=-3.9,
        delta_v_cl_ab_kcal=0.0,
        delta_v_xc_ab_kcal=-3.8,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        tol_mol = TOL_EQ11_KCAL if mode == "fast_eq11" else TOL_KCAL
        res = engine.analyze_fragment(["H9", "H16"], mode=mode)
        assert res.delta_e_add == pytest.approx(-0.6, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(+3.3, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(-3.8, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(-0.5, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(-0.2, abs=tol_mol)
        assert res.mol_famsec == pytest.approx(-0.7, abs=tol_mol)
        assert res.delta_v_cl_intra == pytest.approx(0.0, abs=1e-6)
        assert res.delta_v_xc_intra == pytest.approx(-3.8, abs=1e-6)


def test_benchmark_bph_c3_c12() -> None:
    """Cukrowski (2015) bph {C3, C12} benchmark (SI Table S4, Tables 8-9)."""
    ref, fin = _build_pair_benchmark_states(
        "bph_C3_C12",
        "C3",
        "C12",
        a_ref_add=-38.0948,
        a_ref_self=-37.6173,
        a_fin_add=-38.0960,
        a_fin_self=-37.6230,
        b_ref_add=-38.0949,
        b_ref_self=-37.6175,
        b_fin_add=-38.0960,
        b_fin_self=-37.6230,
        delta_e_int_ab_kcal=+1.1,
        delta_e_int_ar_kcal=+5.6,
        delta_e_int_br_kcal=+5.6,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        tol_mol = TOL_EQ11_KCAL if mode == "fast_eq11" else TOL_KCAL
        res = engine.analyze_fragment(["C3", "C12"], mode=mode)
        assert res.delta_e_add == pytest.approx(-1.4, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(-7.0, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(+1.1, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(-5.9, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(+9.1, abs=tol_mol)
        assert res.mol_famsec == pytest.approx(+3.2, abs=tol_mol)


def test_benchmark_bph_c4_c13() -> None:
    """Cukrowski (2015) bph {C4, C13} benchmark (SI Table S4, Tables 8-9)."""
    ref, fin = _build_pair_benchmark_states(
        "bph_C4_C13",
        "C4",
        "C13",
        a_ref_add=-38.0919,
        a_ref_self=-37.6376,
        a_fin_add=-38.0902,
        a_fin_self=-37.6362,
        b_ref_add=-38.0919,
        b_ref_self=-37.6377,
        b_fin_add=-38.0901,
        b_fin_self=-37.6361,
        delta_e_int_ab_kcal=+0.1,
        delta_e_int_ar_kcal=+0.3,
        delta_e_int_br_kcal=+0.3,
    )
    engine = FAMSECEngine(ref, fin)
    for mode in ("fast_eq11", "fast_eq12"):
        res = engine.analyze_fragment(["C4", "C13"], mode=mode)
        assert res.delta_e_add == pytest.approx(+2.2, abs=TOL_KCAL)
        assert res.delta_e_self == pytest.approx(+1.9, abs=TOL_KCAL)
        assert res.delta_e_int_intra == pytest.approx(+0.1, abs=TOL_KCAL)
        assert res.loc_famsec == pytest.approx(+2.0, abs=TOL_KCAL)
        assert res.delta_e_int_inter == pytest.approx(+0.5, abs=TOL_KCAL)
        assert res.mol_famsec == pytest.approx(+2.5, abs=TOL_KCAL)
