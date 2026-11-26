# vaf bench-build, 2026-11-26T20:17:05+01:00

Linux 7.0.0-43-generic (x86_64), Python 3.12.13; Ollama 0.40.18; Ryzen AI Max 385, 64 GB, Vulkan; think=medium, Unsloth sampling

Each model as vaf_builder builds each request with *Build a flow* (draft, check with a trial on the example inputs, up to two corrections).

| Model | Request | Status | Minutes | Errors per check | Last check | Trial | Steps |
|---|---|---|---|---|---|---|---|
| inkling-2-mini | sources | completed | 5.9 | 0 | ✔ 0 errors | ✔ ran | 13 |
| inkling-2-mini | reminders | completed | 7.3 | 0 | ✔ 0 errors | ✔ ran | 7 |
| inkling-2-mini | minutes | completed | 12.7 | 1 → 0 | ✔ 0 errors | ✔ ran | 12 |

Rounds (seconds · tokens in / out · fullest context):

- inkling-2-mini / sources: draft 352 s · 17,185 / 7,577 · 38%
- inkling-2-mini / reminders: draft 440 s · 16,927 / 9,970 · 41%
- inkling-2-mini / minutes: draft 458 s · 16,951 / 10,413 · 42%; correction_1 304 s · 20,527 / 6,146 · 41%

Trial lines and files:

- inkling-2-mini / sources: Trial run with the example inputs: ran for real: websearch × 2, script dedupe, scrape_website × 5, script merge_pages, script join_results, script make_table; samples for: review, add_source; failed and kept as error entries by the loop's on_error: page × 5; loops on their first 2 items (5 where on_error keeps failures). (inkling-2-mini_sources.md, inkling-2-mini_sources_run_record.md)
- inkling-2-mini / reminders: Trial run with the example inputs: ran for real: analyze_tabular_file, script filter_group; samples for: review, draft × 2. (inkling-2-mini_reminders.md, inkling-2-mini_reminders_run_record.md)
- inkling-2-mini / minutes: Trial run with the example inputs: ran for real: read_file, script chunk_transcript, script dedupe, script format_review, script group_tasks, script overview; samples for: extrakt, review, parsed, mail. (inkling-2-mini_minutes.md, inkling-2-mini_minutes_run_record.md)
