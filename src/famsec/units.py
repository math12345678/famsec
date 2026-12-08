"""Energy unit definitions and conversion helpers for FAMSEC.

Raw AIMAll IQA energies are stored internally in Hartree (a.u.).
Reporting defaults to kcal/mol using ``HARTREE_TO_KCAL = 627.5095``
(matching Cukrowski 2015), with optional kJ/mol and raw Hartree output.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TypeVar, overload

import numpy as np
from numpy.typing import NDArray

HARTREE_TO_KCAL: float = 627.5095
HARTREE_TO_KJ: float = 2625.4996

_ArrayT = TypeVar("_ArrayT", bound=NDArray[np.float64])


class EnergyUnit(StrEnum):
    """Supported energy units for FAMSEC input/output."""

    HARTREE = "hartree"
    KCAL_MOL = "kcal/mol"
    KJ_MOL = "kJ/mol"

    @classmethod
    def parse(cls, value: str | EnergyUnit) -> EnergyUnit:
        """Parse a case-insensitive unit string into an ``EnergyUnit``."""
        if isinstance(value, cls):
            return value
        normalized = value.strip().lower()
        aliases = {
            "hartree": cls.HARTREE,
            "ha": cls.HARTREE,
            "au": cls.HARTREE,
            "a.u.": cls.HARTREE,
            "kcal": cls.KCAL_MOL,
            "kcal/mol": cls.KCAL_MOL,
            "kcal_mol": cls.KCAL_MOL,
            "kj": cls.KJ_MOL,
            "kj/mol": cls.KJ_MOL,
            "kj_mol": cls.KJ_MOL,
        }
        if normalized not in aliases:
            supported = ", ".join(u.value for u in cls)
            raise ValueError(f"Unsupported energy unit {value!r}. Supported: {supported}.")
        return aliases[normalized]


_FACTORS_FROM_HARTREE: dict[EnergyUnit, float] = {
    EnergyUnit.HARTREE: 1.0,
    EnergyUnit.KCAL_MOL: HARTREE_TO_KCAL,
    EnergyUnit.KJ_MOL: HARTREE_TO_KJ,
}


def unit_factor(from_unit: EnergyUnit | str, to_unit: EnergyUnit | str) -> float:
    """Return multiplicative factor to convert ``from_unit`` to ``to_unit``."""
    src = EnergyUnit.parse(from_unit)
    dst = EnergyUnit.parse(to_unit)
    if src is dst:
        return 1.0
    return _FACTORS_FROM_HARTREE[dst] / _FACTORS_FROM_HARTREE[src]


@overload
def convert_energy(
    value: float, from_unit: EnergyUnit | str, to_unit: EnergyUnit | str
) -> float: ...


@overload
def convert_energy(
    value: _ArrayT, from_unit: EnergyUnit | str, to_unit: EnergyUnit | str
) -> _ArrayT: ...


def convert_energy(
    value: float | NDArray[np.float64],
    from_unit: EnergyUnit | str,
    to_unit: EnergyUnit | str,
) -> float | NDArray[np.float64]:
    """Convert a scalar or NumPy array of energies between units."""
    factor = unit_factor(from_unit, to_unit)
    if factor == 1.0:
        return value
    return value * factor


@overload
def from_hartree(value: float, to_unit: EnergyUnit | str) -> float: ...


@overload
def from_hartree(value: _ArrayT, to_unit: EnergyUnit | str) -> _ArrayT: ...


def from_hartree(
    value: float | NDArray[np.float64], to_unit: EnergyUnit | str
) -> float | NDArray[np.float64]:
    """Convert an energy value (or array) from Hartree to ``to_unit``."""
    return convert_energy(value, EnergyUnit.HARTREE, to_unit)


@overload
def to_hartree(value: float, from_unit: EnergyUnit | str) -> float: ...


@overload
def to_hartree(value: _ArrayT, from_unit: EnergyUnit | str) -> _ArrayT: ...


def to_hartree(
    value: float | NDArray[np.float64], from_unit: EnergyUnit | str
) -> float | NDArray[np.float64]:
    """Convert an energy value (or array) from ``from_unit`` to Hartree."""
    return convert_energy(value, from_unit, EnergyUnit.HARTREE)
