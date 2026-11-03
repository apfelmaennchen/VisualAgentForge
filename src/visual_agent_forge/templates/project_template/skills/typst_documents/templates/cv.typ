// CV: a coloured side column (photo, contact, skills, languages) and the
// main column (profile, experience, education). Data: see cv.example.json
#import "_common.typ": *

#let contact = data.at("contact", default: (:))
#let photo = data.at("photo", default: none)

#let side-heading(title) = {
  v(0.9em)
  text(size: 9pt, weight: "bold", fill: white, tracking: 0.08em, upper(title))
  v(-0.5em)
  line(length: 100%, stroke: 0.5pt + white.transparentize(50%))
}

#let main-heading(title) = {
  v(0.8em)
  text(size: 12pt, weight: "bold", fill: accent, upper(title))
  v(-0.6em)
  line(length: 100%, stroke: 0.6pt + accent)
  v(0.2em)
}

#let entry(title, place, period, details) = {
  grid(
    columns: (1fr, auto),
    [*#title* #if place != none [ · #place]],
    text(size: 9pt, fill: muted, period),
  )
  if details != none and details != () {
    v(-0.3em)
    set text(size: 9.5pt)
    if type(details) == array { list(..details.map(md)) } else { md(details) }
  }
  v(0.4em)
}

#let period(item) = {
  let from = item.at("from", default: none)
  let to = item.at("to", default: none)
  if from == none { "" } else if to == none { from + " – " + label("heute", "today") } else { from + " – " + to }
}

#show: base
#set page(paper: "a4", margin: 0pt)
#set text(size: 10pt)

#grid(
  columns: (6.2cm, 1fr),
  // Side column
  block(fill: accent, width: 100%, height: 100%, inset: (x: 0.8cm, top: 1.2cm, bottom: 1cm), {
    set text(fill: white, size: 9pt)
    if photo != none {
      align(center, box(clip: true, radius: 50%, width: 3.6cm, height: 3.6cm, image(photo, width: 3.6cm, height: 3.6cm, fit: "cover")))
      v(0.4em)
    }
    side-heading(label("Kontakt", "Contact"))
    for key in ("email", "phone", "location", "website", "linkedin") {
      let value = contact.at(key, default: none)
      if value != none { block(spacing: 0.5em, value) }
    }
    for group in data.at("skills", default: ()) {
      side-heading(group.at("group", default: label("Kenntnisse", "Skills")))
      for skill in group.at("items", default: ()) { block(spacing: 0.45em, "• " + skill) }
    }
    let languages = data.at("languages", default: ())
    if languages != () {
      side-heading(label("Sprachen", "Languages"))
      for l in languages {
        block(spacing: 0.45em)[*#l.at("name")* #if l.at("level", default: none) != none [— #l.at("level")]]
      }
    }
  }),
  // Main column
  block(inset: (x: 1cm, top: 1.2cm, bottom: 1cm), {
    text(size: 24pt, weight: "bold", fill: accent, data.at("name", default: ""))
    if data.at("headline", default: none) != none {
      v(-0.6em)
      text(size: 12pt, fill: muted, data.at("headline"))
    }
    if data.at("summary", default: none) != none {
      main-heading(label("Profil", "Profile"))
      md(data.at("summary"))
    }
    let experience = data.at("experience", default: ())
    if experience != () {
      main-heading(label("Berufserfahrung", "Experience"))
      for job in experience {
        entry(job.at("role", default: ""), job.at("company", default: none), period(job), job.at("points", default: none))
      }
    }
    let education = data.at("education", default: ())
    if education != () {
      main-heading(label("Ausbildung", "Education"))
      for school in education {
        entry(school.at("degree", default: ""), school.at("school", default: none), period(school), school.at("details", default: none))
      }
    }
    for section in data.at("sections", default: ()) {
      main-heading(section.at("heading", default: ""))
      let items = section.at("items", default: ())
      if type(items) == array { list(..items.map(md)) } else { md(items) }
    }
  }),
)
