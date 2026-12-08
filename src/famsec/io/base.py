"""Abstract IQA parser protocol and JSON/CSV fixture loaders."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from famsec.models import AtomIQA, MoleculeIQA, ParserError
from famsec.units import EnergyUnit, to_hartree


@runtime_checkable
class IQAParser(Protocol):
    """Protocol for quantum-chemical IQA file parsers."""

    def can_parse(self, path: Path) -> bool:
        """Return True if this parser handles ``path``."""
        ...

    def parse(self, path: Path, *, name: str | None = None) -> MoleculeIQA:
        """Parse ``path`` into a ``MoleculeIQA`` (energies in Hartree)."""
        ...


def _matrix_to_json(mat: NDArray[np.float64] | None) -> list[list[float | None]] | None:
    if mat is None:
        return None
    return [
        [None if np.isnan(val) else float(val) for val in row]
        for row in mat
    ]


def _matrix_from_json(raw: Any) -> NDArray[np.float64] | None:
    if raw is None:
        return None
    return np.array(
        [[np.nan if v is None else float(v) for v in row] for row in raw],
        dtype=np.float64,
    )


def save_molecule_json(molecule: MoleculeIQA, path: Path | str) -> Path:
    """Serialize a ``MoleculeIQA`` state to a portable JSON file (Hartree)."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "name": molecule.name,
        "unit": EnergyUnit.HARTREE.value,
        "atoms": [atom.model_dump() for atom in molecule.atoms],
        "e_int_matrix": _matrix_to_json(molecule.e_int_matrix),
        "v_cl_matrix": _matrix_to_json(molecule.v_cl_matrix),
        "v_xc_matrix": _matrix_to_json(molecule.v_xc_matrix),
        "metadata": molecule.metadata,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def load_molecule_json(path: Path | str, *, name: str | None = None) -> MoleculeIQA:
    """Load a ``MoleculeIQA`` state from a JSON fixture file.

    Supports an optional top-level ``"unit"`` field (default ``"hartree"``); all
    energies are converted to Hartree upon loading.
    """
    src = Path(path)
    if not src.is_file():
        raise ParserError(f"JSON IQA file not found: {src}")
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ParserError(f"Invalid JSON in {src}: {exc}") from exc

    if not isinstance(data, dict) or "atoms" not in data:
        raise ParserError(f"JSON file {src} must be an object containing an 'atoms' list.")

    src_unit = EnergyUnit.parse(data.get("unit", EnergyUnit.HARTREE))
    atoms: list[AtomIQA] = []
    for idx, raw_atom in enumerate(data["atoms"]):
        atom_dict = dict(raw_atom)
        atom_dict.setdefault("index", idx)
        for energy_key in ("e_self", "e_add", "e_int_half_sum", "t", "v_ne", "v_ee"):
            if atom_dict.get(energy_key) is not None:
                atom_dict[energy_key] = to_hartree(float(atom_dict[energy_key]), src_unit)
        atoms.append(AtomIQA.model_validate(atom_dict))

    e_int = _matrix_from_json(data.get("e_int_matrix"))
    v_cl = _matrix_from_json(data.get("v_cl_matrix"))
    v_xc = _matrix_from_json(data.get("v_xc_matrix"))
    if src_unit is not EnergyUnit.HARTREE:
        if e_int is not None:
            e_int = to_hartree(e_int, src_unit)
        if v_cl is not None:
            v_cl = to_hartree(v_cl, src_unit)
        if v_xc is not None:
            v_xc = to_hartree(v_xc, src_unit)

    return MoleculeIQA(
        name=name or str(data.get("name", src.stem)),
        atoms=atoms,
        e_int_matrix=e_int,
        v_cl_matrix=v_cl,
        v_xc_matrix=v_xc,
        metadata=dict(data.get("metadata", {})),
    )


def load_molecule_csv(
    atoms_csv: Path | str,
    pairs_csv: Path | str | None = None,
    *,
    name: str | None = None,
    unit: EnergyUnit | str = EnergyUnit.HARTREE,
) -> MoleculeIQA:
    """Load a ``MoleculeIQA`` from tabular CSV files.

    Expected ``atoms_csv`` columns:
        Required: ``label``, ``e_self``.
        Optional: ``element``, ``e_add``, ``e_int_half_sum``, ``t``, ``v_ne``, ``v_ee``,
        ``population``, ``charge``, ``x``, ``y``, ``z``.

    Expected ``pairs_csv`` columns (optional):
        Required: ``atom_a``, ``atom_b``, and at least one of ``e_int`` or (``v_cl`` and ``v_xc``).
    """
    atoms_path = Path(atoms_csv)
    if not atoms_path.is_file():
        raise ParserError(f"Atoms CSV file not found: {atoms_path}")

    src_unit = EnergyUnit.parse(unit)
    df_atoms = pd.read_csv(atoms_path)
    required_cols = {"label", "e_self"}
    missing_cols = required_cols - set(df_atoms.columns)
    if missing_cols:
        raise ParserError(
            f"Atoms CSV {atoms_path} is missing required columns: {sorted(missing_cols)}"
        )

    def _opt_float(row: pd.Series, col: str, convert: bool = True) -> float | None:
        if col not in row.index or pd.isna(row[col]):
            return None
        val = float(row[col])
        return to_hartree(val, src_unit) if convert else val

    atoms: list[AtomIQA] = []
    for idx, (_, row) in enumerate(df_atoms.iterrows()):
        coords = None
        if all(c in row.index and not pd.isna(row[c]) for c in ("x", "y", "z")):
            coords = (float(row["x"]), float(row["y"]), float(row["z"]))
        atoms.append(
            AtomIQA(
                index=idx,
                label=str(row["label"]).strip(),
                element=str(row["element"]).strip()
                if "element" in row.index and not pd.isna(row["element"])
                else "",
                e_self=to_hartree(float(row["e_self"]), src_unit),
                e_add=_opt_float(row, "e_add"),
                e_int_half_sum=_opt_float(row, "e_int_half_sum"),
                t=_opt_float(row, "t"),
                v_ne=_opt_float(row, "v_ne"),
                v_ee=_opt_float(row, "v_ee"),
                population=_opt_float(row, "population", convert=False),
                charge=_opt_float(row, "charge", convert=False),
                coords=coords,
            )
        )

    n = len(atoms)
    label_to_idx = {a.label: a.index for a in atoms}
    e_int_mat: NDArray[np.float64] | None = None
    v_cl_mat: NDArray[np.float64] | None = None
    v_xc_mat: NDArray[np.float64] | None = None

    if pairs_csv is not None:
        pairs_path = Path(pairs_csv)
        if not pairs_path.is_file():
            raise ParserError(f"Pairs CSV file not found: {pairs_path}")
        df_pairs = pd.read_csv(pairs_path)
        if not {"atom_a", "atom_b"}.issubset(df_pairs.columns):
            raise ParserError(f"Pairs CSV {pairs_path} must contain 'atom_a' and 'atom_b' columns.")

        has_eint = "e_int" in df_pairs.columns
        has_vcl = "v_cl" in df_pairs.columns
        has_vxc = "v_xc" in df_pairs.columns
        if not has_eint and not (has_vcl and has_vxc):
            raise ParserError(
                f"Pairs CSV {pairs_path} must contain 'e_int' or both 'v_cl' and 'v_xc'."
            )

        if has_eint:
            e_int_mat = np.full((n, n), np.nan, dtype=np.float64)
            np.fill_diagonal(e_int_mat, 0.0)
        if has_vcl:
            v_cl_mat = np.full((n, n), np.nan, dtype=np.float64)
            np.fill_diagonal(v_cl_mat, 0.0)
        if has_vxc:
            v_xc_mat = np.full((n, n), np.nan, dtype=np.float64)
            np.fill_diagonal(v_xc_mat, 0.0)

        for _, row in df_pairs.iterrows():
            la = str(row["atom_a"]).strip()
            lb = str(row["atom_b"]).strip()
            if la not in label_to_idx or lb not in label_to_idx:
                raise ParserError(f"Unknown atom label in pairs CSV: ({la!r}, {lb!r}).")
            ia, ib = label_to_idx[la], label_to_idx[lb]
            if ia == ib:
                continue
            if e_int_mat is not None and not pd.isna(row["e_int"]):
                val = to_hartree(float(row["e_int"]), src_unit)
                e_int_mat[ia, ib] = e_int_mat[ib, ia] = val
            if v_cl_mat is not None and not pd.isna(row["v_cl"]):
                val = to_hartree(float(row["v_cl"]), src_unit)
                v_cl_mat[ia, ib] = v_cl_mat[ib, ia] = val
            if v_xc_mat is not None and not pd.isna(row["v_xc"]):
                val = to_hartree(float(row["v_xc"]), src_unit)
                v_xc_mat[ia, ib] = v_xc_mat[ib, ia] = val

    return MoleculeIQA(
        name=name or atoms_path.stem,
        atoms=atoms,
        e_int_matrix=e_int_mat,
        v_cl_matrix=v_cl_mat,
        v_xc_matrix=v_xc_mat,
        metadata={"source": str(atoms_path)},
    )


def load_molecule(path: Path | str, *, name: str | None = None) -> MoleculeIQA:
    """Auto-detect file format and load a ``MoleculeIQA`` state.

    Supports:
        - ``.json`` (portable FAMSEC JSON format)
        - ``.sum`` / ``.int`` (AIMAll output files)
        - Directory containing AIMAll ``.sum`` / ``.int`` files or ``atoms.csv`` (+ ``pairs.csv``)
    """
    from famsec.io.aimall import AIMAllParser

    src = Path(path)
    if not src.exists():
        raise ParserError(f"Input path does not exist: {src}")

    if src.is_file():
        suffix = src.suffix.lower()
        if suffix == ".json":
            return load_molecule_json(src, name=name)
        if suffix == ".csv":
            return load_molecule_csv(src, name=name)
        aimall = AIMAllParser()
        if aimall.can_parse(src):
            return aimall.parse(src, name=name)
        raise ParserError(f"Unsupported IQA file extension: {src.suffix!r} ({src})")

    # Directory auto-detection
    atoms_csv = src / "atoms.csv"
    if atoms_csv.is_file():
        pairs_csv = src / "pairs.csv"
        return load_molecule_csv(
            atoms_csv,
            pairs_csv if pairs_csv.is_file() else None,
            name=name or src.name,
        )

    aimall = AIMAllParser()
    if aimall.can_parse(src):
        return aimall.parse(src, name=name)

    raise ParserError(f"Could not find recognizable IQA files in directory: {src}")
