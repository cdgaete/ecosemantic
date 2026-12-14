#import "draw.typ": *

#let cover(data) = {
  if data.logo != none { block(below: 10mm, image(data.logo, width: 28mm)) }
  if data.brand.name != "" { text(font: "Liberation Mono", size: 8pt, fill: quiet)[#data.brand.name] }
  v(10mm)
  text(size: 22pt, weight: "bold", fill: primary(data))[#title-of(data)]
  v(2mm)
  line(length: 100%, stroke: 0.8pt + accent(data))
  v(2mm)
  if data.report.document.description != "" { text(size: 10pt)[#data.report.document.description] }
  v(3mm)
  text(font: "Liberation Mono", size: 8pt, fill: quiet)[#about-of(data)]
  v(20mm)
  cover-drawn(data, size: 9pt, font: "Liberation Mono")
}

#let report(data) = {
  set document(title: title-of(data), date: none)
  set page(
    paper: "a4",
    margin: (x: 20mm, y: 20mm),
    header: running-header(data),
    footer: page-footer(data),
  )
  set figure(gap: 4pt)
  set text(font: "Liberation Sans", size: 9.5pt, lang: "en")
  set par(justify: false, leading: 0.6em)
  show heading.where(level: 1): it => block(above: 12pt, below: 6pt, {
    set text(size: 13pt, weight: "bold", fill: primary(data))
    it.body
    v(2pt)
    line(length: 100%, stroke: 0.8pt + accent(data))
  })
  cover(data)
  pagebreak()
  outline(title: [Contents], depth: 1)
  pagebreak()
  draw-report(data)
}
