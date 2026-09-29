---
name: tabular_file_operations
description: SOP for inspecting, updating, multi-field matching, deduplicating, and orchestrating large-scale updates across CSV, XLSX, and ODS files via batching or sub-agent delegation.
agents:
  - tabular_file_sub_agent
---

# Tabular Data Operations SOP

## Core Rules
1. **Never Guess Row Indices:** Row indices are 0-based. Always inspect or search the file to get exact row numbers before executing updates.
2. **Strict Batch Ceiling (Max 25 Rows):** A single `batch_update_tabular_rows` call MUST NOT exceed 25 rows. To process datasets larger than 25 rows, orchestrate multiple sequential batches or delegate chunks to worker sub-agents.
3. **Audit Trail Mandate:** Before making structural or row-level modifications, ensure an audit tracking column (`llm_status`) exists. Always log a short status note in `llm_status` for every evaluated or modified row.
4. **Defensive Editing (Safety First):** If unsure about a row's data, missing context, or ambiguous requirements, **DO NOT** modify target data fields. Record the reasoning in `llm_status` (e.g., `UNSURE: company vs personal name ambiguous`) and leave original data intact.
5. **Delegation for Large Datasets (> 25 Rows):** When semantic judgment is required across more than 25 rows, slice the dataset into 20-row chunks and spawn isolated worker sub-agents.
6. **Flat Sub-Agent Topology:** Worker sub-agents are execution workers only. They evaluate their assigned slice, run `batch_update_tabular_rows`, and exit. Workers NEVER spawn sub-agents.

---

## Standard Workflows

### Scenario 1: Initializing Audit Trail & Inspecting Data
1. Call `analyze_tabular_file(file_path="filename.csv")` to inspect headers, row counts, and sample data.
2. Check if the `llm_status` tracking column exists in the schema.
3. If missing, call `add_tabular_column(file_path="filename.csv", column_name="llm_status", default_value="Pending")`.

---

### Scenario 2: Direct Single-Batch Processing (<= 25 Rows)
For small datasets or targeted row fixes:
1. Locate target rows using `search_tabular_file_rows` or inspect via `analyze_tabular_file`.
2. Construct a single `batch_update_tabular_rows` payload (maximum 25 row dictionaries).
3. Include updated data fields alongside `llm_status`:

```json
[
  {"row_index": 0, "Vorname": "Erika", "Nachname": "Mustermann", "llm_status": "OK: split name"},
  {"row_index": 1, "llm_status": "UNSURE: company name present, left intact"}
]
```

---

### Scenario 3: Large-Scale Processing via Sub-Agent Delegation (> 25 Rows)
When processing datasets larger than 25 rows that require human-like semantic judgment (e.g., splitting names, categorizing entries):

1. **Calculate Chunks:** Divide the total row count into slices of 20 rows (e.g., Chunk 1: rows 0–19, Chunk 2: rows 20–39).
2. **Ensure Schema Prerequisites:** Add any required target columns (e.g., `Vorname`, `Nachname`, `llm_status`) to the file BEFORE spawning workers.
3. **Spawn Worker Sub-Agent Per Chunk:** Issue a sub-agent execution request for each 20-row chunk using the minimal worker template below.

#### Minimal Sub-Agent Prompt Template (Injected by Master)
```yaml
system_role: "Tabular Batch Worker"
instructions: |
  You are an isolated worker agent processing rows {{start_row}} to {{end_row}} in '{{file_path}}'.
  
  TASK:
  1. Inspect rows {{start_row}} through {{end_row}} using analyze_tabular_file.
  2. For each row, judge the contents of '{{source_column}}'.
  3. Apply logic: {{business_logic_description}}
  4. Execute a single `batch_update_tabular_rows` call containing updates for rows {{start_row}} to {{end_row}}.
  5. Include 'llm_status' for every row in the batch payload.
  
  CONSTRAINTS:
  - Do NOT write long prose explanations per row.
  - Complete all row updates in ONE batch_update_tabular_rows tool call.
  - Do NOT call any sub-agent or delegation tools.
```

---

### Scenario 4: Structural Column Operations
* **Add Column:** `add_tabular_column(file_path=..., column_name="llm_status", default_value="Pending")`
* **Insert Column at Specific Position:** Pass `insert_position=0` to place the new column as the first column in the file.

---

### Scenario 5: Multi-Field & Single-File Deduplication
* **Two-File Comparison:** Delegate matching to `compare_tabular_files(file_path_1=..., file_path_2=..., key_column_1="col_a", key_column_2="col_b", match_mode="fuzzy")`.
* **Single-File Deduplication:** Run `compare_tabular_files` with `file_path_1` and `file_path_2` set to the same file. Ignore self-matches where `file1_row == file2_row`, and record duplicate group IDs using `batch_update_tabular_rows`.