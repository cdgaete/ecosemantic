#import "draw.typ": *

#let cover(data) = {
  if data.logo != none { block(below: 12mm, image(data.logo, width: 32mm)) }
  if data.brand.name != "" { text(size: 9pt, fill: quiet)[#data.brand.name] }
  v(8mm)
  text(size: 26pt, weight: "bold", fill: primary(data))[#title-of(data)]
  v(3mm)
  if data.report.document.description != "" {
    text(size: 12pt)[#data.report.document.description]
  }
  v(4mm)
  text(size: 9pt, fill: quiet)[#about-of(data)]
  v(24mm)
  cover-drawn(data, size: 10pt)
}

#let report(data) = {
  set document(title: title-of(data), date: none)
  set page(
    paper: "a4",
    margin: (x: 25mm, y: 25mm),
    header: running-header(data),
    footer: page-footer(data),
  )
  set figure(gap: 4pt)
  set text(font: "Lato", size: 10pt, lang: "en")
  set par(justify: true, leading: 0.65em)
  show heading.where(level: 1): it => block(above: 14pt, below: 8pt, {
    set text(size: 15pt, weight: "bold", fill: primary(data))
    it.body
    v(1pt)
    line(length: 100%, stroke: 0.6pt + accent(data))
  })
  cover(data)
  pagebreak()
  outline(title: [Contents], depth: 1)
  pagebreak()
  draw-report(data)
}
