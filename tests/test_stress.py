"""Stress and scaling tests for large molecules, multi-RMS clusters, and adversarial inputs."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from famsec.core.engine import FAMSECEngine
from famsec.core.interactions import classify_interactions
from famsec.core.scanner import FAMSECScanner
from famsec.core.systems import partition_molecules, stack_reference_systems
from famsec.export.formula_workbook import generate_formula_workbook
from famsec.io.aimall import parse_aimall_sum
from famsec.models import AtomIQA, MoleculeIQA
from famsec.units import EnergyUnit


def _synthetic_cluster(n_atoms: int, n_mols: int, seed: int) -> tuple[MoleculeIQA, MoleculeIQA]:
    rng = np.random.default_rng(seed)
    elems = ["C", "H", "O", "N"]
    labels = [f"{elems[i % len(elems)]}{i + 1}" for i in range(n_atoms)]
    chunk = max(1, n_atoms // n_mols)

    def _one(name: str, shift: float) -> MoleculeIQA:
        v_xc = np.zeros((n_atoms, n_atoms), dtype=np.float64)
        for m in range(n_mols):
            lo = m * chunk
            hi = n_atoms if m == n_mols - 1 else min(n_atoms, (m + 1) * chunk)
            for i in range(lo, hi - 1):
                v_xc[i, i + 1] = v_xc[i + 1, i] = -0.25 + shift
        bg = rng.uniform(-0.01, 0.0, size=(n_atoms, n_atoms))
        v_xc += 0.5 * (bg + bg.T)
        np.fill_diagonal(v_xc, 0.0)
        cl = rng.uniform(-0.04, 0.04, size=(n_atoms, n_atoms))
        v_cl = 0.5 * (cl + cl.T)
        np.fill_diagonal(v_cl, 0.0)
        e_int = v_cl + v_xc
        e_self = -rng.uniform(0.5, 40.0, size=n_atoms) + shift
        half = 0.5 * e_int.sum(axis=1)
        atoms = [
            AtomIQA(
                index=i,
                label=labels[i],
                e_self=float(e_self[i]),
                e_add=float(e_self[i] + half[i]),
                e_int_half_sum=float(half[i]),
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

    return _one("ref", 0.0), _one("fin", -0.002)


def test_stress_150_atoms_invariants_and_pair_scan() -> None:
    """150-atom system satisfies Eq.7=11=12, antisymmetry, conservation, and 11,175 pairs."""
    ref, fin = _synthetic_cluster(150, n_mols=5, seed=7)
    eng = FAMSECEngine(ref, fin)
    rev = eng.swap()

    for frag in ([0], [0, 1], [0, 1, 2, 3, 4], list(range(0, 20))):
        r_full = eng.analyze_fragment(frag, mode="full")
        r_11 = eng.analyze_fragment(frag, mode="fast_eq11")
        r_12 = eng.analyze_fragment(frag, mode="fast_eq12")
        r_rev = rev.analyze_fragment(frag, mode="full")
        assert r_full.mol_famsec == pytest.approx(r_11.mol_famsec, abs=1e-9)
        assert r_full.mol_famsec == pytest.approx(r_12.mol_famsec, abs=1e-9)
        assert r_full.mol_famsec == pytest.approx(-r_rev.mol_famsec, abs=1e-9)

    whole = eng.analyze_fragment(list(range(150)), mode="full")
    assert whole.delta_e_int_inter == pytest.approx(0.0, abs=1e-9)
    assert whole.mol_famsec == pytest.approx(whole.loc_famsec, abs=1e-9)

    scan = FAMSECScanner(eng).scan_pairs(unit=EnergyUnit.KCAL_MOL)
    assert scan.n_fragments == 150 * 149 // 2


def test_stress_20_molecule_cluster_partition_and_full_excel(tmp_path: Path) -> None:
    """Multi-molecule cluster partitions cleanly and exports a Full live-formula workbook."""
    ref, fin = _synthetic_cluster(24, n_mols=6, seed=19)
    part = partition_molecules(fin, xc_threshold_kcal=80.0)
    assert part.n_molecules == 6
    assert part.n_covalent == 18

    xc = classify_interactions(FAMSECEngine(ref, fin), xc_threshold_kcal=80.0)
    assert xc.covalent_totals.count == 18
    assert xc.non_covalent_totals.count == (24 * 23 // 2) - 18

    out = generate_formula_workbook(ref, fin, tmp_path / "cluster24_full.xlsx", mode="full")
    assert out.is_file() and out.stat().st_size > 10_000


def test_stress_60_atom_aimall_sum_if_present() -> None:
    """Real 60-atom AIMAll .sum stress fixtures parse cleanly and scan all 1,770 pairs."""
    stress_dir = Path(__file__).resolve().parents[2] / "stress_test"
    ref_p, fin_p = stress_dir / "stress60_ref.sum", stress_dir / "stress60_fin.sum"
    if not (ref_p.is_file() and fin_p.is_file()):
        pytest.skip("stress60 .sum fixtures not present")
    ref = parse_aimall_sum(ref_p, name="stress60_ref")
    fin = parse_aimall_sum(fin_p, name="stress60_fin")
    eng = FAMSECEngine(ref, fin)
    res = FAMSECScanner(eng).scan_pairs(unit=EnergyUnit.KCAL_MOL)
    assert res.n_fragments == 1770


def test_stress_20x_water_monomer_stacking_if_present() -> None:
    """Stacking 20 isolated H2O monomers produces 60 atoms, 20 molecules, and 1,710 inter pairs."""
    mono_p = (
        Path(__file__).resolve().parents[2]
        / "cukrowski_samples"
        / "water_hexamers"
        / "1H2O_B3LYP_D3_augccpvtz_opt.sum"
    )
    if not mono_p.is_file():
        pytest.skip("1H2O .sum fixture not present")
    mono = parse_aimall_sum(mono_p, name="1H2O")
    stacked = stack_reference_systems([(mono, 20)], name="20H2O")
    part = partition_molecules(stacked, xc_threshold_kcal=80.0)
    assert part.n_atoms == 60
    assert part.n_molecules == 20
    assert part.n_covalent == 40
    assert part.n_intermolecular == 1710
