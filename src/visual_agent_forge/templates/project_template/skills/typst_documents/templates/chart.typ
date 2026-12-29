// A bar or line chart from numbers, drawn with Typst's own shapes (no
// packages): for a report, a slide or as an SVG/PNG of its own.
// Data: see chart.example.json
#import "_common.typ": *

#let labels = data.at("labels", default: ())
#let series = data.at("series", default: ())
#let kind = data.at("kind", default: "bar")
#let unit = data.at("unit", default: "")
#let colors = (accent, rgb("#e07b39"), rgb("#4a9d5b"), rgb("#8e5ea2"), rgb("#c94f4f"))

#let values = series.map(s => s.at("values", default: ()).map(float)).flatten()
#let top = if values == () { 1.0 } else { calc.max(..values, 0.0) }
#let bottom = if values == () { 0.0 } else { calc.min(..values, 0.0) }
// A round step for the grid: 1, 2 or 5 times a power of ten
#let span = if top - bottom == 0 { 1.0 } else { top - bottom }
#let raw-step = span / 5
#let magnitude = calc.pow(10.0, calc.floor(calc.log(raw-step, base: 10)))
#let step = magnitude * (if raw-step / magnitude <= 1 { 1 } else if raw-step / magnitude <= 2 { 2 } else if raw-step / magnitude <= 5 { 5 } else { 10 })
#let top = calc.ceil(top / step) * step
#let bottom = calc.floor(bottom / step) * step

#let width = 13cm
#let height = 6.5cm
#let y(v) = height * (1 - (v - bottom) / (top - bottom))
#let slot = width / calc.max(labels.len(), 1)

#show: base
#set page(width: 16cm, height: auto, margin: 0.8cm)
#set text(size: 9pt)

#text(size: 13pt, weight: "bold", data.at("title", default: ""))
#if data.at("subtitle", default: none) != none { linebreak(); text(fill: muted, data.at("subtitle")) }
#v(0.4em)
// The unit once above the values, not at each: a word ("Einheiten")
// broke every value's line in the narrow column
#if unit != "" { text(fill: muted, unit); v(0.2em) }

#box(width: width + 1.6cm, height: height + 1.2cm, {
  // Grid lines with values
  let v = bottom
  while v <= top + step / 2 {
    place(dx: 1.6cm, dy: y(v), line(length: width, stroke: 0.4pt + luma(220)))
    place(dx: 0cm, dy: y(v) - 0.5em, box(width: 1.4cm, align(right, number(v))))
    v += step
  }
  place(dx: 1.6cm, dy: y(0.0), line(length: width, stroke: 0.7pt + luma(120)))
  // Bars or lines
  for (si, s) in series.enumerate() {
    let color = colors.at(calc.rem(si, colors.len()))
    let vals = s.at("values", default: ()).map(float)
    if kind == "line" {
      for i in range(1, vals.len()) {
        place(line(
          start: (1.6cm + slot * (i - 0.5), y(vals.at(i - 1))),
          end: (1.6cm + slot * (i + 0.5), y(vals.at(i))),
          stroke: 1.5pt + color,
        ))
      }
      for (i, val) in vals.enumerate() {
        place(dx: 1.6cm + slot * (i + 0.5) - 2.5pt, dy: y(val) - 2.5pt, circle(radius: 2.5pt, fill: color))
      }
    } else {
      let bar = slot * 0.7 / calc.max(series.len(), 1)
      for (i, val) in vals.enumerate() {
        let x = 1.6cm + slot * i + slot * 0.15 + bar * si
        let (top-y, h) = if val >= 0 { (y(val), y(0.0) - y(val)) } else { (y(0.0), y(val) - y(0.0)) }
        place(dx: x, dy: top-y, rect(width: bar, height: h, fill: color))
      }
    }
  }
  // Labels under the axis
  for (i, l) in labels.enumerate() {
    place(dx: 1.6cm + slot * i, dy: height + 0.25cm, box(width: slot, align(center, l)))
  }
})

#if series.len() > 1 {
  v(0.2em)
  for (si, s) in series.enumerate() {
    box(rect(width: 8pt, height: 8pt, fill: colors.at(calc.rem(si, colors.len()))))
    h(0.3em)
    s.at("name", default: "")
    h(1em)
  }
}
#if data.at("source", default: none) != none {
  v(0.2em)
  text(size: 8pt, fill: muted, label("Quelle: ", "Source: ") + data.at("source"))
}
