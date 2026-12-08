"""Multi-state pathway / reaction-coordinate FAMSEC profile helper.

Supports stepwise conformational or reaction pathways (e.g., ``out-out -> in-out -> in-in``
from Mitoraj et al. 2020) and provides a clean foundation for future REP-FAMSEC
(Reaction Energy Profile FAMSEC) extensions.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd
from pydantic import BaseModel, ConfigDict

from famsec.core.engine import FAMSECEngine, RequestedMode
from famsec.models import FragmentResult, MoleculeIQA
from famsec.units import EnergyUnit


class StepwisePoint(BaseModel):
    """Single step along a multi-state FAMSEC pathway."""

    model_config = ConfigDict(frozen=True)

    step_index: int
    ref_name: str
    fin_name: str
    step_result: FragmentResult
    cumulative_result: FragmentResult


class ProfileResult(BaseModel):
    """Complete multi-state FAMSEC profile for a fragment ``G``."""

    model_config = ConfigDict(frozen=True)

    fragment_labels: tuple[str, ...]
    state_names: tuple[str, ...]
    unit: EnergyUnit
    steps: list[StepwisePoint]

    def to_dataframe(self) -> pd.DataFrame:
        """Convert pathway steps (both stepwise and cumulative) to a DataFrame."""
        rows = []
        for pt in self.steps:
            rows.append(
                {
                    "step_index": pt.step_index,
                    "transition": f"{pt.ref_name} -> {pt.fin_name}",
                    "step_delta_e_self": pt.step_result.delta_e_self,
                    "step_delta_e_int_intra": pt.step_result.delta_e_int_intra,
                    "step_delta_e_int_inter": pt.step_result.delta_e_int_inter,
                    "step_loc_famsec": pt.step_result.loc_famsec,
                    "step_mol_famsec": pt.step_result.mol_famsec,
                    "cum_delta_e_self": pt.cumulative_result.delta_e_self,
                    "cum_delta_e_int_intra": pt.cumulative_result.delta_e_int_intra,
                    "cum_delta_e_int_inter": pt.cumulative_result.delta_e_int_inter,
                    "cum_loc_famsec": pt.cumulative_result.loc_famsec,
                    "cum_mol_famsec": pt.cumulative_result.mol_famsec,
                }
            )
        return pd.DataFrame(rows)


def analyze_pathway(
    states: Sequence[MoleculeIQA],
    fragment: Sequence[int | str],
    *,
    mode: RequestedMode = "auto",
    unit: EnergyUnit | str = EnergyUnit.KCAL_MOL,
    strict_labels: bool = True,
) -> ProfileResult:
    """Analyze a sequence of molecular states ``[S_0, S_1, ..., S_m]`` for fragment ``G``.

    Computes both stepwise transitions (``S_{k-1} -> S_k``) and cumulative
    transitions relative to the initial reference state (``S_0 -> S_k``).

    Args:
        states: Ordered sequence of at least 2 ``MoleculeIQA`` states.
        fragment: Atom indices or labels defining fragment ``G``.
        mode: FAMSEC calculation mode (``"auto"``, ``"full"``, ``"fast_eq11"``, ``"fast_eq12"``).
        unit: Reporting energy unit (default ``"kcal/mol"``).
        strict_labels: Enforce exact atom label matching across all states.

    Returns:
        ``ProfileResult`` with stepwise and cumulative ``FragmentResult`` objects.
    """
    if len(states) < 2:
        raise ValueError("analyze_pathway requires at least 2 molecular states.")

    target_unit = EnergyUnit.parse(unit)
    initial = states[0]
    steps: list[StepwisePoint] = []
    frag_labels: tuple[str, ...] = ()

    for idx in range(1, len(states)):
        prev_state = states[idx - 1]
        curr_state = states[idx]

        step_engine = FAMSECEngine(prev_state, curr_state, strict_labels=strict_labels)
        step_res = step_engine.analyze_fragment(fragment, mode=mode, unit=target_unit)

        if idx == 1:
            cum_res = step_res
            frag_labels = step_res.fragment_labels
        else:
            cum_engine = FAMSECEngine(initial, curr_state, strict_labels=strict_labels)
            cum_res = cum_engine.analyze_fragment(fragment, mode=mode, unit=target_unit)

        steps.append(
            StepwisePoint(
                step_index=idx,
                ref_name=prev_state.name,
                fin_name=curr_state.name,
                step_result=step_res,
                cumulative_result=cum_res,
            )
        )

    return ProfileResult(
        fragment_labels=frag_labels,
        state_names=tuple(s.name for s in states),
        unit=target_unit,
        steps=steps,
    )
