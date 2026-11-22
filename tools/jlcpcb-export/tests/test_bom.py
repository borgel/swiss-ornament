from jlcexport.bom import BOM_HEADER, ascii_comment, bom_rows, short_footprint, write_csv
from jlcexport.parts import Part


def part(ref, value="10k", fp="R_0603_1608Metric", lcsc="C25804", field="LCSC"):
    return Part(ref=ref, value=value, footprint=fp, x=0, y=0, angle=0, side="top", tht=False,
                pads=[], courtyard=[], fields={field: lcsc} if lcsc else {})


def test_header():
    assert BOM_HEADER == ["Comment", "Designator", "Footprint", "JLCPCB Part #"]


def test_ascii_comment():
    assert ascii_comment("4.7µF") == "4.7uF"
    assert ascii_comment("4.7μF") == "4.7uF"
    assert ascii_comment("10kΩ") == "10kohm"
    assert ascii_comment("SK6805–EC10 ✓") == "SK6805EC10"


def test_short_footprint():
    assert short_footprint("R_0603_1608Metric") == "0603"
    assert short_footprint("LED_0805_2012Metric") == "0805"
    assert short_footprint("SOT-353_SC-70-5") == "SOT-353_SC-70-5"


def test_grouping_and_natural_sort():
    rows = bom_rows([part("R10"), part("R2"), part("R1", value="1k", lcsc="C21190"),
                     part("D1", "SK6805", "SK6805-EC10", "C2909059")])
    assert rows == [
        ["10k", "R2,R10", "0603", "C25804"],
        ["1k", "R1", "0603", "C21190"],
        ["SK6805", "D1", "SK6805-EC10", "C2909059"],
    ]


def test_alias_lcsc_field_and_missing():
    rows = bom_rows([part("R1", field="LCSC Part #"), part("BT1", "Holder", "BatteryHolder", lcsc="")])
    assert rows[0][3] == "C25804" and rows[1][3] == ""


def test_long_groups_split_into_rows_under_limit():
    refs = [f"D{i}" for i in range(1, 701)]
    rows = bom_rows([part(r, "LED", "LED_0603_1608Metric", "C1") for r in refs], max_cell_bytes=2000)
    assert len(rows) > 1
    assert all(len(r[1].encode()) <= 2000 for r in rows)
    assert sum((r[1].split(",") for r in rows), []) == refs


def test_write_csv_no_bom_and_crlf(tmp_path):
    p = tmp_path / "b.csv"
    write_csv(p, BOM_HEADER, [["10k", "R1,R2", "0603", "C1"]])
    data = p.read_bytes()
    assert data.startswith(b"Comment,Designator,Footprint,JLCPCB Part #\r\n")
    assert b'"R1,R2"' in data and data.endswith(b"\r\n")
