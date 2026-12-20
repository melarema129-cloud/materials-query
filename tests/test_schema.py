"""Schema normalization and repair tests (TC-S1..S4)."""

from agent.schema import (
    CRYSTAL_SYSTEMS,
    VALID_ELEMENTS,
    MaterialQuery,
    normalize_crystal_system,
    normalize_elements,
    validate_and_repair_query,
)


def test_valid_elements_has_118_symbols():
    assert len(VALID_ELEMENTS) == 118
    assert "H" in VALID_ELEMENTS
    assert "Og" in VALID_ELEMENTS
    assert "Li" in VALID_ELEMENTS


def test_tc_s1_crystal_system_normalization():
    assert normalize_crystal_system("立方") == "Cubic"
    assert normalize_crystal_system("立方晶系") == "Cubic"
    assert normalize_crystal_system("cubic") == "Cubic"
    assert normalize_crystal_system("Cubic") == "Cubic"
    assert normalize_crystal_system("四方") == "Tetragonal"
    assert normalize_crystal_system("正交") == "Orthorhombic"
    assert normalize_crystal_system("六方") == "Hexagonal"
    assert normalize_crystal_system("三方") == "Trigonal"
    assert normalize_crystal_system("单斜") == "Monoclinic"
    assert normalize_crystal_system("三斜") == "Triclinic"
    assert normalize_crystal_system("tetragonal") == "Tetragonal"
    assert normalize_crystal_system("unknown-lattice") is None
    assert normalize_crystal_system(None) is None
    assert set(CRYSTAL_SYSTEMS) == {
        "Cubic",
        "Tetragonal",
        "Orthorhombic",
        "Hexagonal",
        "Trigonal",
        "Monoclinic",
        "Triclinic",
    }


def test_tc_s2_element_whitelist_cleaning():
    assert normalize_elements(["li", "FE", " Li ", "Fe"]) == ["Li", "Fe"]
    assert normalize_elements(["Xx", "Xx1", "Ab", "Li"]) == ["Li"]
    assert normalize_elements(["H", "Og", "C"]) == ["H", "Og", "C"]
    assert "Xx" not in VALID_ELEMENTS
    query, warnings = validate_and_repair_query(
        {"elements_include": ["li", "Xx", "FE", "Ab"]}
    )
    assert query.elements_include == ["Li", "Fe"]
    assert "dropped_invalid_elements" in warnings


def test_tc_s3_swapped_band_gap_repair():
    query, warnings = validate_and_repair_query(
        {"band_gap_min": 2.5, "band_gap_max": 1.0}
    )
    assert query.band_gap_min == 1.0
    assert query.band_gap_max == 2.5
    assert "swapped_band_gap_bounds" in warnings


def test_tc_s4_out_of_range_clamping_with_warnings():
    query, warnings = validate_and_repair_query(
        {
            "band_gap_min": -1.0,
            "band_gap_max": 25.0,
            "limit": 99,
            "elements_include": ["Li", "Fe", "O", "Si", "Ti", "Co", "Ni", "Mn", "P"],
            "crystal_system": "not-a-system",
        }
    )
    assert query.band_gap_min == 0.0
    assert query.band_gap_max == 20.0
    assert query.limit == 50
    assert query.elements_include == ["Li", "Fe", "O", "Si", "Ti", "Co", "Ni", "Mn"]
    assert query.crystal_system is None
    assert "clamped_band_gap" in warnings
    assert "clamped_limit" in warnings
    assert "truncated_elements" in warnings
    assert "invalid_crystal_system" in warnings


def test_default_material_query():
    query = MaterialQuery()
    assert query.elements_include == []
    assert query.limit == 10
    assert query.band_gap_min is None
    assert query.crystal_system is None
