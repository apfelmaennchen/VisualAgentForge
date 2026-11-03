// Business letter (DIN 5008 style): sender, recipient in the window,
// date, subject, text. Data: see letter.example.json
#import "_common.typ": *

#let sender = party(data.at("sender", default: none))
#let recipient = party(data.at("recipient", default: none))

#show: base
#set page(paper: "a4", margin: (top: 2cm, bottom: 2cm, left: 2.5cm, right: 2cm))
#set par(justify: true)

#align(right, {
  text(size: 13pt, weight: "bold", fill: accent, field(sender, "name", default: ""))
  linebreak()
  set text(size: 9pt, fill: muted)
  lines(field(sender, "address")).join(linebreak())
  for key in ("email", "phone") {
    if field(sender, key) != none { linebreak(); field(sender, key) }
  }
})

#v(0.6cm)
#text(size: 7.5pt, fill: muted)[#field(sender, "name", default: "") · #lines(field(sender, "address")).join(" · ")]
#v(0.2em)
#field(recipient, "name", default: "") \
#lines(field(recipient, "address")).join(linebreak())

#v(1.2cm)
#align(right, {
  let place = data.at("place", default: none)
  if place != none { place + ", " }
  data.at("date", default: long-date(today))
})

#v(0.6cm)
#text(weight: "bold", data.at("subject", default: ""))

#v(0.6cm)
#data.at("salutation", default: label("Sehr geehrte Damen und Herren,", "Dear Sir or Madam,"))

#md(data.at("body", default: ""))

#v(0.4em)
#data.at("closing", default: label("Mit freundlichen Grüßen", "Kind regards"))
#v(1.2cm)
#data.at("signature", default: field(sender, "name", default: ""))

#if data.at("enclosures", default: ()) != () {
  v(0.8cm)
  text(size: 9pt)[*#label("Anlagen", "Enclosures")* \ #data.at("enclosures").join(linebreak())]
}
