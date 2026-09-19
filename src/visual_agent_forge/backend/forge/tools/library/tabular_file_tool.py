import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Annotated

import pandas as pd
from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

# Optional: Use RapidFuzz for ultra-fast vector/fuzzy matching if installed
try:
    from rapidfuzz import fuzz, process

    USE_RAPIDFUZZ = True
except ImportError:
    USE_RAPIDFUZZ = False

MAX_FILE_SIZE_MB = 50
MAX_OUTPUT_ROWS = 100  # Guard against context-window overflow


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def _clean_markdown_ascii_df(df: pd.DataFrame) -> pd.DataFrame:
    """Removes separator rows (e.g., '---|---' or '===|===') often found in raw text tables."""
    if df.empty:
        return df

    # Fast character-set verification across converted string representations
    combined_str = df.astype(str).agg("".join, axis=1)
    mask = combined_str.apply(lambda val: set(val.strip()).issubset({"-", "=", "|", " ", ":"}))
    return df[~mask].copy()


def _coerce_value(value: str | float | bool | None) -> str | int | float | bool | None:
    """Wandelt String-Repräsentationen von Zahlen in echte int/float Datentypen um."""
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
    """Konvertiert Spalten mit numerischen Werten vor dem Export in echte Zahlenformate.

    Kompatibel mit Pandas 2.x (ohne veraltetes errors='ignore').
    """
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
            read_kwargs["engine"] = "python"  # Automatic delimiter detection fallback

        df = pd.read_csv(path, **read_kwargs)

    # Cleanup separator lines and trailing spaces from headers
    df = _clean_markdown_ascii_df(df)
    df.columns = [str(c).strip() for c in df.columns]

    # Handle duplicate column names to prevent indexing errors during updates
    cols = pd.Series(df.columns)
    for dup in cols[cols.duplicated()].unique():
        cols[cols == dup] = [f"{dup}_{i}" if i != 0 else dup for i in range(sum(cols == dup))]
    df.columns = cols

    # Trim leading/trailing whitespace from text columns without forcing numbers to strings
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)

    return df


def _save_df(df: pd.DataFrame, path: Path, delimiter: str | None = None) -> None:
    """Saves a pandas DataFrame back to disk matching its original extension."""
    ext = path.suffix.lower()

    # Vor dem Schreiben Dtypes bereinigen, damit Zahlen als echte Zahlen exportiert werden
    df_to_save = _clean_and_convert_dtypes(df)

    if ext in [".xlsx", ".xls"]:
        df_to_save.to_excel(path, index=False)
    elif ext == ".ods":
        df_to_save.to_excel(path, engine="odf", index=False)
    else:
        sep = delimiter if delimiter else ","
        df_to_save.to_csv(path, index=False, sep=sep)


def _validate_path(file_path: str, work_dir: Path) -> Path:
    """Security check: Ensures path resolution and access permissions remain within working context."""
    input_path = Path(file_path)
    download_dir = Path(work_dir)
    path = input_path.resolve() if input_path.is_absolute() else (download_dir / input_path).resolve()

    if not path.is_relative_to(download_dir.resolve()):
        raise PermissionError(f"Access denied: '{path}' is outside the permitted working directory.")
    if not path.exists():
        raise FileNotFoundError(f"File not found at path '{path}'.")
    if (path.stat().st_size / (1024 * 1024)) > MAX_FILE_SIZE_MB:
        raise ValueError(f"File '{path.name}' exceeds maximum size limit of {MAX_FILE_SIZE_MB} MB.")

    return path


def _resolve_column_name(df: pd.DataFrame, column: str | int) -> str | None:
    """Resolves column names whether passed as string titles or 0-based integer indexes."""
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
            "Provides metadata overview, or extracts specific rows and columns if requested."
    )
)
def analyze_tabular_file(
        file_path: Annotated[
            str,
            Field(description="Filename or path relative to the downloads directory.")
        ],
        columns: Annotated[
            list[str] | str | None,
            Field(
                default=None,
                description="Optional list or comma-separated string of column names to select (e.g. ['Name', 'Email'] or 'Name, Email')."
            )
        ] = None,
        rows: Annotated[
            list[int] | str | None,
            Field(
                default=None,
                description="Optional row indices or range to extract (e.g. '0-10', [5, 10, 15], or '1, 2, 3')."
            )
        ] = None,
        delimiter: Annotated[
            str | None,
            Field(default=None,
                  description="Optional custom delimiter (e.g. ',' ';' '\\t' '|'). Auto-detected if omitted.")
        ] = None,
        encoding: Annotated[
            str,
            Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
        ] = "utf-8",
        _work_dir: Annotated[
            Path | None,
            Field(default=Path(), description="Internal context for working directory")
        ] = Path()
) -> str:
    """Reads and analyzes tabular files with optional row/column filtering."""
    try:
        path = _validate_path(file_path, _work_dir)
        df = _load_df(path, encoding=encoding, delimiter=delimiter)

        file_size_mb = path.stat().st_size / (1024 * 1024)
        total_rows, total_cols = df.shape
        all_columns = list(df.columns)

        # 1. Column filtering
        selected_columns = all_columns
        if columns:
            requested_cols = [c.strip() for c in columns.split(",")] if isinstance(columns, str) else [str(c).strip()
                                                                                                       for c in columns]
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

        # Show first 5 rows preview if no row filters were provided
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
            "Compares two tabular files (CSV, TSV, XLS, XLSX, ODS) for exact or similar (fuzzy) matching records "
            "based on specified key columns. Returns summary statistics, preview, and optional Excel export."
    )
)
def compare_tabular_files(
        file_path_1: Annotated[str, Field(description="Path or filename of File A")],
        file_path_2: Annotated[str, Field(description="Path or filename of File B")],
        key_column_1: Annotated[str, Field(description="Column name in File A to compare")],
        key_column_2: Annotated[str, Field(description="Column name in File B to compare")],
        match_mode: Annotated[str, Field(default="exact", description="Comparison mode: 'exact' or 'fuzzy'")] = "exact",
        similarity_threshold: Annotated[
            float, Field(default=0.85, description="Similarity cutoff for fuzzy mode (0.0 to 1.0)")] = 0.85,
        output_filename: Annotated[str | None, Field(default=None,
                                                        description="Optional filename to save full match results as Excel/CSV in DOWNLOAD_DIR")] = None,
        _work_dir: Annotated[
            Path | None,
            Field(default=Path(), description="Internal context for working directory")
        ] = Path()
) -> str:
    """Compares two files for exact or fuzzy entry matches."""
    try:
        path1 = _validate_path(file_path_1, _work_dir)
        path2 = _validate_path(file_path_2, _work_dir)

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
                df1_clean,
                df2_clean,
                on="_key_norm",
                suffixes=("_file1", "_file2")
            ).drop(columns=["_key_norm"])

        # Mode 2: Fuzzy matching
        elif match_mode == "fuzzy":
            s1_list = df1[key_column_1].astype(str).tolist()
            s2_list = df2[key_column_2].astype(str).tolist()

            results = []

            if USE_RAPIDFUZZ:
                # Optimized vectorized extraction using RapidFuzz
                for idx1, val1 in enumerate(s1_list):
                    v1_clean = val1.lower().strip()
                    matches = process.extract(
                        v1_clean,
                        [v.lower().strip() for v in s2_list],
                        scorer=fuzz.ratio,
                        score_cutoff=similarity_threshold * 100
                    )
                    for _, score, idx2 in matches:
                        results.append({
                            "similarity_score": round(score / 100.0, 2),
                            f"{key_column_1}_file1": val1,
                            f"{key_column_2}_file2": s2_list[idx2],
                            "file1_row_index": idx1,
                            "file2_row_index": idx2
                        })
            else:
                for idx1, val1 in enumerate(s1_list):
                    v1_clean = val1.lower().strip()
                    for idx2, val2 in enumerate(s2_list):
                        v2_clean = val2.lower().strip()
                        ratio = SequenceMatcher(None, v1_clean, v2_clean).ratio()

                        if ratio >= similarity_threshold:
                            results.append({
                                "similarity_score": round(ratio, 2),
                                f"{key_column_1}_file1": val1,
                                f"{key_column_2}_file2": val2,
                                "file1_row_index": idx1,
                                "file2_row_index": idx2
                            })

            matches_df = pd.DataFrame(results)
            if not matches_df.empty:
                matches_df = matches_df.sort_values(by="similarity_score", ascending=False)

        else:
            return "Error: Invalid match_mode. Use 'exact' or 'fuzzy'."

        total_matches = len(matches_df)

        # Export output file if requested
        save_msg = ""
        if output_filename and total_matches > 0:
            out_path = _work_dir / output_filename
            _save_df(matches_df, out_path)
            save_msg = f"\n💾 Full results ({total_matches} rows) saved to: '{out_path.name}'"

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
# TOOL 3: UPDATE TABULAR FILE CELL
# =============================================================================

@ollama_tool(
    name="update_tabular_file_cell",
    description=(
            "Updates a specific field in a local tabular file (CSV, TSV, XLS, XLSX, ODS) "
            "by specifying the row index, column name or index, and the new value."
    )
)
def update_tabular_file_cell(
        file_path: Annotated[
            str,
            Field(description="Filename or path relative to the downloads directory.")
        ],
        row_index: Annotated[
            int,
            Field(description="0-based row index to update.")
        ],
        column: Annotated[
            str | int,
            Field(description="Column name (e.g. 'Email') or 0-based column index (e.g. 2) to update.")
        ],
        new_value: Annotated[
            str | int | float | bool | None,
            Field(description="The new value to set for the specified cell.")
        ],
        delimiter: Annotated[
            str | None,
            Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted.")
        ] = None,
        encoding: Annotated[
            str,
            Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
        ] = "utf-8",
        _work_dir: Annotated[
            Path | None,
            Field(default=Path(), description="Internal context for working directory")
        ] = Path()
) -> str:
    """Updates a specific cell in a tabular file safely."""
    try:
        path = _validate_path(file_path, _work_dir)
        df = _load_df(path, encoding=encoding, delimiter=delimiter)

        total_rows, total_cols = df.shape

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

        # 4. Coerce new value if it is a numeric string
        parsed_value = _coerce_value(new_value)

        # 5. Safe type assignment & fallback logic
        try:
            df.at[row_index, target_column] = parsed_value
        except (ValueError, TypeError):
            df[target_column] = df[target_column].astype(object)
            df.at[row_index, target_column] = parsed_value

        # 6. Try converting target column back to numeric if all entries permit
        try:
            df[target_column] = pd.to_numeric(df[target_column])
        except (ValueError, TypeError):
            pass

        # 7. Persist update back to disk
        _save_df(df, path, delimiter=delimiter)

        # 8. Generate context preview around updated row
        start_row = max(0, row_index - 1)
        end_row = min(total_rows, row_index + 2)
        preview_df = df.iloc[start_row:end_row]

        return (
            f"Successfully updated cell in '{path.name}':\n"
            f"• Location: Row {row_index}, Column '{target_column}'\n"
            f"• Old Value: '{old_value}'\n"
            f"• New Value: '{parsed_value}'\n\n"
            f"📋 Surrounding Context:\n"
            f"{preview_df.to_string(index=True)}"
        )

    except Exception as e:
        return f"Error updating file '{file_path}': {e!s}"


# =============================================================================
# TOOL 4: SEARCH TABULAR FILE ROWS
# =============================================================================

@ollama_tool(
    name="search_tabular_file_rows",
    description=(
            "Searches a tabular file (CSV, TSV, XLS, XLSX, ODS) and returns all rows "
            "where a specified column matches a given search value (exact, substring, or fuzzy)."
    )
)
def search_tabular_file_rows(
        file_path: Annotated[
            str,
            Field(description="Filename or path relative to the downloads directory.")
        ],
        column: Annotated[
            str | int,
            Field(description="Column name (e.g. 'Status') or 0-based column index (e.g. 1) to search in.")
        ],
        search_value: Annotated[
            str | int | float | bool,
            Field(description="The value to search for within the specified column.")
        ],
        match_mode: Annotated[
            str,
            Field(default="exact",
                  description="Search mode: 'exact' (case-insensitive full match), 'contains' (substring match), or 'fuzzy'.")
        ] = "exact",
        similarity_threshold: Annotated[
            float,
            Field(default=0.85,
                  description="Cutoff threshold for fuzzy matching (0.0 to 1.0). Only used when match_mode='fuzzy'.")
        ] = 0.85,
        delimiter: Annotated[
            str | None,
            Field(default=None, description="Optional custom delimiter (e.g. ',' ';' '\\t'). Auto-detected if omitted.")
        ] = None,
        encoding: Annotated[
            str,
            Field(default="utf-8", description="Encoding of the file (e.g. 'utf-8', 'latin-1').")
        ] = "utf-8",
        _work_dir: Annotated[
            Path | None,
            Field(default=Path(), description="Internal context for working directory")
        ] = Path()
) -> str:
    """Searches a column for matches and returns corresponding rows."""
    try:
        path = _validate_path(file_path, _work_dir)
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
                # Fast vectorized fuzzy search against column values
                matches = process.extract(
                    search_str,
                    column_series.tolist(),
                    scorer=fuzz.ratio,
                    score_cutoff=similarity_threshold * 100
                )
                matched_indices = [df.index[idx] for _, score, idx in matches]
            else:
                matched_indices = [
                    idx for idx, cell_val in column_series.items()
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

        # Retains original data source row index for subsequent cell updates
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