---
name: "Transaction Log Parser"
output_format: "csv"
input_variables:
  - "raw_logs"
output_schema:
  headers: ["timestamp", "user_id", "action", "amount_usd"]
  types:
    timestamp: "ISO-8601"
    user_id: "integer"
    action: "enum(LOGIN, PURCHASE, LOGOUT)"
    amount_usd: "float"
---

Parse the following logs into CSV format adhering strictly to the header schema.

<logs>
{{ raw_logs }}
</logs>