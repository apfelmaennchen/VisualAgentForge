Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.

````markdown
---
name: invoice_reminders
description: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: CSV mit den Spalten invoice, customer, email, amount, due, paid
output: draft_if_ok
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: groups
    type: script
    script: filter_group
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: "Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet."
    show: "{{ steps.groups.report_text }}"
    form:
      - name: decision
        type: buttons
        options: [ok, cancel]
  - id: draft_if_ok
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: per_customer
        type: loop
        over: "{{ steps.groups.customers }}"
        item_var: customer
        concurrency: 2
        steps:
          - id: draft
            type: agent
            agent_id: reminder_writer
            task_id: draft_reminder
            inputs:
              customer_name: "{{ customer.name }}"
              customer_email: "{{ customer.email }}"
              invoice_text: "{{ customer.invoice_text }}"
              total: "{{ customer.total_text }}"
---
# Zahlungserinnerungen

1. Liest die CSV (`invoice, customer, email, amount, due, paid`).
2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.
3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.
4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.

```python
def filter_group(rows):
    from datetime import date, datetime

    today = date.today().isoformat()
    groups = {}
    skipped = 0
    for r in rows:
        due = (r.get("due") or "").strip()
        paid = (r.get("paid") or "").strip().lower()
        name = (r.get("customer") or "").strip()
        email = (r.get("email") or "").strip()
        inv = (r.get("invoice") or "").strip()
        amount_s = (r.get("amount") or "").strip().replace(",", ".")
        if paid in ("yes", "y", "true", "1", "paid", "bezahlt"):
            continue
        if not name or not due:
            skipped += 1
            continue
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError:
            skipped += 1
            continue
        if due >= today:
            continue
        try:
            amount = float(amount_s)
        except ValueError:
            skipped += 1
            continue
        if name not in groups:
            groups[name] = {"name": name, "email": email, "invoices": [], "total": 0.0}
        g = groups[name]
        if not g["email"] and email:
            g["email"] = email
        g["invoices"].append({"invoice": inv, "amount": amount_s, "due": due})
        g["total"] += amount
    out = []
    for g in groups.values():
        total_s = f"{g['total']:.2f}".replace(".", ",") + " €"
        lines = []
        for i in g["invoices"]:
            amt = i["amount"].replace(".", ",")
            lines.append(f"{i['invoice']} — {amt} € — fällig {i['due']}")
        invoice_text = "\n".join(lines)
        out.append({
            "name": g["name"],
            "email": g["email"],
            "invoice_text": invoice_text,
            "total_text": total_s,
            "count": len(g["invoices"]),
        })
    report_lines = []
    for g in out:
        report_lines.append(f"**{g['name']}** ({g['email']}) — {g['count']} offene Rechnung(en) — gesamt {g['total_text']}")
        report_lines.append(g["invoice_text"])
    report = "\n\n".join(report_lines) if report_lines else "Keine überfälligen, unbezahlten Rechnungen gefunden."
    if skipped:
        report += f"\n\n({skipped} Zeile(n) übersprungen: fehlendes Fälligkeitsdatum/Kunde oder unlesbarer Betrag.)"
    return {"customers": out, "report_text": report}
```
````

````markdown
---
name: draft_reminder
description: "Drafts one friendly German payment reminder for one customer, from their list of open overdue invoices."
input_variables:
  - customer_name
  - customer_email
  - invoice_text
  - total
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: "Betreff der Erinnerung"
    body:
      type: string
      description: "Freundliche Zahlungserinnerung mit allen offenen Rechnungen und der Gesamtsumme"
  required: [subject, body]
---
Schreibe eine freundliche, höfliche Zahlungserinnerung für den Kunden {{ customer_name }} ({{ customer_email }}).

Offene, überfällige Rechnungen:
{{ invoice_text }}

Gesamtsumme: {{ total }}

Der Text muss:
- Freundlich und höflich sein, keine Drohungen, keine Fristen erfinden
- Jede Rechnung mit Nummer, Betrag und Fälligkeit nennen und die Gesamtsumme aufführen
- Mit einem freundlichen Gruß und einer Unterschrift enden
- Keine Angaben erfinden, die nicht in der Liste stehen

Antworte nur als JSON-Objekt mit den Feldern subject und body.
````

````markdown
---
name: reminder_writer
model: "default"
max_tool_turns: 0
tools: []
skills: []
options:
  num_ctx: default
  think: false
---
Du schreibst kurze, freundliche deutsche Zahlungserinnerungen an Kunden.
Du verwendest ausschließlich die Daten aus dem Auftrag; du erfindest keine Beträge, Fristen oder Namen.
Du schreibst nur den Erinnerungstext (Betreff und Body) als JSON.
````