"""End-to-end CLI, export (CSV/JSON/MD/XLSX), and headless plot generation tests."""

from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
from click.testing import CliRunner

from famsec.cli import main
from famsec.core.engine import FAMSECEngine
from famsec.core.profile import analyze_pathway
from famsec.core.scanner import FAMSECScanner
from famsec.export.tables import export_fragment_result, export_scan_result
from famsec.io.base import save_molecule_json
from famsec.viz.plots import (
    plot_delta_e_int_heatmap,
    plot_famsec_bars,
    plot_pathway_profile,
)
from tests.test_engine_invariants import make_exact_synthetic_molecule

matplotlib.use("Agg")


def test_exports_all_formats(tmp_path: Path) -> None:
    """Export FragmentResult and ScanResult to CSV, JSON, Markdown, and Excel."""
    ref = make_exact_synthetic_molecule("ref", 6, seed=1)
    fin = make_exact_synthetic_molecule("fin", 6, seed=2)
    engine = FAMSECEngine(ref, fin)
    res = engine.analyze_fragment([0, 1])
    scan = FAMSECScanner(engine).scan_pairs()

    for ext in ("csv", "json", "md", "xlsx"):
        p_frag = export_fragment_result(res, tmp_path / f"frag.{ext}")
        p_scan = export_scan_result(scan, tmp_path / f"scan.{ext}")
        assert p_frag.is_file() and p_frag.stat().st_size > 0
        assert p_scan.is_file() and p_scan.stat().st_size > 0


def test_headless_plots(tmp_path: Path) -> None:
    """Headless Matplotlib bar chart and heatmap save non-empty PNG files."""
    ref = make_exact_synthetic_molecule("ref", 6, seed=3)
    fin = make_exact_synthetic_molecule("fin", 6, seed=4)
    engine = FAMSECEngine(ref, fin)
    scan = FAMSECScanner(engine).scan_pairs()

    bar_path = tmp_path / "bars.png"
    hm_path = tmp_path / "heatmap.png"

    fig1 = plot_famsec_bars(scan, top_k=6, save_path=bar_path)
    plt.close(fig1)
    fig2 = plot_delta_e_int_heatmap(engine, save_path=hm_path)
    plt.close(fig2)

    assert bar_path.is_file() and bar_path.stat().st_size > 1000
    assert hm_path.is_file() and hm_path.stat().st_size > 1000

    s2 = make_exact_synthetic_molecule("s2", 6, seed=5)
    profile = analyze_pathway([ref, fin, s2], fragment=[0, 1])
    prof_path = tmp_path / "pathway.png"
    fig3 = plot_pathway_profile(profile, cumulative=True, save_path=prof_path)
    plt.close(fig3)
    assert prof_path.is_file() and prof_path.stat().st_size > 1000


def test_cli_analyze_scan_validate(tmp_path: Path) -> None:
    """End-to-end CLI smoke tests for `famsec analyze`, `scan`, and `validate`."""
    ref = make_exact_synthetic_molecule("ref6", 6, seed=5)
    fin = make_exact_synthetic_molecule("fin6", 6, seed=6)
    ref_path = save_molecule_json(ref, tmp_path / "ref.json")
    fin_path = save_molecule_json(fin, tmp_path / "fin.json")

    runner = CliRunner()

    # validate
    r_val = runner.invoke(main, ["validate", str(ref_path), str(fin_path)])
    assert r_val.exit_code == 0, r_val.output
    assert "Alignment: OK (6 atoms)" in r_val.output

    # analyze with CSV export and plot
    out_csv = tmp_path / "cli_frag.csv"
    out_png = tmp_path / "cli_frag.png"
    r_an = runner.invoke(
        main,
        [
            "analyze",
            str(ref_path),
            str(fin_path),
            "--fragment",
            "C1,N2",
            "--output",
            str(out_csv),
            "--plot",
            str(out_png),
        ],
    )
    assert r_an.exit_code == 0, r_an.output
    assert "mol-FAMSEC(G)" in r_an.output
    assert out_csv.is_file()
    assert out_png.is_file()

    # scan with JSON export, bar chart, and heatmap
    scan_json = tmp_path / "cli_scan.json"
    scan_bar = tmp_path / "cli_scan_bar.png"
    scan_hm = tmp_path / "cli_scan_hm.png"
    r_sc = runner.invoke(
        main,
        [
            "scan",
            str(ref_path),
            str(fin_path),
            "--size",
            "2",
            "--top",
            "5",
            "--output",
            str(scan_json),
            "--plot",
            str(scan_bar),
            "--heatmap",
            str(scan_hm),
        ],
    )
    assert r_sc.exit_code == 0, r_sc.output
    assert "Top 5 Stabilizing Fragments" in r_sc.output
    assert scan_json.is_file()
    assert scan_bar.is_file()
    assert scan_hm.is_file()

    # report (multi-sheet Excel workbook)
    wb_path = tmp_path / "full_report.xlsx"
    r_rep = runner.invoke(
        main,
        ["report", str(ref_path), str(fin_path), "--output", str(wb_path)],
    )
    assert r_rep.exit_code == 0, r_rep.output
    assert wb_path.is_file() and wb_path.stat().st_size > 2000

    import openpyxl

    wb = openpyxl.load_workbook(wb_path, read_only=True)
    try:
        assert set(wb.sheetnames) == {
            "Summary",
            "Single_Atoms",
            "2-atom_Fragments",
            "3-atom_Fragments",
            "Interactions_XC",
        }
    finally:
        wb.close()
