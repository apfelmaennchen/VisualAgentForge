# vaf bench-build, 2026-11-26T20:43:06+01:00

Linux 7.0.0-43-generic (x86_64), Python 3.12.13; Ollama 0.40.18; Ryzen AI Max 385, 64 GB, Vulkan; think=low, Unsloth sampling

Each model as vaf_builder builds each request with *Build a flow* (draft, check with a trial on the example inputs, up to two corrections).

| Model | Request | Status | Minutes | Errors per check | Last check | Trial | Steps |
|---|---|---|---|---|---|---|---|
| inkling-2-mini | sources | completed | 4.0 | 0 | ✔ 0 errors | ✔ ran | 13 |
| inkling-2-mini | reminders | completed | 4.9 | 1 → 0 | ✔ 0 errors | ✔ ran | 10 |
| inkling-2-mini | minutes | completed | 3.7 | 0 | ✔ 0 errors | ✔ ran | 12 |

Rounds (seconds · tokens in / out · fullest context):

- inkling-2-mini / sources: draft 236 s · 17,185 / 4,766 · 33%
- inkling-2-mini / reminders: draft 170 s · 16,927 / 3,180 · 31%; correction_1 121 s · 18,795 / 1,745 · 31%
- inkling-2-mini / minutes: draft 219 s · 16,951 / 4,420 · 33%

Trial lines and files:

- inkling-2-mini / sources: Trial run with the example inputs: ran for real: websearch × 2, script flatten_searches, scrape_website × 5, script merge_hits, script render_table, script useful_urls; samples for: review, add; failed and kept as error entries by the loop's on_error: scrape × 5; loops on their first 2 items (5 where on_error keeps failures). (inkling-2-mini_sources.md, inkling-2-mini_sources_run_record.md)
- inkling-2-mini / reminders: Trial run with the example inputs: ran for real: get_current_datetime, analyze_tabular_file, script group_overdue; samples for: review, draft × 2. (inkling-2-mini_reminders.md, inkling-2-mini_reminders_run_record.md)
- inkling-2-mini / minutes: Trial run with the example inputs: ran for real: read_file, script dedupe, script format_review, script group_by_person, script overview; samples for: split, teil, review, parse, mail. (inkling-2-mini_minutes.md, inkling-2-mini_minutes_run_record.md)
