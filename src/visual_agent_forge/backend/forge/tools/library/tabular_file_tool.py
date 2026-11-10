"""
Visual Agent Forge - Tabular File Tools
=======================================
Read, search, compare and change table files (CSV, TSV, TXT, XLSX, XLS,
ODS) in the session folders or the knowledge folder.

How files are treated:
- Reading keeps values exactly as written: CSV cells are read as text (no
  "00123" -> 123, no "NA" -> empty); spreadsheets keep their cell types.
- CSV files are saved in their own format: detected delimiter (e.g. ';'
  from German Excel) and the encoding they were read with.
- Workbooks: all sheets are kept when one sheet changes; `sheet` selects
  the sheet (default: the first). Cell formatting is not preserved
  (pandas writes plain values). .xls cannot be written and is saved as .xlsx.
- Changes are saved copy-on-write: files of the session are updated in
  place; shared files (parent session, workbench root, knowledge folder)
  get a changed copy in the session folder, the original stays untouched.
- Rows are numbered from 0 in the order shown by analyze_tabular_file.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from pydantic import Field
from rapidfuzz import fuzz, process

from visual_agent_forge.backend.forge.tools.path_resolver import (
    copy_on_write_path,
    display_path,
    resolve_input_path,
    session_output_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

TABLE_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls", ".xlsm", ".ods"}
EXCEL_EXTENSIONS = {".xlsx", ".xls", ".xlsm"}
DEFAULT_PREVIEW_ROWS = 5  # overview / confirmation previews
MAX_FETCH_ROWS = 100  # explicit row retrieval
MAX_COMPARE_CELLS = 25_000_000  # rows(A) x rows(B) for fuzzy comparison
ROW_INDEX_KEYS = ("row_index", "row", "_row_index")

SheetArg = Annotated[
    str | int | None,
    Field(default=None, description="Workbook sheet name or 0-based index; default the first sheet"),
]
DelimiterArg = Annotated[
    str | None,
    Field(default=None, description="CSV delimiter (',', ';', '\\t', '|'); detected if omitted"),
]
EncodingArg = Annotated[
    str | None,
    Field(default=None, description="Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted"),
]


# --- file layer ---------------------------------------------------------------------------


@dataclass
class Table:
    """A loaded table plus what is needed to save it in the same format."""

    df: pd.DataFrame
    path: Path
    delimiter: str = ","
    encoding: str = "utf-8"
    # The file's own line ending: pandas writes os.linesep, so on Windows a
    # changed cell would turn a whole '\n' file into '\r\n'
    newline: str = "\n"
    sheet: str | None = None
    sheets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def is_workbook(self) -> bool:
        return self.path.suffix.lower() in EXCEL_EXTENSIONS | {".ods"}


def _read_text(path: Path, encoding: str | None) -> tuple[str, str]:
    raw = path.read_bytes()
    candidates = [encoding] if encoding else ["utf-8-sig", "cp1252", "latin-1"]
    for candidate in candidates:
        try:
            return raw.decode(candidate), "utf-8" if candidate == "utf-8-sig" else candidate
        except (UnicodeDecodeError, LookupError):
            continue
    raise ValueError(f"'{path.name}' cannot be decoded as {encoding}; try encoding='latin-1'.")


def _detect_delimiter(text: str, path: Path) -> str:
    if path.suffix.lower() == ".tsv":
        return "\t"
    sample = text[:65536]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        first_line = sample.splitlines()[0] if sample else ""
        return max(",;\t|", key=first_line.count) if first_line else ","


def _is_text(series: pd.Series) -> bool:
    """Text column (pandas 3 'str' dtype or object column holding strings)."""
    return pd.api.types.is_string_dtype(series) or series.dtype == object


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    """Drops ASCII separator rows ('---|---'), trims names and text, makes
    column names unique and numbers the rows 0..n-1."""
    if not df.empty:
        joined = df.apply(lambda row: "".join("" if pd.isna(v) else str(v) for v in row), axis=1)
        separator = joined.apply(lambda text: bool(text.strip()) and set(text.strip()) <= set("-=|: "))
        df = df[~separator]
    df = df.reset_index(drop=True)

    names: list[str] = []
    for column in df.columns:
        name = str(column).strip()
        base, counter = name, 1
        while name in names:
            name = f"{base}_{counter}"
            counter += 1
        names.append(name)
    df.columns = names
    for column in df.columns:
        if _is_text(df[column]):
            df[column] = df[column].map(lambda v: v.strip() if isinstance(v, str) else v)
    return df


def load_table(
    path: Path,
    encoding: str | None = None,
    delimiter: str | None = None,
    sheet: str | int | None = None,
) -> Table:
    suffix = path.suffix.lower()
    if suffix in EXCEL_EXTENSIONS | {".ods"}:
        engine = "odf" if suffix == ".ods" else None
        with pd.ExcelFile(path, engine=engine) as workbook:
            sheets = [str(s) for s in workbook.sheet_names]
            chosen = _choose_sheet(sheets, sheet)
            df = workbook.parse(chosen)
        return Table(df=_clean(df), path=path, sheet=chosen, sheets=sheets)

    text, used_encoding = _read_text(path, encoding)
    separator = delimiter or _detect_delimiter(text, path)
    if separator in ("\\t", "tab"):
        separator = "\t"
    df = pd.read_csv(io.StringIO(text), sep=separator, dtype=str, keep_default_na=False)
    newline = "\r\n" if "\r\n" in text[:65536] else "\n"
    return Table(df=_clean(df), path=path, delimiter=separator, encoding=used_encoding, newline=newline)


def _choose_sheet(sheets: list[str], sheet: str | int | None) -> str:
    if sheet is None or sheet == "":
        return sheets[0]
    name = str(sheet).strip()
    by_lower = {s.lower(): s for s in sheets}
    if name.lower() in by_lower:  # names first: a sheet may be called "2024"
        return by_lower[name.lower()]
    if isinstance(sheet, int) or name.isdigit():
        index = int(name)
        if 0 <= index < len(sheets):
            return sheets[index]
    raise ValueError(f"Sheet '{sheet}' not found. Sheets: {', '.join(sheets)}.")


def save_table(table: Table, df: pd.DataFrame, target: Path) -> Path:
    """Writes df in the table's format; returns the path actually written."""
    suffix = target.suffix.lower()
    if suffix in (".xls", ".xlsm"):
        # .xls cannot be written; .xlsm would lose its macros
        target = target.with_suffix(".xlsx")
        table.notes.append(f"'{suffix}' cannot be written faithfully; saved as '{target.name}'.")
        suffix = ".xlsx"

    if table.is_workbook and suffix in EXCEL_EXTENSIONS | {".ods"}:
        engine = "odf" if suffix == ".ods" else "openpyxl"
        # Keep the other sheets of the workbook
        others: dict[str, pd.DataFrame] = {}
        if len(table.sheets) > 1:
            source_engine = "odf" if table.path.suffix.lower() == ".ods" else None
            with pd.ExcelFile(table.path, engine=source_engine) as workbook:
                others = {name: workbook.parse(name) for name in table.sheets if name != table.sheet}
        with pd.ExcelWriter(target, engine=engine) as writer:
            for name in table.sheets or [table.sheet or "Sheet1"]:
                frame = df if name == (table.sheet or name) else others[name]
                frame.to_excel(writer, sheet_name=name, index=False)
        return target

    df.to_csv(target, sep=table.delimiter, index=False, encoding=table.encoding, lineterminator=table.newline)
    return target


def _open(project: ProjectContext, session_id: str, file_path: str, **kwargs: Any) -> Table:
    path = resolve_input_path(project, session_id, file_path, extensions=TABLE_EXTENSIONS)
    return load_table(path, **{k: v for k, v in kwargs.items() if v not in (None, "")})


def _save_changed(project: ProjectContext, session_id: str, table: Table, df: pd.DataFrame) -> Path:
    target = copy_on_write_path(project, session_id, table.path)
    if target != table.path:
        table.notes.append(
            f"'{table.path.name}' is a shared file; the changed version was saved in the session folder."
        )
    return save_table(table, df, target)


def _column(df: pd.DataFrame, column: str | int) -> str:
    """Column by name (exact, then case-insensitive) or 0-based index."""
    if isinstance(column, int) or (isinstance(column, str) and column.strip().isdigit() and column.strip() not in df.columns):
        index = int(column)
        if 0 <= index < len(df.columns):
            return df.columns[index]
    else:
        name = str(column).strip()
        if name in df.columns:
            return name
        by_lower = {c.lower(): c for c in df.columns}
        if name.lower() in by_lower:
            return by_lower[name.lower()]
    raise ValueError(f"Column '{column}' not found. Columns: {', '.join(map(str, df.columns))}.")


def _value_for(df: pd.DataFrame, column: str, value: Any) -> Any:
    """Value to store: text columns (CSV) stay text; numbers written into
    numeric columns become numbers ("42" -> 42)."""
    if value is None:
        return None
    if isinstance(value, str) and pd.api.types.is_numeric_dtype(df[column]):
        text = value.strip()
        if re.fullmatch(r"-?\d+", text):
            return int(text)
        if re.fullmatch(r"-?\d+\.\d+", text):
            return float(text)
    if _is_text(df[column]) and not isinstance(value, str):
        # CSV columns are text; keep the file's text representation
        return str(value).lower() if isinstance(value, bool) else str(value)
    return value


def _set_cell(df: pd.DataFrame, row: int, column: str, value: Any) -> Any:
    stored = _value_for(df, column, value)
    try:
        df.at[row, column] = stored
    except (ValueError, TypeError):
        df[column] = df[column].astype(object)
        df.at[row, column] = stored
    return stored


def parse_rows(rows: list[int] | list[str] | str | int, total: int) -> list[int]:
    """'0-20', '1, 5, 10', [1, 2] or 7 -> row numbers within 0..total-1."""
    text = ",".join(str(r) for r in rows) if isinstance(rows, list) else str(rows)
    result: list[int] = []
    for start, end in re.findall(r"(\d+)\s*(?:-\s*(\d+))?", text):
        first, last = int(start), int(end or start)
        for number in range(first, min(last, total - 1) + 1):
            if number not in result:
                result.append(number)
    return result


def _notes(table: Table) -> str:
    return "".join(f"\nNote: {note}" for note in table.notes)


def _sheet_info(table: Table) -> str:
    if len(table.sheets) > 1:
        return f"• Sheet: '{table.sheet}' (sheets: {', '.join(table.sheets)})\n"
    return ""


def _records(view: pd.DataFrame) -> list[dict[str, Any]]:
    """Rows as data for a flow: {'_row': n, column: value}, empty cells ""."""
    values = json.loads(view.to_json(orient="records", date_format="iso", force_ascii=False))
    return [
        {"_row": int(index), **{k: ("" if v is None else v) for k, v in record.items()}}
        for index, record in zip(view.index, values)
    ]


# --- tools -------------------------------------------------------------------------------


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="analyze_tabular_file",
    external_content=True,
    description=(
        "Reads a table file (CSV, TSV, XLSX, XLS, ODS) from the work or knowledge folder. "
        "Without 'rows'/'columns': overview (size, columns, sheets) and the first rows. "
        "With 'rows' (e.g. '0-20') and/or 'columns': those cells (max. 100 rows per call)."
    ),
    data_note="{rows: [{'_row': n, column: value, ...}], total_rows, file, note}; all rows or those of 'rows', at most 100 (more is an error: read in ranges), empty cells \"\"",
    read_only=True,
)
def analyze_tabular_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    columns: Annotated[
        list[str] | str | None,
        Field(default=None, description="Columns to show, e.g. ['Name', 'Email'] or 'Name, Email'"),
    ] = None,
    rows: Annotated[
        list[int] | int | str | None,
        Field(default=None, description=f"Row numbers to show (0-based), e.g. '0-20' or [5, 10]; not a count: "
                                        f"without it you get all rows (up to {MAX_FETCH_ROWS})"),
    ] = None,
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df
    total_rows = len(df)

    selected = list(df.columns)
    unknown: list[str] = []
    if columns:
        requested = columns.split(",") if isinstance(columns, str) else [str(c) for c in columns]
        selected = []
        for name in (c.strip() for c in requested if str(c).strip()):
            try:
                selected.append(_column(df, name))
            except ValueError:
                unknown.append(name)
        if not selected:
            raise ValueError(f"None of the columns {requested} exist. Columns: {', '.join(df.columns)}.")

    view = df[selected]
    explicit = rows is not None or columns is not None or _json_output
    if rows is not None:
        numbers = parse_rows(rows, total_rows)
        single = isinstance(rows, int) or (isinstance(rows, str) and rows.strip().isdigit())
        if single and not numbers and total_rows:
            # rows: 500 meant as "up to 500 rows" selects row 500: say so instead of an empty table
            # (a range past the end stays empty: flows read long tables in pages, '100-199')
            raise ValueError(f"There is no row {rows} in '{table.path.name}': it has {total_rows} rows, numbered "
                             f"0-{total_rows - 1}. 'rows' selects row numbers ('0-20'), it is not a count; leave it "
                             f"out for all rows (up to {MAX_FETCH_ROWS}).")
        view = view.iloc[numbers]
    limit = MAX_FETCH_ROWS if explicit else DEFAULT_PREVIEW_ROWS
    note = ""
    if len(view) > limit and _json_output:
        # A flow would go on with the first rows only, unseen: say how to read it all
        raise ValueError(f"'{table.path.name}' has {len(view)} rows to give, a flow gets at most {limit} at once: "
                         f"read them in ranges ('rows: 0-{limit - 1}', then '{limit}-{2 * limit - 1}', ...) or "
                         "select the rows you need with search_tabular_file_rows.")
    if len(view) > limit:
        view = view.head(limit)
        if explicit:
            note = f"\nOutput limited to {limit} rows; request further rows in chunks (e.g. rows='{limit}-{2 * limit - 1}')."
    if unknown:
        note += f"\nUnknown columns ignored: {', '.join(unknown)}."
    if _json_output:
        # Data for a flow: a loop goes over 'rows'; empty cells are ""
        return {"file": table.path.name, "total_rows": total_rows, "rows": _records(view), "note": note.strip()}
    table_text = view.to_string(index=True) if len(view) else "(no rows)"

    if explicit:
        return (
            f"Data from '{table.path.name}':\n"
            f"{_sheet_info(table)}"
            f"• Columns: {', '.join(selected)}\n"
            f"• Rows shown: {len(view)} of {total_rows}{note}\n\n{table_text}"
        )
    size_mb = table.path.stat().st_size / (1024 * 1024)
    csv_info = f"• Delimiter: {table.delimiter!r}, encoding: {table.encoding}\n" if not table.is_workbook else ""
    return (
        f"Table file: '{table.path.name}' ({display_path(_project, table.path)})\n"
        f"{_sheet_info(table)}"
        f"• Size: {size_mb:.2f} MB\n{csv_info}"
        f"• Rows: {total_rows}\n"
        f"• Columns ({len(df.columns)}): {', '.join(map(str, df.columns))}\n\n"
        f"First {len(view)} rows (row numbers on the left):\n{table_text}\n\n"
        "Use 'rows' (e.g. '0-20') or 'columns' to read more."
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="compare_tabular_files",
    data_note='text: the rows only in one file and the differences',
    description=(
        "Finds matching records in two table files by a key column, exactly or fuzzy "
        "(similar spelling). Optionally saves all matches as a new file in the session folder."
    ),
)
def compare_tabular_files(
    _project: ProjectContext,
    _session_id: str,
    file_path_1: Annotated[str, Field(description="File A")],
    file_path_2: Annotated[str, Field(description="File B")],
    key_column_1: Annotated[str, Field(description="Key column in file A")],
    key_column_2: Annotated[str, Field(description="Key column in file B")],
    match_mode: Annotated[str, Field(default="exact", description="'exact' or 'fuzzy'")] = "exact",
    similarity_threshold: Annotated[
        float, Field(default=0.85, description="Minimum similarity for fuzzy mode (0.0-1.0)")
    ] = 0.85,
    output_filename: Annotated[
        str | None,
        Field(default=None, description="Optional file to save all matches, e.g. 'matches.xlsx'"),
    ] = None,
) -> str:
    table_1 = _open(_project, _session_id, file_path_1)
    table_2 = _open(_project, _session_id, file_path_2)
    df1, df2 = table_1.df, table_2.df
    column_1, column_2 = _column(df1, key_column_1), _column(df2, key_column_2)
    keys_1 = df1[column_1].astype(str).str.strip().str.lower()
    keys_2 = df2[column_2].astype(str).str.strip().str.lower()

    mode = str(match_mode).lower()
    if mode == "exact":
        left = df1.assign(_key=keys_1, file1_row=df1.index)
        right = df2.assign(_key=keys_2, file2_row=df2.index)
        matches = pd.merge(left, right, on="_key", suffixes=("_file1", "_file2")).drop(columns=["_key"])
    elif mode == "fuzzy":
        if len(df1) * len(df2) > MAX_COMPARE_CELLS:
            raise ValueError(
                f"Too many combinations for fuzzy comparison ({len(df1)} x {len(df2)} rows); "
                "filter the files first or use match_mode='exact'."
            )
        cutoff = min(max(float(similarity_threshold), 0.0), 1.0) * 100
        candidates = keys_2.tolist()
        results = []
        for row_1, key in keys_1.items():
            for _, score, row_2 in process.extract(key, candidates, scorer=fuzz.ratio, score_cutoff=cutoff, limit=5):
                results.append({
                    "similarity": round(score / 100.0, 2),
                    f"{column_1} (file 1)": df1.at[row_1, column_1],
                    f"{column_2} (file 2)": df2.at[row_2, column_2],
                    "file1_row": row_1,
                    "file2_row": row_2,
                })
        matches = pd.DataFrame(results)
        if not matches.empty:
            matches = matches.sort_values("similarity", ascending=False, kind="stable")
    else:
        raise ValueError("match_mode must be 'exact' or 'fuzzy'.")

    saved = ""
    if output_filename and len(matches):
        target = session_output_path(_project, _session_id, output_filename)
        suffix = target.suffix.lower()
        if suffix not in TABLE_EXTENSIONS or suffix == ".xls":
            target = target.with_suffix(".xlsx" if suffix == ".xls" else ".csv")
        if suffix in EXCEL_EXTENSIONS | {".ods"}:
            matches.to_excel(target, index=False, engine="odf" if suffix == ".ods" else "openpyxl")
        else:
            matches.to_csv(target, index=False, sep=table_1.delimiter, encoding=table_1.encoding,
                           lineterminator=table_1.newline)
        saved = f"\nAll {len(matches)} matches saved to '{display_path(_project, target)}'."

    preview = matches.head(DEFAULT_PREVIEW_ROWS).to_string(index=False) if len(matches) else "No matches."
    return (
        f"Compared '{table_1.path.name}' [{column_1}] with '{table_2.path.name}' [{column_2}] ({mode}).\n"
        f"• Matches: {len(matches)}{saved}\n\n"
        f"First {min(DEFAULT_PREVIEW_ROWS, len(matches))} matches:\n{preview}"
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="update_tabular_file_cell",
    data_note='text: the old and new value, with the rows around it',
    description=(
        "Changes one cell of a table file (row number from analyze_tabular_file, column "
        "name or index). Shared files are changed as a copy in the session folder."
    ),
)
def update_tabular_file_cell(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    row_index: Annotated[int, Field(description="0-based row number")],
    column: Annotated[str | int, Field(description="Column name or 0-based column index")],
    new_value: Annotated[str | int | float | bool | None, Field(description="New cell value")],
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
) -> str:
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df
    if not 0 <= int(row_index) < len(df):
        raise ValueError(f"Row {row_index} does not exist (rows 0-{len(df) - 1}).")
    target_column = _column(df, column)
    old_value = df.at[int(row_index), target_column]
    stored = _set_cell(df, int(row_index), target_column, new_value)
    saved = _save_changed(_project, _session_id, table, df)

    context = df.iloc[max(0, int(row_index) - 1): int(row_index) + 2]
    return (
        f"Updated row {row_index}, column '{target_column}': '{old_value}' -> '{stored}'.\n"
        f"• Saved: {display_path(_project, saved)}{_notes(table)}\n\n"
        f"Surrounding rows:\n{context.to_string(index=True)}"
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="batch_update_tabular_rows",
    data_note='text: how many cells changed, with the changed rows',
    description=(
        "Changes several cells of a table file in one call. 'updates' is a list of flat "
        "dicts with 'row_index' plus column: value pairs, e.g. "
        "[{'row_index': 0, 'Status': 'Active', 'Score': 90}, {'row_index': 2, 'Status': 'Pending'}]."
    ),
)
def batch_update_tabular_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    updates: Annotated[
        list[dict[str, Any]],
        Field(description="List of {'row_index': <0-based row>, '<column>': <value>, ...}"),
    ],
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
) -> str:
    if not updates:
        raise ValueError("No updates given.")
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df

    changed_rows: list[int] = []
    cells = 0
    problems: list[str] = []
    for number, item in enumerate(updates):
        row = next((item[k] for k in ROW_INDEX_KEYS if k in item), None)
        if isinstance(row, str) and row.strip().isdigit():
            row = int(row)
        if not isinstance(row, int) or isinstance(row, bool):
            problems.append(f"Update #{number}: missing or invalid 'row_index'.")
            continue
        if not 0 <= row < len(df):
            problems.append(f"Update #{number}: row {row} does not exist (0-{len(df) - 1}).")
            continue
        for key, value in item.items():
            if key in ROW_INDEX_KEYS:
                continue
            try:
                column = _column(df, key)
            except ValueError:
                problems.append(f"Row {row}: column '{key}' not found.")
                continue
            _set_cell(df, row, column, value)
            cells += 1
            if row not in changed_rows:
                changed_rows.append(row)

    if not changed_rows:
        raise ValueError("Nothing was changed:\n" + "\n".join(problems))
    saved = _save_changed(_project, _session_id, table, df)
    warnings = ""
    if problems:
        warnings = f"\nSkipped ({len(problems)}):\n" + "\n".join(problems[:10])
    preview = df.iloc[sorted(changed_rows)[:DEFAULT_PREVIEW_ROWS]]
    return (
        f"Updated {cells} cell(s) in {len(changed_rows)} row(s).\n"
        f"• Saved: {display_path(_project, saved)}{_notes(table)}{warnings}\n\n"
        f"Changed rows (first {len(preview)}):\n{preview.to_string(index=True)}"
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="search_tabular_file_rows",
    external_content=True,
    description=(
        "Returns the rows of a table file whose column matches a value: 'exact' "
        "(ignoring case), 'contains' or 'fuzzy' (similar spelling)."
    ),
    data_note="{rows: [{'_row': n, column: value, ...}], matches}; at most 100 matches (more is an error: narrow the search)",
    read_only=True,
)
def search_tabular_file_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    column: Annotated[str | int, Field(description="Column name or 0-based column index")],
    search_value: Annotated[str | int | float | bool, Field(description="Value to look for")],
    match_mode: Annotated[
        str, Field(default="exact", description="'exact', 'contains' or 'fuzzy'")
    ] = "exact",
    similarity_threshold: Annotated[
        float, Field(default=0.85, description="Minimum similarity for fuzzy mode (0.0-1.0)")
    ] = 0.85,
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df
    target_column = _column(df, column)
    needle = str(search_value).strip().lower()
    values = df[target_column].astype(str).str.strip().str.lower()

    mode = str(match_mode).lower()
    if mode == "exact":
        found = df[values == needle]
    elif mode == "contains":
        found = df[values.str.contains(needle, regex=False, na=False)]
    elif mode == "fuzzy":
        cutoff = min(max(float(similarity_threshold), 0.0), 1.0) * 100
        hits = process.extract(needle, values.tolist(), scorer=fuzz.ratio, score_cutoff=cutoff, limit=None)
        found = df.iloc[[index for _, _, index in hits]]
    else:
        raise ValueError("match_mode must be 'exact', 'contains' or 'fuzzy'.")

    if _json_output:
        if len(found) > MAX_FETCH_ROWS:
            raise ValueError(f"{len(found)} rows in '{table.path.name}' match, a flow gets at most {MAX_FETCH_ROWS} "
                             "at once: narrow the search, or read the table in ranges with analyze_tabular_file.")
        return {"rows": _records(found), "matches": len(found)}
    if found.empty:
        return f"No rows in '{table.path.name}' where '{target_column}' matches '{search_value}' ({mode})."
    note = ""
    if len(found) > MAX_FETCH_ROWS:
        note = f"\nShowing the first {MAX_FETCH_ROWS} of {len(found)} rows; refine the search."
    return (
        f"{len(found)} row(s) in '{table.path.name}' where '{target_column}' matches '{search_value}' ({mode}):"
        f"{note}\n\n{found.head(MAX_FETCH_ROWS).to_string(index=True)}"
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="add_tabular_column",
    data_note='text: what changed, with the first rows',
    description=(
        "Adds a column to a table file, optionally with a value for all rows and at a "
        "position (0 = first). Shared files are changed as a copy in the session folder."
    ),
)
def add_tabular_column(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    column_name: Annotated[str, Field(description="Name of the new column")],
    default_value: Annotated[
        str | int | float | bool | None,
        Field(default=None, description="Value for all existing rows"),
    ] = None,
    insert_position: Annotated[
        int | None,
        Field(default=None, description="0-based position; appended at the end if omitted"),
    ] = None,
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
) -> str:
    name = str(column_name or "").strip()
    if not name:
        raise ValueError("The column name must not be empty.")
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df
    if name in df.columns:
        raise ValueError(f"Column '{name}' already exists.")

    value: Any = default_value
    if not table.is_workbook:
        value = "" if value is None else (str(value).lower() if isinstance(value, bool) else str(value))
    position = len(df.columns) if insert_position is None else min(max(int(insert_position), 0), len(df.columns))
    df.insert(loc=position, column=name, value=value)
    saved = _save_changed(_project, _session_id, table, df)
    return (
        f"Added column '{name}' at position {position} ({len(df)} rows set to '{value if value is not None else ''}').\n"
        f"• Saved: {display_path(_project, saved)}{_notes(table)}\n"
        f"• Columns: {', '.join(map(str, df.columns))}\n\n"
        f"First rows:\n{df.head(DEFAULT_PREVIEW_ROWS).to_string(index=True)}"
    )


@ollama_tool(
    category=ToolCategory.SPREADSHEETS,
    name="append_tabular_rows",
    data_note='text: how many rows were added, with the last rows',
    description=(
        "Appends rows to a table file. 'rows' is a list of dicts mapping column names to "
        "values, e.g. [{'Name': 'Alice', 'Email': 'alice@example.com'}]. Unknown column "
        "names are reported, not added."
    ),
)
def append_tabular_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path of the table")],
    rows: Annotated[
        list[dict[str, Any]],
        Field(description="Rows as dicts, e.g. [{'Name': 'Alice', 'Email': 'alice@example.com'}]"),
    ],
    delimiter: DelimiterArg = None,
    encoding: EncodingArg = None,
    sheet: SheetArg = None,
) -> str:
    if not rows:
        raise ValueError("No rows given.")
    table = _open(_project, _session_id, file_path, encoding=encoding, delimiter=delimiter, sheet=sheet)
    df = table.df
    unknown: list[str] = []
    new_rows = []
    for item in rows:
        row: dict[str, Any] = {}
        for key, value in item.items():
            try:
                column = _column(df, key)
            except ValueError:
                if key not in unknown:
                    unknown.append(str(key))
                continue
            row[column] = _value_for(df, column, value)
        new_rows.append(row)
    if not any(new_rows):
        raise ValueError(f"None of the given columns exist. Columns: {', '.join(map(str, df.columns))}.")

    fill = "" if not table.is_workbook else None
    appended = pd.DataFrame(new_rows, columns=df.columns)
    if fill is not None:
        appended = appended.fillna(fill)
    before = len(df)
    df = pd.concat([df, appended], ignore_index=True)
    saved = _save_changed(_project, _session_id, table, df)
    warning = f"\nIgnored unknown columns: {', '.join(unknown)}." if unknown else ""
    return (
        f"Appended {len(new_rows)} row(s) ({before} -> {len(df)}).\n"
        f"• Saved: {display_path(_project, saved)}{_notes(table)}{warning}\n\n"
        f"New rows:\n{df.tail(len(new_rows)).head(DEFAULT_PREVIEW_ROWS).to_string(index=True)}"
    )
