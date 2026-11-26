The only error is the `output` name: `drafts` is nested inside the condition, so it isn't a top-level step. Removing the `output` line (the run then returns the last step's result).

````markdown
---
name: "zahlungserinnerungen"
description: "Findet überfällige, unbezahlte Rechnungen aus einer CSV, zeigt die Liste zur Prüfung und entwirft nach OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe)."
session_history: false
inputs:
  - name: file
    type: file
    label: "CSV-Datei mit Rechnungen"
    description: "CSV mit Spalten: invoice, customer, email, amount, due, paid"
steps:
  - id: now
    type: tool
    tool: get_current_datetime
    inputs: {}
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: group
    type: script
    script: group_overdue
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.now.date }}"
  - id: review
    type: hitl
    message: |
      **Überfällig und noch nicht bezahlt** (fällig vor {{ steps.now.date }}):

      {{ steps.group.summary }}

      Entwerfen wir freundliche Erinnerungen pro Kunde? (Nur Entwürfe, nichts wird gesendet.)
    form:
      - name: decision
        type: buttons
        options: [ok, stop]
  - id: route
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.group.customers }}"
        item_var: cust
        concurrency: 2
        on_error: collect
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ cust.customer }}"
              email: "{{ cust.email }}"
              invoice_lines: "{{ cust.invoice_lines }}"
    else:
      - id: aborted
        type: script
        script: aborted_result
        execution_mode: python
        inputs: {}
---

# Zahlungserinnerungen

Liest eine CSV (`invoice,customer,email,amount,due,paid`), filtert die überfälligen und nicht bezahlten Rechnungen, zeigt die Liste pro Kunde zur Prüfung und entwirft nach dem OK eine freundliche Zahlungserinnerung pro Kunde (eine gesamt, nicht pro Rechnung). Es wird nichts gesendet – nur Entwürfe.

```python
def group_overdue(rows, today):
    groups = {}
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError(f"Unerwartete Zeile: {r!r}")
        due = str(r.get("due") or "").strip()
        paid = str(r.get("paid") or "").strip().lower()
        if paid in ("yes", "y", "true", "paid", "bezahlt"):
            continue
        if not due or due >= today:
            continue
        try:
            amt = float(str(r.get("amount") or "0").replace(",", "."))
        except ValueError:
            amt = 0.0
        c = str(r.get("customer") or "Unbekannt").strip()
        g = groups.setdefault(c, {"customer": c, "email": str(r.get("email") or "").strip(), "invoices": [], "total": 0.0})
        g["total"] += amt
        g["invoices"].append({"invoice": r.get("invoice"), "amount": r.get("amount"), "due": due})
    summary_lines = []
    customers = []
    for g in groups.values():
        lines = "\n".join(f"- {i['invoice']}: {i['amount']} EUR (faellig {i['due']})" for i in g["invoices"])
        summary_lines.append(f"- {g['customer']} ({len(g['invoices'])} Rechnung(en), gesamt {g['total']:.2f} EUR)")
        customers.append({"customer": g["customer"], "email": g["email"], "total": round(g["total"], 2), "invoice_lines": lines})
    return {"customers": customers, "summary": "\n".join(summary_lines) if summary_lines else "Keine ueberfaelligen, unbezahlten Rechnungen."}

def aborted_result():
    return {"drafts": [], "note": "Abgebrochen: Prüfung nicht bestaetigt."}
```
````

````markdown
---
name: draft_payment_reminder
description: "Entwirft eine freundliche Zahlungserinnerung für einen Kunden mit allen seinen offenen, überfälligen Rechnungen (nur Entwurf, nichts wird gesendet)."
input_variables: [customer, email, invoice_lines]
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: Betreff der Erinnerung
    body:
      type: string
      description: freundlicher Zahlungserinnerungstext mit allen Rechnungen und Gesamtsumme
  required: [subject, body]
---
Schreibe eine freundliche Zahlungserinnerung für den Kunden **{{ customer }}** (E-Mail: {{ email }}). Die offenen, überfälligen Rechnungen im Detail:

{{ invoice_lines }}

Der Text soll:
- freundlich und nicht anklagend klingen,
- alle aufgeführten Rechnungen samt Fälligkeit und Betrag nennen,
- die Gesamtsumme nennen,
- höflich um Zahlung binnen einer angemessenen Frist bitten (z. B. 14 Tage),
- mit Namen und Anschrift des Absenders auskommen (neutral: "Ihr Team"), ohne Signatur-Platzhalter-Unfug.

Verwende nur die genannten Rechnungen und Beträge; erfinde keine Zahlen. Antworte als JSON mit subject und body.
````