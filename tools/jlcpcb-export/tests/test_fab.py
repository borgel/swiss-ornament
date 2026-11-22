import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from jlcexport.fab import (FabOptions, drc_cmd, drc_error_count, drill_cmd, export, find_kicad_cli,
                           gerber_cmd, gerber_layers, safe_stem, zip_members)

FIXTURE = Path(__file__).parent / "fixtures" / "mini.kicad_pcb"
MAC_CLI = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"


def test_safe_stem():
    assert safe_stem("my board ü.kicad_pcb") == "my_board__"
    assert safe_stem("ornament-v1.2.kicad_pcb") == "ornament-v1.2"
    assert safe_stem("") == "board"


def test_gerber_layers():
    base = ["F.Cu", "B.Cu", "F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts"]
    assert gerber_layers(2) == base
    assert gerber_layers(4) == ["F.Cu", "In1.Cu", "In2.Cu"] + base[1:]


def test_gerber_cmd_defaults_and_toggles():
    cmd = gerber_cmd("cli", "b.kicad_pcb", "out", ["F.Cu", "B.Cu"], FabOptions())
    assert cmd[:4] == ["cli", "pcb", "export", "gerbers"] and cmd[-1] == "b.kicad_pcb"
    assert cmd[cmd.index("--layers") + 1] == "F.Cu,B.Cu"
    for flag in ("--subtract-soldermask", "--check-zones"):
        assert flag in cmd
    assert cmd[cmd.index("--precision") + 1] == "6"
    for flag in ("--no-x2", "--no-netlist", "--no-protel-ext", "--use-drill-file-origin",
                 "--exclude-refdes", "--exclude-value", "--include-border-title"):
        assert flag not in cmd
    off = FabOptions(x2=False, netlist=False, protel_ext=False, use_drill_origin=True, plot_refs=False,
                     plot_values=False, subtract_mask=False, check_zones=False)
    cmd = gerber_cmd("cli", "b", "out", ["F.Cu"], off)
    for flag in ("--no-x2", "--no-netlist", "--no-protel-ext", "--use-drill-file-origin",
                 "--exclude-refdes", "--exclude-value"):
        assert flag in cmd
    assert "--subtract-soldermask" not in cmd and "--check-zones" not in cmd


def test_drill_cmd():
    cmd = drill_cmd("cli", "b", "out", FabOptions())
    s = " ".join(cmd)
    for part in ("--format excellon", "--excellon-units mm", "--excellon-zeros-format decimal",
                 "--excellon-oval-format alternate", "--drill-origin absolute", "--excellon-separate-th"):
        assert part in s
    assert "--generate-map" not in cmd and "--excellon-mirror-y" not in cmd
    s = " ".join(drill_cmd("cli", "b", "out", FabOptions(use_drill_origin=True, separate_th=False)))
    assert "--drill-origin plot" in s and "--excellon-separate-th" not in s


def test_drc_cmd_and_count():
    cmd = drc_cmd("cli", "b", "r.json")
    assert cmd[:3] == ["cli", "pcb", "drc"] and "--severity-error" in cmd and "json" in cmd
    report = {"violations": [{"severity": "error"}, {"severity": "warning"}],
              "unconnected_items": [{"severity": "error"}]}
    assert drc_error_count(report) == 2


def test_zip_members():
    files = ["b-F_Cu.gtl", "b-job.gbrjob", "b-PTH.drl", "b-NPTH.drl", "b-In1_Cu.g1", "b-drl_map.gbr", "b-Edge_Cuts.gm1"]
    assert zip_members(files) == ["b-Edge_Cuts.gm1", "b-F_Cu.gtl", "b-In1_Cu.g1", "b-NPTH.drl", "b-PTH.drl"]


def test_find_kicad_cli_order():
    exists = lambda p: p in {"/conf/kicad-cli", "/env/kicad-cli", MAC_CLI, "/x/KiCad.app/Contents/MacOS/kicad-cli"}
    kw = dict(exists=exists, which=lambda n: "/path/kicad-cli", exe="/usr/bin/python3")
    assert find_kicad_cli("/conf/kicad-cli", env={"KICAD_CLI": "/env/kicad-cli"}, **kw) == "/conf/kicad-cli"
    assert find_kicad_cli("", env={"KICAD_CLI": "/env/kicad-cli"}, **kw) == "/env/kicad-cli"
    bundle = "/x/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3"
    assert find_kicad_cli("", env={}, exists=exists, which=lambda n: None, exe=bundle) == "/x/KiCad.app/Contents/MacOS/kicad-cli"
    assert find_kicad_cli("", env={}, **kw) == "/path/kicad-cli"
    assert find_kicad_cli("", env={}, exists=exists, which=lambda n: None, exe="/usr/bin/python3") == MAC_CLI
    assert find_kicad_cli("", env={}, exists=lambda p: False, which=lambda n: None, exe="/p") is None


def _fake_run(fail_on=None, drc_errors=0, prefix="b"):
    def run(cmd, **kw):
        sub = cmd[2] if cmd[1:3] == ["pcb", "drc"] else cmd[3]
        if sub == fail_on:
            return subprocess.CompletedProcess(cmd, 1, "", "boom: bad things")
        out = Path(cmd[cmd.index("--output") + 1])
        if sub == "drc":
            out.write_text(json.dumps({"violations": [{"severity": "error"}] * drc_errors}))
        elif sub == "gerbers":
            for n in (f"{prefix}-F_Cu.gtl", f"{prefix}-job.gbrjob"):
                (out / n).write_text("G04*")
        elif sub == "drill":
            (out / f"{prefix}-PTH.drl").write_text("M48")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


ROWS = dict(bom_rows=[["10k", "R1", "0603", "C1"]], cpl_rows=[["R1", "1", "2", "top", "0"]])


def test_export_writes_all_three(tmp_path):
    out = tmp_path / "jlc"
    res = export("b.kicad_pcb", out, "b", 2, o=FabOptions(), cli="cli", run=_fake_run(drc_errors=3), **ROWS)
    assert not res.errors
    assert sorted(p.name for p in out.iterdir()) == ["b-bom.csv", "b-cpl.csv", "b-gerbers.zip"]
    assert zipfile.ZipFile(out / "b-gerbers.zip").namelist() == ["b-F_Cu.gtl", "b-PTH.drl"]
    assert any("3" in w and "DRC" in w for w in res.warnings)
    assert (out / "b-cpl.csv").read_text().startswith("Designator,Mid X,Mid Y,Layer,Rotation")


def test_export_failure_leaves_output_untouched(tmp_path):
    out = tmp_path / "jlc"
    out.mkdir()
    (out / "b-cpl.csv").write_text("old")
    res = export("b.kicad_pcb", out, "b", 2, o=FabOptions(), cli="cli", run=_fake_run(fail_on="gerbers"), **ROWS)
    assert res.errors and "gerbers" in res.errors[0] and "boom" in res.errors[0]
    assert (out / "b-cpl.csv").read_text() == "old" and not res.written
    assert sorted(p.name for p in out.iterdir()) == ["b-cpl.csv"]


def test_export_skips_drc_when_off(tmp_path):
    calls = []
    run = _fake_run()
    export("b", tmp_path / "o", "b", 2, o=FabOptions(run_drc=False), cli="cli",
           run=lambda c, **k: calls.append(c[2]) or run(c, **k), **ROWS)
    assert "drc" not in calls


@pytest.mark.skipif(not (shutil.which("kicad-cli") or Path(MAC_CLI).exists()), reason="kicad-cli not installed")
def test_end_to_end_with_real_kicad_cli(tmp_path):
    board = tmp_path / "mini.kicad_pcb"
    shutil.copy(FIXTURE, board)
    res = export(str(board), tmp_path / "out", "mini", 2, o=FabOptions(), cli=find_kicad_cli(), **ROWS)
    assert not res.errors, res.errors
    names = zipfile.ZipFile(tmp_path / "out" / "mini-gerbers.zip").namelist()
    exts = sorted(Path(n).suffix for n in names)
    assert exts == sorted([".gtl", ".gbl", ".gto", ".gbo", ".gts", ".gbs", ".gtp", ".gbp", ".gm1", ".drl", ".drl"])
    assert "mini-PTH.drl" in names and "mini-NPTH.drl" in names


def test_zip_member_names_use_the_safe_stem(tmp_path):
    out = tmp_path / "jlc"
    res = export("/p/Mein Böard v2.kicad_pcb", out, "Mein_B_ard_v2", 2, o=FabOptions(), cli="cli",
                 run=_fake_run(prefix="Mein Böard v2"), **ROWS)
    assert not res.errors
    names = zipfile.ZipFile(out / "Mein_B_ard_v2-gerbers.zip").namelist()
    assert names == ["Mein_B_ard_v2-F_Cu.gtl", "Mein_B_ard_v2-PTH.drl"]


def test_locked_old_file_leaves_all_old_outputs_in_place(tmp_path, monkeypatch):
    import os

    from jlcexport import fab

    out = tmp_path / "jlc"
    out.mkdir()
    for n in ("b-bom.csv", "b-cpl.csv", "b-gerbers.zip"):
        (out / n).write_text("old " + n)
    real = os.replace

    def replace(src, dst):
        if str(src).endswith("b-cpl.csv"):  # e.g. open in Excel on Windows
            raise PermissionError("locked")
        return real(src, dst)

    monkeypatch.setattr(fab.os, "replace", replace)
    res = export("b.kicad_pcb", out, "b", 2, o=FabOptions(), cli="cli", run=_fake_run(), **ROWS)
    assert res.errors and "b-cpl.csv" in res.errors[0] and not res.written
    assert sorted(p.name for p in out.iterdir()) == ["b-bom.csv", "b-cpl.csv", "b-gerbers.zip"]
    for n in ("b-bom.csv", "b-cpl.csv", "b-gerbers.zip"):
        assert (out / n).read_text() == "old " + n


@pytest.mark.skipif(not (shutil.which("kicad-cli") or Path(MAC_CLI).exists()), reason="kicad-cli not installed")
def test_end_to_end_non_ascii_board_name(tmp_path):
    board = tmp_path / "Mein Böard.kicad_pcb"
    shutil.copy(FIXTURE, board)
    stem = safe_stem(board.name)
    res = export(str(board), tmp_path / "out", stem, 2, o=FabOptions(), cli=find_kicad_cli(), **ROWS)
    assert not res.errors, res.errors
    names = zipfile.ZipFile(tmp_path / "out" / f"{stem}-gerbers.zip").namelist()
    assert names and all(n.startswith(stem + "-") and n.isascii() and " " not in n for n in names)
