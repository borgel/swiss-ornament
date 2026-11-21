from placer.ordering import common_prefix, sort_refs


def test_sort_refs_natural():
    assert sort_refs(["D10", "D2", "D1", "D100", "D3"]) == ["D1", "D2", "D3", "D10", "D100"]


def test_sort_refs_mixed_prefixes_group_by_prefix():
    assert sort_refs(["LED2", "D2", "LED10", "D1"]) == ["D1", "D2", "LED2", "LED10"]


def test_prefix():
    assert common_prefix("LED12") == "LED" and common_prefix("D1") == "D"
