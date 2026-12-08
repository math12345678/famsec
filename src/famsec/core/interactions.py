"""Covalent vs. non-covalent diatomic interaction classification (Cukrowski XC threshold).

In Prof. Cukrowski's FAMSEC / REP-FAMSEC workflow (e.g. ``80XC`` workbooks),
unique atom pairs are classified objectively using the quantum exchange-correlation
energy ``|V_xc(A, B)| >= threshold_kcal`` (default ``80.0 kcal/mol``) rather than
relying on QTAIM bond paths.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from famsec.core.engine import FAMSECEngine
from famsec.models import MissingInteractionDataError
from famsec.units import EnergyUnit, from_hartree

InteractionClass = Literal["covalent", "non_covalent"]


class PairInteractionRecord(BaseModel):
    """Diatomic interaction record across ref and fin states."""

    model_config = ConfigDict(frozen=True)

    atom_a: str
    atom_b: str
    interaction_class: InteractionClass
    e_int_ref: float
    e_int_fin: float
    delta_e_int: float
    v_cl_ref: float
    v_cl_fin: float
    delta_v_cl: float
    v_xc_ref: float
    v_xc_fin: float
    delta_v_xc: float


class InteractionGroupTotals(BaseModel):
    """Combined energetic strength of a group of interactions (covalent or non-covalent)."""

    model_config = ConfigDict(frozen=True)

    count: int
    e_int_ref: float
    e_int_fin: float
    delta_e_int: float
    v_cl_ref: float
    v_cl_fin: float
    delta_v_cl: float
    v_xc_ref: float
    v_xc_fin: float
    delta_v_xc: float


class InteractionClassificationReport(BaseModel):
    """Complete covalent vs. non-covalent breakdown at a chosen ``|V_xc|`` cutoff."""

    model_config = ConfigDict(frozen=True)

    ref_name: str
    fin_name: str
    unit: EnergyUnit
    xc_threshold_kcal: float
    covalent_totals: InteractionGroupTotals
    non_covalent_totals: InteractionGroupTotals
    pairs: list[PairInteractionRecord]

    def to_dataframe(self) -> pd.DataFrame:
        """Convert all pair records into a tidy ``pandas.DataFrame``."""
        return pd.DataFrame([p.model_dump() for p in self.pairs])


def classify_interactions(
    engine: FAMSECEngine,
    *,
    xc_threshold_kcal: float = 80.0,
    unit: EnergyUnit | str = EnergyUnit.KCAL_MOL,
    reference_state: Literal["ref", "fin", "either"] = "either",
) -> InteractionClassificationReport:
    """Classify all unique atom pairs into covalent vs. non-covalent by ``|V_xc|``.

    Args:
        engine: ``FAMSECEngine`` with full ``E_int``, ``V_cl``, and ``V_xc`` matrices.
        xc_threshold_kcal: Exchange-correlation cutoff in kcal/mol (default ``80.0``,
            matching Cukrowski's ``80XC`` convention).
        unit: Reporting energy unit for output totals and pair records.
        reference_state: Whether to classify a pair as covalent if ``|V_xc| >= cutoff``
            in ``"ref"``, ``"fin"``, or ``"either"`` (default ``"either"``).

    Returns:
        ``InteractionClassificationReport`` with per-pair breakdowns and group totals.
    """
    if not engine.has_full_matrices or not engine.has_full_components:
        raise MissingInteractionDataError(
            "Covalent/non-covalent XC classification requires full (N, N) E_int, V_cl, "
            "and V_xc matrices in both ref and fin states."
        )

    assert engine.ref.e_int_matrix is not None and engine.fin.e_int_matrix is not None
    assert engine.ref.v_cl_matrix is not None and engine.fin.v_cl_matrix is not None
    assert engine.ref.v_xc_matrix is not None and engine.fin.v_xc_matrix is not None

    target_unit = EnergyUnit.parse(unit)
    n = engine.n_atoms
    ii, jj = np.triu_indices(n, k=1)

    vxc_ref_kcal = from_hartree(engine.ref.v_xc_matrix[ii, jj], EnergyUnit.KCAL_MOL)
    vxc_fin_kcal = from_hartree(engine.fin.v_xc_matrix[ii, jj], EnergyUnit.KCAL_MOL)

    if reference_state == "ref":
        is_cov = np.abs(vxc_ref_kcal) >= xc_threshold_kcal
    elif reference_state == "fin":
        is_cov = np.abs(vxc_fin_kcal) >= xc_threshold_kcal
    else:
        is_cov = (np.abs(vxc_ref_kcal) >= xc_threshold_kcal) | (
            np.abs(vxc_fin_kcal) >= xc_threshold_kcal
        )

    e_ref = from_hartree(engine.ref.e_int_matrix[ii, jj], target_unit)
    e_fin = from_hartree(engine.fin.e_int_matrix[ii, jj], target_unit)
    de = e_fin - e_ref

    vcl_ref = from_hartree(engine.ref.v_cl_matrix[ii, jj], target_unit)
    vcl_fin = from_hartree(engine.fin.v_cl_matrix[ii, jj], target_unit)
    dvcl = vcl_fin - vcl_ref

    vxc_ref = from_hartree(engine.ref.v_xc_matrix[ii, jj], target_unit)
    vxc_fin = from_hartree(engine.fin.v_xc_matrix[ii, jj], target_unit)
    dvxc = vxc_fin - vxc_ref

    labels = engine.ref.labels
    records: list[PairInteractionRecord] = []
    for k in range(len(ii)):
        cls_name: InteractionClass = "covalent" if bool(is_cov[k]) else "non_covalent"
        records.append(
            PairInteractionRecord(
                atom_a=labels[int(ii[k])],
                atom_b=labels[int(jj[k])],
                interaction_class=cls_name,
                e_int_ref=float(e_ref[k]),
                e_int_fin=float(e_fin[k]),
                delta_e_int=float(de[k]),
                v_cl_ref=float(vcl_ref[k]),
                v_cl_fin=float(vcl_fin[k]),
                delta_v_cl=float(dvcl[k]),
                v_xc_ref=float(vxc_ref[k]),
                v_xc_fin=float(vxc_fin[k]),
                delta_v_xc=float(dvxc[k]),
            )
        )

    def _totals(mask: np.ndarray) -> InteractionGroupTotals:
        return InteractionGroupTotals(
            count=int(np.sum(mask)),
            e_int_ref=float(np.sum(e_ref[mask])),
            e_int_fin=float(np.sum(e_fin[mask])),
            delta_e_int=float(np.sum(de[mask])),
            v_cl_ref=float(np.sum(vcl_ref[mask])),
            v_cl_fin=float(np.sum(vcl_fin[mask])),
            delta_v_cl=float(np.sum(dvcl[mask])),
            v_xc_ref=float(np.sum(vxc_ref[mask])),
            v_xc_fin=float(np.sum(vxc_fin[mask])),
            delta_v_xc=float(np.sum(dvxc[mask])),
        )

    return InteractionClassificationReport(
        ref_name=engine.ref.name,
        fin_name=engine.fin.name,
        unit=target_unit,
        xc_threshold_kcal=xc_threshold_kcal,
        covalent_totals=_totals(is_cov),
        non_covalent_totals=_totals(~is_cov),
        pairs=records,
    )
