#import "draw.typ": *

#let margin-of(data) = (x: side-of(data, 20mm), y: ends-of(data, 20mm))
#let body-size = 9.5pt

#let base-chart-style = chart-style
#let chart-style(data) = (
  ..(base-chart-style(data)),
  room: paper-of(data).height - 2 * margin-of(data).y,
  body-width: paper-of(data).width - 2 * margin-of(data).x,
  prose-size: prose-size-of(data, body-size),
)

#let cover(data) = {
  if data.report.opening != none { data.brand.primary = data.brand.label }
  draft-box(data)
  let brand = text(font: "Liberation Mono", size: 8pt, fill: quiet)[#data.brand.name]
  if data.report.opening != none {
    opening-brand(data, brand)
  } else {
    if data.logo != none { block(below: 10mm, image(data.logo, width: 28mm)) }
    if data.brand.name != "" { brand }
    v(10mm)
  }
  text(size: 22pt, weight: "bold", fill: primary(data))[#title-of(data)]
  v(2mm)
  line(length: 100%, stroke: 0.8pt + accent(data))
  v(2mm)
  if data.report.document.description != "" { text(size: 10pt)[#data.report.document.description] }
  v(3mm)
  text(font: "Liberation Mono", size: 8pt, fill: quiet)[#about-of(data)]
  if data.report.opening != none {
    opening-column(data, chart-style(data))
    v(5mm)
  } else {
    v(20mm)
  }
  cover-drawn(data, size: 9pt, font: "Liberation Mono")
}

#let report(data) = {
  if data.report.look.settings.primary != none { data.brand.primary = data.brand.label }
  set document(title: title-of(data), date: none)
  set page(
    paper: paper-of(data).name,
    margin: margin-of(data),
    header: running-header(data),
    footer: page-footer(data),
  )
  set figure(gap: 4pt)
  set text(font: "Liberation Sans", size: body-size, lang: data.report.document.language)
  set par(justify: false, leading: 0.6em)
  show heading.where(level: 1): it => block(above: space-of(data, 12pt), below: 6pt, {
    set text(size: 13pt, weight: "bold", fill: primary(data))
    it.body
    v(2pt)
    line(length: 100%, stroke: 0.8pt + accent(data))
  })
  if data.report.opening == none {
    cover(data)
  } else {
    set par(spacing: 7pt)
    with-exponents(cover(data))
  }
  pagebreak()
  if has-contents(data) {
    outline(title: [#data.report.words.contents], depth: 1)
    pagebreak()
  }
  with-exponents(draw-report(data, chart-style(data)))
}
