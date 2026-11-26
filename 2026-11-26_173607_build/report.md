# vaf bench-build, 2026-11-26T17:36:07+01:00

Linux 7.0.0-43-generic (x86_64), Python 3.12.13; Ollama 0.40.18; Ryzen AI Max 385, 64 GB, Vulkan; Unsloth sampling, think high (default)

Each model as vaf_builder builds each request with *Build a flow* (draft, check with a trial on the example inputs, up to two corrections).

| Model | Request | Status | Minutes | Errors per check | Last check | Trial | Steps |
|---|---|---|---|---|---|---|---|
| inkling-2-mini | sources | completed | 35.6 | 1 → 1 → 0 | ✔ 0 errors | ✔ ran | 12 |
| inkling-2-mini | reminders | completed | 12.9 | 0 | ✔ 0 errors | ✔ ran | 8 |
| inkling-2-mini | minutes | completed | 73.3 | 1 → 1 → 0 | ✔ 0 errors | ✔ ran | 12 |

Rounds (seconds · tokens in / out · fullest context):

- inkling-2-mini / sources: draft 1001 s · 139,525 / 22,363 · 67%; correction_1 158 s · 19,746 / 2,597 · 34%; correction_2 970 s · 197,446 / 21,631 · 69%
- inkling-2-mini / reminders: draft 771 s · 16,933 / 18,038 · 53%
- inkling-2-mini / minutes: draft 2125 s · 16,957 / 48,579 · 100%; correction_1 1405 s · 17,127 / 32,750 · 76%; correction_2 869 s · 21,718 / 19,610 · 63%

Trial lines and files:

- inkling-2-mini / sources: Trial run with the example inputs: ran for real: websearch × 2, script collect_hits, scrape_website × 5, script filter_sources, script build_rows; samples for: eval × 2, review, add_one; loops on their first 2 items (5 where on_error keeps failures). (inkling-2-mini_sources.md, inkling-2-mini_sources_run_record.md)
- inkling-2-mini / reminders: Trial run with the example inputs: ran for real: analyze_tabular_file, get_current_datetime, script overdue_invoices; samples for: review, draft × 2. (inkling-2-mini_reminders.md, inkling-2-mini_reminders_run_record.md)
- inkling-2-mini / minutes: Trial run with the example inputs: ran for real: read_file, script split_parts, script merge_tasks, script format_list, script parse_list, script group_tasks, script overview; samples for: extract_part, review. (inkling-2-mini_minutes.md, inkling-2-mini_minutes_run_record.md)
