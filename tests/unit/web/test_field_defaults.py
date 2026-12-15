"""Wache: Pydantic-``Field`` traegt seinen Default ausgeschrieben (``default=``).

``Field("update", pattern=...)`` wirkt zur Laufzeit genau wie
``Field(default="update", pattern=...)``. mypy erkennt den Default aber nur in der
ausgeschriebenen Form; positional verlangt es das Feld bei jedem Konstruktoraufruf
(``Missing named argument``). Bei ``FirmwareTriggerRequest`` war das schon einmal ein
echter Befund, weil der Endpoint das Modell ohne Body selbst baut; dieselbe Form stand
danach noch in gut 40 weiteren Feldern.

``Field(...)`` (Pflichtfeld) bleibt erlaubt: dort ist "kein Default" genau richtig.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[3] / "src" / "opn_cockpit"


def _positionale_defaults(quelltext: str) -> list[int]:
    """Zeilen aller ``Field(...)``-Aufrufe, deren erstes Argument ein positionaler Default ist."""
    zeilen: list[int] = []
    for knoten in ast.walk(ast.parse(quelltext)):
        if not isinstance(knoten, ast.Call) or not knoten.args:
            continue
        funktion = knoten.func
        if isinstance(funktion, ast.Name):
            name = funktion.id
        elif isinstance(funktion, ast.Attribute):
            name = funktion.attr
        else:
            continue
        if name != "Field":
            continue
        erstes = knoten.args[0]
        if isinstance(erstes, ast.Constant) and erstes.value is Ellipsis:
            continue
        zeilen.append(knoten.lineno)
    return zeilen


def test_erkennt_positionalen_default() -> None:
    assert _positionale_defaults('x = Field("update", pattern="a")') == [1]
    assert _positionale_defaults("x = pydantic.Field(None)") == [1]
    assert _positionale_defaults('x = Field(default="update")') == []
    assert _positionale_defaults("x = Field(..., min_length=1)") == []
    assert _positionale_defaults("x = Field(default_factory=list)") == []


def test_kein_field_mit_positionalem_default() -> None:
    dateien = sorted(SRC.rglob("*.py"))
    assert dateien, f"keine Quelldateien unter {SRC}"
    funde = [
        f"{pfad.relative_to(SRC.parent)}:{zeile}"
        for pfad in dateien
        for zeile in _positionale_defaults(pfad.read_text(encoding="utf-8"))
    ]
    assert funde == [], (
        "Field mit positionalem Default, bitte `default=` ausschreiben "
        f"(mypy erkennt ihn sonst nicht): {funde}"
    )
