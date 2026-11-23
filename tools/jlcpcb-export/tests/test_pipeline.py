from pathlib import Path

from jlcexport.fab import ExportResult
from jlcexport.parts import Part
from jlcexport.pipeline import run_export
from jlcexport.settings import merged


def part(ref, tht=False, side="top", fp="R_0603_1608Metric", lcsc="C1", **kw):
    return Part(ref=ref, value="10k", footprint=fp, x=10.0, y=20.0, angle=0.0, side=side, tht=tht,
                pads=[(10.0, 20.0), (12.0, 20.0)], courtyard=kw.pop("courtyard", []),
                fields={"LCSC": lcsc} if lcsc else {}, **kw)


class FakeAdapter:
    def __init__(self, parts, fail_save=False):
        self._parts = parts
        self.fail_save = fail_save
        self.saved = False

    def save(self):
        if self.fail_save:
            raise RuntimeError("read-only")
        self.saved = True

    def parts(self):
        return self._parts

    def board_file(self):
        return Path("/proj/My Board.kicad_pcb")

    def copper_count(self):
        return 2

    def drill_origin(self):
        return (5.0, 6.0)


class Recorder:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or ExportResult(written=["/proj/jlcpcb/My_Board-bom.csv"])

    def __call__(self, board_file, out_dir, stem, copper_count, bom_rows, cpl_rows, o, cli):
        self.calls.append(dict(board_file=board_file, out_dir=out_dir, stem=stem, bom=bom_rows, cpl=cpl_rows, o=o, cli=cli))
        return self.result


PARTS = [part("R1"), part("U2", fp="SOT-353_SC-70-5", side="bottom"), part("BT3", tht=True, lcsc=""),
         part("H1", no_bom=True, no_pos=True)]


def test_happy_path_saves_exports_and_summarises():
    a, rec = FakeAdapter(PARTS), Recorder()
    ok, text = run_export(a, merged({}), export_fn=rec, find_cli=lambda c: "/cli")
    assert ok and a.saved
    call = rec.calls[0]
    assert call["out_dir"] == Path("/proj/jlcpcb") and call["stem"] == "My_Board" and call["cli"] == "/cli"
    assert [r[0] for r in call["cpl"]] == ["R1", "U2", "BT3"]
    assert "3 parts" in text and "2 top, 1 bottom" in text
    assert "H1" in text and "U2: 180°" in text and "BT3" in text and "My_Board-bom.csv" in text


def test_drill_origin_and_absolute_output_dir():
    rec = Recorder()
    run_export(FakeAdapter(PARTS), merged({"use_drill_origin": True, "output_dir": "/abs/out"}),
               export_fn=rec, find_cli=lambda c: "/cli")
    assert rec.calls[0]["out_dir"] == Path("/abs/out")
    assert rec.calls[0]["cpl"][0][1:3] == ["5", "-14"]


def test_selection_error_stops_before_export():
    rec = Recorder()
    ok, text = run_export(FakeAdapter([part("D1"), part("d1")]), merged({}), export_fn=rec, find_cli=lambda c: "/cli")
    assert not ok and not rec.calls and "uppercase" in text


def test_missing_cli_and_failed_save_are_errors():
    ok, text = run_export(FakeAdapter(PARTS), merged({}), export_fn=Recorder(), find_cli=lambda c: None)
    assert not ok and "kicad-cli" in text
    ok, text = run_export(FakeAdapter(PARTS, fail_save=True), merged({}), export_fn=Recorder(), find_cli=lambda c: "/cli")
    assert not ok and "save" in text.lower()


def test_export_errors_reported():
    ok, text = run_export(FakeAdapter(PARTS), merged({}), export_fn=Recorder(ExportResult(errors=["kicad-cli gerbers failed"])),
                          find_cli=lambda c: "/cli")
    assert not ok and "gerbers failed" in text and "Nothing was written" in text


# --- LCSC suggestions -------------------------------------------------------------------

from dataclasses import replace  # noqa: E402

from jlcexport.catalog import CatalogResult  # noqa: E402
from jlcexport.lcsc import parse_catalog  # noqa: E402

SAMPLE = (Path(__file__).parent / "fixtures" / "basic-preferred-sample.csv").read_text(encoding="utf-8")


def cat_fn(calls=None, warnings=()):
    def f():
        if calls is not None:
            calls.append(1)
        return CatalogResult(parse_catalog(SAMPLE), "2026-11-22", list(warnings))
    return f


SUGG_PARTS = [part("R1", lcsc=""), part("R2", lcsc=""), part("R3", lcsc="C99"),
              part("R4", lcsc="", dnp=True), replace(part("C7", fp="C_0603_1608Metric", lcsc=""), value="12.3u")]


def _bom(rec):
    return {r[1]: r[3] for r in rec.calls[0]["bom"]}


def _run(parts, s=None, catalog_fn=None, rec=None):
    rec = rec or Recorder()
    ok, text = run_export(FakeAdapter(parts), merged(s or {}), export_fn=rec, find_cli=lambda c: "/cli",
                          catalog_fn=catalog_fn or cat_fn())
    return ok, text, rec


def test_suggestions_fill_the_bom_and_are_listed():
    ok, text, rec = _run(SUGG_PARTS)
    assert ok
    assert _bom(rec) == {"R1,R2": "C25804", "R3": "C99", "C7": ""}
    assert "R1, R2 10k 0603 -> C25804 Basic, 10kΩ ±1%" in text
    assert "2026-11-22" in text and "C7" in text.split("No LCSC suggestion")[1]
    assert "R4" not in text.split("Left out")[0]  # DNP: no suggestion line
    assert "No LCSC number (JLCPCB will ask about these): C7" in text


def test_suggestions_listed_only_when_not_used():
    ok, text, rec = _run(SUGG_PARTS[:2], {"use_suggestions": False})
    assert _bom(rec) == {"R1,R2": ""}
    assert "-> C25804" in text and "not put in the BOM" in text


def test_listed_only_suggestions_with_skip_no_lcsc_still_leave_parts_out():
    ok, text, rec = _run(SUGG_PARTS[:3], {"use_suggestions": False, "skip_no_lcsc": True})
    assert _bom(rec) == {"R3": "C99"} and "-> C25804" in text


def test_catalog_warnings_shown_and_export_continues():
    ok, text, rec = _run(SUGG_PARTS[:2], catalog_fn=lambda: CatalogResult(
        [], "", ["Could not download the JLCPCB parts list (offline)"]))
    assert ok and "offline" in text.split("Warnings")[1]


def test_suggestions_off_never_loads_the_catalog():
    calls = []
    _run(SUGG_PARTS[:2], {"suggest_lcsc": False}, catalog_fn=cat_fn(calls))
    assert calls == []
