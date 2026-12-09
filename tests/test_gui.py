"""Headless offscreen smoke tests for the PySide6 FAMSEC desktop GUI."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PySide6 = pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from famsec.gui.app import FAMSECMainWindow, _configure_qt_plugins  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    _configure_qt_plugins()
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_gui_demo_workflow_and_bidirectional_swap(qapp: QApplication) -> None:
    """Verify demo load, fragment analysis, swap antisymmetry, scanner, and heatmap."""
    win = FAMSECMainWindow()
    try:
        win.load_demo_states()
        assert win.engine is not None
        assert win.last_fragment_result is not None
        fwd_mol = win.last_fragment_result.mol_famsec
        # Demo simulates H-bond formation for {O1, H5} -> stabilizing (< 0)
        assert fwd_mol < 0.0
        assert win.frag_table.rowCount() >= 8
        assert win.frag_plot_pane.figure is not None

        # Run combinatorial pair scan (C(8,2) = 28 pairs)
        win.run_combinatorial_scan()
        assert win.last_scan_result is not None
        assert win.last_scan_result.n_fragments == 28
        assert win.scan_table.rowCount() == 28
        assert win.scan_plot_pane.figure is not None

        # Render pairwise heatmap
        win.render_heatmap()
        assert win.heatmap_pane.figure is not None

        # Tab 4: 80XC classification
        win.run_xc_classification()
        assert win.last_xc_report is not None
        assert win.xc_table.rowCount() == 28
        assert win.xc_plot_pane.figure is not None

        # Tab 5: Multi-state pathway (using ref -> fin -> ref)
        assert win.ref_mol is not None and win.fin_mol is not None
        win.pathway_states = [
            ("ref", win.ref_mol),
            ("fin", win.fin_mol),
            ("ref2", win.ref_mol),
        ]
        win.pathway_frag_edit.setText("O1,H5")
        win.run_pathway_analysis()
        assert win.last_profile_result is not None
        assert win.pathway_plot_pane.figure is not None

        # Tab 6: Atom Friendliness & QTAIM
        win.run_atom_friendliness()
        assert win.atoms_table.rowCount() == 8
        assert win.atoms_plot_pane.figure is not None

        # Select All button & Font Size scaling control
        win._select_all_atoms()
        assert len(win._selected_labels()) == 8
        win.font_size_spin.setValue(15)
        assert qapp.font().pointSize() == 15

        # Bi-directional swap must negate mol-FAMSEC
        win.swap_states()
        for idx in (0, 4):
            item = win.atom_list.item(idx)
            assert item is not None
            from PySide6.QtCore import Qt

            item.setCheckState(Qt.CheckState.Checked)
        win.run_fragment_analysis()
        assert win.last_fragment_result is not None
        assert win.last_fragment_result.mol_famsec == pytest.approx(-fwd_mol, abs=1e-9)
    finally:
        win.close()
