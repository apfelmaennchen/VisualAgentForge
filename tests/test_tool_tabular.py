"""Tabular tools: formats are preserved, shared files are copied on write."""

import pandas as pd
import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library.tabular_file_tool import (
    add_tabular_column,
    analyze_tabular_file,
    append_tabular_rows,
    batch_update_tabular_rows,
    compare_tabular_files,
    parse_rows,
    search_tabular_file_rows,
    update_tabular_file_cell,
)

GERMAN_CSV = "Name;PLZ;Betrag;Notiz\nMüller;01234;1,50;NA\nSchäfer;00815;2,00;\nGroß;10115;3,75;x\n"


@pytest.fixture
def files(workbench):
    own = workbench.root / "s1" / "child"
    (own / "kunden.csv").write_bytes(GERMAN_CSV.encode("cp1252"))
    (workbench.root / "shared.csv").write_text("id,status\n1,open\n2,open\n", encoding="utf-8")
    with pd.ExcelWriter(own / "book.xlsx") as writer:
        pd.DataFrame({"Kunde": ["A", "B"], "Umsatz": [100, 200]}).to_excel(writer, sheet_name="Kunden", index=False)
        pd.DataFrame({"Monat": ["Jan", "Feb"], "Wert": [1.5, 2.5]}).to_excel(writer, sheet_name="2024", index=False)
    knowledge = workbench.project.knowledge_dir
    knowledge.mkdir(parents=True, exist_ok=True)
    (knowledge / "preise.csv").write_text("artikel,preis\nA,10\nB,20\n", encoding="utf-8")
    return workbench


def own(workbench, name):
    return workbench.root / "s1" / "child" / name


@pytest.mark.parametrize(
    "raw, expected",
    [("0-3", [0, 1, 2, 3]), ("5, 1-2", [5, 1, 2]), ([3, 1], [3, 1]), (2, [2]), ("0-99", list(range(10)))],
)
def test_parse_rows(raw, expected):
    assert parse_rows(raw, 10) == expected


def test_german_csv_is_read_and_written_in_its_format(files):
    overview = run_tool(analyze_tabular_file, files.project, file_path="kunden.csv")
    assert not overview.is_error, overview
    assert "Delimiter: ';', encoding: cp1252" in overview and "01234" in overview and "Rows: 3" in overview

    result = run_tool(update_tabular_file_cell, files.project, file_path="kunden.csv", row_index=1, column="betrag", new_value="2,50")
    assert not result.is_error, result
    written = own(files, "kunden.csv").read_bytes().decode("cp1252")
    assert written == GERMAN_CSV.replace("Schäfer;00815;2,00", "Schäfer;00815;2,50")


def test_shared_files_are_copied_on_write(files):
    result = run_tool(update_tabular_file_cell, files.project, file_path="shared.csv", row_index=0, column="status", new_value="done")
    assert "shared file" in result and "workbench/s1/child/shared.csv" in result
    assert (files.root / "shared.csv").read_text() == "id,status\n1,open\n2,open\n"
    assert own(files, "shared.csv").read_text() == "id,status\n1,done\n2,open\n"
    # the session's copy is found first from now on
    again = run_tool(analyze_tabular_file, files.project, file_path="shared.csv", rows="0")
    assert "done" in again

    knowledge = run_tool(add_tabular_column, files.project, file_path="preise.csv", column_name="waehrung", default_value="EUR")
    assert not knowledge.is_error, knowledge
    assert "EUR" not in (files.project.knowledge_dir / "preise.csv").read_text()
    assert own(files, "preise.csv").read_text() == "artikel,preis,waehrung\nA,10,EUR\nB,20,EUR\n"


def test_workbook_keeps_all_sheets(files):
    overview = run_tool(analyze_tabular_file, files.project, file_path="book.xlsx")
    assert "sheets: Kunden, 2024" in overview

    result = run_tool(update_tabular_file_cell, files.project, file_path="book.xlsx", sheet="2024", row_index=0, column="Wert", new_value="9.5")
    assert not result.is_error, result
    sheets = pd.read_excel(own(files, "book.xlsx"), sheet_name=None)
    assert list(sheets) == ["Kunden", "2024"]
    assert sheets["Kunden"]["Umsatz"].tolist() == [100, 200]
    assert sheets["2024"]["Wert"].tolist() == [9.5, 2.5]  # numeric stays numeric
    assert run_tool(analyze_tabular_file, files.project, file_path="book.xlsx", sheet="Nope").is_error


def test_separator_rows_do_not_shift_row_numbers(files):
    own(files, "md.csv").write_text("a|b\n---|---\n1|x\n2|y\n")
    shown = run_tool(analyze_tabular_file, files.project, file_path="md.csv", rows="0-1")
    assert "0  1  x" in shown.replace("   ", "  ")
    run_tool(update_tabular_file_cell, files.project, file_path="md.csv", row_index=1, column="b", new_value="z")
    assert own(files, "md.csv").read_text() == "a|b\n1|x\n2|z\n"


def test_search_and_columns(files):
    exact = run_tool(search_tabular_file_rows, files.project, file_path="kunden.csv", column="name", search_value="müller")
    assert "1 row(s)" in exact
    contains = run_tool(search_tabular_file_rows, files.project, file_path="kunden.csv", column=1, search_value="08", match_mode="contains")
    assert "Schäfer" in contains and "Müller" not in contains
    fuzzy = run_tool(search_tabular_file_rows, files.project, file_path="kunden.csv", column="Name", search_value="Mueller", match_mode="fuzzy", similarity_threshold=0.7)
    assert "Müller" in fuzzy
    missing = run_tool(search_tabular_file_rows, files.project, file_path="kunden.csv", column="Ort", search_value="x")
    assert missing.is_error and "Columns: Name, PLZ" in missing


def test_line_endings_stay_as_they_were(files):
    # Excel on Windows writes \r\n, most other tools \n: a changed cell keeps either
    (own(files, "excel.csv")).write_bytes(b"a;b\r\n1;2\r\n")
    assert not run_tool(update_tabular_file_cell, files.project, file_path="excel.csv", row_index=0, column="b", new_value="3").is_error
    assert own(files, "excel.csv").read_bytes() == b"a;b\r\n1;3\r\n"
    assert not run_tool(update_tabular_file_cell, files.project, file_path="kunden.csv", row_index=0, column="Notiz", new_value="y").is_error
    assert b"\r" not in own(files, "kunden.csv").read_bytes()


def test_batch_update_and_append(files):
    result = run_tool(
        batch_update_tabular_rows, files.project, file_path="kunden.csv",
        updates=[{"row_index": 0, "Notiz": "vip"}, {"row_index": "2", "PLZ": "10117"}, {"row_index": 9, "Notiz": "x"}, {"Notiz": "no row"}],
    )
    assert "Updated 2 cell(s)" in result and "Skipped (2)" in result
    appended = run_tool(append_tabular_rows, files.project, file_path="kunden.csv", rows=[{"Name": "Neu", "PLZ": "00001", "Ort": "Berlin"}])
    assert "Ignored unknown columns: Ort" in appended
    text = own(files, "kunden.csv").read_bytes().decode("cp1252")
    assert "Müller;01234;1,50;vip" in text and "Groß;10117" in text and text.endswith("Neu;00001;;\n")


def test_compare_exact_fuzzy_and_export(files):
    own(files, "a.csv").write_text("name\nACME GmbH\nBeta AG\n")
    own(files, "b.csv").write_text("firma\nacme gmbh\nBeta A.G.\n")
    exact = run_tool(compare_tabular_files, files.project, file_path_1="a.csv", file_path_2="b.csv", key_column_1="name", key_column_2="firma")
    assert "Matches: 1" in exact
    fuzzy = run_tool(
        compare_tabular_files, files.project, file_path_1="a.csv", file_path_2="b.csv", key_column_1="name",
        key_column_2="firma", match_mode="fuzzy", similarity_threshold=0.8, output_filename="../../matches.xlsx",
    )
    assert "Matches: 2" in fuzzy and "workbench/s1/child/matches.xlsx" in fuzzy
    assert len(pd.read_excel(own(files, "matches.xlsx"))) == 2


def test_path_rules_apply(files):
    for path in files.escapes():
        assert run_tool(analyze_tabular_file, files.project, file_path=path).is_error
    own(files, "report.pdf").write_bytes(b"%PDF")
    assert "Unsupported file type" in run_tool(analyze_tabular_file, files.project, file_path="report.pdf")


def test_non_text_values_in_text_columns(files):
    run_tool(batch_update_tabular_rows, files.project, file_path="kunden.csv", updates=[{"row_index": 0, "PLZ": 99999, "Notiz": True}])
    assert "Müller;99999;1,50;true" in own(files, "kunden.csv").read_bytes().decode("cp1252")


def test_records_for_flows(files):
    """In a flow (_json_output): the rows as data to loop over (row numbers kept, empty cells "")."""
    from visual_agent_forge.backend.forge.tools.tool_executor import ToolResult

    result = run_tool(analyze_tabular_file, files.project, file_path="kunden.csv", json_output=True, rows="0-1")
    assert not result.is_error, result
    data = result.data
    assert data["total_rows"] >= 2 and [r["_row"] for r in data["rows"]] == [0, 1]
    assert set(data["rows"][0]) >= {"_row", "Name", "PLZ"}
    assert isinstance(ToolResult.from_tool_output(data).data, dict)


def test_search_rows_gives_flows_records(files):
    data = run_tool(search_tabular_file_rows, files.project, json_output=True, file_path="kunden.csv",
                    column="Name", search_value="Müller").data
    assert data["matches"] == 1 and data["rows"][0]["Name"] == "Müller" and "_row" in data["rows"][0]


def test_rows_as_a_count_is_an_error_not_an_empty_table(files):
    """gemma4:26b wrote rows: 500 for 'up to 500 rows'; the tool selected row
    500 of a short table and returned no rows, so the flow found nothing."""
    result = run_tool(analyze_tabular_file, files.project, file_path="kunden.csv", rows=500, json_output=True)
    assert result.is_error and "'rows' selects row numbers ('0-20'), it is not a count" in result
    whole = run_tool(analyze_tabular_file, files.project, file_path="kunden.csv", json_output=True).data
    assert whole["rows"] and len(whole["rows"]) == whole["total_rows"]


def test_a_range_past_the_end_stays_empty_for_paging(files):
    page = run_tool(analyze_tabular_file, files.project, file_path="kunden.csv", rows="100-199", json_output=True)
    assert not page.is_error and page.data["rows"] == []


def test_a_flow_never_gets_a_table_cut_short(files):
    """In a chat the model reads on; a flow would go on with the first 100
    rows unseen: more than 100 is an error that says how to read it all."""
    (own(files, "big.csv")).write_text("nr,status\n" + "".join(f"{i},open\n" for i in range(250)), encoding="utf-8")
    whole = run_tool(analyze_tabular_file, files.project, file_path="big.csv", json_output=True)
    assert whole.is_error and "has 250 rows to give, a flow gets at most 100 at once" in whole
    assert "'rows: 0-99', then '100-199'" in whole
    page = run_tool(analyze_tabular_file, files.project, file_path="big.csv", rows="200-299", json_output=True)
    assert not page.is_error and len(page.data["rows"]) == 50
    found = run_tool(search_tabular_file_rows, files.project, json_output=True, file_path="big.csv",
                     column="status", search_value="open")
    assert found.is_error and "250 rows in 'big.csv' match, a flow gets at most 100" in found
    # The chat keeps its preview
    assert "Rows: 250" in run_tool(analyze_tabular_file, files.project, file_path="big.csv")
