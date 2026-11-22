"""Gerbers, drill and DRC through kicad-cli, and the all-or-nothing export of the three files.

kicad-cli reads the board file on disk, so the caller saves the board first.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .bom import BOM_HEADER, write_csv
from .cpl import CPL_HEADER

_DEFAULT_PATHS = (
    "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
    r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe",
    "/usr/bin/kicad-cli",
    "/usr/local/bin/kicad-cli",
)


@dataclass
class FabOptions:
    use_drill_origin: bool = False
    protel_ext: bool = True
    x2: bool = True
    netlist: bool = True
    subtract_mask: bool = True
    plot_refs: bool = True
    plot_values: bool = True
    check_zones: bool = True
    separate_th: bool = True
    run_drc: bool = True


@dataclass
class ExportResult:
    written: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)  # macOS file names come back decomposed (NFD)


def safe_stem(name: str) -> str:
    name = _nfc(name)
    stem = name[: -len(".kicad_pcb")] if name.endswith(".kicad_pcb") else name
    return re.sub(r"[^A-Za-z0-9._-]", "_", stem) or "board"


def gerber_layers(copper_count: int) -> List[str]:
    inner = [f"In{i}.Cu" for i in range(1, max(copper_count - 2, 0) + 1)]
    return ["F.Cu"] + inner + ["B.Cu", "F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen",
                               "F.Mask", "B.Mask", "Edge.Cuts"]


def find_kicad_cli(configured: str = "", env=os.environ, exists=os.path.exists, which=shutil.which,
                   exe: str = sys.executable) -> Optional[str]:
    candidates = [configured, env.get("KICAD_CLI", "")]
    if "KiCad.app/" in exe:
        candidates.append(exe.split("KiCad.app/")[0] + "KiCad.app/Contents/MacOS/kicad-cli")
    elif exe.lower().endswith("python.exe"):
        candidates.append(os.path.join(os.path.dirname(exe), "kicad-cli.exe"))
    for c in candidates:
        if c and exists(c):
            return c
    found = which("kicad-cli")
    if found:
        return found
    for c in _DEFAULT_PATHS:
        if exists(c):
            return c
    return None


def gerber_cmd(cli: str, board: str, outdir: str, layers: List[str], o: FabOptions) -> List[str]:
    cmd = [cli, "pcb", "export", "gerbers", "--output", str(outdir), "--layers", ",".join(layers),
           "--precision", "6"]
    flags = [
        (not o.x2, "--no-x2"),
        (not o.netlist, "--no-netlist"),
        (not o.protel_ext, "--no-protel-ext"),
        (o.subtract_mask, "--subtract-soldermask"),
        (o.use_drill_origin, "--use-drill-file-origin"),
        (not o.plot_refs, "--exclude-refdes"),
        (not o.plot_values, "--exclude-value"),
        (o.check_zones, "--check-zones"),
    ]
    return cmd + [f for on, f in flags if on] + [str(board)]


def drill_cmd(cli: str, board: str, outdir: str, o: FabOptions) -> List[str]:
    cmd = [cli, "pcb", "export", "drill", "--output", str(outdir), "--format", "excellon",
           "--excellon-units", "mm", "--excellon-zeros-format", "decimal",
           "--excellon-oval-format", "alternate",
           "--drill-origin", "plot" if o.use_drill_origin else "absolute"]
    if o.separate_th:
        cmd.append("--excellon-separate-th")
    return cmd + [str(board)]


def drc_cmd(cli: str, board: str, report: str) -> List[str]:
    return [cli, "pcb", "drc", "--output", str(report), "--format", "json", "--severity-error", str(board)]


def drc_error_count(report: dict) -> int:
    items = list(report.get("violations", [])) + list(report.get("unconnected_items", []))
    return sum(1 for i in items if i.get("severity", "error") == "error")


def zip_members(files: List[str]) -> List[str]:
    """Gerber and drill files for the zip; no job file, maps or reports."""
    keep = [f for f in files if not f.endswith((".gbrjob", ".rpt", ".json")) and "drl_map" not in f]
    return sorted(keep)


def _run(run, cmd, what: str, res: ExportResult) -> bool:
    try:
        p = run(cmd, capture_output=True, text=True)
    except OSError as e:
        res.errors.append(f"kicad-cli {what} could not start: {e}")
        return False
    if p.returncode != 0:
        tail = "\n".join((p.stderr or p.stdout or "").strip().splitlines()[-8:])
        res.errors.append(f"kicad-cli {what} failed (exit {p.returncode}):\n{tail}")
        return False
    return True


def export(board_file, out_dir, stem: str, copper_count: int, bom_rows, cpl_rows, o: FabOptions,
           cli: str, run=subprocess.run) -> ExportResult:
    """Build BOM, CPL and Gerber zip in a temp dir; move them into out_dir only if all succeed."""
    res = ExportResult()
    out_dir = Path(out_dir)
    with tempfile.TemporaryDirectory(prefix="jlcexport-") as tmp:
        tmp = Path(tmp)
        if o.run_drc:
            report = tmp / "drc.json"
            if _run(run, drc_cmd(cli, board_file, report), "drc", res):
                try:
                    n = drc_error_count(json.loads(report.read_text()))
                    if n:
                        res.warnings.append(f"DRC reports {n} error(s); JLCPCB asks for zero DRC errors")
                except (OSError, ValueError) as e:
                    res.warnings.append(f"Could not read the DRC report: {e}")
            else:
                res.warnings.append("DRC did not run: " + res.errors.pop())

        gdir = tmp / "gerbers"
        gdir.mkdir()
        if not (_run(run, gerber_cmd(cli, board_file, gdir, gerber_layers(copper_count), o), "gerbers", res)
                and _run(run, drill_cmd(cli, board_file, gdir, o), "drill", res)):
            return res

        files = {
            f"{stem}-bom.csv": tmp / f"{stem}-bom.csv",
            f"{stem}-cpl.csv": tmp / f"{stem}-cpl.csv",
            f"{stem}-gerbers.zip": tmp / f"{stem}-gerbers.zip",
        }
        write_csv(files[f"{stem}-bom.csv"], BOM_HEADER, bom_rows)
        write_csv(files[f"{stem}-cpl.csv"], CPL_HEADER, cpl_rows)
        members = zip_members([p.name for p in gdir.iterdir() if p.is_file()])
        if not any(m.endswith(".drl") for m in members):
            res.warnings.append("No drill file was produced (board has no holes?)")
        board_stem = _nfc(Path(board_file).stem)  # kicad-cli names every plot after the board file
        with zipfile.ZipFile(files[f"{stem}-gerbers.zip"], "w", zipfile.ZIP_DEFLATED) as z:
            for m in members:
                n = _nfc(m)
                arc = stem + n[len(board_stem):] if n.startswith(board_stem) else safe_stem(n)
                z.write(gdir / m, arc)

        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            res.errors.append(f"Could not create {out_dir}: {e}")
            return res
        _install(files, out_dir, res)
    return res


def _install(files, out_dir: Path, res: ExportResult) -> None:
    """Replace the outputs as a set: stage, move old files aside, put new ones in place.

    Any failure restores the old files and removes staged ones, so the folder never mixes
    a new BOM/CPL with an old zip (e.g. when the old CPL is open in Excel on Windows).
    """
    staged, backed_up, installed = [], [], []
    current = out_dir
    try:
        for name, src in files.items():
            current = out_dir / name
            tmp = out_dir / f".{name}.new"
            shutil.copyfile(str(src), str(tmp))
            staged.append((tmp, current))
        for _tmp, dest in staged:
            current = dest
            if dest.exists():
                old = dest.with_name(f".{dest.name}.old")
                os.replace(dest, old)
                backed_up.append((old, dest))
        for tmp, dest in staged:
            current = dest
            os.replace(tmp, dest)
            installed.append(dest)
    except OSError as e:
        for dest in installed:
            _quiet(os.remove, dest)
        for old, dest in backed_up:
            _quiet(os.replace, old, dest)
        for tmp, _dest in staged:
            _quiet(os.remove, tmp)
        res.errors.append(f"Could not write {current}: {e.strerror or e}. "
                          "The previous files were left as they were.")
        return
    for old, _dest in backed_up:
        _quiet(os.remove, old)
    res.written.extend(str(d) for d in installed)


def _quiet(fn, *args) -> None:
    try:
        fn(*args)
    except OSError:
        pass
