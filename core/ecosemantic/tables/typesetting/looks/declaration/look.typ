#import "draw.typ": *

#let margin-of(data) = (x: side-of(data, 22mm), y: ends-of(data, 22mm))
#let body-size = 11pt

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
  let brand = text(size: 10pt, fill: quiet)[#data.brand.name]
  if data.report.opening != none {
    opening-brand(data, brand)
  } else {
    v(10mm)
    if data.logo != none { block(below: 14mm, image(data.logo, width: 34mm)) }
    if data.brand.name != "" { brand }
    v(10mm)
  }
  text(size: 27pt, fill: primary(data))[#title-of(data)]
  v(5mm)
  if data.report.document.description != "" {
    text(size: 12pt, fill: quiet)[#data.report.document.description]
  }
  if data.report.opening != none {
    v(4mm)
    text(size: 9pt, fill: quiet)[#about-of(data)]
    opening-column(data, chart-style(data))
    v(5mm)
  } else {
    v(28mm)
  }
  if cover-fields(data) != () {
    line(length: 45%, stroke: 0.6pt + accent(data))
    v(3mm)
  }
  cover-drawn(data, size: 11pt)
  if data.report.opening == none {
    v(1fr)
    text(size: 9pt, fill: quiet)[#about-of(data)]
  }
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
  set text(font: "Liberation Serif", size: body-size, lang: data.report.document.language)
  set par(justify: true, leading: 0.7em, first-line-indent: (amount: 0em, all: true))
  show heading.where(level: 1): it => block(above: space-of(data, 16pt), below: 8pt, {
    set text(size: 16pt, fill: primary(data))
    it.body
    v(2pt)
    line(length: 100%, stroke: 0.4pt + accent(data))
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
