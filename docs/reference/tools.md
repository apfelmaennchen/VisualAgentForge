# Tool reference

**All 62 tools with the description and parameters the model sees.** Generated from the tools' own metadata — do not edit by hand; after changing a tool run `uv run vaf tools --markdown > docs/reference/tools.md` (`tests/test_tool_reference.py` fails while this page is out of date).

How agents get tools, approvals and the safety rules: [concepts/tools.md](../concepts/tools.md). Settings: [configuration](configuration.md#project-settings).

- **Mail:** [`imap_read_emails`](#imap_read_emails), [`imap_set_flags`](#imap_set_flags), [`imap_move_email`](#imap_move_email), [`imap_create_folder`](#imap_create_folder), [`imap_delete_email`](#imap_delete_email), [`imap_list_folders`](#imap_list_folders), [`imap_download_attachments`](#imap_download_attachments), [`smtp_send_email`](#smtp_send_email)
- **Spreadsheets:** [`analyze_tabular_file`](#analyze_tabular_file), [`add_tabular_column`](#add_tabular_column), [`append_tabular_rows`](#append_tabular_rows), [`compare_tabular_files`](#compare_tabular_files), [`update_tabular_file_cell`](#update_tabular_file_cell), [`search_tabular_file_rows`](#search_tabular_file_rows), [`batch_update_tabular_rows`](#batch_update_tabular_rows)
- **Documents and files:** [`download_file`](#download_file), [`analyze_pdf_file`](#analyze_pdf_file), [`read_file`](#read_file), [`write_text_file`](#write_text_file), [`edit_text_file`](#edit_text_file), [`render_typst`](#render_typst), [`markdown_to_pdf`](#markdown_to_pdf), [`apply_text_edits`](#apply_text_edits), [`compare_texts`](#compare_texts), [`split_text`](#split_text), [`merge_texts`](#merge_texts), [`move_file`](#move_file), [`list_files`](#list_files), [`ocr_image_file`](#ocr_image_file)
- **Knowledge:** [`knowledge_list_structure`](#knowledge_list_structure), [`knowledge_list_files`](#knowledge_list_files), [`knowledge_search`](#knowledge_search), [`knowledge_fetch_context_window`](#knowledge_fetch_context_window), [`knowledge_file_outline`](#knowledge_file_outline), [`knowledge_fetch_chunks`](#knowledge_fetch_chunks), [`knowledge_add`](#knowledge_add), [`knowledge_move`](#knowledge_move), [`knowledge_delete`](#knowledge_delete), [`knowledge_metadata`](#knowledge_metadata)
- **Web:** [`websearch`](#websearch), [`scrape_website`](#scrape_website), [`openalex_search`](#openalex_search), [`xray_search_linkedin`](#xray_search_linkedin), [`generic_api_request`](#generic_api_request)
- **Places:** [`geocode_search`](#geocode_search), [`route_planner`](#route_planner)
- **Agent helpers:** [`get_current_datetime`](#get_current_datetime), [`calculator`](#calculator), [`load_skill_profile`](#load_skill_profile), [`load_skill_resource`](#load_skill_resource), [`memory_store_fact`](#memory_store_fact), [`memory_retrieve_fact`](#memory_retrieve_fact), [`memory_list_keys`](#memory_list_keys), [`memory_delete_fact`](#memory_delete_fact), [`session_history_search`](#session_history_search), [`session_history_read`](#session_history_read), [`run_sub_agent`](#run_sub_agent), [`list_flows`](#list_flows), [`start_flow`](#start_flow), [`get_flow_run`](#get_flow_run), [`check_flow_draft`](#check_flow_draft), [`flow_building_blocks`](#flow_building_blocks)

## Mail

### `imap_read_emails`

DEFAULT tool for checking emails. Lists or searches emails in INBOX (or another folder), newest first: ID, date, sender, subject, attachment hint. With include_body=true it also returns the text of each email (shortened). Reading does not mark emails as seen.

**Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** {emails: [{email_id, date, sender, to, subject, has_attachments, body}], matches}; body only with include_body · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `folder` | text |  | `INBOX` | Folder to read, default INBOX |
| `search_criteria` | text |  | `ALL` | IMAP search, e.g. ALL, UNSEEN, FROM "anna@example.com", SUBJECT "invoice", SINCE 01-Sep-2026, UID 1234 |
| `limit` | integer |  | `10` | Maximum number of emails (1-50) |
| `include_body` | true/false |  | `False` | Also return the text of each email |

### `imap_set_flags`

Adds or removes an IMAP flag (\Seen, \Answered, \Flagged, \Draft, \Deleted) on emails (a list of IDs, up to 50). Setting \Deleted needs a person's approval.

**Approval:** when it sets the \Deleted flag · **Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** text: which emails were flagged and which were not found

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `email_ids` | list of text or text | yes |  | One or more email IDs as returned by imap_read_emails, e.g. ["4711", "4712"] |
| `flag` | text | yes |  | The flag to add or remove |
| `action` | text |  | `add` | add or remove |
| `folder` | text |  | `INBOX` | Folder of the email |

### `imap_move_email`

Moves emails (a list of IDs, up to 50) from a source folder to a target folder in one go.

**Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** text: which emails were moved and which were not found

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `email_ids` | list of text or text | yes |  | One or more email IDs as returned by imap_read_emails, e.g. ["4711", "4712"] |
| `target_folder` | text | yes |  | Folder to move the email to |
| `source_folder` | text |  | `INBOX` | Folder the email is in |

### `imap_create_folder`

Creates a new mail folder on the IMAP server.

**Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** text: created, or that it already exists

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `folder_name` | text | yes |  | Name of the new folder |

### `imap_delete_email`

Deletes emails (a list of IDs, up to 50): moves them to the trash folder if the server has one, otherwise marks them as deleted. A person approves each call (one approval for the whole list).

**Approval:** always · **Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** text: which emails were deleted and which were not found

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `email_ids` | list of text or text | yes |  | One or more email IDs as returned by imap_read_emails, e.g. ["4711", "4712"] |
| `folder` | text |  | `INBOX` | Folder the emails are in now (not the trash: they are moved there) |

### `imap_list_folders`

Lists the mail folders on the IMAP server. Only needed for folders other than INBOX or when another tool reports that a folder does not exist.

**Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** {folders: [{name, special}]}, special e.g. 'Trash' or '' · **Read-only:** usable in watch triggers

No parameters.

### `imap_download_attachments`

Saves the attachments of one email into the session's work folder and returns their file names for other tools (e.g. analyze_pdf_file). Existing files are not overwritten.

**Settings:** `IMAP_PASSWORD`, `IMAP_PORT`, `IMAP_SERVER`, `IMAP_USER`, `IMAP_USE_SSL` · **Data in flows:** {files: [file names for other tools], paths: [workbench/... paths], skipped: [...]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `email_id` | text | yes |  | Email ID as returned by imap_read_emails |
| `folder` | text |  | `INBOX` | Folder of the email |

### `smtp_send_email`

Sends an email to one or more recipients, as plain text or HTML, optionally with attachments (file names from the session's work folder or the knowledge folder). A person approves every email before it is sent.

**Approval:** always (in a flow with `to_addresses` and `cc_addresses` written as fixed values: no review step needed) · **Settings:** `SMTP_PASSWORD`, `SMTP_PORT`, `SMTP_SENDER_EMAIL`, `SMTP_SERVER`, `SMTP_USER`, `SMTP_USE_SSL`, `SMTP_USE_TLS` · **Data in flows:** text: a confirmation (to whom, which subject)

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `to_addresses` | list of text | yes |  | Recipients, e.g. ['anna@example.com'] |
| `subject` | text | yes |  | Subject line |
| `body` | text | yes |  | Message text |
| `is_html` | true/false |  | `False` | True if the body is HTML |
| `attachments` | list of text |  |  | File names or paths to attach, e.g. ['offer.pdf'] |
| `cc_addresses` | list of text |  |  | CC recipients |

## Spreadsheets

### `analyze_tabular_file`

Reads a table file (CSV, TSV, XLSX, XLS, ODS) from the work or knowledge folder. Without 'rows'/'columns': overview (size, columns, sheets) and the first rows. With 'rows' (e.g. '0-20') and/or 'columns': those cells (max. 100 rows per call).

**Data in flows:** {rows: [{'_row': n, column: value, ...}], total_rows, file, note}; all rows or those of 'rows', at most 100 (more is an error: read in ranges), empty cells "" · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `columns` | list of text or text |  |  | Columns to show, e.g. ['Name', 'Email'] or 'Name, Email' |
| `rows` | list of integer or integer or text |  |  | Row numbers to show (0-based), e.g. '0-20' or [5, 10]; not a count: without it you get all rows (up to 100) |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

### `add_tabular_column`

Adds a column to a table file, optionally with a value for all rows and at a position (0 = first). Shared files are changed as a copy in the session folder.

**Data in flows:** text: what changed, with the first rows

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `column_name` | text | yes |  | Name of the new column |
| `default_value` | text or integer or number or true/false |  |  | Value for all existing rows |
| `insert_position` | integer |  |  | 0-based position; appended at the end if omitted |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

### `append_tabular_rows`

Appends rows to a table file. 'rows' is a list of dicts mapping column names to values, e.g. [{'Name': 'Alice', 'Email': 'alice@example.com'}]. Unknown column names are reported, not added.

**Data in flows:** text: how many rows were added, with the last rows

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `rows` | list of object | yes |  | Rows as dicts, e.g. [{'Name': 'Alice', 'Email': 'alice@example.com'}] |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

### `compare_tabular_files`

Finds matching records in two table files by a key column, exactly or fuzzy (similar spelling). Optionally saves all matches as a new file in the session folder.

**Data in flows:** text: the rows only in one file and the differences

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path_1` | text | yes |  | File A |
| `file_path_2` | text | yes |  | File B |
| `key_column_1` | text | yes |  | Key column in file A |
| `key_column_2` | text | yes |  | Key column in file B |
| `match_mode` | text |  | `exact` | 'exact' or 'fuzzy' |
| `similarity_threshold` | number |  | `0.85` | Minimum similarity for fuzzy mode (0.0-1.0) |
| `output_filename` | text |  |  | Optional file to save all matches, e.g. 'matches.xlsx' |

### `update_tabular_file_cell`

Changes one cell of a table file (row number from analyze_tabular_file, column name or index). Shared files are changed as a copy in the session folder.

**Data in flows:** text: the old and new value, with the rows around it

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `row_index` | integer | yes |  | 0-based row number |
| `column` | text or integer | yes |  | Column name or 0-based column index |
| `new_value` | text or integer or number or true/false | yes |  | New cell value |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

### `search_tabular_file_rows`

Returns the rows of a table file whose column matches a value: 'exact' (ignoring case), 'contains' or 'fuzzy' (similar spelling).

**Data in flows:** {rows: [{'_row': n, column: value, ...}], matches}; at most 100 matches (more is an error: narrow the search) · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `column` | text or integer | yes |  | Column name or 0-based column index |
| `search_value` | text or integer or number or true/false | yes |  | Value to look for |
| `match_mode` | text |  | `exact` | 'exact', 'contains' or 'fuzzy' |
| `similarity_threshold` | number |  | `0.85` | Minimum similarity for fuzzy mode (0.0-1.0) |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

### `batch_update_tabular_rows`

Changes several cells of a table file in one call. 'updates' is a list of flat dicts with 'row_index' plus column: value pairs, e.g. [{'row_index': 0, 'Status': 'Active', 'Score': 90}, {'row_index': 2, 'Status': 'Pending'}].

**Data in flows:** text: how many cells changed, with the changed rows

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name or path of the table |
| `updates` | list of object | yes |  | List of {'row_index': <0-based row>, '<column>': <value>, ...} |
| `delimiter` | text |  |  | CSV delimiter (',', ';', '\t', '\|'); detected if omitted |
| `encoding` | text |  |  | Text encoding, e.g. 'utf-8' or 'latin-1'; detected if omitted |
| `sheet` | text or integer |  |  | Workbook sheet name or 0-based index; default the first sheet |

## Documents and files

### `download_file`

Downloads a file (CSV, Excel, PDF, JSON, image, ...) from an http(s) URL into the session's work folder and returns the local file name for other tools. Maximum size 15 MB; existing files are not overwritten.

**Settings:** `ALLOW_PRIVATE_HOSTS` · **Data in flows:** {files: [file name], paths: [workbench/... path], size (bytes), content_type}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `url` | text | yes |  | Direct http(s) URL of the file |
| `filename` | text |  |  | Optional file name to save as; by default taken from the server or the URL. |

### `analyze_pdf_file`

Reads a PDF file from the session's work folder or the knowledge folder. Without 'pages' it returns an overview (page count, title, author) and the first pages; with 'pages' it returns those pages (max. 10 per call). Pages come as Markdown: headings as #, tables as Markdown tables.

**Data in flows:** text: the PDF's text, page by page · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name (e.g. 'offer.pdf') or path relative to the work or knowledge folder. |
| `pages` | list of integer or integer or text |  |  | Pages to read, e.g. [8, 9] or '8-10'. |

### `read_file`

Reads a document from the work or knowledge folder as text: Markdown, text, JSON, YAML, XML, SVG, TOML, LaTeX and Typst markup as they are; Word, PowerPoint, Excel, OpenDocument, PDF, CSV, HTML and e-books converted to Markdown, as the knowledge base reads them. In a chat it returns a part per call (a quarter of your context; call again with 'start' for the rest); a longer file starts with its outline (headings with their characters), and 'section' reads one section by its heading. Types: .md, .txt, .pdf, .docx, .odt, .pptx, .odp, .xlsx, .xls, .ods, .csv, .html, .htm, .epub, .json, .yaml, .yml, .typ, .tsv, .xml, .svg, .toml, .tex.

**Data in flows:** text: the whole file as Markdown (from 'start' on, without it all of it); the section under one heading only with section · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | File name (e.g. 'meeting.docx') or path relative to the work or knowledge folder |
| `start` | integer |  | `0` | Character to start at, for the rest of a long file (the last call or the outline says where); with 'section': where to look for its heading, for a heading the file has twice |
| `section` | text |  | `` | A heading of the file, e.g. 'Costs': only its section, with its subsections |

### `write_text_file`

Saves a text file (Markdown, text, JSON, YAML, CSV, XML, SVG, TOML, LaTeX, Typst; no scripts or HTML) in your work folder: a draft, notes, a plan or data to work on over time. The work folder is the chat's or the flow run's own folder in the project's workbench (in a loop of a flow, the pass's folder in it); give a file name only, no folder. The answer names the path; move_file files it into a project folder afterwards. An existing file of that name is only replaced with replace=true (its old version is kept as a dated copy); to change parts of it, use edit_text_file.

**Approval:** when replace makes a file more than 40% shorter · **Data in flows:** {path, characters, replaced, backup}: path relative to the project (workbench/<work folder>/<name>); backup the old version's dated copy when one was replaced, else null

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `name` | text | yes |  | File name with its type, no folder, e.g. 'blueprint.md' |
| `text` | text | yes |  | The whole content |
| `replace` | true/false |  | `False` | True: replace a file of that name |

### `edit_text_file`

Changes a text file (one write_text_file takes, also a Typst document's kept .typ) and saves it: replaces each 'old' passage with its 'new' one and inserts each insertion's 'text' after its 'after' passage (empty 'after': at the end). Quote passages as they are in the file (read it with read_file first); whitespace and quotation marks do not need to match. Every edit needs 'old' and 'new' ('new': '' deletes the passage), every insertion 'text'; one without changes nothing. Says what was not found; the rest stays as it was. A file of the knowledge base is saved as a copy in your work folder.

**Data in flows:** {path, applied, not_found: [{kind: edit|insertion, find, new}], characters}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | The file, e.g. 'blueprint.md' or a path in the work folder |
| `edits` | list of object |  |  | Replacements, e.g. [{'old': 'passage of the file', 'new': 'its replacement'}] |
| `insertions` | list of object |  |  | New passages, e.g. [{'after': 'passage of the file', 'text': 'new paragraph'}] |

### `render_typst`

Renders a document with Typst into the session's work folder: PDF, SVG or PNG (the extension of output_name decides). Either template + data (a template of the skill typst_documents filled from JSON: invoice, cv, letter, chart, ...) or source (Typst markup; it is kept as <name>.typ, change that file and render it as template). Images or data files the document uses go into files. A Markdown file becomes a PDF with markdown_to_pdf.

**Data in flows:** {files: [file names, one per page for SVG/PNG], paths: [workbench/... paths], source}: source the kept .typ file of a source document (null with a template)

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `output_name` | text | yes |  | File name of the result, e.g. 'invoice-2026-017.pdf' (.pdf, .svg or .png) |
| `template` | text |  |  | Template name from the skill typst_documents, e.g. 'invoice', or a .typ file of the work folder |
| `data` | object |  |  | The template's data as a JSON object (see the template's example in the skill) |
| `source` | text |  |  | Typst markup of the whole document, instead of a template |
| `files` | list of text |  |  | Files from the work or knowledge folder the document uses, e.g. ['logo.png']; used by their plain names |

### `markdown_to_pdf`

Makes a PDF of a Markdown file from the work or knowledge folder, word for word and without rewriting it: headings, lists, tables, code, links and the file's images, A4 with page numbers. For a draft, a blueprint, a dossier or a saved flow result; to change the text, edit the Markdown file and make the PDF again.

**Data in flows:** {path, pages}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | The Markdown file, e.g. 'blueprint.md' |
| `output_name` | text |  |  | File name of the PDF; default: the Markdown file's name with .pdf |

### `apply_text_edits`

For flows: builds changes a model suggested into a text, by code, word for word (to change a file, use edit_text_file): replaces each 'old' passage with its 'new' one, and inserts each insertion's 'text' after its 'after' passage (empty 'after': at the end; a passage an edit replaced: after its new wording). Whitespace, line breaks, quotation marks and commas between words do not need to match exactly. Every edit needs 'old' and 'new' ('new': '' deletes), every insertion 'text'; one without changes nothing. Returns the changed text and lists what was not found; the rest of the text stays as it was.

**Data in flows:** {text, applied, not_found: [{kind: edit|insertion, find, new}]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `text` | text | yes |  | The text to change |
| `edits` | list of object |  |  | Replacements, e.g. [{'old': 'exact passage of the text', 'new': 'its replacement'}] |
| `insertions` | list of object |  |  | New passages, e.g. [{'after': 'passage of the text', 'text': 'new sentence'}] |

### `compare_texts`

Compares two versions of a text: the sentences that changed (before and after), the word counts, whether 'after' is longer than max_words, and which passages of 'keep' were in 'before' but are no longer in 'after' word for word, each with the most similar stretch of 'after', how alike it is (0-1) and whether only word endings changed (e.g. the tense). 'after' may be a model's answer: a short lead-in line ending in ':' and code fences are removed first.

**Data in flows:** {text (after, cleaned), words_before, words_after, over_limit, changed: [{before, after}], missing: [passages of keep], missing_details: [{passage, closest, similarity (0-1), only_endings (still there if word endings may differ, e.g. another tense)}]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `before` | text | yes |  | The earlier version |
| `after` | text | yes |  | The new version |
| `keep` | list of text |  |  | Passages that must stay word for word (whitespace and quotation marks aside) |
| `max_words` | integer |  |  | Highest word count allowed for 'after' |

### `split_text`

Splits a text into numbered parts: paragraphs (blank lines), lines or sentences. 'auto' takes paragraphs, or lines when the text has fewer than three paragraphs (text from a PDF). A flow can then work on the parts one by one and put them together with merge_texts.

**Data in flows:** {parts: [{nr, text, words}], by: paragraph|line|sentence, words}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `text` | text | yes |  | The text to split |
| `by` | text |  | `auto` | 'auto' (default), 'paragraph', 'line' or 'sentence' |

### `merge_texts`

Puts parts together into one text, e.g. the answers of a loop that revised a text part by part: 'by' as split_text cut it (paragraphs: a blank line between, lines: a line break, sentences: a space). A model's lead-in line ending in ':' and code fences are removed from each part; an empty part takes its place from 'fallbacks' (e.g. the original, for a part not revised).

**Data in flows:** {text, words, from_fallback: [nr of the parts taken from fallbacks]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `parts` | list | yes |  | The parts in order (text, or empty for none) |
| `fallbacks` | list |  |  | Per part what to take when it is empty, e.g. the originals |
| `by` | text |  | `paragraph` | 'paragraph' (default), 'line' or 'sentence', as split_text gave it |

### `move_file`

Moves (or copies) a file into a folder of the project, e.g. 'ablage/rechnungen/2026'; missing folders are created. The file can come from the work folder or a project folder ('inbox/scan.pdf'). Never overwrites: a name taken gets a number ('scan (2).pdf'), or with on_conflict 'skip' the file stays. Not into or out of agents, tasks, skills, flows, scripts or hidden folders. An empty target_folder is your work folder: to rename a file there (new_name), or to copy a project file into it (keep_source=true).

**Data in flows:** {path (relative to the project), action: moved|copied|skipped, source}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `source` | text | yes |  | The file: a name in the work folder, or a path in the project, e.g. 'inbox/scan.pdf' |
| `target_folder` | text | yes |  | Folder relative to the project folder, e.g. 'ablage/rechnungen' (created if missing); '' for your work folder |
| `new_name` | text |  |  | Optional new file name; without an extension the old one is kept |
| `keep_source` | true/false |  | `False` | Copy instead of move: the source stays |
| `on_conflict` | text |  | `rename` | When the name is taken: 'rename' (default, adds a number), 'skip' or 'error' |

### `list_files`

Lists the folders and files in a folder of the project. folder '.' is the project folder itself, 'ablage' a folder in it; VAF's own folders (agents, flows, .forge …) are left out. Optional: only some files (pattern '*.pdf'), also those in sub-folders (recursive). E.g. to see which filing folders exist before moving a file.

**Data in flows:** {folder, folders: [path], files: [{path, name, size, modified}], truncated} · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `folder` | text |  | `.` | Folder relative to the project folder, e.g. 'ablage' or 'ablage/2026'; '.' for the project folder itself |
| `pattern` | text |  | `*` | Only files matching this, e.g. '*.pdf' |
| `recursive` | true/false |  | `False` | Also the files of sub-folders |

### `ocr_image_file`

Extracts the text from an image file (.png, .jpg, .jpeg, .bmp, .webp) in the session's work folder or the knowledge folder, e.g. screenshots, scanned documents or receipts. Returns only the recognised text, not a description of the picture.

**Data in flows:** text: the text found in the image · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | Image file name (e.g. 'receipt.png') or path relative to the work or knowledge folder. |

## Knowledge

### `knowledge_list_structure`

Lists the folders of the project's knowledge base. Use it before searching to pass a precise 'sub_path' to knowledge_search.

**Data in flows:** text: the folders of the knowledge base · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `max_depth` | integer |  | `2` | Folder depth to show (1-5) |

### `knowledge_list_files`

Lists the files of the project's knowledge base, or of one folder in it, with what is known about each: the URL it was taken from and when, its language, its number of chunks, its first heading (often the title) and its status (indexed, not yet indexed, failed …). For an overview of the sources, a reference list or to pick files to read; to find passages use knowledge_search. Also the sources that could not be loaded, waiting for a file the person uploads, and the bibliographic data a person checked (title, authors, year …), which is more reliable than a reading.

**Data in flows:** {folder, files: [{path, status, source, retrieved_at, language, chunks, first_heading, checked: {title, authors, year, published_in, doi, kind}, attention}], not_loaded: [{url, folder, title, error}]}: path relative to knowledge/; source and retrieved_at null for a file taken from no URL; first_heading null when the text has none; checked: the data a person saved in Knowledge › Files (its fields null or [] when left empty), null when nobody did; attention: why a flow marked the file for a look, else null; not_loaded: placeholders of sources that could not be loaded (no file yet), title null when none was given; both for the folder and its sub-folders · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `folder` | text |  | `` | Folder in knowledge/, e.g. 'papers'; empty for all |

### `knowledge_search`

Searches the project's knowledge base (hybrid: meaning + keywords). Returns matching chunks with chunk_id, file, its source (the URL it was taken from, if any), language, section and a snippet. Read the text around a hit with knowledge_fetch_context_window. Keywords are only found in the language they are written in: when the knowledge base has documents in several languages (the result says which), put the question in each of them into 'alternatives', e.g. query 'EVA duration', alternatives ['Dauer Außeneinsatz Mondoberfläche']. No fitting hit: search again with other words.

**Data in flows:** {hits: [{chunk_id, file, source, language, section, score, text}]}, text is the whole chunk; source: the URL the file was taken from, null for a file that came from none · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | text | yes |  | Question or search terms |
| `alternatives` | list of text |  |  | The same question in the other languages of the documents, or in other words; all are searched and the hits combined |
| `sub_path` | text |  |  | Optional folder to search in, e.g. 'contracts/2026', or one file, e.g. 'contracts/2026/lease.pdf' |
| `limit` | integer |  | `5` | Number of results (1-20) |

### `knowledge_fetch_context_window`

Reads the text around a search hit: the chunk (chunk_id from knowledge_search) with 'before' and 'after' chunks of the same document; 0 and 0 for the chunk alone. To read a whole section or a file part by part: knowledge_file_outline, then knowledge_fetch_chunks.

**Data in flows:** text: the chunks around the hit; pass it on as {{ steps.<id> }} · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `chunk_id` | integer | yes |  | Chunk ID of the hit, from knowledge_search |
| `before` | integer |  | `1` | Chunks before it (0-10) |
| `after` | integer |  | `1` | Chunks after it (0-10) |

### `knowledge_file_outline`

Returns the outline of an indexed knowledge file as JSON: total chunks, its sections (header, first_chunk, last_chunk, chunk_count) and 'windows': reading portions of at most max_chunks chunks (default 50), each to read with one knowledge_fetch_chunks call.

**Data in flows:** {file_path, total_chunks, sections: [{header, first_chunk, last_chunk, chunk_count}], windows: [{title, headers, first_chunk, last_chunk, chunk_count}]}; small sections share a window, one larger than max_chunks comes in parts · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `file_path` | text | yes |  | Relative path of the file in knowledge/, e.g. 'contracts/vendor.pdf' |
| `max_chunks` | integer |  |  | Reading portions of at most this many chunks (1-50, about 260 tokens each; default 50): size them to the context of the agent that reads them, e.g. 18 for 32k |

### `knowledge_fetch_chunks`

Reads a section or a reading window of a knowledge file: from first_chunk to last_chunk as knowledge_file_outline gives them, up to 50 chunks, in order, with their headings. For the text around a search hit use knowledge_fetch_context_window.

**Data in flows:** text: the chunks in order, each section under its heading; pass it on as {{ steps.<id> }} · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `first_chunk` | integer | yes |  | Id of the first chunk to read |
| `last_chunk` | integer | yes |  | Id of the last chunk to read (same file) |

### `knowledge_add`

Takes a source into the project's knowledge base, so later searches find it: a web page (kept as Markdown with its headings; Wikipedia with tables and infobox), a file behind a URL (PDF, DOCX, EPUB, ...) or a file of the work folder (e.g. one attached in the chat). Indexing runs in the background, search finds it a minute later. A page of the same title or a file of the same name from another source stays, the new one gets a free name; a URL taken before is refused (the answer names its file). A URL that cannot be loaded (paywall, 403, no text) can leave a placeholder in its folder, where the person uploads the file by hand; a work file given with its url fills that placeholder.

**Approval:** always · **Data in flows:** {path (in knowledge/), title (of a web page, else null), replaced, beside (a file of that name from another source that stays, else null), indexing}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `source` | text | yes |  | An http(s) URL, or the name or path of a file in the work folder |
| `folder` | text |  |  | Folder in knowledge/, e.g. 'contracts/2026'; default: 'web' for a web page, the top level for a file |
| `url` | text |  |  | With a work file: the URL it was taken from (e.g. downloaded by hand after a placeholder); kept as its source and ends that placeholder |
| `placeholder_if_failed` | true/false |  | `False` | With a URL that cannot be loaded: leave a placeholder in the folder (shown in Knowledge › Files with the URL and the error, where the person uploads the file) and still fail |
| `title` | text |  |  | The title a placeholder shows (with placeholder_if_failed) |

### `knowledge_move`

Moves files of the knowledge base into another folder, e.g. to sort a large folder by subject. Each file keeps its index entries and source URL, nothing is indexed again; the folder is created if missing. A file whose name is taken in the target stays where it is and is named under failed; the others move. Not while an index update runs.

**Approval:** always · **Data in flows:** {folder, moved: [{from, to}], failed: [{path, error}]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `paths` | list of text | yes |  | Files to move, as knowledge_list_files gives them, e.g. ['ontology/owl-primer.pdf'] |
| `folder` | text | yes |  | Target folder in knowledge/, e.g. 'ontology/reasoning'; '' for the top level |

### `knowledge_delete`

Deletes files of the knowledge base with their index entries and source URLs, as the bin in Knowledge › Files does. A file that cannot be deleted is named under failed; the others are deleted. An empty list deletes nothing (a review where nothing was ticked). Not while an index update runs.

**Approval:** always · **Data in flows:** {deleted: [path], failed: [{path, error}]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `paths` | list of text | yes |  | Files to delete, as knowledge_list_files gives them, e.g. ['ontology/a_2406.08223v2.pdf'] |

### `knowledge_metadata`

Keeps what was found about files of the knowledge base, for the person in Knowledge › Files: the bibliographic data read from each (shown with the file and filled into its metadata dialog; data the person saved is never overwritten) and a 'needs attention' mark with its reason. Files under checked (read again and found fine) lose an earlier mark. The files are not changed.

**Data in flows:** {noted: [path], not_found: [path]}

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `found` | object |  |  | File -> {title, authors, year, published_in, doi, kind} as read; missing fields stay empty |
| `attention` | object |  |  | File -> why it needs a look, e.g. {'ontology/a.pdf': 'no title found in the text'} |
| `checked` | list of text |  |  | Files checked and found fine: their earlier mark ends |

## Web

### `websearch`

Searches the public internet (DuckDuckGo) for current or external information: news, facts, companies, documentation. Returns links with title and snippet; read a page with scrape_website. For the project's own documents use knowledge_search.

**Data in flows:** {results: [{title, url, snippet}]} · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | text | yes |  | Search terms |
| `max_results` | integer |  | `4` | Number of results (1-10) |

### `scrape_website`

Reads the main text of a web page (http/https) as Markdown, without menus and ads; a PDF behind the URL is read too. Use it after websearch to read a result in full.

**Settings:** `ALLOW_PRIVATE_HOSTS` · **Data in flows:** text: the page's main text (cut at max_chars, with a note) · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `url` | text | yes |  | Full URL starting with http:// or https:// |
| `max_chars` | integer |  | `4000` | Maximum characters (500-16000) |

### `openalex_search`

Searches OpenAlex, a free catalogue of scholarly papers, in titles and abstracts: research a general web search rarely finds. Put a phrase in quotes ('"career calling"'); English terms find most. Returns title, year, citations, authors, journal, abstract and the links (the PDF first; read it with scrape_website). Open access only unless told otherwise.

**Settings:** `ALLOW_PRIVATE_HOSTS` · **Data in flows:** {total, results: [{title, year, cited_by, authors, journal, type, doi, pdf_url, url, abstract}]}; a field OpenAlex has no value for is null · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | text | yes |  | Words or a "phrase" to find in titles and abstracts |
| `max_results` | integer |  | `10` | Number of works (1-25) |
| `year_from` | integer |  |  | Only works from this year on |
| `open_access_only` | true/false |  | `True` | Only works free to read |
| `reviews_only` | true/false |  | `False` | Only review articles (overviews) |

### `xray_search_linkedin`

Finds public LinkedIn profiles by role, company or industry and location (X-ray search via DuckDuckGo, no login), e.g. for lead generation or finding the right contact person.

**Data in flows:** text: the profiles found, one per line · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `role` | text | yes |  | Job title or role, e.g. 'Geschäftsführer', 'Head of Sales' |
| `industry_or_company` | text |  |  | Industry or company, e.g. 'Maschinenbau', 'Siemens' |
| `location` | text |  |  | City, region or country, e.g. 'Hamburg' |
| `max_results` | integer |  | `5` | Number of profiles (1-20) |

### `generic_api_request`

Sends an HTTP request (GET, POST, PUT, PATCH, DELETE) to a REST API and returns the response (JSON pretty-printed). An API key from the project configuration can be attached by naming its variable; it is only sent to the hosts configured for it. Requests other than GET are approved by a person first.

**Approval:** every method except GET · **Settings:** `<NAME> + <NAME>_HOSTS (API keys)`, `ALLOW_PRIVATE_HOSTS` · **Data in flows:** the response body: JSON is read as data (fields as the API gives them), other bodies as text · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `url` | text | yes |  | Full URL, e.g. 'https://api.example.com/v1/data' |
| `method` | text |  | `GET` | GET, POST, PUT, PATCH or DELETE |
| `api_key_env_var` | text |  |  | Name of the project variable holding the API key, e.g. 'OPENWEATHER_API_KEY' |
| `auth_location` | text |  | `bearer` | Where the key goes: 'bearer' (Authorization: Bearer), 'header' (custom header) or 'query' (URL parameter) |
| `auth_key_name` | text |  | `Authorization` | Header or parameter name for 'header'/'query', e.g. 'X-API-Key' or 'appid' |
| `params` | object |  |  | URL query parameters |
| `headers` | object |  |  | Additional HTTP headers |
| `json_body` | object or list |  |  | JSON body for POST, PUT or PATCH |
| `timeout` | integer |  | `10` | Timeout in seconds (1 to 30) |

## Places

### `geocode_search`

Finds the coordinates (latitude/longitude) and address of a place name, address, landmark or POI via OpenStreetMap. Use it before route_planner.

**Data in flows:** {places: [{name, lat, lon, coords, type}]}, coords as 'lat,lon' for route_planner · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | text | yes |  | Place, e.g. 'Elbphilharmonie Hamburg' or 'Alexanderplatz Berlin' |
| `limit` | integer |  | `3` | Number of matches (1-5) |
| `country_code` | text |  |  | Optional ISO country code(s), e.g. 'de' or 'de,at' |

### `route_planner`

Calculates distance, travel time and route segments between two coordinates ('lat,lon', e.g. '53.5511,9.9937') by car (default), bike or on foot. Use geocode_search first to turn place names into coordinates.

**Data in flows:** {distance_km, duration_min, duration ('1 h 5 min'), mode} · **Read-only:** usable in watch triggers · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `origin_coords` | text | yes |  | Start as 'lat,lon', e.g. '47.7818,9.4797' |
| `destination_coords` | text | yes |  | Destination as 'lat,lon', e.g. '53.5511,9.9937' |
| `mode` | text |  | `driving` | 'driving', 'cycling' or 'walking' |
| `detail_level` | text |  | `overview` | 'summary' (distance/time), 'overview' (main roads), 'detailed' (turn by turn) |

## Agent helpers

### `get_current_datetime`

Returns the current date, time, weekday, calendar week and time zone. Use it first whenever the answer depends on today's date, e.g. before searching for current or recent news, events or information. With the Unix time of now and of today's start, a timestamp in Unix seconds from an API is dated without converting it: at or after today's start is today, and its age is the difference (calculator).

**Data in flows:** {date, time, weekday, weekday_number (1 = Monday), week, year, month, day, time_zone, tomorrow, saturday, sunday, unix, today_start_unix}; dates as YYYY-MM-DD, saturday/sunday the coming weekend, unix the seconds since 1970 now, today_start_unix those of 00:00 today, local time · **Read-only:** usable in watch triggers

No parameters.

### `calculator`

Evaluates a math expression exactly. Use it for every calculation instead of mental arithmetic (percentages, sums, unit conversions, multi-step math).
Rules: one Python-style expression; '.' for decimals (16.5, not 16,5); operators + - * / // % and ** for powers; no units, text or assignments.
Functions: round(x, digits), sqrt, abs, min, max, sum, log, log10, exp, sin, cos, tan, ceil, floor; constants pi, e.
Several results in one call: a list in square brackets, e.g. '[40 * 467.3, 20 * 60.0]' gives 'Results: 18692, 1200' in the list's order.
Examples: '75.4 * 0.70', '220 * (16.5 * 1.40) / 100', 'round(77.3 * 0.85 - 12.1, 2)'

**Data in flows:** text: 'Result: <number>', for a list of expressions 'Results: <number>, <number>, …' in its order · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `expression` | text | yes |  | The expression, e.g. 'round(19.99 * 1.19, 2)' |

### `load_skill_profile`

Loads the instructions of one of your skills (see 'Available skills') and lists its files.

**Flows:** not in a tool step. Skills are instructions for a model: use an agent step whose agent has the skill.

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `skill_name` | text | yes |  | Skill name as listed under 'Available skills' |

### `load_skill_resource`

Reads one file of a skill (template, reference, schema, example) as listed by load_skill_profile. A long Markdown file comes as its outline (headings with their size): then load the section that answers.

**Flows:** not in a tool step. Skills are instructions for a model: use an agent step whose agent has the skill.

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `skill_name` | text | yes |  | Skill name, e.g. 'tabular_file_operations' |
| `resource_path` | text | yes |  | Path inside the skill folder, e.g. 'templates/report.json' |
| `section` | text |  |  | A heading of the file, as its outline lists it: only that section, with its sub-sections |

### `memory_store_fact`

Remembers a fact under a short key; overwrites the old value. Private by default: only you read it, in this conversation (notes for the task at hand); it goes with the conversation. is_private=false keeps it for the project, known to all agents in every later conversation: facts about the user (name, place, language) and rules for how to work (key 'rule_…', one short sentence). Never store passwords or other secrets.

**Approval:** when outside content is in the conversation (a file, page, mail ... read) · **Data in flows:** text: a confirmation

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `key` | text | yes |  | Short descriptive key, e.g. 'customer_name' |
| `value` | text | yes |  | The information to remember |
| `is_private` | true/false |  | `True` | False: kept for the project, shared with all agents; default private (only you, this conversation) |

### `memory_retrieve_fact`

Reads remembered facts by their keys (your private value first, then the shared one): one key, or several at once, e.g. ["user_name", "user_interests"]. Pick the keys that matter from memory_list_keys.

**Data in flows:** the stored value: JSON is read as data, otherwise text · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `key` | list of text or text | yes |  | Key of the fact, or a list of up to 20 keys |

### `memory_list_keys`

Lists the facts you can read (the shared ones and your private ones of this conversation): each key with its value when that is short (up to 200 characters); read longer ones with memory_retrieve_fact.

**Data in flows:** text: the stored keys, each with its value when that is short · **Read-only:** usable in watch triggers

No parameters.

### `memory_delete_fact`

Forgets a remembered fact, e.g. when the user asks you to forget something.

**Data in flows:** text: a confirmation

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `key` | text | yes |  | Key of the fact to forget |

### `session_history_search`

Searches the earlier turns of this conversation, also those no longer in your context: by words ('query'), turn numbers ('first_turn', 'last_turn') or date ('since', 'until': 'today', 'yesterday', '2026-09-24'). Without a query it lists the turns of that range, the newest last; without anything the last 'limit' turns. Each turn comes compressed: the request, the tools used, the answer, shortened. Read one in full with session_history_read.

**Flows:** A flow has its earlier results as `steps.<id>`; the history adds the turns before the run. · **Data in flows:** text: the matching turns, one line each · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | text |  | `` | Words to find, e.g. 'Miller offer price' |
| `first_turn` | integer |  |  | From this turn number on |
| `last_turn` | integer |  |  | Up to this turn number |
| `since` | text |  |  | From this date/time on |
| `until` | text |  |  | Up to this date/time (a date: that whole day) |
| `limit` | integer |  | `5` | Turns to return (1-20) |

### `session_history_read`

Reads an earlier turn of this conversation in full: the request, every tool call with its result and the whole answer. 'before'/'after' add the neighbouring turns.

**Flows:** A flow has its earlier results as `steps.<id>`; the history adds the turns before the run. · **Data in flows:** text: the turns, with their messages · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `turn` | integer | yes |  | Turn number, from session_history_search |
| `before` | integer |  | `0` | Turns before it (0-3) |
| `after` | integer |  | `0` | Turns after it (0-3) |

### `run_sub_agent`

Runs a specialised agent on one self-contained task and returns its answer; only agents one of your skills names (load that skill first: it says when and how). The sub-agent does not see your conversation: put everything it needs into the prompt, and pass images as file names.

**Flows:** not in a tool step. Use an agent step: it runs the agent with its own task and shows it in the run. · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `prompt` | text | yes |  | Complete, precise task for the sub-agent (a local LLM): include all details, what to look at and the structure of the answer you need. |
| `agent` | text | yes |  | Agent to run, as a skill of yours names it, e.g. 'vaf_image_analyzer' |
| `images` | list of text |  |  | Optional image file names from the work or knowledge folder, or base64 data. |

### `list_flows`

Lists the flows of this project: id, name, what each does, and its inputs (type, required or optional with default, choices). Call it before start_flow.

**Flows:** not in a tool step. A flow runs another flow with a 'flow' step (a sub-flow).

No parameters.

### `start_flow`

Starts a flow of this project in the background (the user approves the start). 'inputs' fill its start form, e.g. {"recipient": "...", "items": "..."}; leave out optional inputs you do not know. Returns the execution_id at once: reviews of the flow happen in the Flows view, and when the run stops you get a system note in this chat.

**Approval:** always · **Flows:** not in a tool step. A flow runs another flow with a 'flow' step (a sub-flow).

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `flow_id` | text | yes |  | The flow's id from list_flows, e.g. 'write_invoice' |
| `inputs` | object |  |  | Values for the flow's inputs, by input name |

### `get_flow_run`

The state of a flow run started with start_flow: running, waiting for the user's review, failed, or completed with its result (shortened) and the documents it made. To discuss a result, read it whole: 'start' pages through the result, 'step' reads one step's result (the report lists the step ids), e.g. the sources a dossier was written from, and 'find' reads only the parts holding a text (the section under its heading), e.g. one source's summary by its file name; a text not in the result (or the step) is looked up in every step: the answer reads it from the smallest step holding it and names the others. 'save_as' saves the whole result (or the step's) as a file in your work folder, without reading it: to keep, read by section (read_file), change or add to the knowledge base.

**Flows:** not in a tool step. A flow runs another flow with a 'flow' step (a sub-flow). · **Outside content:** the model reads the result framed as data

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `execution_id` | text | yes |  | The execution_id start_flow returned |
| `step` | text |  |  | A step id (or path such as 'summarize[2].one') whose result to read |
| `start` | integer |  | `0` | Read from this character on (the report says where to go on) |
| `find` | text |  |  | Only the parts holding this text, e.g. a file name or a heading |
| `save_as` | text |  |  | A file name, e.g. 'book_summary.md': saves the result (or the step's) whole in your work folder instead of showing it |

### `check_flow_draft`

Checks a flow file you drafted, as the Flows editor would, before you give it to the user: YAML and schema errors, unknown agents, tasks, tools and arguments (with the closest known name), unmapped task variables, references to steps that are not available. Pass the complete file (or your whole answer with the flow and its new task and agent in code blocks). Fix the errors by changing only the places they name, and check again; warnings are hints.

**Data in flows:** {errors, warnings, report, answer, flow, task_files, agent_files, outline}: answer is the text checked, flow the flow file found in it, task_files and agent_files the new files it brings, outline its steps as lines (what runs on a model, loops, reviews) · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `flow_text` | text | yes |  | The complete flow file, or a whole answer with the flow (and a new task) in code blocks |
| `task_text` | text |  | `` | The complete new task file your answer brings along (frontmatter and prompt), if any |
| `new_tasks` | text |  | `` | Ids of further new tasks your answer brings, comma-separated; they count as existing |
| `example_inputs` | text or object |  |  | Values for the flow's inputs as 'name: value' lines: a flow without errors then runs on them as a trial (reading tools and its Python scripts; agents, sending and reviews as samples), and what fails there counts as an error |
| `current_flow` | text |  |  | The flow file the answer changes, if it changes one: an answer that only changes a task or an agent of it is checked with this flow as it is |
| `previous_answer` | text |  | `` | In a correction round, the whole answer of the round before: an answer with only the changed files is checked with that round's flow and its other files |

### `flow_building_blocks`

What a flow of this project can use, before you write one: its agents, its tasks with their variables and answer fields, its flows with their inputs, and every tool for a tool step with its arguments (* = required) and the fields of its data. Use only these names. With current_flow, also the complete files of the project's agents and tasks that flow uses, to change them.

**Data in flows:** text: the project's agents, tasks, flows and tools, for a flow draft · **Read-only:** usable in watch triggers

| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `current_flow` | text |  |  | A flow's complete file that is to be changed: its agents' and tasks' files come along |
