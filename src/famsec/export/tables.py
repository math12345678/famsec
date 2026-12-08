"""Tabular and structured export utilities (CSV, JSON, Markdown, Excel)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from famsec.models import FragmentResult, ScanResult

ExportFormat = Literal["auto", "csv", "json", "md", "xlsx"]


def _resolve_format(path: Path, fmt: ExportFormat) -> Literal["csv", "json", "md", "xlsx"]:
    if fmt != "auto":
        return fmt
    ext = path.suffix.lower()
    mapping: dict[str, Literal["csv", "json", "md", "xlsx"]] = {
        ".csv": "csv",
        ".json": "json",
        ".md": "md",
        ".markdown": "md",
        ".xlsx": "xlsx",
    }
    if ext not in mapping:
        raise ValueError(
            f"Cannot infer export format from extension {ext!r}. "
            "Specify fmt explicitly ('csv', 'json', 'md', 'xlsx')."
        )
    return mapping[ext]


def _fmt_num(val: float | None, decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{val:+.{decimals}f}"


def fragment_result_to_dict(result: FragmentResult) -> dict[str, Any]:
    """Flatten a ``FragmentResult`` into a table-friendly dictionary."""
    return {
        "fragment": "-".join(result.fragment_labels),
        "ref": result.ref_name,
        "fin": result.fin_name,
        "unit": result.unit.value,
        "mode": result.mode,
        "delta_e_add": result.delta_e_add,
        "delta_e_self": result.delta_e_self,
        "delta_e_int_intra": result.delta_e_int_intra,
        "delta_e_int_inter": result.delta_e_int_inter,
        "loc_famsec": result.loc_famsec,
        "mol_famsec": result.mol_famsec,
        "delta_v_cl_intra": result.delta_v_cl_intra,
        "delta_v_xc_intra": result.delta_v_xc_intra,
        "delta_v_cl_inter": result.delta_v_cl_inter,
        "delta_v_xc_inter": result.delta_v_xc_inter,
        "delta_population": result.delta_population,
        "residual_eq11_vs_full": result.diagnostics.residual_eq11_vs_full,
        "residual_eq12_vs_full": result.diagnostics.residual_eq12_vs_full,
        "quadrature_warning": result.diagnostics.quadrature_warning,
    }


def fragment_results_to_dataframe(results: Sequence[FragmentResult]) -> pd.DataFrame:
    """Convert one or more ``FragmentResult`` objects into a ``pandas.DataFrame``."""
    return pd.DataFrame([fragment_result_to_dict(r) for r in results])


def format_fragment_markdown(result: FragmentResult, *, decimals: int = 2) -> str:
    """Format a single ``FragmentResult`` as a clean GitHub-Flavored Markdown table."""
    frag_str = "{" + ", ".join(result.fragment_labels) + "}"
    unit = result.unit.value
    header_line = (
        f"### FAMSEC Analysis: `{result.ref_name}` -> `{result.fin_name}` "
        f"| Fragment `G = {frag_str}`"
    )
    lines = [
        header_line,
        "",
        f"- **Mode:** `{result.mode}` | **Unit:** `{unit}`",
        "",
        f"| Quantity | Value ({unit}) |",
        "| :--- | ---: |",
        f"| ΔE_add(G) | {_fmt_num(result.delta_e_add, decimals)} |",
        f"| ΔE_self(G) | {_fmt_num(result.delta_e_self, decimals)} |",
        f"| ΔE_int(G) | {_fmt_num(result.delta_e_int_intra, decimals)} |",
        f"| **loc-FAMSEC(G)** | **{_fmt_num(result.loc_famsec, decimals)}** |",
        f"| ΔE_int(G,H) | {_fmt_num(result.delta_e_int_inter, decimals)} |",
        f"| **mol-FAMSEC(G)** | **{_fmt_num(result.mol_famsec, decimals)}** |",
    ]
    if result.delta_v_cl_intra is not None and result.delta_v_xc_intra is not None:
        lines.append(f"| ΔV_cl(G) | {_fmt_num(result.delta_v_cl_intra, decimals)} |")
        lines.append(f"| ΔV_xc(G) | {_fmt_num(result.delta_v_xc_intra, decimals)} |")
    if result.delta_v_cl_inter is not None and result.delta_v_xc_inter is not None:
        lines.append(f"| ΔV_cl(G,H) | {_fmt_num(result.delta_v_cl_inter, decimals)} |")
        lines.append(f"| ΔV_xc(G,H) | {_fmt_num(result.delta_v_xc_inter, decimals)} |")
    if result.delta_population is not None:
        lines.append(f"| ΔN(G) (e) | {result.delta_population:+.4f} |")

    if result.diagnostics.warnings:
        lines.append("")
        lines.append("**Diagnostics Warnings:**")
        for w in result.diagnostics.warnings:
            lines.append(f"- {w}")

    return "\n".join(lines) + "\n"


def format_scan_markdown(
    scan: ScanResult,
    *,
    top_k: int = 10,
    by: Literal["mol_famsec", "loc_famsec", "delta_e_int_intra"] = "mol_famsec",
    decimals: int = 2,
) -> str:
    """Format top stabilizing and destabilizing fragments from a ``ScanResult``."""
    unit = scan.unit.value
    stab = scan.top_stabilizing(top_k, by=by)
    destab = scan.top_destabilizing(top_k, by=by)

    def _table(title: str, rows: list[Any]) -> list[str]:
        out = [
            f"#### {title}",
            "",
            f"| Rank | Fragment | ΔE_self ({unit}) | ΔE_int(G) ({unit}) | loc-FAMSEC ({unit}) | "
            f"ΔE_int(G,H) ({unit}) | mol-FAMSEC ({unit}) |",
            "| ---: | :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for rank, rec in enumerate(rows, start=1):
            frag = "-".join(rec.fragment_labels)
            out.append(
                f"| {rank} | `{frag}` | {_fmt_num(rec.delta_e_self, decimals)} | "
                f"{_fmt_num(rec.delta_e_int_intra, decimals)} | "
                f"{_fmt_num(rec.loc_famsec, decimals)} | "
                f"{_fmt_num(rec.delta_e_int_inter, decimals)} | "
                f"**{_fmt_num(rec.mol_famsec, decimals)}** |"
            )
        return out

    header = [
        f"### FAMSEC Combinatorial Scan: `{scan.ref_name}` -> `{scan.fin_name}`",
        "",
        f"- **Fragment size:** `{scan.fragment_size}` | **Total fragments:** `{scan.n_fragments}` "
        f"| **Ranked by:** `{by}` | **Unit:** `{unit}`",
        "",
    ]
    return (
        "\n".join(
            header
            + _table(f"Top {len(stab)} Stabilizing Fragments", stab)
            + [""]
            + _table(f"Top {len(destab)} Destabilizing Fragments", destab)
        )
        + "\n"
    )


def export_fragment_result(
    result: FragmentResult,
    path: Path | str,
    *,
    fmt: ExportFormat = "auto",
) -> Path:
    """Export a ``FragmentResult`` to CSV, JSON, Markdown, or Excel."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    target = _resolve_format(out_path, fmt)

    if target == "json":
        out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    elif target == "csv":
        fragment_results_to_dataframe([result]).to_csv(out_path, index=False)
    elif target == "md":
        out_path.write_text(format_fragment_markdown(result), encoding="utf-8")
    elif target == "xlsx":
        fragment_results_to_dataframe([result]).to_excel(out_path, index=False)
    return out_path


def export_scan_result(
    scan: ScanResult,
    path: Path | str,
    *,
    fmt: ExportFormat = "auto",
    top_k: int | None = None,
) -> Path:
    """Export a ``ScanResult`` to CSV, JSON, Markdown, or Excel."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    target = _resolve_format(out_path, fmt)

    if target == "json":
        payload = json.loads(scan.model_dump_json())
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    elif target == "csv":
        df = scan.to_dataframe()
        if top_k is not None:
            df = df.reindex(df["mol_famsec"].abs().sort_values(ascending=False).index).head(top_k)
        df.to_csv(out_path, index=False)
    elif target == "md":
        out_path.write_text(format_scan_markdown(scan, top_k=top_k or 10), encoding="utf-8")
    elif target == "xlsx":
        df = scan.to_dataframe()
        df.to_excel(out_path, index=False)
    return out_path
