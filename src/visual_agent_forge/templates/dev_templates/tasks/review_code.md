---
name: Pyrhon Code Review
description: Review the provided python code including ruff check.
input_variables:
  - target_file
  - audit_report
  - code
---
You are performing a security and code quality review on `{{ target_file }}`.

Below is the file content along with the static analysis diagnostics from Ruff:

<code> {{ code }} </code>
<ruff> {{ audit_report }} </ruff>

Please analyze the source code against the reported static analysis findings and suggest improvements.