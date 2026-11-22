import pytest

from jlcexport.parts import Part, lcsc_of, select_assembled


def part(ref="R1", lcsc="C1", **kw):
    fields = kw.pop("fields", {"LCSC": lcsc} if lcsc else {})
    base = dict(ref=ref, value="10k", footprint="R_0603_1608Metric", x=0.0, y=0.0, angle=0.0,
                side="top", tht=False, pads=[(0, 0)], courtyard=[], fields=fields)
    base.update(kw)
    return Part(**base)


def reasons(sel):
    return dict(sel.excluded)


@pytest.mark.parametrize("ref", ["", "R?", "REF**"])
def test_unannotated_refs_are_excluded(ref):
    sel = select_assembled([part(ref=ref), part("R2")])
    assert [p.ref for p in sel.kept] == ["R2"]
    assert len(sel.excluded) == 1 and "annotated" in sel.excluded[0][1]


def test_dnp_excluded():
    assert "DNP" in reasons(select_assembled([part(dnp=True), part("R2")]))["R1"]


def test_both_exclude_flags_drop_without_warning():
    sel = select_assembled([part(no_bom=True, no_pos=True), part("R2")])
    assert "R1" in reasons(sel) and not sel.warnings


@pytest.mark.parametrize("flag", ["no_bom", "no_pos"])
def test_one_exclude_flag_drops_from_both_with_warning(flag):
    sel = select_assembled([part(**{flag: True}), part("R2")])
    assert "R1" in reasons(sel)
    assert any("R1" in w and "both" in w for w in sel.warnings)


def test_no_pads_excluded():
    assert "pads" in reasons(select_assembled([part(has_pads=False, pads=[]), part("R2")]))["R1"]


def test_tht_excluded_only_when_disabled():
    parts = [part("BT1", tht=True), part("R2")]
    assert [p.ref for p in select_assembled(parts).kept] == ["BT1", "R2"]
    sel = select_assembled(parts, include_tht=False)
    assert "through-hole" in reasons(sel)["BT1"]


def test_missing_lcsc_kept_with_warning_or_skipped():
    parts = [part("BT3", lcsc=""), part("R2")]
    sel = select_assembled(parts)
    assert [p.ref for p in sel.kept] == ["BT3", "R2"]
    assert any("BT3" in w and "LCSC" in w for w in sel.warnings)
    sel = select_assembled(parts, skip_no_lcsc=True)
    assert "LCSC" in reasons(sel)["BT3"]


def test_lcsc_alias_fallback_and_mpn_ignored():
    assert lcsc_of(part(fields={"LCSC": "", "LCSC Part #": "C123"}), "LCSC") == "C123"
    assert lcsc_of(part(fields={"MPN": "RC0603"}), "LCSC") == ""
    assert lcsc_of(part(fields={"Part": " C9 "}), "Part") == "C9"


def test_case_insensitive_designator_collision_is_error():
    sel = select_assembled([part("D1"), part("d1")])
    assert sel.errors and "D1" in sel.errors[0] and "d1" in sel.errors[0]


def test_nothing_to_assemble_is_error():
    sel = select_assembled([part(dnp=True)])
    assert any("no parts" in e.lower() for e in sel.errors)
