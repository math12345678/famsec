"""Combinatorial scanner correctness and performance tests."""

from __future__ import annotations

import time

import pytest

from famsec.core.engine import FAMSECEngine
from famsec.core.scanner import FAMSECScanner
from tests.test_engine_invariants import make_exact_synthetic_molecule


def test_scan_pairs_c18_2_matches_engine_exactly() -> None:
    """All C(18, 2) = 153 pairs in vectorized scan_pairs match FAMSECEngine exactly."""
    ref = make_exact_synthetic_molecule("ref18", 18, seed=10)
    fin = make_exact_synthetic_molecule("fin18", 18, seed=20)
    engine = FAMSECEngine(ref, fin)
    scanner = FAMSECScanner(engine)

    scan = scanner.scan_pairs()
    assert scan.n_fragments == 153
    assert scan.fragment_size == 2

    # Spot-check every pair against engine.analyze_fragment
    for rec in scan.records:
        direct = engine.analyze_fragment(rec.fragment_indices, mode="full")
        assert rec.delta_e_add == pytest.approx(direct.delta_e_add, abs=1e-9)
        assert rec.delta_e_self == pytest.approx(direct.delta_e_self, abs=1e-9)
        assert rec.delta_e_int_intra == pytest.approx(direct.delta_e_int_intra, abs=1e-9)
        assert rec.delta_e_int_inter == pytest.approx(direct.delta_e_int_inter, abs=1e-9)
        assert rec.loc_famsec == pytest.approx(direct.loc_famsec, abs=1e-9)
        assert rec.mol_famsec == pytest.approx(direct.mol_famsec, abs=1e-9)
        assert rec.delta_v_cl_intra == pytest.approx(direct.delta_v_cl_intra, abs=1e-9)
        assert rec.delta_v_xc_intra == pytest.approx(direct.delta_v_xc_intra, abs=1e-9)

    top_stab = scan.top_stabilizing(5)
    top_destab = scan.top_destabilizing(5)
    assert top_stab[0].mol_famsec <= top_stab[-1].mol_famsec
    assert top_destab[0].mol_famsec >= top_destab[-1].mol_famsec


def test_scan_triples_and_general_k_match_engine() -> None:
    """Vectorized triples (k=3) and general k=4 scans match direct engine evaluation."""
    ref = make_exact_synthetic_molecule("ref7", 7, seed=30)
    fin = make_exact_synthetic_molecule("fin7", 7, seed=40)
    engine = FAMSECEngine(ref, fin)
    scanner = FAMSECScanner(engine)

    tri = scanner.scan_triples()
    assert tri.n_fragments == 35  # C(7, 3)
    for rec in tri.records[:10]:
        direct = engine.analyze_fragment(rec.fragment_indices, mode="full")
        assert rec.mol_famsec == pytest.approx(direct.mol_famsec, abs=1e-9)
        assert rec.loc_famsec == pytest.approx(direct.loc_famsec, abs=1e-9)

    quad = scanner.scan_combinations(4)
    assert quad.n_fragments == 35  # C(7, 4)
    for rec in quad.records[:10]:
        direct = engine.analyze_fragment(rec.fragment_indices, mode="full")
        assert rec.mol_famsec == pytest.approx(direct.mol_famsec, abs=1e-9)

    custom = scanner.scan_custom_fragments([[0, 1], [2, 3, 4]])
    assert custom.n_fragments == 2
    assert custom.fragment_size == -1


def test_scan_pairs_n100_performance() -> None:
    """Scanning all C(100, 2) = 4,950 pairs completes in well under 1 second."""
    ref = make_exact_synthetic_molecule("ref100", 100, seed=77)
    fin = make_exact_synthetic_molecule("fin100", 100, seed=88)
    engine = FAMSECEngine(ref, fin)
    scanner = FAMSECScanner(engine)

    t0 = time.perf_counter()
    scan = scanner.scan_pairs()
    elapsed = time.perf_counter() - t0

    assert scan.n_fragments == 4950
    assert elapsed < 1.0, f"scan_pairs for N=100 took {elapsed:.3f}s (expected < 1.0s)"
