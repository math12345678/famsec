"""Algebraic invariants, k-atom generalization, antisymmetry, and diagnostics tests."""

from __future__ import annotations

import numpy as np
import pytest

from famsec.core.engine import FAMSECEngine
from famsec.core.profile import analyze_pathway
from famsec.models import (
    AtomAlignmentError,
    AtomIQA,
    MatrixSymmetryError,
    MissingInteractionDataError,
    MoleculeIQA,
)
from famsec.units import HARTREE_TO_KCAL, HARTREE_TO_KJ, EnergyUnit


def make_exact_synthetic_molecule(
    name: str,
    n_atoms: int,
    seed: int,
    *,
    quadrature_noise_ha: float = 0.0,
) -> MoleculeIQA:
    """Create a self-consistent synthetic ``MoleculeIQA`` with exact ``E_int = V_cl + V_xc``."""
    rng = np.random.default_rng(seed)
    elements = ["C", "N", "O", "H"]
    v_cl_raw = rng.normal(0.0, 0.08, size=(n_atoms, n_atoms))
    v_cl = 0.5 * (v_cl_raw + v_cl_raw.T)
    np.fill_diagonal(v_cl, 0.0)

    v_xc_raw = -np.abs(rng.normal(0.0, 0.04, size=(n_atoms, n_atoms)))
    v_xc = 0.5 * (v_xc_raw + v_xc_raw.T)
    np.fill_diagonal(v_xc, 0.0)

    e_int = v_cl + v_xc
    e_self = rng.uniform(-75.0, -0.4, size=n_atoms)
    e_int_half = 0.5 * np.sum(e_int, axis=1) + quadrature_noise_ha
    e_add = e_self + e_int_half
    pops = rng.uniform(0.5, 8.5, size=n_atoms)

    atoms = [
        AtomIQA(
            index=i,
            label=f"{elements[i % len(elements)]}{i + 1}",
            e_self=float(e_self[i]),
            e_add=float(e_add[i]),
            e_int_half_sum=float(e_int_half[i]),
            population=float(pops[i]),
        )
        for i in range(n_atoms)
    ]
    return MoleculeIQA(
        name=name,
        atoms=atoms,
        e_int_matrix=e_int,
        v_cl_matrix=v_cl,
        v_xc_matrix=v_xc,
    )


@pytest.mark.parametrize("k", [1, 2, 3, 4, 5, 6, 8])
def test_eq7_eq11_eq12_exact_identity_for_general_k(k: int) -> None:
    """Full Matrix (Eq. 7) == Eq. 11 == Eq. 12 to machine precision for k=1..N."""
    ref = make_exact_synthetic_molecule("ref", 8, seed=101)
    fin = make_exact_synthetic_molecule("fin", 8, seed=202)
    engine = FAMSECEngine(ref, fin)
    frag = list(range(k))

    res_full = engine.analyze_fragment(frag, mode="full")
    res_11 = engine.analyze_fragment(frag, mode="fast_eq11")
    res_12 = engine.analyze_fragment(frag, mode="fast_eq12")

    assert res_full.mol_famsec == pytest.approx(res_11.mol_famsec, abs=1e-9)
    assert res_full.mol_famsec == pytest.approx(res_12.mol_famsec, abs=1e-9)
    assert res_full.delta_e_int_inter == pytest.approx(res_11.delta_e_int_inter, abs=1e-9)
    assert res_full.delta_e_int_inter == pytest.approx(res_12.delta_e_int_inter, abs=1e-9)
    assert res_full.diagnostics.residual_eq11_vs_full == pytest.approx(0.0, abs=1e-9)
    assert res_full.diagnostics.residual_eq12_vs_full == pytest.approx(0.0, abs=1e-9)
    assert not res_full.diagnostics.quadrature_warning

    # Check V_cl + V_xc == E_int
    assert res_full.delta_v_cl_intra is not None and res_full.delta_v_xc_intra is not None
    assert res_full.delta_v_cl_inter is not None and res_full.delta_v_xc_inter is not None
    assert res_full.delta_v_cl_intra + res_full.delta_v_xc_intra == pytest.approx(
        res_full.delta_e_int_intra, abs=1e-9
    )
    assert res_full.delta_v_cl_inter + res_full.delta_v_xc_inter == pytest.approx(
        res_full.delta_e_int_inter, abs=1e-9
    )

    # Full molecule G = M must recover ΔE_IQA identically
    if k == 8:
        assert res_full.delta_e_int_inter == pytest.approx(0.0, abs=1e-12)
        assert res_full.mol_famsec == pytest.approx(engine.delta_e_iqa(), abs=1e-9)
        assert res_full.loc_famsec == pytest.approx(engine.delta_e_iqa(), abs=1e-9)


def test_bidirectional_antisymmetry() -> None:
    """Swapping (ref, fin) must negate every Δ quantity identically."""
    ref = make_exact_synthetic_molecule("ref", 7, seed=11)
    fin = make_exact_synthetic_molecule("fin", 7, seed=22)
    fwd = FAMSECEngine(ref, fin).analyze_fragment([0, 2, 5], mode="full")
    rev = FAMSECEngine(ref, fin).swap().analyze_fragment([0, 2, 5], mode="full")

    assert rev.delta_e_add == pytest.approx(-fwd.delta_e_add, abs=1e-11)
    assert rev.delta_e_self == pytest.approx(-fwd.delta_e_self, abs=1e-11)
    assert rev.delta_e_int_intra == pytest.approx(-fwd.delta_e_int_intra, abs=1e-11)
    assert rev.delta_e_int_inter == pytest.approx(-fwd.delta_e_int_inter, abs=1e-11)
    assert rev.loc_famsec == pytest.approx(-fwd.loc_famsec, abs=1e-11)
    assert rev.mol_famsec == pytest.approx(-fwd.mol_famsec, abs=1e-11)
    assert rev.delta_population is not None and fwd.delta_population is not None
    assert rev.delta_population == pytest.approx(-fwd.delta_population, abs=1e-11)
    for lbl in fwd.fragment_labels:
        assert rev.atom_friendliness[lbl] == pytest.approx(-fwd.atom_friendliness[lbl], abs=1e-11)
        assert rev.atom_inter_complement[lbl] == pytest.approx(
            -fwd.atom_inter_complement[lbl], abs=1e-11
        )


def test_quadrature_residual_warning_triggered() -> None:
    """Residuals > 0.5 kcal/mol between Eq. 11/12 and Full Matrix trigger a diagnostic warning."""
    ref = make_exact_synthetic_molecule("ref", 5, seed=31, quadrature_noise_ha=0.0)
    # Inject 0.001 Ha (~0.63 kcal/mol) per-atom noise into fin's reported half-sum
    fin = make_exact_synthetic_molecule("fin", 5, seed=32, quadrature_noise_ha=0.001)
    engine = FAMSECEngine(ref, fin, quadrature_warn_kcal=0.5)
    res = engine.analyze_fragment([0, 1], mode="full")

    assert res.diagnostics.quadrature_warning is True
    assert res.diagnostics.residual_eq11_vs_full is not None
    assert abs(res.diagnostics.residual_eq11_vs_full) > 0.5
    assert any("Quadrature residual" in w for w in res.diagnostics.warnings)


def test_unit_conversions_consistent() -> None:
    """Reporting in Hartree, kcal/mol, and kJ/mol scales by exact unit factors."""
    ref = make_exact_synthetic_molecule("ref", 5, seed=41)
    fin = make_exact_synthetic_molecule("fin", 5, seed=42)
    engine = FAMSECEngine(ref, fin)

    r_ha = engine.analyze_fragment([0, 1], unit=EnergyUnit.HARTREE)
    r_kcal = engine.analyze_fragment([0, 1], unit=EnergyUnit.KCAL_MOL)
    r_kj = engine.analyze_fragment([0, 1], unit=EnergyUnit.KJ_MOL)

    assert r_kcal.mol_famsec == pytest.approx(r_ha.mol_famsec * HARTREE_TO_KCAL, abs=1e-9)
    assert r_kj.mol_famsec == pytest.approx(r_ha.mol_famsec * HARTREE_TO_KJ, abs=1e-9)


def test_multi_state_pathway_telescoping() -> None:
    """Stepwise transitions along out-out -> in-out -> in-in telescope to cumulative."""
    s0 = make_exact_synthetic_molecule("out-out", 6, seed=51)
    s1 = make_exact_synthetic_molecule("in-out", 6, seed=52)
    s2 = make_exact_synthetic_molecule("in-in", 6, seed=53)

    profile = analyze_pathway([s0, s1, s2], fragment=[0, 1])
    assert len(profile.steps) == 2
    step1, step2 = profile.steps

    assert step1.step_result.mol_famsec + step2.step_result.mol_famsec == pytest.approx(
        step2.cumulative_result.mol_famsec, abs=1e-9
    )
    df = profile.to_dataframe()
    assert len(df) == 2
    assert list(df["transition"]) == ["out-out -> in-out", "in-out -> in-in"]


def test_validation_guardrails() -> None:
    """Non-symmetric matrices, missing full matrices, and atom mismatches fail loudly."""
    atoms = [AtomIQA(index=0, label="C1", e_self=-37.5), AtomIQA(index=1, label="H2", e_self=-0.5)]

    with pytest.raises(MatrixSymmetryError, match="not symmetric"):
        MoleculeIQA(name="bad_sym", atoms=atoms, e_int_matrix=np.array([[0.0, 0.1], [-0.1, 0.0]]))

    with pytest.raises(MatrixSymmetryError, match="zero diagonal"):
        MoleculeIQA(name="bad_diag", atoms=atoms, e_int_matrix=np.array([[0.05, 0.0], [0.0, 0.0]]))

    # Missing full matrix in Full Mode suggests Fast Mode
    mol_no_mat = MoleculeIQA(name="partial", atoms=atoms)
    engine = FAMSECEngine(mol_no_mat, mol_no_mat)
    with pytest.raises(MissingInteractionDataError, match="fast_eq11"):
        engine.analyze_fragment([0, 1], mode="full")

    # Atom count mismatch
    ref = make_exact_synthetic_molecule("r", 4, seed=1)
    fin_diff = make_exact_synthetic_molecule("f", 5, seed=2)
    with pytest.raises(AtomAlignmentError, match="Atom count mismatch"):
        FAMSECEngine(ref, fin_diff)
