"""Comprehensive FAMSEC stress test, numerical torture, and performance benchmark suite.

Run with:
    famsec/.venv/bin/python famsec/scripts/stress_test.py
"""

from __future__ import annotations

import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from famsec.core.engine import FAMSECEngine  # noqa: E402
from famsec.core.interactions import classify_interactions  # noqa: E402
from famsec.core.profile import analyze_pathway  # noqa: E402
from famsec.core.scanner import FAMSECScanner  # noqa: E402
from famsec.core.systems import partition_molecules, stack_reference_systems  # noqa: E402
from famsec.export.formula_workbook import (  # noqa: E402
    generate_formula_workbook,
    generate_higher_order_fragment_workbook,
)
from famsec.io.aimall import parse_aimall_sum  # noqa: E402
from famsec.io.base import load_molecule_json  # noqa: E402
from famsec.models import (  # noqa: E402
    AtomAlignmentError,
    AtomIQA,
    MatrixSymmetryError,
    MissingInteractionDataError,
    MoleculeIQA,
)
from famsec.units import EnergyUnit  # noqa: E402
from famsec.viz.plots import plot_delta_e_int_heatmap  # noqa: E402


@dataclass
class BenchRow:
    name: str
    scale: str
    elapsed_ms: float
    status: str
    detail: str


def make_synthetic_pair(
    n_atoms: int,
    *,
    seed: int = 42,
    n_molecules: int = 1,
) -> tuple[MoleculeIQA, MoleculeIQA]:
    """Generate a physically consistent synthetic (ref, fin) pair with exact IQA identities."""
    rng = np.random.default_rng(seed)
    elems = ["C", "H", "O", "N"]
    labels = [f"{elems[i % len(elems)]}{i + 1}" for i in range(n_atoms)]

    def _build(name: str, base_shift: float) -> MoleculeIQA:
        v_xc = np.zeros((n_atoms, n_atoms), dtype=np.float64)
        v_cl = np.zeros((n_atoms, n_atoms), dtype=np.float64)
        # Create covalent chain(s) per constituent molecule (|V_xc| ~ 0.25 Ha ~ 157 kcal/mol)
        chunk = max(1, n_atoms // n_molecules)
        for m in range(n_molecules):
            lo = m * chunk
            hi = n_atoms if m == n_molecules - 1 else min(n_atoms, (m + 1) * chunk)
            for i in range(lo, hi - 1):
                val = -0.25 + rng.uniform(-0.03, 0.03) + base_shift
                v_xc[i, i + 1] = v_xc[i + 1, i] = val
        # Weak non-covalent background interactions
        noise_xc = rng.uniform(-0.015, 0.0, size=(n_atoms, n_atoms))
        noise_xc = 0.5 * (noise_xc + noise_xc.T)
        np.fill_diagonal(noise_xc, 0.0)
        v_xc += noise_xc

        noise_cl = rng.uniform(-0.05, 0.05, size=(n_atoms, n_atoms))
        noise_cl = 0.5 * (noise_cl + noise_cl.T)
        np.fill_diagonal(noise_cl, 0.0)
        v_cl += noise_cl

        e_int = v_cl + v_xc
        np.fill_diagonal(e_int, 0.0)
        e_self = -rng.uniform(0.5, 75.0, size=n_atoms) + base_shift * 0.1
        e_int_half = 0.5 * e_int.sum(axis=1)
        e_add = e_self + e_int_half

        atoms = [
            AtomIQA(
                index=i,
                label=labels[i],
                e_self=float(e_self[i]),
                e_add=float(e_add[i]),
                e_int_half_sum=float(e_int_half[i]),
                charge=float(rng.uniform(-0.6, 0.6)),
                lagrangian=float(rng.uniform(-1e-4, 1e-4)),
                k_scaled=float(e_add[i]),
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

    return _build(f"synth{n_atoms}_ref", 0.0), _build(f"synth{n_atoms}_fin", -0.002)


def run_all_stress_tests() -> list[BenchRow]:
    results: list[BenchRow] = []
    repo_root = Path(__file__).resolve().parents[2]
    stress_dir = repo_root / "stress_test"
    hex_dir = repo_root / "cukrowski_samples" / "water_hexamers"

    def _bench(name: str, scale: str, fn) -> None:
        t0 = time.perf_counter()
        try:
            detail = fn()
            dt = (time.perf_counter() - t0) * 1000.0
            results.append(BenchRow(name, scale, dt, "PASS", str(detail)))
        except Exception as exc:  # noqa: BLE001
            dt = (time.perf_counter() - t0) * 1000.0
            results.append(BenchRow(name, scale, dt, "FAIL", f"{type(exc).__name__}: {exc}"))

    # 1. AIMAll .sum parsing (N=60)
    s60_ref_p = stress_dir / "stress60_ref.sum"
    s60_fin_p = stress_dir / "stress60_fin.sum"
    mol60_pair: list[MoleculeIQA] = []
    if s60_ref_p.is_file() and s60_fin_p.is_file():
        def _t_parse60() -> str:
            r = parse_aimall_sum(s60_ref_p, name="stress60_ref")
            f = parse_aimall_sum(s60_fin_p, name="stress60_fin")
            mol60_pair.extend([r, f])
            assert r.n_atoms == 60 and f.n_atoms == 60
            return f"{r.n_atoms} atoms, {60 * 59 // 2} pairs parsed"

        _bench("AIMAll .sum parse (ref+fin)", "N=60", _t_parse60)

    # 2. Vectorized pair & triple scan on N=60
    if len(mol60_pair) == 2:
        eng60 = FAMSECEngine(mol60_pair[0], mol60_pair[1])
        scan60 = FAMSECScanner(eng60)

        def _t_pairs60() -> str:
            res = scan60.scan_pairs(unit=EnergyUnit.KCAL_MOL)
            assert res.n_fragments == 1770
            # Spot-check top fragment against FAMSECEngine Full Matrix Eq. 7
            top = res.records[0]
            ref_r = eng60.analyze_fragment(
                top.fragment_indices, unit=EnergyUnit.KCAL_MOL, mode="full"
            )
            assert abs(top.mol_famsec - ref_r.mol_famsec) < 1e-9
            return f"1,770 pairs, top mol-FAMSEC={top.mol_famsec:.2f} kcal/mol"

        _bench("Vectorized scan_pairs", "N=60 (1,770)", _t_pairs60)

        def _t_triples60() -> str:
            res = scan60.scan_triples(unit=EnergyUnit.KCAL_MOL)
            assert res.n_fragments == 34220
            return f"34,220 triples, top mol-FAMSEC={res.records[0].mol_famsec:.2f} kcal/mol"

        _bench("Vectorized scan_triples", "N=60 (34,220)", _t_triples60)

    # 3. N=100 JSON load + pairs + 80XC + Heatmap render
    s100_ref_p = stress_dir / "stress100_ref.json"
    s100_fin_p = stress_dir / "stress100_fin.json"
    if s100_ref_p.is_file() and s100_fin_p.is_file():
        def _t_n100() -> str:
            r = load_molecule_json(s100_ref_p)
            f = load_molecule_json(s100_fin_p)
            eng = FAMSECEngine(r, f)
            scan = FAMSECScanner(eng).scan_pairs(unit=EnergyUnit.KCAL_MOL)
            assert scan.n_fragments == 4950
            xc = classify_interactions(eng, xc_threshold_kcal=80.0)
            assert xc.covalent_totals.count + xc.non_covalent_totals.count == 4950
            fig = plot_delta_e_int_heatmap(eng, clip_percentile=98.0)
            plt.close(fig)
            return f"4,950 pairs, {xc.covalent_totals.count} cov, heatmap rendered"

        _bench("N=100 full pipeline + heatmap", "N=100 (4,950)", _t_n100)

    # 4. N=150 synthetic scaling + conservation + Eq.7 == Eq.11 == Eq.12 + antisymmetry
    def _t_n150() -> str:
        ref150, fin150 = make_synthetic_pair(150, seed=7, n_molecules=5)
        eng = FAMSECEngine(ref150, fin150)
        rev = eng.swap()
        # Verify Eq. 7 == Eq. 11 == Eq. 12 and antisymmetry across random sizes
        rng = np.random.default_rng(123)
        for k in (1, 2, 3, 5, 10, 25):
            frag = sorted(rng.choice(150, size=k, replace=False).tolist())
            r_full = eng.analyze_fragment(frag, mode="full")
            r_11 = eng.analyze_fragment(frag, mode="fast_eq11")
            r_12 = eng.analyze_fragment(frag, mode="fast_eq12")
            r_rev = rev.analyze_fragment(frag, mode="full")
            assert abs(r_full.mol_famsec - r_11.mol_famsec) < 1e-9
            assert abs(r_full.mol_famsec - r_12.mol_famsec) < 1e-9
            assert abs(r_full.mol_famsec + r_rev.mol_famsec) < 1e-9
        # Whole-molecule conservation law
        whole = eng.analyze_fragment(list(range(150)), mode="full")
        assert abs(whole.delta_e_int_inter) < 1e-9
        assert abs(whole.mol_famsec - whole.loc_famsec) < 1e-9
        # Pair scan over C(150, 2) = 11,175 pairs
        res = FAMSECScanner(eng).scan_pairs(unit=EnergyUnit.KCAL_MOL)
        assert res.n_fragments == 11175
        return "11,175 pairs, Eq.7=11=12 (<1e-9), swap & conservation OK"

    _bench("N=150 scaling & math invariants", "N=150 (11,175)", _t_n150)

    # 5. Higher-order k=4 scan on N=20 (4,845 fragments)
    def _t_k4() -> str:
        r20, f20 = make_synthetic_pair(20, seed=99)
        res = FAMSECScanner(FAMSECEngine(r20, f20)).scan_combinations(4)
        assert res.n_fragments == 4845
        return "C(20,4)=4,845 4-atom fragments scanned"

    _bench("Higher-order k=4 scan", "N=20 (4,845)", _t_k4)

    # 6. Multi-RMS stacking: 20 x 1H2O (60 atoms, 20 molecules)
    mono_p = hex_dir / "1H2O_B3LYP_D3_augccpvtz_opt.sum"
    if mono_p.is_file():
        def _t_stack20() -> str:
            mono = parse_aimall_sum(mono_p, name="1H2O")
            stacked = stack_reference_systems([(mono, 20)], name="20H2O")
            part = partition_molecules(stacked, xc_threshold_kcal=80.0)
            assert part.n_atoms == 60
            assert part.n_molecules == 20
            assert part.n_covalent == 40
            assert part.n_noncovalent_intra == 20
            assert part.n_intermolecular == 1710
            return "60 atoms, 20 mols, 40 cov, 1,710 inter pairs"

        _bench("Multi-RMS 20x1H2O stack + 80XC", "20 mols (60 at)", _t_stack20)

    # 7. Multi-state REP-FAMSEC pathway (10 states, N=30)
    def _t_pathway() -> str:
        states = [make_synthetic_pair(30, seed=10)[0]]
        for step in range(1, 10):
            _, s = make_synthetic_pair(30, seed=10 + step)
            states.append(s)
        prof = analyze_pathway(states, fragment=[0, 1, 2])
        assert len(prof.steps) == 9
        cum_val = prof.steps[-1].cumulative_result.mol_famsec
        return f"10 states, 9 steps, cumulative={cum_val:.2f} kcal/mol"

    _bench("Multi-state REP pathway", "10 states, N=30", _t_pathway)

    # 8. Live-formula Full Excel workbook stress test (N=25, 300 pairs + 2,300 triples + Intermol)
    def _t_excel_stress() -> str:
        r25, f25 = make_synthetic_pair(25, seed=31, n_molecules=5)
        with tempfile.TemporaryDirectory() as td:
            out_full = Path(td) / "stress25_full.xlsx"
            generate_formula_workbook(
                r25, f25, out_full, mode="full", custom_fragments=[[0, 1, 2, 3, 4]]
            )
            kb_full = out_full.stat().st_size / 1024.0
            out_k4 = Path(td) / "stress14_4atom.xlsx"
            r14, f14 = make_synthetic_pair(14, seed=32)
            generate_higher_order_fragment_workbook(r14, f14, 4, out_k4)
            kb_k4 = out_k4.stat().st_size / 1024.0
            return f"Full N=25 ({kb_full:.0f} KB) + k=4 N=14 C(14,4)=1001 ({kb_k4:.0f} KB)"

    _bench("Live-formula Excel (Full + k=4)", "N=25 / k=4", _t_excel_stress)

    # 9. Adversarial / defensive error rejection tests
    def _t_adversarial() -> str:
        r10, f10 = make_synthetic_pair(10, seed=55)
        # Wrong atom count
        r8, _ = make_synthetic_pair(8, seed=56)
        try:
            FAMSECEngine(r8, f10)
            raise AssertionError("Should reject mismatched atom count")
        except AtomAlignmentError:
            pass
        # Asymmetric matrix
        bad = r10.e_int_matrix.copy()
        assert bad is not None
        bad[0, 1] += 1.0
        try:
            MoleculeIQA(name="bad", atoms=r10.atoms, e_int_matrix=bad)
            raise AssertionError("Should reject asymmetric matrix")
        except MatrixSymmetryError:
            pass
        # Partial NaN matrix falls back to fast_eq12 and rejects full
        nan_mat = r10.e_int_matrix.copy()
        nan_mat[5, 6] = nan_mat[6, 5] = np.nan
        r_part = MoleculeIQA(name="part", atoms=r10.atoms, e_int_matrix=nan_mat)
        eng_p = FAMSECEngine(r_part, f10)
        res_fast = eng_p.analyze_fragment([0, 1], mode="auto")
        assert res_fast.mode in ("fast_eq12", "fast_eq11")
        try:
            eng_p.analyze_fragment([0, 1], mode="full")
            raise AssertionError("Should reject full mode with NaN")
        except MissingInteractionDataError:
            pass
        return "Alignment, symmetry, and NaN partial-IQA guards verified"

    _bench("Adversarial & edge-case guards", "3 fault modes", _t_adversarial)

    # 10. Headless PySide6 GUI stress test on N=60
    if len(mol60_pair) == 2:
        def _t_gui60() -> str:
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            from PySide6.QtWidgets import QApplication

            from famsec.gui.app import FAMSECMainWindow, _configure_qt_plugins

            _configure_qt_plugins()
            app = QApplication.instance() or QApplication([])
            assert app is not None
            win = FAMSECMainWindow()
            try:
                win.ref_edit.setText(str(s60_ref_p))
                win.fin_edit.setText(str(s60_fin_p))
                win.load_from_inputs()
                assert win.engine is not None
                win.run_combinatorial_scan()
                assert win.scan_table.rowCount() == 1770
                win.render_heatmap()
                win.run_xc_classification()
                win.run_atom_friendliness()
                return "60-atom GUI load, 1,770-row scan, heatmap, 80XC, QTAIM OK"
            finally:
                win.close()

        _bench("Headless PySide6 GUI stress", "N=60 (6 tabs)", _t_gui60)

    return results


def main() -> int:
    rows = run_all_stress_tests()
    print("\n" + "=" * 96)
    print(f"{'FAMSEC STRESS TEST & BENCHMARK REPORT':^96}")
    print("=" * 96)
    print(f"{'Test':<34} {'Scale':<16} {'Time (ms)':>10}  {'Status':<6}  {'Details'}")
    print("-" * 96)
    failed = 0
    total_ms = 0.0
    for row in rows:
        total_ms += row.elapsed_ms
        if row.status != "PASS":
            failed += 1
        print(
            f"{row.name:<34} {row.scale:<16} {row.elapsed_ms:>10.1f}  "
            f"{row.status:<6}  {row.detail}"
        )
    print("-" * 96)
    print(f"Summary: {len(rows) - failed}/{len(rows)} PASSED | Total time: {total_ms / 1000:.2f} s")
    print("=" * 96 + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
