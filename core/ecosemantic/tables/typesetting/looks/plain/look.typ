#import "draw.typ": *

#let margin-of(data) = (x: side-of(data, 25mm), y: ends-of(data, 25mm))
#let body-size = 10pt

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
  let brand = text(size: 9pt, fill: quiet)[#data.brand.name]
  if data.report.opening != none {
    opening-brand(data, brand)
  } else {
    if data.logo != none { block(below: 12mm, image(data.logo, width: 32mm)) }
    if data.brand.name != "" { brand }
    v(8mm)
  }
  text(size: 26pt, weight: "bold", fill: primary(data))[#title-of(data)]
  v(3mm)
  if data.report.document.description != "" {
    text(size: 12pt)[#data.report.document.description]
  }
  v(4mm)
  text(size: 9pt, fill: quiet)[#about-of(data)]
  if data.report.opening != none {
    opening-column(data, chart-style(data))
    v(5mm)
  } else {
    v(24mm)
  }
  cover-drawn(data, size: 10pt)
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
  set text(font: "Lato", size: body-size, lang: data.report.document.language)
  set par(justify: true, leading: 0.65em)
  show heading.where(level: 1): it => block(above: space-of(data, 14pt), below: 8pt, {
    set text(size: 15pt, weight: "bold", fill: primary(data))
    it.body
    v(1pt)
    line(length: 100%, stroke: 0.6pt + accent(data))
  })
  if data.report.opening == none {
    cover(data)
  } else {
    set par(spacing: 7pt)
    cover(data)
  }
  pagebreak()
  if has-contents(data) {
    outline(title: [#data.report.words.contents], depth: 1)
    pagebreak()
  }
  draw-report(data, chart-style(data))
}
