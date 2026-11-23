from pathlib import Path

import pytest

from jlcexport.lcsc import Entry, generic_kind, parse_catalog, parse_value, suggest
from jlcexport.parts import Part

SAMPLE = (Path(__file__).parent / "fixtures" / "basic-preferred-sample.csv").read_text(encoding="utf-8")


def part(ref, value, footprint):
    return Part(ref, value, footprint, 0, 0, 0, "top", False, [], [])


@pytest.mark.parametrize("text,value", [
    ("10k", 1e4), ("4k7", 4.7e3), ("10kΩ", 1e4), ("10 kohm", 1e4), ("1R5", 1.5), ("0", 0.0),
    ("0R", 0.0), ("100", 100.0), ("2.2M", 2.2e6), ("100m", 0.1), ("10K", 1e4), ("1k 1%", 1e3),
])
def test_parse_resistor_values(text, value):
    assert parse_value(text, "R").value == pytest.approx(value)


@pytest.mark.parametrize("text,value", [
    ("100n", 1e-7), ("100nF", 1e-7), ("0.1u", 1e-7), ("0.1µF", 1e-7), ("4u7", 4.7e-6), ("10pF", 1e-11),
    ("2n2", 2.2e-9),
])
def test_parse_capacitor_values(text, value):
    assert parse_value(text, "C").value == pytest.approx(value)


def test_parse_requirements():
    s = parse_value("100n 50V X7R", "C")
    assert (s.voltage, s.dielectric) == (50.0, "X7R")
    s = parse_value("100n/6.3V", "C")
    assert s.voltage == 6.3 and s.dielectric is None
    assert parse_value("10p NP0", "C").dielectric == "C0G"
    assert parse_value("10k 1%", "R").tolerance == 1.0
    assert parse_value("10k", "R").tolerance is None


@pytest.mark.parametrize("text,kind", [("100", "C"), ("DNP", "R"), ("", "R"), ("k", "R"), ("10x", "R"),
                                       ("10k DNP", "R"), ("10k NTC", "R"), ("1 1/4W", "R"), ("10u Tant", "C")])
def test_unparseable_values(text, kind):
    assert parse_value(text, kind) is None


@pytest.mark.parametrize("text,volts", [("10u 25 V", 25.0), ("1u 50VDC", 50.0), ("10u 6V3", 6.3),
                                        ("100n 100 V X7R", 100.0)])
def test_voltage_spellings_are_requirements(text, volts):
    assert parse_value(text, "C").voltage == volts


def test_spaced_units_and_size_code_token():
    assert parse_value("1 uF", "C").value == pytest.approx(1e-6)
    assert parse_value("10k 0603", "R").value == 1e4


def test_bad_catalog_rows_are_skipped_not_raised():
    header = SAMPLE.splitlines()[0]
    good = SAMPLE.splitlines()[1]
    cols = header.split(",")
    short = '1234,1,1,0,Resistors,"Chip Resistor - Surface Mount"'  # cut before package
    row = dict.fromkeys(cols, "")
    row.update(lcsc="99", subcategory="Chip Resistor - Surface Mount", package="0603", stock="inf",
               library_type="base", attributes='{"Resistance": 100}')
    import csv
    import io
    buf = io.StringIO()
    csv.DictWriter(buf, cols).writerow(row)
    cat = parse_catalog("\n".join([header, short, buf.getvalue().strip(), good]))
    assert [e.lcsc for e in cat] == ["C" + good.split(",")[0]]


def test_huge_field_is_a_value_error():
    with pytest.raises(ValueError):
        parse_catalog(SAMPLE.splitlines()[0] + '\n1,"' + "x" * 200_000 + '"\n')


def test_generic_kind():
    assert generic_kind(part("R3", "10k", "R_0603_1608Metric")) == "R"
    assert generic_kind(part("C1", "100n", "C_0402_1005Metric")) == "C"
    assert generic_kind(part("FB1", "600", "R_0603_1608Metric")) is None
    assert generic_kind(part("C2", "100u", "CP_Elec_6.3x5.4")) is None
    assert generic_kind(part("R4", "10k", "R_Axial_DIN0207")) is None


def test_parse_catalog():
    cat = parse_catalog(SAMPLE)
    assert {e.kind for e in cat} == {"R", "C"} and len(cat) == 8
    r = next(e for e in cat if e.lcsc == "C25804")
    assert (r.kind, r.package, r.value, r.tolerance, r.basic) == ("R", "0603", 1e4, 1.0, True)
    c = next(e for e in cat if e.lcsc == "C14663")
    assert (c.package, c.voltage, c.dielectric, c.tolerance) == ("0603", 50.0, "X7R", 10.0)
    assert c.value == pytest.approx(1e-7)
    assert "50V" in c.summary and "X7R" in c.summary


def test_parse_catalog_rejects_wrong_columns():
    with pytest.raises(ValueError):
        parse_catalog("a,b\n1,2\n")


def test_suggest_picks_matching_part():
    cat = parse_catalog(SAMPLE)
    e, _ = suggest(part("R1", "10k", "R_0603_1608Metric"), cat)
    assert e.lcsc == "C25804"
    e, _ = suggest(part("C1", "100n", "C_0603_1608Metric"), cat)
    assert e.lcsc == "C14663"


def test_suggest_honours_voltage_and_dielectric():
    cat = parse_catalog(SAMPLE)
    e, _ = suggest(part("C1", "100n 25V", "C_0402_1005Metric"), cat)
    assert e.lcsc == "C307331"  # the 16V one is too low
    e, why = suggest(part("C2", "10u 50V", "C_0603_1608Metric"), cat)
    assert e is None and "50V" in why
    e, why = suggest(part("C3", "10u X7R", "C_0603_1608Metric"), cat)
    assert e is None and "X7R" in why


def test_suggest_no_match_reason():
    e, why = suggest(part("R9", "12.3k", "R_0603_1608Metric"), parse_catalog(SAMPLE))
    assert e is None and "0603" in why


def test_suggest_prefers_stock_then_basic_then_quantity():
    def entry(lcsc, basic, stock):
        return Entry(lcsc, "R", "0603", 1e4, None, None, 1.0, basic, stock, "")
    cat = [entry("C1", True, 0), entry("C2", False, 50), entry("C3", False, 9000)]
    assert suggest(part("R1", "10k", "R_0603_1608Metric"), cat)[0].lcsc == "C3"
    cat.append(entry("C4", True, 10))
    assert suggest(part("R1", "10k", "R_0603_1608Metric"), cat)[0].lcsc == "C4"


def test_suggest_tolerance_requirement():
    cat = [Entry("C5", "R", "0603", 1e4, None, None, 5.0, True, 10, "")]
    assert suggest(part("R1", "10k 1%", "R_0603_1608Metric"), cat)[0] is None
    assert suggest(part("R1", "10k", "R_0603_1608Metric"), cat)[0].lcsc == "C5"
