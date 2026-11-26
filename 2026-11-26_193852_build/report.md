# vaf bench-build, 2026-11-26T19:38:52+01:00

Linux 7.0.0-43-generic (x86_64), Python 3.12.13; Ollama 0.40.18; Ryzen AI Max 385, 64 GB, Vulkan; reference, current VAF

Each model as vaf_builder builds each request with *Build a flow* (draft, check with a trial on the example inputs, up to two corrections).

| Model | Request | Status | Minutes | Errors per check | Last check | Trial | Steps |
|---|---|---|---|---|---|---|---|
| qwen3.8:27b | sources | completed | 16.7 | 1 → 1 → 1 | ✘ 1 error(s) | ✔ ran | 11 |
| qwen3.8:27b | reminders | completed | 8.4 | 0 | ✔ 0 errors | ✔ ran | 8 |
| qwen3.8:27b | minutes | completed | 13.0 | 0 | ✔ 0 errors | ✔ ran | 17 |

Rounds (seconds · tokens in / out · fullest context):

- qwen3.8:27b / sources: draft 584 s · 15,443 / 13,051 · 43%; correction_1 273 s · 15,625 / 5,150 · 32%; correction_2 139 s · 17,375 / 2,228 · 30%
- qwen3.8:27b / reminders: draft 505 s · 15,215 / 10,495 · 39%
- qwen3.8:27b / minutes: draft 780 s · 15,232 / 16,171 · 48%

Trial lines and files:

- qwen3.8:27b / sources: Trial run with the example inputs: ran for real: websearch × 3, script dedupe_results, scrape_website × 5, script collect_texts; loops on their first 2 items (5 where on_error keeps failures). (qwen3.8_27b_sources.md, qwen3.8_27b_sources_run_record.md)
- qwen3.8:27b / reminders: Trial run with the example inputs: ran for real: analyze_tabular_file, get_current_datetime, script overdue_customers; samples for: review, write × 2. (qwen3.8_27b_reminders.md, qwen3.8_27b_reminders_run_record.md)
- qwen3.8:27b / minutes: Trial run with the example inputs: ran for real: read_file, script chunk_transcript, script join_tasks, script keep_tasks, script format_tasks, script parse_tasks, script group_tasks, script build_overview; samples for: tasks, review. (qwen3.8_27b_minutes.md, qwen3.8_27b_minutes_run_record.md)
