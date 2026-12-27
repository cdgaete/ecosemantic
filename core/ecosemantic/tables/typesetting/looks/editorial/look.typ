#import "draw.typ": *

#let serif = "Liberation Serif"
#let paper = rgb("#fdfcf7")
#let ink = rgb("#183932")
#let muted = rgb("#496058")
#let rule = rgb("#c8cdc2")
#let tint = rgb("#e9eee5")
#let rust = rgb("#ab421e")
#let margin-of(data) = (x: side-of(data, 35pt), top: 76pt, bottom: 90pt)
#let body-size = 10.5pt

#let chart-style(data) = (
  ink: ink,
  "graph-ink": ink,
  ring: false,
  muted: muted,
  track: rule,
  rule: rule,
  axis: muted,
  bar: ink,
  credit: tiling(
    size: (4pt, 4pt),
    rotate(45deg, line(length: 150%, stroke: 0.5pt + ink)),
  ),
  credit-stroke: 0.5pt + ink,
  separate-stroke: (paint: ink, thickness: 0.5pt, dash: "dashed"),
  separate-fill: faint.lighten(60%),
  interval-band: ink.lighten(75%),
  interval-mark: ink,
  rise: rust,
  fall: ink,
  fall-fill: tiling(
    size: (4pt, 4pt),
    rotate(45deg, line(length: 150%, stroke: 0.5pt + ink)),
  ),
  label-size: 8.5pt,
  figure-size: 8.5pt,
  axis-size: 7.5pt,
  heading-size: 8pt,
  bar-height: 5pt,
  bar-radius: 0pt,
  bar-track-height: 0.5pt,
  bar-track-radius: 0pt,
  interval-height: 6pt,
  radius: 1pt,
  line-weight: 0.5pt,
  mark-weight: 0.8pt,
  grid-weight: 0.4pt,
  gutter: 3mm,
  label-weight: "regular",
  figure-weight: "semibold",
  header-weight: "semibold",
  strong-weight: "bold",
  share-fill: rust,
  bar-min: 0.5pt,
  connector: (paint: ink, thickness: 0.5pt, dash: "dashed"),
  fall-stroke: 0.5pt + ink,
  paper: paper,
  base-fill: tint,
  marker-radius: 2.8pt,
  point-stroke: 0.9pt + rust,
  bin: rgb("#779189"),
  reported-line: (paint: rust, thickness: 0.5pt, dash: "dashed"),
  halo: 1.8pt + paper,
  caption-above: true,
  caption-title-font: serif,
  caption-title-size: 20pt,
  caption-title-fill: ink,
  caption-title-weight: "regular",
  caption-line-size: 8pt,
  caption-line-fill: rust,
  "section-description": quiet,
  "section-description-sticky": false,
  room: paper-of(data).height - margin-of(data).top - margin-of(data).bottom,
  body-width: paper-of(data).width - 2 * margin-of(data).x,
  prose-size: prose-size-of(data, body-size),
)

#let masthead(data) = context {
  let first = here().page() == 1
  let logo = data.logo != none
  block(width: 100%, stroke: (bottom: 1pt + ink), inset: (bottom: 10pt), {
    grid(
      columns: (auto, auto, 1fr),
      column-gutter: 9pt,
      align: (left + horizon, left + horizon, right + horizon),
      if logo {
        image(data.logo, width: if first { 32pt } else { 22pt },
          height: if first { 31pt } else { 21pt }, fit: "contain")
      } else {
        grid(columns: 2, column-gutter: 3pt,
          rect(width: 4.5pt, height: 19pt, fill: primary(data)),
          rect(width: 4.5pt, height: 19pt, fill: accent(data)),
        )
      },
      text(size: if first { 15pt } else { 12pt }, weight: "bold", data.brand.name),
      {
        set text(size: 9pt, fill: muted)
        if first and logo {
          grid(columns: (1fr, auto), column-gutter: 10pt, align: right + horizon,
            about-of(data), rect(width: 19pt, height: 2.6pt, fill: accent(data)))
        } else if first { about-of(data) } else { running-title(data) }
      },
    )
  })
}

#let foot(data) = context {
  set par(spacing: 0pt)
  if here().page() != 1 {
    page-footer(data)
  } else {
    let fields = data.report.document.cover
    let keys = ("client", "author", "version", "date").filter(key => fields.at(key) != "")
    let widths = (client: 1.6fr, author: 3fr, version: 0.9fr, date: 1.25fr)
    block(width: 100%, stroke: (top: 0.8pt + ink), inset: (top: 15pt), {
      grid(
        columns: keys.map(key => widths.at(key)) + (if keys == () { 1fr } else { auto },),
        column-gutter: 10pt,
        align: (..keys.map(key => left), right),
        ..keys.map(key => {
          text(size: 8.5pt, weight: "bold", tracking: 0.95pt, fill: primary(data),
            upper(data.cover_labels.at(key)))
          v(8pt)
          text(size: 10.5pt, weight: "bold", fields.at(key))
        }),
        if data.report.draft == none {
          text(size: 10pt, weight: "bold", fill: primary(data), counter(page).display("01"))
        } else {
          [#metadata("draft") <ecosemantic-draft-mark>]
          text(size: 8pt, fill: muted)[#data.report.words.draft_version #data.report.seq · #counter(page).display("01")]
        },
      )
    })
  }
}

#let result-number(held, photo) = layout(size => {
  let large = if photo { 77.4pt } else { 96.7pt }
  let number = text(font: serif, size: large, tracking: -0.034em, held.printed)
  let unit = if held.unit != none {
    text(size: if photo { 21pt } else { 22.3pt }, weight: "bold", held.unit)
  }
  let space = if photo and unit != none { measure(unit).width + 13pt } else { 0pt }
  let beside = photo and space < size.width / 2
  let available = if beside { size.width - space } else { size.width }
  let factor = calc.min(1, available / measure(number).width)
  if not photo { v(12pt) }
  text(font: serif, size: large * factor, tracking: -0.034em, held.printed)
  if unit != none {
    if beside { h(13pt) } else { v(22pt) }
    unit
  }
})

#let details(data, held, item) = {
  set par(leading: 0.55em)
  text(size: 12.6pt, weight: "bold", held.per)
  headline-quiet-lines(held, 6pt, 11.5pt, muted)
  for fact in held.facts {
    v(12pt)
    text(size: 10.4pt, weight: "bold", fill: primary(data), fact.label)
    v(6pt)
    text(size: 11.5pt, fact.value)
  }
  v(12pt)
  text(size: 11.5pt, weight: "bold", held.case)
  v(6pt)
  text(size: 11.5pt, weight: "bold", held.method)
  if held.state == "partial" {
    v(4pt)
    text(size: 9pt, fill: muted, gap-of(item))
  }
}

#let feature(data, result, photo) = {
  let picture = if photo != none {
    image-of(data, data.report.blocks.at(photo.id), maximum: 66.7mm, side: right)
  }
  if result == none {
    if photo != none { align(right, block(width: 65mm, picture)) }
  } else {
    let held = data.report.blocks.at(result.id)
    let number = result-number(held, photo != none)
    let facts = details(data, held, result)
    let style = chart-style(data)
    let content = {
      if photo == none {
        grid(columns: (47%, 1fr), column-gutter: 18pt,
          block(width: 100%, stroke: (right: 1pt + rule), inset: (right: 12pt, bottom: 15pt), number),
          facts,
        )
      } else {
        grid(columns: (1fr, 65mm), column-gutter: 14pt,
          { number; v(17pt); facts }, picture)
      }
    }
    block(
      width: 100%,
      breakable: overflows-body(content, style.body-width, style.room),
      content,
    )
  }
}

#let model(data, held, drawing, unit) = {
  let style = (
    ..graph-style(data, ink),
    unit: unit, arrow: ink, weight: 1.1pt, fill: tint, band-fill: tint,
    stroke: (top: 1.25pt + ink), dashed: (paint: ink, thickness: 1pt, dash: "dashed"),
    band-label: 13.8pt, band-figure: 16.4pt,
    band-stroke: (top: 1.5pt + ink), band-weight: "bold",
    inset: 12pt, padding: 10pt, gutter: 3pt,
    spaced: true,
  )
  block(width: 100%, breakable: drawing == none, stroke: (top: 1pt + ink), inset: (top: 15pt), {
    graph-heading(
      text(font: serif, size: 23pt, held.title),
      text(size: 10pt, weight: "bold", fill: primary(data), held.counts),
    )
    v(19pt)
    if drawing == none {
      graph-list(data, held)
    } else {
      layout(space => {
        let sizes = box-sizes(held, drawing, space.width, style)
        graph-drawn(data, held, drawing, style + sizes)
      })
    }
    v(20pt)
    text(font: serif, size: 12pt, held.note)
  })
}

#let front(data, result, photo, graph, rest) = context {
  let margin = margin-of(data)
  let width = page.width - 2 * margin.x
  let description = block(width: 100%, {
    set par(leading: 0.59em)
    text(size: 13pt, fill: muted, data.report.document.description)
  })
  let defer = measure(description, width: width).height > 3 * 17pt
  let lead = {
    draft-box(data)
    title-block(title-of(data), width)
    if not defer and data.report.document.description != "" {
      v(17pt)
      description
    }
    if result != none or photo != none {
      v(25pt)
      feature(data, result, photo)
    }
  }
  lead
  let continued-graph = none
  if graph != none {
    let held = data.report.blocks.at(graph.id)
    let room = page.height - margin.top - margin.bottom - measure(lead, width: width).height - 24pt
    let chosen = opening-graph(data, held, width, room, photo != none, model)
    if chosen.held == none {
      continued-graph = chosen.continued
    } else {
      v(24pt, weak: true)
      chosen.held
    }
  }
  let follows = if rest != () { not is-wide(rest.first()) } else { data.report.sections != () }
  if defer or continued-graph != none or follows {
    pagebreak()
    if defer { description }
    if continued-graph != none {
      v(24pt, weak: true)
      continued-graph
    }
  }
}

#let report(data) = {
  data.brand.primary = data.brand.label
  set document(title: title-of(data), date: none)
  set text(font: "Lato", size: body-size, lang: data.report.document.language, fill: ink, hyphenate: false)
  set par(leading: 0.6em)
  set page(paper: paper-of(data).name, fill: paper, margin: margin-of(data),
    header: masthead(data), header-ascent: 18pt,
    footer: foot(data), footer-descent: 14pt)
  set figure(gap: 4pt)
  show heading.where(level: 1): it => block(above: 0pt, below: 8pt,
    text(font: serif, size: 22pt, it.body))
  let items = opening-items(data)
  let first(kind) = items.find(item => drawn-as(data, item) == kind)
  let result = first("headline")
  let photo = first("image")
  let graph = first("graph")
  let rest = items.filter(item => item not in (result, photo, graph))
  data.brand.accent = rule.to-hex()
  gas-glyphs(with-exponents({
    {
      set block(spacing: 0pt)
      set par(spacing: 0pt)
      front(data, result, photo, graph, rest)
    }
    items-of(data, rest, chart-style(data))
    if data.report.sections != () {
      if has-contents(data) {
        v(18pt, weak: true)
        outline(title: [#data.report.words.contents], depth: 1)
      }
      for (index, section) in data.report.sections.enumerate() {
        if breaks-before-section(data, index) { pagebreak(weak: true) }
        block(sticky: true, breakable: false, above: space-of(data, 20pt), below: 3pt,
          draw-section-heading(data, section, appendix: opens-appendix(data, index)))
        items-of(data, section.items, chart-style(data), after-heading: true)
      }
    }
  }))
}
