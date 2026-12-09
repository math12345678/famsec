"""FAMSEC: Fragment Attributed Molecular System Energy Change (IQA/QCT)."""

from famsec.core.engine import FAMSECEngine, validate_atom_alignment
from famsec.core.profile import ProfileResult, StepwisePoint, analyze_pathway
from famsec.core.scanner import FAMSECScanner
from famsec.io.aimall import AIMAllParser, parse_aimall_int, parse_aimall_sum
from famsec.io.base import (
    load_molecule,
    load_molecule_csv,
    load_molecule_json,
    save_molecule_json,
)
from famsec.models import (
    AtomAlignmentError,
    AtomIQA,
    DiagnosticReport,
    FAMSECError,
    FragmentResult,
    FragmentScanRecord,
    InvalidFragmentError,
    MatrixSymmetryError,
    MissingInteractionDataError,
    MoleculeIQA,
    ParserError,
    ScanResult,
)
from famsec.units import (
    HARTREE_TO_KCAL,
    HARTREE_TO_KJ,
    EnergyUnit,
    convert_energy,
    from_hartree,
    to_hartree,
)

__version__ = "0.1.2"

__all__ = [
    "AIMAllParser",
    "AtomAlignmentError",
    "AtomIQA",
    "DiagnosticReport",
    "EnergyUnit",
    "FAMSECEngine",
    "FAMSECError",
    "FAMSECScanner",
    "FragmentResult",
    "FragmentScanRecord",
    "HARTREE_TO_KCAL",
    "HARTREE_TO_KJ",
    "InvalidFragmentError",
    "MatrixSymmetryError",
    "MissingInteractionDataError",
    "MoleculeIQA",
    "ParserError",
    "ProfileResult",
    "ScanResult",
    "StepwisePoint",
    "__version__",
    "analyze_pathway",
    "convert_energy",
    "from_hartree",
    "load_molecule",
    "load_molecule_csv",
    "load_molecule_json",
    "parse_aimall_int",
    "parse_aimall_sum",
    "save_molecule_json",
    "to_hartree",
    "validate_atom_alignment",
]
