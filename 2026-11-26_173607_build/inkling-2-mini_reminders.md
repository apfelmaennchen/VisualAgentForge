Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.

Da es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.

```markdown
---
name: Zahlungserinnerungen
description: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: "Spalten: invoice, customer, email, amount, due, paid"
output: route
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: today
    type: tool
    tool: get_current_datetime
  - id: overdue
    type: script
    script: overdue_invoices
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |-
      **Überfällige, unbezahlte Rechnungen**

      {{ steps.overdue.summary }}

      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.
      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).
    form:
      - name: decision
        type: buttons
        options: [freigeben, abbrechen]
  - id: route
    type: condition
    condition: "steps.review.decision == 'freigeben'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.overdue.customers }}"
        item_var: customer
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer_name: "{{ customer.customer }}"
              email: "{{ customer.email }}"
              invoices_text: "{{ customer.invoices_text }}"
              total_text: "{{ customer.total_text }}"
---

# Zahlungserinnerungen

Liest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.

- Der Einstieg verlangt nur die Datei (`file`).
- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.
- Bei „abbrechen“ entsteht nichts.

```python
def overdue_invoices(rows, today):
    from datetime import date
    if not isinstance(rows, list):
        raise ValueError("rows must be a list, got %s" % type(rows).__name__)
    today_d = date.fromisoformat(today)
    groups = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        paid = str(row.get("paid", "")).strip().lower()
        if paid in ("yes", "y", "true", "1", "paid", "ja", "wahr"):
            continue
        due = str(row.get("due", "")).strip()
        try:
            due_d = date.fromisoformat(due)
        except ValueError:
            skipped += 1
            continue
        if due_d >= today_d:
            continue
        amount_raw = str(row.get("amount", "")).strip()
        try:
            amount_num = float(amount_raw.replace(",", "."))
        except ValueError:
            amount_num = 0.0
        cust = str(row.get("customer", "")).strip() or "Unbekannt"
        email = str(row.get("email", "")).strip()
        g = groups.setdefault(cust, {"customer": cust, "email": email, "invoices": [], "total": 0.0})
        if not g["email"] and email:
            g["email"] = email
        g["invoices"].append({"invoice": str(row.get("invoice", "")).strip(), "amount": amount_raw, "due": due})
        g["total"] += amount_num
    customers = []
    for g in groups.values():
        g["invoices"].sort(key=lambda i: i["due"])
        g["invoices_text"] = " | ".join("%s: %s EUR (fällig %s)" % (i["invoice"], i["amount"], i["due"]) for i in g["invoices"])
        g["total_text"] = "%.2f" % g["total"]
        customers.append(g)
    lines = []
    for g in customers:
        lines.append("- **%s** (%s): %d Rechnung(en), Gesamt: %s EUR" % (g["customer"], g["email"] or "keine E-Mail", len(g["invoices"]), g["total_text"]))
        lines.append("  " + g["invoices_text"])
    if skipped:
        lines.append("Achtung: %d Zeile(n) uebersprungen (ungueltige Fälligkeit o.ae.)." % skipped)
    summary = "\n".join(lines) if lines else "Keine überfälligen, unbezahlten Rechnungen gefunden."
    return {"customers": customers, "count": len(customers), "invoice_count": sum(len(g["invoices"]) for g in customers), "skipped": skipped, "summary": summary}
```
```

```markdown
---
name: draft_payment_reminder
description: Entwirft eine freundliche Zahlungserinnerung für genau einen Kunden mit all seinen offenen, überfälligen Rechnungen. Nur Entwurf, nichts wird gesendet.
input_variables: [customer_name, email, invoices_text, total_text]
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: "Betreffzeile der Zahlungserinnerung"
    body:
      type: string
      description: "Freundlicher Brief-Text auf Deutsch mit Kundenname, alle Rechnungen und Gesamtbetrag"
  required: [subject, body]
---
Du schreibst eine freundliche Zahlungserinnerung (nur ein Entwurf, der nicht gesendet wird) für genau einen Kunden.

Kunde: {{ customer_name }}
E-Mail des Kunden: {{ email }}
Gesamtbetrag: {{ total_text }} EUR
Offene Rechnungen (fällig vor heute, nicht bezahlt):
{{ invoices_text }}

Regeln:
- Freundlicher, respektvoller Ton — nicht anklagend, kein Bedrängen
- Nenne jede Rechnung einzeln (Rechnungsnummer, Betrag, Fälligkeit) und den Gesamtbetrag einzeln
- Bitte um Zahlung oder Überweisung; weise auf die Fälligkeit hin
- Anrede "Sehr geehrte Damen und Herren", Schlussformel "Freundliche Grüße"
- Keine Erfindungen: nur nennen, was in den Angaben steht; keine Fristen, keine Leistungen erfinden
- Sprache: Deutsch, 8 bis 12 Sätze
```