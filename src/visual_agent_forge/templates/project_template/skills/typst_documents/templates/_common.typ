// Shared by the templates: the data render_typst passes in, labels in
// German and English, money and text helpers. Files starting with "_"
// are not listed as templates.

#let data = json(bytes(sys.inputs.at("data", default: "{}")))
#let lang = data.at("lang", default: "de")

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

#let accent = rgb(data.at("accent", default: "#1f4e79"))
#let muted = rgb("#666666")

#let base(body) = {
  set document(title: data.at("title", default: none))
  set text(font: ("Libertinus Serif", "New Computer Modern"), size: 10.5pt, lang: lang)
  set par(justify: false, leading: 0.6em)
  body
}
