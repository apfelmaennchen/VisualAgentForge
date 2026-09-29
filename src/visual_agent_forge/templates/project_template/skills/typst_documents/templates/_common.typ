// Shared by the templates: the data render_typst passes in, labels in
// German and English, money and text helpers. Files starting with "_"
// are not listed as templates.

#let data = json(bytes(sys.inputs.at("data", default: "{}")))
#let lang = data.at("lang", default: "en")

// A value or a default: data fields are optional unless a template says so
#let field(d, key, default: none) = if d == none { default } else { d.at(key, default: default) }

// Text from the data may use Typst markup (*bold*, _italic_, lists)
#let md(text) = if text == none { [] } else { eval(str(text), mode: "markup") }

// Address lines: a list, or one string with line breaks
#let lines(value) = {
  if value == none { () } else if type(value) == array { value } else { str(value).split("\n") }
}

#let label(de, en) = if lang == "de" { de } else { en }

// 1234.5 -> "1.234,50 EUR" (de) / "1,234.50 EUR" (en), rounded to cents
#let money(value, currency: "EUR") = {
  let cents = int(calc.round(float(value) * 100))
  let sign = if cents < 0 { "-" } else { "" }
  cents = calc.abs(cents)
  let whole = str(calc.quo(cents, 100))
  let frac = str(calc.rem(cents, 100))
  if frac.len() < 2 { frac = "0" + frac }
  let groups = ()
  while whole.len() > 3 {
    groups.insert(0, whole.slice(whole.len() - 3))
    whole = whole.slice(0, whole.len() - 3)
  }
  groups.insert(0, whole)
  let (sep, dec) = if lang == "de" { (".", ",") } else { (",", ".") }
  sign + groups.join(sep) + dec + frac + " " + currency
}

// 2 -> "2", 1.5 -> "1,5" (de)
#let number(value) = {
  let text = str(calc.round(float(value), digits: 2))
  if text.ends-with(".0") { text = text.slice(0, text.len() - 2) }
  if lang == "de" { text.replace(".", ",") } else { text }
}

// Dates: today's by default, written the way the language does
#let today = datetime.today()
#let months-de = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
                  "September", "Oktober", "November", "Dezember")
#let long-date(d) = if lang == "de" { str(d.day()) + ". " + months-de.at(d.month() - 1) + " " + str(d.year()) } else { d.display("[month repr:long] [day], [year]") }
#let short-date(d) = if lang == "de" { d.display("[day].[month].[year]") } else { d.display("[year]-[month]-[day]") }

// The first value of a record under one of these column names (any case)
#let pick(record, names) = {
  for (key, value) in record {
    if lower(str(key)) in names and value != none and str(value) != "" { return str(value) }
  }
  none
}

// A sender or recipient: text lines (name first, then the address), a dict
// with name and address, or a record from a table (a CRM export) with
// columns like name/company/street/zip/city, also in German
#let party(value) = {
  if value == none { return (name: "", address: ()) }
  if type(value) == str {
    let rows = value.split("\n").map(l => l.trim()).filter(l => l != "")
    return (name: rows.at(0, default: ""), address: rows.slice(calc.min(1, rows.len())))
  }
  let zip-names = ("zip", "plz", "postleitzahl", "postcode", "postal code")
  let city-names = ("city", "ort", "stadt", "town")
  if "address" in value and (type(value.address) == array or (pick(value, zip-names) == none and pick(value, city-names) == none)) {
    // Already name + address lines (e.g. the examples)
    return value + (name: value.at("name", default: ""), address: lines(value.address))
  }
  let name = pick(value, ("name", "kontakt", "ansprechpartner", "contact", "full name"))
  let company = pick(value, ("company", "firma", "unternehmen", "organisation", "organization"))
  let street = pick(value, ("street", "straße", "strasse", "adresse", "address"))
  let zip = pick(value, zip-names)
  let city = pick(value, city-names)
  let address = ()
  if name != none and company != none { address.push(company) }
  if street != none { address.push(street) }
  let parts = (zip, city).filter(x => x != none)
  let place = if parts.len() > 0 { parts.join(" ") } else { "" }
  if place != "" { address.push(place) }
  (name: if name != none { name } else if company != none { company } else { "" }, address: address,
   email: pick(value, ("email", "e-mail", "mail")))
}

#let accent = rgb(data.at("accent", default: "#1f4e79"))
#let muted = rgb("#666666")

#let base(body) = {
  set document(title: data.at("title", default: none))
  set text(font: ("Libertinus Serif", "New Computer Modern"), size: 10.5pt, lang: lang)
  set par(justify: false, leading: 0.6em)
  body
}
