// A bar, line or pie chart from numbers, drawn with Typst's own shapes
// (no packages): for a report, a slide or as an SVG/PNG of its own. The
// template computes the shares and angles of a pie, not the model.
// Data: see chart.example.json
#import "_common.typ": *

#let labels = data.at("labels", default: ())
#let series = data.at("series", default: ())
#let kind = data.at("kind", default: "bar")
// Any other kind was drawn as bars and reported as rendered: a model that
// guessed "pie" said it was done with a bar chart (2026-12-29)
#if kind not in ("bar", "line", "pie") { panic("Unknown kind \"" + str(kind) + "\": use \"bar\", \"line\" or \"pie\".") }
#let unit = data.at("unit", default: "")
#let colors = (accent, rgb("#e07b39"), rgb("#4a9d5b"), rgb("#8e5ea2"), rgb("#c94f4f"),
  rgb("#d4a72c"), rgb("#3aa3b5"), rgb("#7a7a7a"))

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
#if unit != "" and kind != "pie" { text(fill: muted, unit); v(0.2em) }

// A pie: one series, its values as shares of the whole. A wrong input is
// an error, not a drawing that hides it (negative shares, a second series)
#let pie() = {
  if series.len() != 1 { panic("A pie chart takes exactly one series, not " + str(series.len()) + ".") }
  let vals = series.at(0).at("values", default: ()).map(float)
  if vals.len() != labels.len() { panic("A pie chart needs one value per label: " + str(vals.len()) + " values, " + str(labels.len()) + " labels.") }
  if vals.any(v => v < 0) { panic("A pie chart cannot show negative values.") }
  let total = vals.sum(default: 0.0)
  if total <= 0 { panic("A pie chart needs values above 0.") }
  let r = 3cm
  grid(columns: (2 * r + 1cm, 1fr), align: horizon,
    box(width: 2 * r, height: 2 * r, {
      let start = -90deg
      for (i, val) in vals.enumerate() {
        let sweep = 360deg * val / total
        // The arc as a polygon with a point at least every 2 degrees
        let steps = calc.max(2, int(calc.ceil(sweep / 2deg)))
        let points = ((r, r),)
        for k in range(steps + 1) {
          let a = start + sweep * k / steps
          points.push((r + r * calc.cos(a), r + r * calc.sin(a)))
        }
        if val > 0 { place(polygon(fill: colors.at(calc.rem(i, colors.len())), stroke: 0.8pt + white, ..points)) }
        start += sweep
      }
    }),
    for (i, l) in labels.enumerate() {
      let val = vals.at(i)
      box(rect(width: 8pt, height: 8pt, fill: colors.at(calc.rem(i, colors.len()))))
      h(0.4em)
      [#l: #number(val)#if unit != "" { " " + unit } (#number(calc.round(val / total * 100, digits: 1)) %)]
      linebreak()
    },
  )
}

#if kind == "pie" { pie() } else [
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

]

#if kind != "pie" and series.len() > 1 {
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
