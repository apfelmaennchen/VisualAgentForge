"""
Visual Agent Forge - Tabular File Operations Module
===================================================
Provides LLM tools for reading, analyzing, comparing, searching, and updating
tabular data files (CSV, TSV, XLS, XLSX, ODS) with session-isolated storage.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Reviewed & Refactored
AI Provenance:  AI-Assisted
"""

import re
from difflib import SequenceMatcher
from typing import Annotated, Any

import pandas as pd
from pydantic import Field
from pathlib import Path

from visual_agent_forge.backend.forge.tools.path_resolver import resolve_read_path, resolve_write_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext

# Optional: Use RapidFuzz for ultra-fast vector/fuzzy matching if installed
try:
    from rapidfuzz import fuzz, process

    USE_RAPIDFUZZ = True
except ImportError:
    USE_RAPIDFUZZ = False

MAX_OUTPUT_ROWS = 100  # Guard against context-window overflow


def _clean_markdown_ascii_df(df: pd.DataFrame) -> pd.DataFrame:
    """Removes separator rows (e.g., '---|---' or '===|===') often found in raw text tables."""
    if df.empty:
        return df

    # Explicitly stringify all values to avoid TypeError on floats/NaNs in str.join
    combined_str = df.apply(lambda row: "".join(str(val) for val in row), axis=1)
    mask = combined_str.apply(lambda val: set(val.strip()).issubset({"-", "=", "|", " ", ":"}))
    return df[~mask].copy()


def _coerce_value(value: str | float | bool | None) -> str | int | float | bool | None:
    """Converts string representations of numbers into true int/float data types."""
    if isinstance(value, str):
        val_str = value.strip()
        if re.match(r"^-?\d+$", val_str):
            try:
                return int(val_str)
            except ValueError:
                pass
        if re.match(r"^-?\d+\.\d+$", val_str):
            try:
                return float(val_str)
            except ValueError:
                pass
    return value


def _clean_and_convert_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """Converts numeric object columns to proper numeric types prior to export."""
    df_copy = df.copy()
    for col in df_copy.columns:
        if df_copy[col].dtype == "object":
            try:
                df_copy[col] = pd.to_numeric(df_copy[col])
            except (ValueError, TypeError):
                pass
    return df_copy


def _load_df(path: Path, encoding: str = "utf-8", delimiter: str | None = None) -> pd.DataFrame:
    """Universal loader for CSV, TSV, TXT, XLS, XLSX, and ODS files."""
    ext = path.suffix.lower()

    if ext in [".xlsx", ".xls"]:
        df = pd.read_excel(path)
    elif ext == ".ods":
        df = pd.read_excel(path, engine="odf")
    else:
        read_kwargs = {"encoding": encoding}
        if delimiter:
            read_kwargs["sep"] = delimiter
        else:
            read_kwargs["sep"] = None
            read_kwargs["engine"] = "python"

        df = pd.read_csv(path, **read_kwargs)

    df = _clean_markdown_ascii_df(df)
    df.columns = [str(c).strip() for c in df.columns]

    # Handle duplicate column names
    cols = pd.Series(df.columns)
    for dup in cols[cols.duplicated()].unique():
        cols[cols == dup] = [f"{dup}_{i}" if i != 0 else dup for i in range(sum(cols == dup))]
    df.columns = cols

    # Trim leading/trailing whitespace from string entries
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

    return df


def _save_df(df: pd.DataFrame, path: Path, delimiter: str | None = None) -> None:
    """Saves a pandas DataFrame back to disk matching its file extension."""
    ext = path.suffix.lower()
    df_to_save = _clean_and_convert_dtypes(df)

    if ext in [".xlsx", ".xls"]:
        df_to_save.to_excel(path, index=False)
    elif ext == ".ods":
        df_to_save.to_excel(path, engine="odf", index=False)
    else:
        sep = delimiter if delimiter else ","
        df_to_save.to_csv(path, index=False, sep=sep)


def _resolve_column_name(df: pd.DataFrame, column: str | int) -> str | None:
    """Resolves column names specified as string titles or 0-based integer indices."""
    total_cols = len(df.columns)

    if isinstance(column, int) or (isinstance(column, str) and column.isdigit()):
        col_idx = int(column)
        if 0 <= col_idx < total_cols:
            return df.columns[col_idx]
        return None

    col_str = str(column).strip()
    if col_str in df.columns:
        return col_str

    return None


def _parse_row_selection(rows: list[int] | str, total_rows: int) -> list[int]:
    """Converts row selections ('0-10', '1, 5, 10' or [1, 2]) into valid index lists."""
    if isinstance(rows, list):
        return [int(r) for r in rows if isinstance(r, int) or str(r).isdigit()]

    if isinstance(rows, str):
        range_match = re.match(r"^(\d+)\s*-\s*(\d+)$", rows.strip())
        if range_match:
            start, end = map(int, range_match.groups())
            return list(range(start, min(end + 1, total_rows)))

        return [int(n) for n in re.findall(r"\d+", rows)]

    return []


# =============================================================================
# TOOL 1: ANALYZE & EXTRACT TABULAR FILE
# =============================================================================

@ollama_tool(
    name="analyze_tabular_file",
    description=(
        "Analyzes a local tabular file (CSV, TSV, XLS, XLSX, ODS). "
        "Searches in session workbench or root workbench. "
        "Provides metadata overview, or extracts specific rows and columns if requested."
    ),
)
def analyze_tabular_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or relative path of the tabular file to analyze.")
    ],
    columns: Annotated[
        list[str] | str | None,
        Field(
            default=None,
            description="Optional list or comma-separated string of column names to select (e.g. ['Name', 'Email'] or 'Name, Email').",
        ),
    ] = None,
    rows: Annotated[
        list[int] | str | None,
        Field(
            default=None,
            description="Optional row indices or range to extract (e.g. '0-10', [5, 10, 15], or '1, 2, 3').",
        ),
    ] = None,
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t' '|'). Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
    ] = "utf-8",
) -> str:
    """Reads and analyzes tabular files with optional row/column filtering."""
    try:
        path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(path, encoding=encoding, delimiter=delimiter)

        file_size_mb = path.stat().st_size / (1024 * 1024)
        total_rows, total_cols = df.shape
        all_columns = list(df.columns)

        # 1. Column filtering
        selected_columns = all_columns
        if columns:
            requested_cols = (
                [c.strip() for c in columns.split(",")]
                if isinstance(columns, str)
                else [str(c).strip() for c in columns]
            )
            valid_cols = [c for c in requested_cols if c in all_columns]
            if valid_cols:
                selected_columns = valid_cols

        df_filtered = df[selected_columns]

        # 2. Row filtering
        is_custom_slice = False
        if rows is not None:
            parsed_indices = _parse_row_selection(rows, total_rows)
            valid_indices = [r for r in parsed_indices if 0 <= r < total_rows]
            if valid_indices:
                df_filtered = df_filtered.iloc[valid_indices]
                is_custom_slice = True

        # 3. Truncate output preview
        truncation_note = ""
        if len(df_filtered) > MAX_OUTPUT_ROWS:
            df_filtered = df_filtered.head(MAX_OUTPUT_ROWS)
            truncation_note = f"\n⚠️ Output truncated to first {MAX_OUTPUT_ROWS} rows."

        if not is_custom_slice:
            df_filtered = df_filtered.head(5)

        table_output = df_filtered.to_string(index=is_custom_slice)

        if is_custom_slice or columns:
            return (
                f"Data extracted from '{path.name}':\n"
                f"• Selected Columns ({len(selected_columns)}): {', '.join(selected_columns)}\n"
                f"• Output Rows: {len(df_filtered)} of {total_rows}{truncation_note}\n\n"
                f"📋 Extracted Content:\n"
                f"{table_output}"
            )

        return (
            f"Successfully analyzed file: '{path.name}'\n"
            f"• File Size: {file_size_mb:.2f} MB\n"
            f"• Total Rows (Data): {total_rows}\n"
            f"• Total Columns: {total_cols}\n"
            f"• Column Names: {', '.join(all_columns)}\n\n"
            f"📋 Preview (First {len(df_filtered)} Rows):\n"
            f"{table_output}\n\n"
            f"💡 Note: To retrieve specific data, pass 'columns' (e.g. columns=['Name', 'Email']) "
            f"or 'rows' (e.g. rows='0-20' or rows=[5, 10])."
        )

    except Exception as e:
        return f"Error analyzing file '{file_path}': {e!s}"


# =============================================================================
# TOOL 2: COMPARE TABULAR FILES
# =============================================================================

@ollama_tool(
    name="compare_tabular_files",
    description=(
        "Compares two tabular files (CSV, TSV, XLS, XLSX, ODS) for exact or fuzzy matching records "
        "based on key columns. Saves optional match exports directly to the session workbench."
    ),
)
def compare_tabular_files(
    _project: ProjectContext,
    _session_id: str,
    file_path_1: Annotated[str, Field(description="Filename or path of File A")],
    file_path_2: Annotated[str, Field(description="Filename or path of File B")],
    key_column_1: Annotated[str, Field(description="Column name in File A to compare")],
    key_column_2: Annotated[str, Field(description="Column name in File B to compare")],
    match_mode: Annotated[
        str, Field(default="exact", description="Comparison mode: 'exact' or 'fuzzy'")
    ] = "exact",
    similarity_threshold: Annotated[
        float, Field(default=0.85, description="Similarity cutoff for fuzzy mode (0.0 to 1.0)")
    ] = 0.85,
    output_filename: Annotated[
        str | None,
        Field(
            default=None,
            description="Optional filename to save match results into session workbench (e.g. 'matches.xlsx').",
        ),
    ] = None,
) -> str:
    """Compares two tabular files and saves optional exports into workbench/<session_id>/."""
    try:
        path1 = resolve_read_path(_project, _session_id, file_path_1)
        path2 = resolve_read_path(_project, _session_id, file_path_2)

        df1 = _load_df(path1)
        df2 = _load_df(path2)

        if key_column_1 not in df1.columns:
            return f"Error: Column '{key_column_1}' not found in {path1.name}. Available: {list(df1.columns)}"
        if key_column_2 not in df2.columns:
            return f"Error: Column '{key_column_2}' not found in {path2.name}. Available: {list(df2.columns)}"

        # Mode 1: Exact join comparison
        if match_mode == "exact":
            df1_clean = df1.copy()
            df2_clean = df2.copy()
            df1_clean["_key_norm"] = df1_clean[key_column_1].astype(str).str.strip().str.lower()
            df2_clean["_key_norm"] = df2_clean[key_column_2].astype(str).str.strip().str.lower()

            matches_df = pd.merge(
                df1_clean, df2_clean, on="_key_norm", suffixes=("_file1", "_file2")
            ).drop(columns=["_key_norm"])

        # Mode 2: Fuzzy matching
        elif match_mode == "fuzzy":
            s1_list = df1[key_column_1].astype(str).tolist()
            s2_list = df2[key_column_2].astype(str).tolist()

            results = []

            if USE_RAPIDFUZZ:
                for idx1, val1 in enumerate(s1_list):
                    v1_clean = val1.lower().strip()
                    matches = process.extract(
                        v1_clean,
                        [v.lower().strip() for v in s2_list],
                        scorer=fuzz.ratio,
                        score_cutoff=similarity_threshold * 100,
                    )
                    for _, score, idx2 in matches:
                        results.append(
                            {
                                "similarity_score": round(score / 100.0, 2),
                                f"{key_column_1}_file1": val1,
                                f"{key_column_2}_file2": s2_list[idx2],
                                "file1_row_index": idx1,
                                "file2_row_index": idx2,
                            }
                        )
            else:
                for idx1, val1 in enumerate(s1_list):
                    v1_clean = val1.lower().strip()
                    for idx2, val2 in enumerate(s2_list):
                        v2_clean = val2.lower().strip()
                        ratio = SequenceMatcher(None, v1_clean, v2_clean).ratio()

                        if ratio >= similarity_threshold:
                            results.append(
                                {
                                    "similarity_score": round(ratio, 2),
                                    f"{key_column_1}_file1": val1,
                                    f"{key_column_2}_file2": val2,
                                    "file1_row_index": idx1,
                                    "file2_row_index": idx2,
                                }
                            )

            matches_df = pd.DataFrame(results)
            if not matches_df.empty:
                matches_df = matches_df.sort_values(by="similarity_score", ascending=False)

        else:
            return "Error: Invalid match_mode. Use 'exact' or 'fuzzy'."

        total_matches = len(matches_df)

        # Export output file directly into workbench/<session_id>/
        save_msg = ""
        if output_filename and total_matches > 0:
            out_path = resolve_write_path(_project, _session_id, output_filename)
            _save_df(matches_df, out_path)
            save_msg = f"\n💾 Full results ({total_matches} rows) saved to session workbench: '{out_path.name}'"

        preview = matches_df.head(5).to_string(index=False) if total_matches > 0 else "No matches found."

        return (
            f"Comparison completed between '{path1.name}' and '{path2.name}'.\n"
            f"• Mode: {match_mode.upper()}\n"
            f"• Key Columns: File1['{key_column_1}'] <-> File2['{key_column_2}']\n"
            f"• Total Matches Found: {total_matches}\n"
            f"{save_msg}\n\n"
            f"📋 Matches Preview (Top 5):\n{preview}"
        )

    except Exception as e:
        return f"Error during comparison: {e!s}"


# =============================================================================
# TOOL 3: UPDATE TABULAR FILE CELL (SINGLE CELL)
# =============================================================================

@ollama_tool(
    name="update_tabular_file_cell",
    description=(
        "Updates a single cell in a tabular file by row index and column name/index. "
        "Saves the updated file into the session workbench (workbench/<session_id>/)."
    ),
)
def update_tabular_file_cell(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or path of the tabular file to update.")
    ],
    row_index: Annotated[int, Field(description="0-based row index to update.")],
    column: Annotated[
        str | int,
        Field(description="Column name (e.g. 'Email') or 0-based column index (e.g. 2) to update."),
    ],
    new_value: Annotated[
        str | int | float | bool | None,
        Field(description="The new value to set for the specified cell."),
    ],
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
    ] = "utf-8",
) -> str:
    """Updates a tabular cell and writes back to workbench/<session_id>/<filename>."""
    try:
        read_path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(read_path, encoding=encoding, delimiter=delimiter)

        total_rows, _ = df.shape

        # 1. Validate row index
        if not (0 <= row_index < total_rows):
            return (
                f"Error: Invalid row_index {row_index}. "
                f"File contains {total_rows} rows (valid indices: 0 to {total_rows - 1})."
            )

        # 2. Resolve target column name
        target_column = _resolve_column_name(df, column)
        if target_column is None:
            return f"Error: Column '{column}' not found. Available columns: {list(df.columns)}"

        # 3. Log old value
        old_value = df.at[row_index, target_column]

        # 4. Coerce new value if numeric
        parsed_value = _coerce_value(new_value)

        # 5. Set new cell value
        try:
            df.at[row_index, target_column] = parsed_value
        except (ValueError, TypeError):
            df[target_column] = df[target_column].astype(object)
            df.at[row_index, target_column] = parsed_value

        try:
            df[target_column] = pd.to_numeric(df[target_column])
        except (ValueError, TypeError):
            pass

        # 6. Save directly into session workbench (Copy-on-Write)
        save_path = resolve_write_path(_project, _session_id, file_path)
        _save_df(df, save_path, delimiter=delimiter)

        # 7. Generate context preview
        start_row = max(0, row_index - 1)
        end_row = min(total_rows, row_index + 2)
        preview_df = df.iloc[start_row:end_row]

        return (
            f"Successfully updated cell and saved to session workbench ({_session_id}):\n"
            f"• Location: Row {row_index}, Column '{target_column}'\n"
            f"• Old Value: '{old_value}'\n"
            f"• New Value: '{parsed_value}'\n"
            f"• Saved To: '{save_path.name}'\n\n"
            f"📋 Surrounding Context:\n"
            f"{preview_df.to_string(index=True)}"
        )

    except Exception as e:
        return f"Error updating file '{file_path}': {e!s}"


# =============================================================================
# TOOL 4: BATCH UPDATE TABULAR ROWS (COMPACT & HIGH-THROUGHPUT)
# =============================================================================

@ollama_tool(
    name="batch_update_tabular_rows",
    description=(
        "Updates multiple rows/cells in a tabular file in a single batch call without nested Pydantic models. "
        "Accepts a list of flat dictionaries where each dict MUST specify 'row_index' plus key-value column updates. "
        "Example: [{'row_index': 0, 'Status': 'Active', 'Score': 90}, {'row_index': 2, 'Status': 'Pending'}]. "
        "Saves the updated file directly to the session workbench."
    ),
)
def batch_update_tabular_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or path of the tabular file to update.")
    ],
    updates: Annotated[
        list[dict[str, Any]],
        Field(
            description=(
                "List of row update dicts. Each dictionary MUST contain 'row_index' (0-based int) "
                "plus column keys and their new target values. "
                "Example: [{'row_index': 0, 'Status': 'Verified'}, {'row_index': 5, 'Score': 88, 'Notes': 'Updated'}]"
            )
        ),
    ],
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
    ] = "utf-8",
) -> str:
    """Performs bulk row updates using compact dict payloads to minimize token overhead."""
    try:
        if not updates:
            return "No updates provided in the request payload."

        read_path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(read_path, encoding=encoding, delimiter=delimiter)
        total_rows, _ = df.shape

        modified_rows_indices: set[int] = set()
        cell_updates_count = 0
        errors: list[str] = []

        for idx, item in enumerate(updates):
            # Extract row_index from common dict key variants
            row_idx_val = item.get("row_index", item.get("row", item.get("_row_index")))
            if row_idx_val is None or not isinstance(row_idx_val, int):
                errors.append(f"Update item #{idx} skipped: Missing or invalid integer 'row_index'.")
                continue

            if not (0 <= row_idx_val < total_rows):
                errors.append(f"Row index {row_idx_val} out of bounds (0..{total_rows - 1}).")
                continue

            # Process column updates inside the dict
            for col_key, raw_val in item.items():
                if col_key in ("row_index", "row", "_row_index"):
                    continue

                target_col = _resolve_column_name(df, col_key)
                if target_col is None:
                    errors.append(f"Row {row_idx_val}: Column '{col_key}' not found.")
                    continue

                parsed_val = _coerce_value(raw_val)

                try:
                    df.at[row_idx_val, target_col] = parsed_val
                except (ValueError, TypeError):
                    df[target_col] = df[target_col].astype(object)
                    df.at[row_idx_val, target_col] = parsed_val

                modified_rows_indices.add(row_idx_val)
                cell_updates_count += 1

        if not modified_rows_indices:
            return "Batch update failed to modify any cells. Errors:\n" + "\n".join(errors)

        # Save result to session workbench
        save_path = resolve_write_path(_project, _session_id, file_path)
        _save_df(df, save_path, delimiter=delimiter)

        # Generate preview of updated rows
        updated_sorted = sorted(modified_rows_indices)
        preview_df = df.iloc[updated_sorted[:MAX_OUTPUT_ROWS]]

        error_summary = f"\n⚠️ Warnings ({len(errors)}):\n" + "\n".join(errors[:5]) if errors else ""

        return (
            f"Successfully batch-updated file and saved to session workbench ({_session_id}):\n"
            f"• Target File: '{save_path.name}'\n"
            f"• Total Rows Modified: {len(modified_rows_indices)}\n"
            f"• Total Cells Updated: {cell_updates_count}\n"
            f"{error_summary}\n\n"
            f"📋 Updated Rows Preview (First {len(preview_df)} affected rows):\n"
            f"{preview_df.to_string(index=True)}"
        )

    except Exception as e:
        return f"Error batch-updating file '{file_path}': {e!s}"


# =============================================================================
# TOOL 5: SEARCH TABULAR FILE ROWS
# =============================================================================

@ollama_tool(
    name="search_tabular_file_rows",
    description=(
        "Searches a tabular file (CSV, TSV, XLS, XLSX, ODS) across session or root workbench "
        "and returns matching rows based on exact, substring, or fuzzy matching."
    ),
)
def search_tabular_file_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or path of the tabular file to search.")
    ],
    column: Annotated[
        str | int,
        Field(description="Column name (e.g. 'Status') or 0-based column index (e.g. 1) to search in."),
    ],
    search_value: Annotated[
        str | int | float | bool,
        Field(description="The value to search for within the specified column."),
    ],
    match_mode: Annotated[
        str,
        Field(
            default="exact",
            description="Search mode: 'exact' (case-insensitive full match), 'contains' (substring match), or 'fuzzy'.",
        ),
    ] = "exact",
    similarity_threshold: Annotated[
        float,
        Field(
            default=0.85,
            description="Cutoff threshold for fuzzy matching (0.0 to 1.0). Only used when match_mode='fuzzy'.",
        ),
    ] = 0.85,
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
    ] = "utf-8",
) -> str:
    """Searches a column for matches and returns corresponding rows."""
    try:
        path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(path, encoding=encoding, delimiter=delimiter)

        # 1. Resolve column name
        target_column = _resolve_column_name(df, column)
        if target_column is None:
            return f"Error: Column '{column}' not found. Available columns: {list(df.columns)}"

        # 2. Execute matching mode
        search_str = str(search_value).strip().lower()
        column_series = df[target_column].astype(str).str.strip().str.lower()

        if match_mode == "exact":
            mask = column_series == search_str
            matches_df = df[mask].copy()

        elif match_mode == "contains":
            mask = column_series.str.contains(re.escape(search_str), na=False, regex=True)
            matches_df = df[mask].copy()

        elif match_mode == "fuzzy":
            if USE_RAPIDFUZZ:
                matches = process.extract(
                    search_str,
                    column_series.tolist(),
                    scorer=fuzz.ratio,
                    score_cutoff=similarity_threshold * 100,
                )
                matched_indices = [df.index[idx] for _, score, idx in matches]
            else:
                matched_indices = [
                    idx
                    for idx, cell_val in column_series.items()
                    if SequenceMatcher(None, search_str, cell_val).ratio() >= similarity_threshold
                ]

            matches_df = df.loc[matched_indices].copy()

        else:
            return "Error: Invalid match_mode. Use 'exact', 'contains', or 'fuzzy'."

        total_matches = len(matches_df)
        if total_matches == 0:
            return (
                f"No matching rows found in '{path.name}' for column '{target_column}' "
                f"with value '{search_value}' (mode: {match_mode})."
            )

        # 3. Truncate output preview if necessary
        truncation_note = ""
        if total_matches > MAX_OUTPUT_ROWS:
            matches_df = matches_df.head(MAX_OUTPUT_ROWS)
            truncation_note = f"\n⚠️ Showing first {MAX_OUTPUT_ROWS} of {total_matches} total matches."

        table_output = matches_df.to_string(index=True)

        return (
            f"Found {total_matches} matching row(s) in '{path.name}':\n"
            f"• Target Column: '{target_column}'\n"
            f"• Search Value: '{search_value}' (Mode: {match_mode.upper()})\n"
            f"{truncation_note}\n\n"
            f"📋 Matching Rows:\n"
            f"{table_output}"
        )

    except Exception as e:
        return f"Error searching file '{file_path}': {e!s}"

# =============================================================================
# TOOL 6: ADD COLUMN TO TABULAR FILE
# =============================================================================

@ollama_tool(
    name="add_tabular_column",
    description=(
        "Adds or inserts a new column into a tabular file (CSV, TSV, XLS, XLSX, ODS). "
        "Allows setting a default value for all existing rows or placing the column at a specific index. "
        "Saves the updated file directly to the session workbench."
    ),
)
def add_tabular_column(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or relative path of the tabular file.")
    ],
    column_name: Annotated[
        str, Field(description="Name of the new column to add.")
    ],
    default_value: Annotated[
        str | int | float | bool | None,
        Field(
            default=None,
            description="Optional default value to fill for all existing rows in the new column.",
        ),
    ] = None,
    insert_position: Annotated[
        int | None,
        Field(
            default=None,
            description="Optional 0-based index position to insert the column (e.g. 0 for first column). Appends to end if omitted.",
        ),
    ] = None,
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter. Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file.")
    ] = "utf-8",
) -> str:
    """Adds a new column with a default value and saves back to session workbench."""
    try:
        col_clean = column_name.strip()
        if not col_clean:
            return "Error: Column name cannot be empty."

        read_path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(read_path, encoding=encoding, delimiter=delimiter)

        if col_clean in df.columns:
            return f"Error: Column '{col_clean}' already exists in '{read_path.name}'."

        parsed_val = _coerce_value(default_value)

        # Insert at specific column position or append at the end
        total_cols = len(df.columns)
        if insert_position is not None and 0 <= insert_position <= total_cols:
            df.insert(loc=insert_position, column=col_clean, value=parsed_val)
        else:
            df[col_clean] = parsed_val

        save_path = resolve_write_path(_project, _session_id, file_path)
        _save_df(df, save_path, delimiter=delimiter)

        return (
            f"Successfully added column '{col_clean}' to '{save_path.name}':\n"
            f"• Default Value: '{parsed_val}'\n"
            f"• Total Rows Populated: {len(df)}\n"
            f"• New Column Layout ({len(df.columns)} cols): {', '.join(list(df.columns))}\n\n"
            f"📋 Preview (First 5 Rows):\n"
            f"{df.head(5).to_string(index=False)}"
        )

    except Exception as e:
        return f"Error adding column to '{file_path}': {e!s}"

# =============================================================================
# TOOL 7: APPEND ROWS TO TABULAR FILE
# =============================================================================

@ollama_tool(
    name="append_tabular_rows",
    description=(
        "Appends one or more new rows to an existing tabular file (CSV, TSV, XLS, XLSX, ODS). "
        "Accepts a list of dictionaries mapping column names to row values. "
        "Saves the updated file directly to the session workbench."
    ),
)
def append_tabular_rows(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str, Field(description="Filename or relative path of the tabular file to append rows to.")
    ],
    rows: Annotated[
        list[dict[str, Any]],
        Field(
            description=(
                "List of row dictionaries to append. Keys should correspond to existing column names. "
                "Example: [{'Name': 'Alice', 'Status': 'Active'}, {'Name': 'Bob', 'Score': 95}]"
            )
        ),
    ],
    delimiter: Annotated[
        str | None,
        Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted."),
    ] = None,
    encoding: Annotated[
        str, Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
    ] = "utf-8",
) -> str:
    """Appends new rows to a tabular file and saves back to the session workbench."""
    try:
        if not rows:
            return "No rows provided in request payload."

        read_path = resolve_read_path(_project, _session_id, file_path)
        df = _load_df(read_path, encoding=encoding, delimiter=delimiter)
        initial_row_count = len(df)

        # 1. Map and coerce input dictionary keys to existing DataFrame columns
        processed_rows = []
        for row_dict in rows:
            cleaned_row = {}
            for col_key, raw_val in row_dict.items():
                target_col = _resolve_column_name(df, col_key)
                if target_col is not None:
                    cleaned_row[target_col] = _coerce_value(raw_val)
                else:
                    # Retain key as-is if adding a value for a column that auto-expands
                    cleaned_row[col_key] = _coerce_value(raw_val)
            processed_rows.append(cleaned_row)

        # 2. Append new rows using pandas concat
        new_rows_df = pd.DataFrame(processed_rows)
        df_updated = pd.concat([df, new_rows_df], ignore_index=True)

        # 3. Save directly into session workbench
        save_path = resolve_write_path(_project, _session_id, file_path)
        _save_df(df_updated, save_path, delimiter=delimiter)

        total_rows_after = len(df_updated)
        appended_count = total_rows_after - initial_row_count
        added_preview = df_updated.tail(appended_count)

        return (
            f"Successfully appended {appended_count} row(s) to '{save_path.name}':\n"
            f"• Initial Row Count: {initial_row_count}\n"
            f"• New Total Rows: {total_rows_after}\n"
            f"• Saved To: '{save_path.name}'\n\n"
            f"📋 Appended Rows Preview:\n"
            f"{added_preview.to_string(index=True)}"
        )

    except Exception as e:
        return f"Error appending rows to '{file_path}': {e!s}"