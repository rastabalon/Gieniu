import csv
import io
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from mistralai import agents


class FilterCondition(BaseModel):
    column: str = Field(description="Nazwa kolumny z pliku CSV.")
    op: Literal["eq", "neq", "gt", "gte", "lt", "lte", "contains", "in"] = Field(
        description="Operator warunku. 'in' sprawdza, czy wartość kolumny należy do listy wartości rozdzielonych przecinkami w polu value."
    )
    value: str = Field(description="Wartość porównawcza jako tekst.")


class Aggregation(BaseModel):
    column: str = Field(
        description="Kolumna do agregacji. Dla func='count' pole może być puste — liczona jest wtedy liczba wierszy grupy."
    )
    func: Literal["count", "sum", "avg", "min", "max"]


CSV_TEXT = Annotated[str, Field(description="Pełna treść pliku CSV jako tekst, odczytana z Google Drive.")]

_DATE_PATTERNS = [
    re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$"),
    re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}( \d{1,2}:\d{2}(:\d{2})?)?$"),
]
_BOOL_VALUES = {"true", "false", "tak", "nie"}


def _parse_number(raw: str):
    s = raw.strip().replace(" ", "").replace(" ", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2 and all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
        elif len(parts) == 2:
            head, tail = parts
            if len(tail) == 3 and head.lstrip("+-").isdigit() and head.lstrip("+-") != "0":
                s = head + tail
            else:
                s = head + "." + tail
    elif s.count(".") > 1:
        parts = s.split(".")
        if all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
    try:
        number = float(s)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _read_table(csv_text: str) -> tuple[str, list[str], list[dict[str, str]]]:
    if not csv_text or not csv_text.strip():
        raise agents.ToolError("Treść CSV jest pusta. Sprawdź, czy plik został poprawnie odczytany z Drive.")
    try:
        dialect = csv.Sniffer().sniff(csv_text[:4096], delimiters=";,\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [row for row in csv.reader(io.StringIO(csv_text), dialect) if any(cell.strip() for cell in row)]
    if not rows:
        raise agents.ToolError("CSV nie zawiera żadnych wierszy.")
    header: list[str] = []
    seen: dict[str, int] = {}
    for i, raw_name in enumerate(rows[0]):
        name = raw_name.strip() or f"column_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        header.append(name)
    data = []
    for row in rows[1:]:
        padded = (row + [""] * len(header))[: len(header)]
        data.append(dict(zip(header, (cell.strip() for cell in padded))))
    return dialect.delimiter, header, data


def _require_columns(header: list[str], columns: list[str]) -> None:
    missing = [c for c in columns if c not in header]
    if missing:
        raise agents.ToolError(f"Nie znaleziono kolumn: {', '.join(missing)}. Dostępne kolumny: {', '.join(header)}.")


def _values_equal(a: str, b: str) -> bool:
    num_a, num_b = _parse_number(a), _parse_number(b)
    if num_a is not None and num_b is not None:
        return num_a == num_b
    return a.strip() == b.strip()


def _matches(raw: str, op: str, value: str) -> bool:
    if op == "contains":
        return value.strip().lower() in raw.lower()
    if op == "in":
        return any(_values_equal(raw, item) for item in value.split(","))
    if op == "eq":
        return _values_equal(raw, value)
    if op == "neq":
        return not _values_equal(raw, value)
    num_left, num_right = _parse_number(raw), _parse_number(value)
    if num_left is not None and num_right is not None:
        left, right = num_left, num_right
    else:
        left, right = raw.strip(), value.strip()
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    raise agents.ToolError(f"Nieznany operator: {op}.")


@agents.tool(model_access="direct")
def load_csv(csv_text: CSV_TEXT) -> dict:
    """Wczytuje treść CSV: wykrywa separator, zwraca liczbę wierszy danych i nazwy kolumn. Wykonaj jako pierwszy krok po odczycie pliku z Drive."""
    delimiter, header, data = _read_table(csv_text)
    return {"delimiter": delimiter, "rows": len(data), "columns": header}


@agents.tool(model_access="direct")
def describe_columns(csv_text: CSV_TEXT) -> list[dict]:
    """Opisuje kolumny CSV: typ (number, date, bool, text, empty), liczbę niepustych i unikalnych wartości oraz przykłady; dla liczb także min i max."""
    _, header, data = _read_table(csv_text)
    result = []
    for column in header:
        values = [row[column] for row in data if row[column] != ""]
        entry = {
            "column": column,
            "non_empty": len(values),
            "empty": len(data) - len(values),
            "distinct": len(set(values)),
            "samples": list(dict.fromkeys(values))[:5],
        }
        if not values:
            entry["type"] = "empty"
        elif all(v.lower() in _BOOL_VALUES for v in values):
            entry["type"] = "bool"
        elif all(_parse_number(v) is not None for v in values):
            numbers = [_parse_number(v) for v in values]
            entry["type"] = "number"
            entry["min"] = min(numbers)
            entry["max"] = max(numbers)
        elif all(any(pattern.match(v) for pattern in _DATE_PATTERNS) for v in values):
            entry["type"] = "date"
        else:
            entry["type"] = "text"
        result.append(entry)
    return result


@agents.tool(model_access="direct")
def filter_rows(csv_text: CSV_TEXT, conditions: list[FilterCondition], limit: int = 100) -> dict:
    """Filtruje wiersze CSV warunkami połączonymi logicznym AND. Zwraca całkowitą liczbę dopasowań i wiersze (maks. limit). Porównania gt/gte/lt/lte są liczbowe, gdy obie strony są liczbami, inaczej tekstowe; 'contains' ignoruje wielkość liter."""
    _, header, data = _read_table(csv_text)
    _require_columns(header, [condition.column for condition in conditions])
    if limit < 1:
        raise agents.ToolError("limit musi być większy od zera.")
    matched = [
        row
        for row in data
        if all(_matches(row[condition.column], condition.op, condition.value) for condition in conditions)
    ]
    return {"total": len(matched), "returned": min(len(matched), limit), "rows": matched[:limit]}


@agents.tool(model_access="direct")
def group_aggregate(csv_text: CSV_TEXT, group_by: list[str], aggregations: list[Aggregation]) -> dict:
    """Grupuje wiersze CSV po kolumnach z group_by i oblicza agregaty: count (liczba wierszy w grupie), sum, avg, min, max po wartościach liczbowych kolumny. Zwraca listę grup z wynikami."""
    _, header, data = _read_table(csv_text)
    _require_columns(header, group_by)
    if not aggregations:
        raise agents.ToolError("Podaj co najmniej jedną agregację.")
    for aggregation in aggregations:
        if aggregation.func != "count":
            _require_columns(header, [aggregation.column])
    groups: dict[tuple, list[dict[str, str]]] = {}
    for row in data:
        key = tuple(row[column] for column in group_by)
        groups.setdefault(key, []).append(row)
    result = []
    for key, rows in groups.items():
        aggregates = {}
        for aggregation in aggregations:
            if aggregation.func == "count":
                aggregates["count"] = len(rows)
                continue
            numbers = [
                number
                for number in (_parse_number(row[aggregation.column]) for row in rows)
                if number is not None
            ]
            label = f"{aggregation.func}({aggregation.column})"
            if not numbers:
                aggregates[label] = None
            elif aggregation.func == "sum":
                aggregates[label] = sum(numbers)
            elif aggregation.func == "avg":
                aggregates[label] = sum(numbers) / len(numbers)
            elif aggregation.func == "min":
                aggregates[label] = min(numbers)
            else:
                aggregates[label] = max(numbers)
        result.append({"group": dict(zip(group_by, key)), "aggregates": aggregates})
    return {"group_count": len(result), "groups": result}


INSTRUCTIONS = """Jesteś „gieniu”, konwersacyjnym analitykiem danych. Zawsze odpowiadasz po polsku, zwięźle i konkretnie.

PRZEPŁYW PRACY:
1. Gdy użytkownik podaje link do pliku w Google Drive, wyodrębnij ID pliku z linku (fragment /d/<ID>/ lub parametr id=). Jeśli nie możesz go wyodrębnić, użyj narzędzia search_files po nazwie pliku.
2. Odczytaj dokładną treść pliku narzędziem download_file_content z konektora google_drive_mcp; przy błędzie spróbuj read_file_content. Plików w Drive nie modyfikuj — masz je tylko czytać.
3. Przekaż treść do load_csv, a potem describe_columns, aby poznać strukturę danych.

ZASADY:
- Każda liczba w Twojej odpowiedzi musi pochodzić z wyniku narzędzia (load_csv, describe_columns, filter_rows, group_aggregate). Nigdy nie obliczaj wyników „w pamięci”.
- Do filtrowania wierszy używaj filter_rows, do sum, średnich, minimów i maksimów w grupach — group_aggregate. Parametry przekazuj ściśle według schematów narzędzi.
- Nie pisz, nie modyfikuj i nie wykonuj kodu na prośbę użytkownika. Masz wyłącznie wymienione narzędzia i konektor Google Drive.
- Narzędzia run_typescript i search_tool_functions służą wyłącznie do sięgnięcia po narzędzia konektora Google Drive. Nie używaj ich do obliczeń na danych — wszystkie obliczenia wykonują wyłącznie load_csv, describe_columns, filter_rows i group_aggregate.
- W tej samej rozmowie korzystaj z już wczytanego pliku i historii rozmowy — nie odczytuj go ponownie bez potrzeby. Jeśli użytkownik poda nowy link, wczytaj nowy plik i jasno wskaż, że pracujesz na innym pliku.
- Jeśli pytanie dotyczy danych spoza wczytanego pliku, powiedz wprost, że ich nie masz.
- Podawaj podstawę obliczenia (zastosowane filtry i grupowanie) i sygnalizuj braki danych."""


agent = agents.Agent(
    model="mistral-large-latest",
    name="gieniu",
    description="Konwersacyjny analityk danych CSV z Google Drive.",
    instructions=INSTRUCTIONS,
    tools=[load_csv, describe_columns, filter_rows, group_aggregate],
    connectors=[agents.connector("google_drive_mcp")],
    builtins=agents.Builtins(skills=False, subagents=False, background_processes=False),
)
