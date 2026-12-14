#import "draw.typ": *

#let cover(data) = {
  v(10mm)
  if data.logo != none { block(below: 14mm, image(data.logo, width: 34mm)) }
  if data.brand.name != "" { text(size: 10pt, fill: quiet)[#data.brand.name] }
  v(10mm)
  text(size: 27pt, fill: primary(data))[#title-of(data)]
  v(5mm)
  if data.report.document.description != "" {
    text(size: 12pt, fill: quiet)[#data.report.document.description]
  }
  v(28mm)
  if cover-fields(data) != () {
    line(length: 45%, stroke: 0.6pt + accent(data))
    v(3mm)
  }
  cover-drawn(data, size: 11pt)
  v(1fr)
  text(size: 9pt, fill: quiet)[#about-of(data)]
}

#let report(data) = {
  set document(title: title-of(data), date: none)
  set page(
    paper: "a4",
    margin: (x: 22mm, y: 22mm),
    header: running-header(data),
    footer: page-footer(data),
  )
  set figure(gap: 4pt)
  set text(font: "Liberation Serif", size: 11pt, lang: "en")
  set par(justify: true, leading: 0.7em, first-line-indent: (amount: 0em, all: true))
  show heading.where(level: 1): it => block(above: 16pt, below: 8pt, {
    set text(size: 16pt, fill: primary(data))
    it.body
    v(2pt)
    line(length: 100%, stroke: 0.4pt + accent(data))
  })
  cover(data)
  pagebreak()
  outline(title: [Contents], depth: 1)
  pagebreak()
  draw-report(data)
}
