"""Query schema, normalization, and validation/repair helpers."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

CrystalSystem = Literal[
    "Cubic",
    "Tetragonal",
    "Orthorhombic",
    "Hexagonal",
    "Trigonal",
    "Monoclinic",
    "Triclinic",
]

CRYSTAL_SYSTEMS: tuple[CrystalSystem, ...] = (
    "Cubic",
    "Tetragonal",
    "Orthorhombic",
    "Hexagonal",
    "Trigonal",
    "Monoclinic",
    "Triclinic",
)

VALID_ELEMENTS: frozenset[str] = frozenset(
    {
        "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
        "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
        "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
        "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
        "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
        "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
        "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
        "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
        "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
        "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
        "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
        "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
    }
)

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "query_materials",
            "description": (
                "Parse a materials search request into structured filters. "
                "Band gap values are in electron volts (eV)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "elements_include": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 8,
                        "description": "Chemical element symbols that must be present, e.g. Li, Fe.",
                    },
                    "band_gap_min": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 20.0,
                        "description": "Minimum band gap in eV.",
                    },
                    "band_gap_max": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 20.0,
                        "description": "Maximum band gap in eV.",
                    },
                    "crystal_system": {
                        "type": "string",
                        "enum": list(CRYSTAL_SYSTEMS),
                        "description": "Crystal system name.",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 50,
                        "description": "Maximum number of material records to return.",
                    },
                },
                "additionalProperties": False,
            },
        },
    }
]

_CRYSTAL_SYSTEM_ALIASES: dict[str, CrystalSystem] = {
    "cubic": "Cubic",
    "立方": "Cubic",
    "立方晶系": "Cubic",
    "等轴": "Cubic",
    "等轴晶系": "Cubic",
    "tetragonal": "Tetragonal",
    "四方": "Tetragonal",
    "四方晶系": "Tetragonal",
    "正方": "Tetragonal",
    "正方晶系": "Tetragonal",
    "orthorhombic": "Orthorhombic",
    "正交": "Orthorhombic",
    "正交晶系": "Orthorhombic",
    "斜方": "Orthorhombic",
    "斜方晶系": "Orthorhombic",
    "hexagonal": "Hexagonal",
    "六方": "Hexagonal",
    "六方晶系": "Hexagonal",
    "六角": "Hexagonal",
    "六角晶系": "Hexagonal",
    "trigonal": "Trigonal",
    "rhombohedral": "Trigonal",
    "三方": "Trigonal",
    "三方晶系": "Trigonal",
    "菱方": "Trigonal",
    "菱方晶系": "Trigonal",
    "monoclinic": "Monoclinic",
    "单斜": "Monoclinic",
    "单斜晶系": "Monoclinic",
    "triclinic": "Triclinic",
    "三斜": "Triclinic",
    "三斜晶系": "Triclinic",
}


class MaterialQuery(BaseModel):
    elements_include: list[str] = Field(default_factory=list, max_length=8)
    band_gap_min: float | None = Field(default=None, ge=0.0, le=20.0)
    band_gap_max: float | None = Field(default=None, ge=0.0, le=20.0)
    crystal_system: CrystalSystem | None = None
    limit: int = Field(default=10, ge=1, le=50)


def normalize_crystal_system(raw: str | None) -> CrystalSystem | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text in CRYSTAL_SYSTEMS:
        return text  # type: ignore[return-value]
    key = text.lower().replace("_", " ").replace("-", " ")
    key = " ".join(key.split())
    if key in _CRYSTAL_SYSTEM_ALIASES:
        return _CRYSTAL_SYSTEM_ALIASES[key]
    compact = key.replace(" ", "")
    if compact in _CRYSTAL_SYSTEM_ALIASES:
        return _CRYSTAL_SYSTEM_ALIASES[compact]
    # Allow phrases such as "cubic crystal system" / "立方晶系材料".
    for alias, canonical in sorted(_CRYSTAL_SYSTEM_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias in key or alias in compact or alias in text:
            return canonical
    return None


def _canonical_element_symbol(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    if len(text) == 1:
        return text.upper()
    return text[0].upper() + text[1:].lower()


def normalize_elements(raw: list[str] | None) -> list[str]:
    if not raw:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if item is None:
            continue
        symbol = _canonical_element_symbol(str(item))
        if not symbol or symbol not in VALID_ELEMENTS or symbol in seen:
            continue
        seen.add(symbol)
        cleaned.append(symbol)
    return cleaned


def _as_element_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p for p in value.replace(";", ",").replace(" ", ",").split(",") if p.strip()]
        return parts or [value]
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _coerce_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coerce_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None


def validate_and_repair_query(payload: dict) -> tuple[MaterialQuery, list[str]]:
    warnings: list[str] = []
    data = dict(payload or {})

    raw_elements = _as_element_list(data.get("elements_include"))
    dropped_invalid = False
    provisional: list[str] = []
    seen: set[str] = set()
    for item in raw_elements:
        if item is None:
            dropped_invalid = True
            continue
        symbol = _canonical_element_symbol(str(item))
        if not symbol:
            dropped_invalid = True
            continue
        if symbol not in VALID_ELEMENTS:
            dropped_invalid = True
            continue
        if symbol not in seen:
            seen.add(symbol)
            provisional.append(symbol)
    if dropped_invalid:
        warnings.append("dropped_invalid_elements")
    if len(provisional) > 8:
        provisional = provisional[:8]
        warnings.append("truncated_elements")

    band_gap_min = _coerce_float(data.get("band_gap_min"))
    band_gap_max = _coerce_float(data.get("band_gap_max"))
    clamped = False
    if band_gap_min is not None:
        if band_gap_min < 0.0 or band_gap_min > 20.0:
            band_gap_min = min(20.0, max(0.0, band_gap_min))
            clamped = True
    if band_gap_max is not None:
        if band_gap_max < 0.0 or band_gap_max > 20.0:
            band_gap_max = min(20.0, max(0.0, band_gap_max))
            clamped = True
    if clamped:
        warnings.append("clamped_band_gap")

    if (
        band_gap_min is not None
        and band_gap_max is not None
        and band_gap_min > band_gap_max
    ):
        band_gap_min, band_gap_max = band_gap_max, band_gap_min
        warnings.append("swapped_band_gap_bounds")

    raw_crystal = data.get("crystal_system")
    crystal_system: CrystalSystem | None = None
    if raw_crystal is not None and str(raw_crystal).strip():
        crystal_system = normalize_crystal_system(str(raw_crystal))
        if crystal_system is None:
            warnings.append("invalid_crystal_system")

    limit = _coerce_int(data.get("limit"))
    if limit is None:
        limit = 10
    elif limit < 1 or limit > 50:
        limit = min(50, max(1, limit))
        warnings.append("clamped_limit")

    try:
        query = MaterialQuery(
            elements_include=provisional,
            band_gap_min=band_gap_min,
            band_gap_max=band_gap_max,
            crystal_system=crystal_system,
            limit=limit,
        )
    except ValidationError:
        query = MaterialQuery()
        warnings.append("schema_repair_fallback")
    return query, warnings
