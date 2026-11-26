Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.

````markdown
---
name: Zahlungserinnerungen
description: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).
inputs:
  - name: file
    type: file
    label: Rechnungs-CSV
    description: "CSV mit den Spalten invoice, customer, email, amount, due, paid"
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
    inputs: {}
  - id: pick
    type: script
    execution_mode: python
    script: overdue_customers
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |
      {% if steps.pick.count == 0 %}
      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.
      {% else %}
      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:

      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}
      {% endfor %}
      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.
      {% endif %}
    form:
      - name: decision
        type: buttons
        options: [entwerfen, abbrechen]
  - id: route
    type: condition
    condition: "steps.pick.count > 0 and steps.review.decision == 'entwerfen'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.pick.customers }}"
        item_var: kunde
        concurrency: 2
        on_error: collect
        steps:
          - id: write
            type: agent
            agent_id: reminder_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ kunde.customer }}"
              email: "{{ kunde.email }}"
              invoices: "{{ kunde.invoices }}"
              total: "{{ kunde.total }}"
---
# Zahlungserinnerungen

1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.
2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro Kunde zusammen (Rechnungsnummern, Fälligkeitsdaten, Einzel- und Gesamtsummen).
3. **review:** Du siehst die Liste und entscheidest: **entwerfen** oder **abbrechen**.
4. **route → drafts:** Pro Kunde schreibt der Agent genau eine Erinnerung mit all seinen offenen Rechnungen; eine fehlerhafte Erinnerung schlägt nicht den ganzen Durchlauf fehl.

Ergebnis: eine Liste der Entwürfe `{customer, email, subject, body}`. Es wird nichts gesendet.

```python
def overdue_customers(rows, today):
    """Filtert unbezahlte Rechnungen mit Fälligkeit vor heute und fasst sie pro Kunde zusammen."""
    if not isinstance(rows, list):
        raise ValueError(f"rows: Liste mit Zeilen erwartet, bekam {type(rows).__name__}")
    if not isinstance(today, str) or not today:
        raise ValueError(f"today: Datum YYYY-MM-DD erwartet, bekam {today!r}")

    paid_values = ("yes", "true", "1", "ja")
    customers = {}
    order = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"rows: jede Zeile muss ein Objekt sein, bekam {type(row).__name__}")
        if str(row.get("paid", "")).strip().lower() in paid_values:
            continue
        due = str(row.get("due", "")).strip()
        if not due or due >= today:
            continue
        name = str(row.get("customer", "")).strip() or "Unbekannter Kunde"
        if name not in customers:
            customers[name] = {"customer": name, "email": "", "invoices": [], "sum": 0.0, "sum_ok": True}
            order.append(name)
        c = customers[name]
        email = str(row.get("email", "")).strip()
        if email and not c["email"]:
            c["email"] = email
        c["invoices"].append({
            "invoice": str(row.get("invoice", "")).strip(),
            "amount": row.get("amount", ""),
            "due": due,
        })
        try:
            c["sum"] += float(str(row.get("amount", "")).replace(",", ".").replace("€", "").strip())
        except ValueError:
            c["sum_ok"] = False

    result = []
    for name in order:
        c = customers[name]
        c["invoices"].sort(key=lambda inv: inv["due"])
        c["total"] = f"{c['sum']:.2f}" if c["sum_ok"] else ""
        del c["sum"], c["sum_ok"]
        result.append(c)

    grand = 0.0
    for c in result:
        try:
            grand += float(c["total"])
        except ValueError:
            pass
    return {
        "customers": result,
        "count": len(result),
        "grand_total": f"{grand:.2f}" if result else "",
    }
```
````

Die neue Task für den Erinnerungsentwurf:

````markdown
---
name: draft_payment_reminder
description: Entwirft eine freundliche Zahlungserinnerung an einen Kunden mit all seinen offenen Rechnungen (nur Entwurf, wird nicht gesendet).
input_variables:
  - customer
  - email
  - invoices
  - total
output_format: json
output_schema:
  type: object
  properties:
    customer:
      type: string
      description: "Name des Kunden, wie in der Aufgabe"
    email:
      type: string
      description: "E-Mail-Adresse des Kunden, wie in der Aufgabe"
    subject:
      type: string
      description: "Kurze Betreffzeile für die Erinnerung"
    body:
      type: string
      description: "Vollständiger Text der Zahlungserinnerung"
  required: [customer, email, subject, body]
---
Entwirf eine freundliche, höfliche Zahlungserinnerung auf Deutsch an den Kunden {{ customer }} ({{ email }}).

Die offenen Rechnungen dieses Kunden sind:
{{ invoices }}

Die offene Gesamtsumme beträgt {{ total }}.

Anforderungen an den Text:
- Nenne jede offene Rechnung mit Nummer, Fälligkeitsdatum und Betrag.
- Halte den Ton freundlich und verständnisvoll: keine Drohungen, keine Fristen, keine Zinsen oder Mahngebühren.
- Erinnere daran, dass die Zahlung vielleicht schon unterwegs ist, und bitte um eine kurze Rückmeldung, falls etwas nicht stimmt.
- Bleibe unter 150 Wörtern.

Erfinde keine Rechnungen, Beträge oder Daten, die nicht in der Liste stehen. Gib das Ergebnis als JSON mit den Feldern customer, email, subject und body zurück.
````

Der dazugehörige Agent (reine Textarbeit, ohne Tools):

````markdown
---
name: reminder_writer
model: "default"
max_tool_turns: 0
tools: []
options:
  num_ctx: default
  think: false
---
Du schreibst freundliche, professionelle E-Mails auf Deutsch, etwa Zahlungserinnerungen.

Regeln:
- Nimm nur Beträge, Rechnungsnummern und Daten auf, die die Aufgabe angibt; erfinde nichts hinzu.
- Ton: freundlich und verständnisvoll, ohne Drohungen, Fristen, Zinsen oder Mahngebühren.
- Antworte exakt im Format, das die Aufgabe verlangt (z. B. nur das JSON-Objekt), ohne Kommentare.
````