#import "draw.typ": *

#let ink = rgb("#201e29")
#let muted = rgb("#56525f")
#let rule = rgb("#cfccd8")
#let paper = white
#let body-size = 10.5pt
#let margin-of(data) = (x: side-of(data, 34pt), top: 84pt, bottom: 76pt)

#let label(data) = rgb(data.brand.label_on_tint)
#let tint-of(data) = rgb(data.brand.tint)
#let on-tint(data) = rgb(data.brand.on_tint)

#let brand-name-face = text.with(
  font: "Lato",
  size: 14pt,
  weight: "bold",
  fill: ink,
)

#let about-face = text.with(font: "Lato", size: 8.5pt, fill: muted)

#let brand-mark(data, width) = {
  let name = data.brand.name
  if data.logo != none {
    let logo = image(data.logo, height: 18pt, fit: "contain")
    if name == "" {
      logo
    } else {
      let room = calc.max(0pt, width - measure(logo).width - 8pt)
      grid(
        columns: (auto, auto),
        column-gutter: 8pt,
        align: horizon,
        logo,
        brand-name-face(ellipsized(name, brand-name-face, room)),
      )
    }
  } else if name != "" {
    brand-name-face(ellipsized(name, brand-name-face, width))
  } else {
    []
  }
}

#let head-line(data, beside) = layout(size => {
  let mark = brand-mark(data, size.width / 2)
  let taken = measure(mark).width
  grid(
    columns: (taken, 1fr),
    column-gutter: 12pt,
    align: (left + horizon, right + horizon),
    mark,
    beside(size.width - taken - 12pt),
  )
})

#let number-face(size) = text.with(
  font: "Lato",
  size: size,
  weight: "bold",
  tracking: -0.03em,
  top-edge: "cap-height",
  bottom-edge: "baseline",
)

#let unit-face = text.with(
  font: "Lato",
  size: 22pt,
  weight: "bold",
  top-edge: "cap-height",
  bottom-edge: "baseline",
)

#let hatch-ink = tiling(
  size: (4pt, 4pt),
  rotate(45deg, line(length: 150%, stroke: 0.5pt + ink)),
)

#let base-chart-style = chart-style
#let chart-style(data) = (
  ..(base-chart-style(data)),
  ink: ink,
  "graph-ink": ink,
  ring: true,
  muted: muted,
  track: tint-of(data),
  rule: rule,
  axis: muted,
  bar: label(data),
  credit: hatch-ink,
  credit-stroke: 0.5pt + ink,
  separate-stroke: (paint: label(data), thickness: 0.5pt, dash: "dashed"),
  separate-fill: tint-of(data),
  interval-band: label(data).lighten(75%),
  interval-mark: label(data),
  rise: label(data),
  fall: ink,
  fall-fill: hatch-ink,
  label-size: 8.5pt,
  figure-size: 8.5pt,
  axis-size: 7.5pt,
  heading-size: 8pt,
  bar-height: 5pt,
  bar-radius: 0pt,
  bar-track-height: 5pt,
  bar-track-radius: 0pt,
  interval-height: 6pt,
  radius: 0pt,
  line-weight: 0.5pt,
  mark-weight: 0.8pt,
  grid-weight: 0.4pt,
  gutter: 3mm,
  label-weight: "regular",
  figure-weight: "bold",
  header-weight: "bold",
  strong-weight: "bold",
  share-fill: ink,
  bar-min: 0.5pt,
  connector: (paint: ink, thickness: 0.5pt, dash: "dashed"),
  fall-stroke: 0.5pt + ink,
  paper: paper,
  base-fill: tint-of(data),
  marker-radius: 2.8pt,
  point-stroke: 0.9pt + label(data),
  bin: label(data),
  reported-line: (paint: label(data), thickness: 0.5pt, dash: "dashed"),
  halo: 1.8pt + paper,
  caption-above: true,
  caption-title-font: "Lato",
  caption-title-size: 17pt,
  caption-title-fill: ink,
  caption-title-weight: "bold",
  caption-line-size: 8pt,
  caption-line-fill: label(data),
  "section-description": ink,
  "section-description-sticky": true,
  room: paper-of(data).height - margin-of(data).top - margin-of(data).bottom,
  body-width: paper-of(data).width - 2 * margin-of(data).x,
  prose-size: prose-size-of(data, body-size),
)

#let two-rule(stated-primary, stated-accent) = box(width: 56pt, height: 5pt, {
  place(left + top, rect(width: 38pt, height: 5pt, fill: stated-primary, stroke: none))
  place(left + top, dx: 38pt, rect(width: 18pt, height: 5pt, fill: stated-accent, stroke: none))
})

#let briefing-headline(data, held, width) = {
  set par(justify: false, leading: 0.6em)
  set text(hyphenate: false)
  if held.title != "" {
    block(width: 100%, text(
      font: "Lato",
      size: 9.5pt,
      weight: "bold",
      fill: on-tint(data),
      tracking: 0.6pt,
    )[#upper(held.title)])
    v(15pt)
  }
  let number-width = measure(number-face(92pt)(held.printed)).width
  let unit-width = if held.unit == none { 0pt } else { measure(unit-face(held.unit)).width }
  let beside = held.unit != none and number-width + 12pt + unit-width <= width
  let available = if beside { width - unit-width - 12pt } else { width }
  let factor = calc.min(1, available / number-width)
  let number-size = 92pt * factor
  let under-space = calc.max(0.24 * number-size, 12pt)
  block(width: 100%, {
    number-face(number-size)(fill: on-tint(data))[#held.printed]
    if beside {
      h(12pt)
      box(unit-face(fill: ink)[#held.unit])
    }
  })
  if held.unit != none and not beside {
    v(under-space)
    block(width: 100%, unit-face(fill: ink)[#whole-words(held.unit, unit-face, width)])
  }
  if held.per != "" {
    v(if held.unit != none and not beside { 12pt } else { under-space })
    block(width: 100%, text(font: "Lato", size: 12.5pt, weight: "bold", fill: ink)[#held.per])
  }
  let quiet = ()
  if held.separate != "" { quiet.push(("text", held.separate)) }
  if held.taken != "" { quiet.push(("text", held.taken)) }
  for fact in held.facts { quiet.push(("fact", fact)) }
  if held.case != "" { quiet.push(("case", held.case)) }
  if held.method != "" { quiet.push(("method", held.method)) }
  for (index, line) in quiet.enumerate() {
    v(if index == 0 { 10pt } else { 9pt })
    if line.at(0) == "fact" {
      let fact = line.at(1)
      block(width: 100%, text(size: 9.5pt, fill: ink)[
        #text(font: "Lato", weight: "bold", fill: on-tint(data))[#upper(fact.label)]
        #h(1.5mm)
        #fact.value
      ])
    } else if line.at(0) == "case" {
      block(width: 100%, text(font: "Lato", size: 10.5pt, weight: "bold", fill: ink)[#line.at(1)])
    } else {
      block(width: 100%, text(font: "Lato", size: 9.5pt, fill: ink)[#line.at(1)])
    }
  }
}

#let briefing-image(data, held, maximum) = {
  if held.image == none { return [] }
  let name = "image-" + held.image.sha256 + "." + image-suffix.at(held.image.kind)
  block(width: 100%, above: 0pt, below: 4pt, {
    set align(right)
    layout(size => {
      if size.width * held.image.height / held.image.width <= maximum {
        image(name, width: 100%, alt: held.alt)
      } else {
        image(name, width: auto, height: maximum, alt: held.alt)
      }
    })
    if held.title != "" [
      #v(9pt)
      #block(width: 100%, text(font: "Lato", size: 10pt, weight: "bold", fill: ink)[#held.title])
    ]
    if held.credit != "" [
      #v(6pt)
      #block(width: 100%, text(font: "Lato", size: 8pt, fill: ink)[#held.credit])
    ]
  })
}

#let briefing-field(data, result, photo, stated-primary, stated-accent, width) = {
  let held = if result != none { data.report.blocks.at(result.id) } else { none }
  let picture = if photo != none { data.report.blocks.at(photo.id) } else { none }
  draft-box(data)
  head-line(data, room => if data.report.about != "" {
    block(width: room, {
      set par(justify: false, leading: 0.6em)
      set align(right)
      text(
        font: "Lato",
        size: 8.5pt,
        weight: "bold",
        tracking: 0.6pt,
        fill: ink,
      )[#data.report.about]
    })
  } else {
    []
  })
  v(14pt)
  two-rule(stated-primary, stated-accent)
  v(18pt)
  title-block(
    title-of(data),
    width,
    sizes: (46pt, 36pt, 28pt, 22pt),
    font: "Lato",
    weight: "bold",
    tracking: -0.02em,
    first-lines: 2,
    next-lines: 2,
  )
  if data.report.document.description != "" {
    v(16pt)
    page-description(data.report.document.description, 13pt, ink, leading: 0.6em)
  }
  if result != none or photo != none {
    v(32pt)
    if result != none and photo != none {
      grid(
        columns: (1fr, 176pt),
        align: top,
        briefing-headline(data, held, width - 176pt - 24pt),
        briefing-image(data, picture, 176pt),
      )
    } else if result != none {
      briefing-headline(data, held, width)
    } else {
      align(right, briefing-image(data, picture, 176pt))
    }
  }
}

#let briefing-model(data, held, drawing, unit) = {
  let style = (
    ..graph-style(data, ink),
    unit: unit,
    arrow: ink,
    weight: 0.8pt,
    fill: tint-of(data),
    band-fill: ink,
    "band-label-fill": white,
    "band-figure-fill": white,
    "figure-fill": on-tint(data),
    stroke: (top: 1.2pt + ink),
    dashed: (paint: ink, thickness: 1pt, dash: "dashed"),
    band-label: 13.8pt,
    band-figure: 16.4pt,
    band-stroke: (top: 1.2pt + ink),
    band-weight: "bold",
    inset: 12pt,
    padding: 10pt,
    gutter: 3pt,
    spaced: false,
  )
  block(width: 100%, breakable: drawing == none, {
    graph-heading(
      text(font: "Lato", size: 24pt, weight: "bold", fill: ink, held.title),
      text(font: "Lato", size: 10pt, fill: muted, held.counts),
    )
    if held.note != "" {
      v(12pt)
      text(font: "Lato", size: 10.5pt, fill: muted)[#held.note]
    }
    v(16pt)
    if drawing == none {
      graph-list(data, held)
    } else {
      layout(space => {
        let sizes = box-sizes(held, drawing, space.width, style)
        graph-drawn(data, held, drawing, style + sizes)
      })
    }
  })
}

#let briefing-background(data, stated-primary, stated-accent) = context {
  let number = counter(page).get().first()
  let margin = margin-of(data)
  let page-width = if page.flipped { page.height } else { page.width }
  let page-height = if page.flipped { page.width } else { page.height }
  let body-width = page-width - 2 * margin.x
  if number > 1 {
    place(
      left + top,
      dx: margin.x,
      dy: 28pt,
      box(
        width: body-width,
        height: 17pt,
        align(
          horizon,
          head-line(data, room => text(
            font: "Lato",
            size: 8.5pt,
            weight: "bold",
            tracking: 0.6pt,
            fill: ink,
            ellipsized(running-title-at(data, number), text.with(
              font: "Lato",
              size: 8.5pt,
              weight: "bold",
              tracking: 0.6pt,
            ), room),
          )),
        ),
      ),
    )
    place(left + top, dx: margin.x, dy: 59pt, two-rule(stated-primary, stated-accent))
  }
  place(
    left + top,
    dx: margin.x,
    dy: page-height - 67pt,
    line(length: body-width, stroke: 0.8pt + ink),
  )
  let draft = data.report.draft != none
  let words = data.report.words
  let stamp = (if draft { words.draft_version } else { words.version }) + " " + str(data.report.seq)
  let title-face = text.with(font: "Lato", size: 9pt, weight: "bold")
  let version = [
    #if draft [#metadata("draft") <ecosemantic-draft-mark>]
    #text(font: "Lato", size: 8pt, fill: muted)[#stamp] <ecosemantic-version>
  ]
  place(
    left + top,
    dx: margin.x,
    dy: page-height - 57pt,
    box(
      width: body-width,
      height: 28pt,
      align(
        horizon,
        grid(
          columns: (1fr, auto, auto, 28pt),
          column-gutter: 12pt,
          align: (left + horizon, right + horizon, right + horizon, center + horizon),
          layout(size => text(
            font: "Lato",
            size: 9pt,
            weight: "bold",
            fill: ink,
            ellipsized(title-of(data), title-face, size.width),
          )),
          if data.report.about != "" {
            about-face(ellipsized(data.report.about, about-face, body-width / 2))
          } else {
            []
          },
          version,
          box(width: 28pt, height: 28pt, {
            place(center + horizon, circle(radius: 14pt, fill: label(data)))
            place(
              center + horizon,
              text(
                font: "Lato",
                size: 9pt,
                weight: "bold",
                fill: white,
                counter(page).display("01"),
              ),
            )
          }),
        ),
      ),
    ),
  )
  if number == 1 {
    let fields = block(width: body-width, cover-fields-row(data, "Lato", label(data), ink))
    let fields-height = measure(fields, width: body-width).height
    if fields-height > 0pt {
      place(
        top + left,
        dx: margin.x,
        dy: page-height - margin.bottom - fields-height,
        fields,
      )
    }
  }
}

#let briefing-heading(data, section, appendix: false) = context {
  if appendix { [#metadata("appendix") <ecosemantic-appendix>] }
  let margin = margin-of(data)
  block(
    width: 100%,
    fill: tint-of(data),
    outset: (x: margin.x),
    inset: (y: 12pt),
    above: space-of(data, 20pt),
    below: 14pt,
    sticky: true,
    breakable: false,
    {
      block(
        above: 0pt,
        below: 0pt,
        heading(level: 1, numbering: none, outlined: true)[#(section.number + " " + section.title)],
      )
      if section.description != "" {
        v(9pt)
        block(width: 100%, text(font: "Lato", size: 11pt, fill: ink)[#section.description])
      }
    },
  )
}

#let briefing-sections(data, style) = {
  for (index, section) in data.report.sections.enumerate() {
    if breaks-before-section(data, index) { pagebreak(weak: true) }
    briefing-heading(data, section, appendix: opens-appendix(data, index))
    items-of(data, section.items, style, after-heading: true)
  }
}

#let briefing-field-band(data, result, photo, stated-primary, stated-accent, page-width) = {
  let margin = margin-of(data)
  let page-height = if page.flipped { page.width } else { page.height }
  let width = page-width - 2 * margin.x
  let content = block(
    width: width,
    inset: (top: 28pt, bottom: 24pt),
    {
      set block(spacing: 0pt)
      set par(spacing: 0pt)
      set par(justify: false, leading: 0.6em)
      set text(font: "Lato",
        size: body-size,
        lang: data.report.document.language,
        fill: ink,
        hyphenate: false,
      )
      briefing-field(data, result, photo, stated-primary, stated-accent, width)
    },
  )
  let field-height = measure(content, width: width).height
  let fill = place(
    top + left,
    dx: -margin.x,
    dy: -margin.top,
    rect(width: page-width, height: calc.min(field-height, page-height - margin.bottom), fill: tint-of(data), stroke: none),
  )
  (body: [#fill #v(-margin.top) #content], height: field-height)
}

#let briefing-cover(data, stated-primary, stated-accent) = context {
  let band = briefing-field-band(data, none, none, stated-primary, stated-accent, page.width)
  band.body
}

#let briefing-front(data, result, photo, graph, rest, stated-primary, stated-accent) = context {
  let margin = margin-of(data)
  let page-width = page.width
  let page-height = page.height
  let width = page-width - 2 * margin.x
  let band = briefing-field-band(data, result, photo, stated-primary, stated-accent, page-width)
  band.body
  let field-height = band.height
  let continued-graph = none
  if graph != none {
    let held = data.report.blocks.at(graph.id)
    let fields-height = measure(
      cover-fields-row(data, "Lato", label(data), ink),
      width: width,
    ).height
    let reserved = if fields-height > 0pt { fields-height + 14pt } else { 0pt }
    let room = page-height - margin.bottom - field-height - 24pt - reserved
    let chosen = opening-graph(data, held, width, room, photo != none, briefing-model)
    if chosen.held == none {
      continued-graph = chosen.continued
    } else {
      v(24pt)
      chosen.held
    }
  }
  let follows = if rest != () { not is-wide(rest.first()) } else { data.report.sections != () }
  if continued-graph != none or follows {
    pagebreak()
    if continued-graph != none {
      v(24pt, weak: true)
      continued-graph
    }
  }
}

#let report(data) = {
  let stated-primary = rgb(data.brand.primary)
  let stated-accent = rgb(data.brand.accent)
  data.brand.primary = data.brand.label_on_tint
  set document(title: title-of(data), date: none)
  set page(
    paper: paper-of(data).name,
    fill: paper,
    margin: margin-of(data),
    background: briefing-background(data, stated-primary, stated-accent),
  )
  set figure(gap: 4pt)
  set text(font: "Lato",
    size: body-size,
    lang: data.report.document.language,
    fill: ink,
    hyphenate: false,
  )
  set par(justify: false, leading: 0.6em)
  show heading.where(level: 1): it => text(
    font: "Lato",
    size: 22pt,
    weight: "bold",
    fill: ink,
    it.body,
  )
  show outline.entry: it => block(above: 12pt, it)
  let items = opening-items(data)
  let first(kind) = items.find(item => drawn-as(data, item) == kind)
  let result = first("headline")
  let photo = first("image")
  let graph = first("graph")
  let rest = items.filter(item => item not in (result, photo, graph))
  gas-glyphs(with-exponents({
    {
      set block(spacing: 0pt)
      set par(spacing: 0pt)
      if data.report.opening == none {
        briefing-cover(data, stated-primary, stated-accent)
        if data.report.sections != () { pagebreak() }
      } else {
        briefing-front(data, result, photo, graph, rest, stated-primary, stated-accent)
      }
    }
    if data.report.opening != none {
      items-of(data, rest, chart-style(data))
    }
    if data.report.sections != () {
      if has-contents(data) {
        v(18pt, weak: true)
        outline(title: [#data.report.words.contents], depth: 1)
      }
      briefing-sections(data, chart-style(data))
    }
  }))
}
