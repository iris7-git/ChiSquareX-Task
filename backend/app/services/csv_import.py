import csv
import io
from dataclasses import dataclass

from pydantic import ValidationError

from app.schemas import IngestRequest

REQUIRED_HEADERS = ("source", "raw_text")
KNOWN_HEADERS = frozenset({*REQUIRED_HEADERS, "external_id"})


class CsvFileError(Exception):
    """The whole file is unusable (as opposed to a single bad row)."""


@dataclass(frozen=True)
class ParsedRow:
    row_number: int  # 1-based position among data records (blank lines count)
    source: str | None
    external_id: str | None
    request: IngestRequest | None  # None = invalid row
    error: str | None


@dataclass(frozen=True)
class ParsedCsv:
    rows: list[ParsedRow]
    ignored_columns: list[str]


def _short(values: list[str], n: int = 10) -> str:
    shown = [v.strip()[:40] or "(blank)" for v in values[:n]]
    return ", ".join(shown) + (", …" if len(values) > n else "")


def _cell(cells: list[str], index: int | None) -> str:
    return cells[index] if index is not None and index < len(cells) else ""


def _format_errors(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "row"
        parts.append(f"{loc}: {err['msg'].removeprefix('Value error, ')}")
    return "; ".join(parts)


def _parse_row(number: int, cells: list[str], idx: dict[str, int], width: int) -> ParsedRow:
    source = _cell(cells, idx["source"]).strip()[:64]
    external = _cell(cells, idx.get("external_id")).strip()[:128] or None
    if len(cells) > width:
        return ParsedRow(
            number, source, external, None,
            f"Row has {len(cells)} cells but the header has {width}. "
            "If raw_text contains commas, wrap it in double quotes.",
        )
    try:
        req = IngestRequest.model_validate(
            {
                "source": _cell(cells, idx["source"]),
                "raw_text": _cell(cells, idx["raw_text"]),
                "external_id": _cell(cells, idx.get("external_id")) or None,
            }
        )
    except ValidationError as exc:
        return ParsedRow(number, source, external, None, _format_errors(exc))
    return ParsedRow(number, req.source, req.external_id, req, None)


def parse_csv(data: bytes, *, max_rows: int) -> ParsedCsv:
    """Parse an uploaded CSV. Raises CsvFileError for file-level problems; row-level
    problems become ParsedRow entries with `request=None` so one bad row never aborts the rest."""
    try:
        text = data.decode("utf-8-sig")  # tolerates the BOM Excel adds
    except UnicodeDecodeError:
        raise CsvFileError(
            "The file is not valid UTF-8. In Excel, save as 'CSV UTF-8 (Comma delimited)'."
        ) from None
    reader = csv.reader(io.StringIO(text.replace("\x00", ""), newline=""))

    header: list[str] | None = None
    try:
        for record in reader:
            if any(c.strip() for c in record):
                header = record
                break
    except csv.Error as exc:
        raise CsvFileError(f"Could not read the header row: {exc}") from None
    if header is None:
        raise CsvFileError("The file is empty.")

    names = [h.strip().lower() for h in header]
    dupes = sorted({n for n in names if n and names.count(n) > 1})
    if dupes:
        raise CsvFileError(f"Duplicate column(s): {', '.join(dupes)}.")
    missing = [h for h in REQUIRED_HEADERS if h not in names]
    if missing:
        hint = ""
        if len(names) == 1 and any(d in names[0] for d in ";\t|"):
            hint = " The columns must be separated by commas (not semicolons, tabs or pipes)."
        raise CsvFileError(
            f"Missing required column(s): {', '.join(missing)}. Found: {_short(header)}.{hint}"
        )

    idx = {n: i for i, n in enumerate(names) if n in KNOWN_HEADERS}
    ignored = [h.strip()[:40] for h, n in zip(header, names, strict=True) if n and n not in idx]

    rows: list[ParsedRow] = []
    number = 0
    while True:
        number += 1
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            row = ParsedRow(number, None, None, None, f"Malformed CSV row: {exc}")
        else:
            if not any(c.strip() for c in cells):
                continue  # blank line
            row = _parse_row(number, cells, idx, len(names))
        if len(rows) >= max_rows:
            raise CsvFileError(f"Too many rows (max {max_rows} per file).")
        rows.append(row)
    return ParsedCsv(rows, ignored)