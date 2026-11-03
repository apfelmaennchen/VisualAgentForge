// Invoice: sender, recipient, items; the totals are computed here.
// Data: see invoice.example.json
#import "_common.typ": *

#let sender = party(data.at("sender", default: none))
#let recipient = party(data.at("recipient", default: none))
#let date = data.at("date", default: short-date(today))
#let due_days = data.at("due_days", default: none)
#let due_date = data.at("due_date", default: if due_days != none { short-date(today + duration(days: int(due_days))) })
// Free lines for the footer (bank, tax number) instead of the sender's fields
#let payment_details = lines(data.at("payment_details", default: none))
#let currency = data.at("currency", default: "EUR")
#let items = data.at("items", default: ())
#let tax_rate = float(data.at("tax_rate", default: 19))
#let logo = data.at("logo", default: none)

#let line_total(item) = float(item.at("quantity", default: 1)) * float(item.at("price", default: 0))
#let net = items.map(line_total).sum(default: 0.0)
#let tax = calc.round(net * tax_rate / 100, digits: 2)
#let gross = net + tax

#show: base
#set page(
  paper: "a4",
  margin: (top: 2cm, bottom: 3.2cm, left: 2.5cm, right: 2cm),
  footer: {
    set text(size: 8pt, fill: muted)
    line(length: 100%, stroke: 0.4pt + muted)
    grid(
      columns: (1fr, 2fr),
      gutter: 1em,
      [
        *#field(sender, "name", default: "")* \
        #lines(field(sender, "address")).join(linebreak())
      ],
      if payment_details != () {
        payment_details.join(linebreak())
      } else {
        grid(
          columns: (1fr, 1fr),
          gutter: 1em,
          [
            #if field(sender, "email") != none [#field(sender, "email") \ ]
            #if field(sender, "phone") != none [#field(sender, "phone") \ ]
            #if field(sender, "tax_id") != none [#label("Steuernr./USt-IdNr.", "Tax ID"): #field(sender, "tax_id")]
          ],
          {
            let bank = field(sender, "bank", default: (:))
            if field(bank, "iban") != none [
              #field(bank, "name", default: "") \
              IBAN: #field(bank, "iban") \
              #if field(bank, "bic") != none [BIC: #field(bank, "bic")]
            ]
          },
        )
      },
    )
  },
)

// Head: sender (or logo) on the right
#grid(
  columns: (1fr, auto),
  [],
  if logo != none { image(logo, height: 1.6cm) } else {
    set align(right)
    text(size: 16pt, weight: "bold", fill: accent, field(sender, "name", default: ""))
  },
)

#v(1.2cm)

// Address window: sender line, recipient; info block on the right
#grid(
  columns: (1fr, 5.5cm),
  gutter: 1cm,
  [
    #text(size: 7.5pt, fill: muted)[
      #field(sender, "name", default: "") · #lines(field(sender, "address")).join(" · ")
    ]
    #v(0.3em)
    *#field(recipient, "name", default: "")* \
    #lines(field(recipient, "address")).join(linebreak())
  ],
  {
    set text(size: 9.5pt)
    table(
      columns: (auto, 1fr),
      stroke: none,
      inset: (x: 0pt, y: 3pt),
      column-gutter: 1em,
      label("Rechnungsnr.", "Invoice no."), [*#data.at("number", default: "")*],
      label("Datum", "Date"), date,
      ..if due_date != none {
        (label("Fällig am", "Due"), due_date)
      },
      ..if field(recipient, "customer_id") != none {
        (label("Kundennr.", "Customer no."), field(recipient, "customer_id"))
      },
    )
  },
)

#v(1.2cm)

#text(size: 16pt, weight: "bold", fill: accent, data.at("title", default: label("Rechnung", "Invoice")))

#v(0.3em)
#md(data.at("intro", default: label(
  "Vielen Dank für Ihren Auftrag. Ich berechne Ihnen folgende Leistungen:",
  "Thank you for your order. I am charging you for the following:",
)))

#v(0.5em)

#table(
  columns: (auto, 1fr, auto, auto, auto),
  align: (right, left, right, right, right),
  stroke: (x, y) => if y == 0 { (bottom: 0.8pt + accent) } else { (bottom: 0.3pt + luma(210)) },
  inset: (x: 5pt, y: 6pt),
  table.header(
    [*#label("Pos.", "No.")*], [*#label("Beschreibung", "Description")*],
    [*#label("Menge", "Qty")*], [*#label("Einzelpreis", "Unit price")*], [*#label("Gesamt", "Amount")*],
  ),
  ..items.enumerate().map(((i, item)) => (
    str(i + 1),
    md(item.at("description", default: "")),
    number(item.at("quantity", default: 1)) + if item.at("unit", default: none) != none { " " + item.at("unit") },
    money(item.at("price", default: 0), currency: currency),
    money(line_total(item), currency: currency),
  )).flatten(),
)

#align(right, table(
  columns: (auto, auto),
  stroke: none,
  align: (left, right),
  inset: (x: 5pt, y: 4pt),
  label("Nettobetrag", "Net amount"), money(net, currency: currency),
  ..if tax_rate > 0 {
    (label("zzgl. " + number(tax_rate) + " % USt.", "VAT " + number(tax_rate) + " %"), money(tax, currency: currency))
  },
  table.hline(stroke: 0.8pt + accent),
  [*#label("Rechnungsbetrag", "Total")*], [*#money(gross, currency: currency)*],
))

#if data.at("tax_note", default: none) != none {
  v(0.3em)
  text(size: 9pt, fill: muted, md(data.at("tax_note")))
}

#v(0.8em)
#md(data.at("payment_terms", default: if due_date != none {
  label(
    "Bitte überweisen Sie den Betrag bis zum " + due_date + " unter Angabe der Rechnungsnummer.",
    "Please transfer the amount by " + due_date + ", quoting the invoice number.",
  )
} else { "" }))

#if data.at("notes", default: none) != none {
  v(0.5em)
  md(data.at("notes"))
}

#v(0.8em)
#md(data.at("closing", default: label("Mit freundlichen Grüßen", "Kind regards")))
#v(0.2em)
#field(sender, "name", default: "")
