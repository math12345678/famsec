"""Qt-free synthetic demo system shared by the Qt GUI, FAMSEC Lite, and smoke tests."""

from __future__ import annotations

import numpy as np

from famsec.models import AtomIQA, MoleculeIQA


def build_demo_states() -> tuple[MoleculeIQA, MoleculeIQA]:
    """Create a realistic 8-atom synthetic (ref, fin) demo system for one-click exploration."""
    labels = ["O1", "C2", "C3", "N4", "H5", "H6", "H7", "H8"]

    def _state(name: str, seed: int, hbond_boost: float) -> MoleculeIQA:
        rng = np.random.default_rng(seed)
        v_cl_raw = rng.normal(0.0, 0.05, size=(8, 8))
        v_cl = 0.5 * (v_cl_raw + v_cl_raw.T)
        np.fill_diagonal(v_cl, 0.0)

        v_xc_raw = -np.abs(rng.normal(0.0, 0.02, size=(8, 8)))
        v_xc = 0.5 * (v_xc_raw + v_xc_raw.T)
        np.fill_diagonal(v_xc, 0.0)

        # Simulate formation of an intramolecular O1...H5 hydrogen bond in fin state
        v_cl[0, 4] = v_cl[4, 0] = -0.02 + hbond_boost * (-0.065)
        v_xc[0, 4] = v_xc[4, 0] = -0.005 + hbond_boost * (-0.015)

        e_int = v_cl + v_xc
        e_self_base = np.array([-74.8, -37.6, -37.6, -54.2, -0.36, -0.45, -0.45, -0.45])
        e_self = e_self_base + hbond_boost * np.array(
            [0.014, -0.003, 0.002, 0.004, 0.016, -0.001, 0.001, 0.000]
        )
        e_int_half = 0.5 * np.sum(e_int, axis=1)
        e_add = e_self + e_int_half
        pops = np.array([9.1, 5.8, 6.0, 7.6, 0.44, 0.98, 0.99, 0.99]) + hbond_boost * np.array(
            [0.03, -0.01, 0.0, 0.01, -0.03, 0.0, 0.0, 0.0]
        )
        atoms = [
            AtomIQA(
                index=i,
                label=labels[i],
                e_self=float(e_self[i]),
                e_add=float(e_add[i]),
                e_int_half_sum=float(e_int_half[i]),
                population=float(pops[i]),
            )
            for i in range(8)
        ]
        return MoleculeIQA(
            name=name,
            atoms=atoms,
            e_int_matrix=e_int,
            v_cl_matrix=v_cl,
            v_xc_matrix=v_xc,
        )

    return _state("open_ref", seed=100, hbond_boost=0.0), _state(
        "hbonded_fin", seed=100, hbond_boost=1.0
    )
