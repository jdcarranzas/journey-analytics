"""Formato de los números que ve el lector (D5 de la tanda 06): una sola función para todas las páginas.

- `pct`: fracción → porcentaje pegado, 1 decimal ("3.3%"), 2 si queda bajo 1 % ("0.21%"); 0 exacto da "0%".
- `percent`: lo mismo para un valor que la tabla ya guarda en porcentaje (`*_pct`: 3.3 → "3.3%").
- `int`: miles con coma ("7,892").
- `num`: 1 decimal, con coma de miles ("1,234.5").
- `steps`: pasos con 2 decimales ("4.27").
- `raw`: el valor guardado, 4 cifras significativas (tablas del reporte completo: las tasas van como fracción).
- `ci`: intervalo de una tasa, `(low, high)` → "95% CI 2.9–3.7%".
- Nulo → "n/a".
"""

from __future__ import annotations

from typing import Literal


def plural(n: float | None, one: str, many: str | None = None) -> str:
    """'1 day', '2 days', '7,892 sessions' (n entero)."""
    word = one if n == 1 else (many or f"{one}s")
    return f"{fmt(n, 'int')} {word}"


Kind = Literal["pct", "percent", "int", "num", "steps", "raw", "ci"]
NA = "n/a"


def fmt(value: float | tuple[float | None, float | None] | None, kind: Kind) -> str:
    if kind == "ci":
        assert isinstance(value, tuple), "ci recibe (low, high)"
        low, high = value
        if low is None or high is None:
            return NA
        return f"95% CI {fmt(low, 'pct')[:-1]}–{fmt(high, 'pct')}"
    assert not isinstance(value, tuple)
    if value is None:
        return NA
    if kind == "percent":
        return fmt(value / 100, "pct")
    if kind == "pct":
        share = value * 100
        if share == 0:
            return "0%"
        return f"{share:.2f}%" if abs(share) < 1 else f"{share:.1f}%"
    if kind == "raw":
        return f"{value:,.4g}" if value != int(value) or abs(value) >= 1e15 else f"{int(value):,}"
    if kind == "int":
        return f"{round(value):,}"
    if kind == "num":
        return f"{value:,.1f}"
    return f"{value:,.2f}"
