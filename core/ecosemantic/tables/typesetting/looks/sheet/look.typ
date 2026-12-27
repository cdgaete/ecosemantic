#import "draw.typ": *

#let ink = rgb("#142234")
#let muted = rgb("#46566b")
#let rule = rgb("#a0b0bf")
#let tint = rgb("#edf3f8")
#let paper = white
#let mono = "Liberation Mono"
#let body-size = 10pt
#let margin-of(data) = (x: side-of(data, 40pt), top: 88pt, bottom: 76pt)

#let label(data) = rgb(data.brand.label_on_tint)

#let base-chart-style = chart-style
#let chart-style(data) = (
  ..(base-chart-style(data)),
  ink: ink,
  "graph-ink": ink,
  muted: muted,
  track: tint,
  rule: rule,
  axis: muted,
  bar: label(data),
  credit: tiling(
    size: (4pt, 4pt),
    rotate(45deg, line(length: 150%, stroke: 0.5pt + ink)),
  ),
  credit-stroke: 0.5pt + ink,
  separate-stroke: (paint: label(data), thickness: 0.5pt, dash: "dashed"),
  separate-fill: tint,
  interval-band: label(data).lighten(75%),
  interval-mark: label(data),
  rise: label(data),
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
  header-weight: "semibold",
  strong-weight: "bold",
  share-fill: ink,
  bar-min: 0.5pt,
  connector: (paint: ink, thickness: 0.5pt, dash: "dashed"),
  fall-stroke: 0.5pt + ink,
  paper: paper,
  base-fill: tint,
  marker-radius: 2.8pt,
  point-stroke: 0.9pt + label(data),
  bin: label(data),
  reported-line: (paint: label(data), thickness: 0.5pt, dash: "dashed"),
  halo: 1.8pt + paper,
  caption-above: false,
  caption-title-font: "Liberation Serif",
  caption-title-size: 20pt,
  caption-title-fill: label(data),
  caption-title-weight: "regular",
  caption-line-size: 8pt,
  caption-line-fill: label(data),
  room: paper-of(data).height - margin-of(data).top - margin-of(data).bottom,
  body-width: paper-of(data).width - 2 * margin-of(data).x,
  prose-size: prose-size-of(data, body-size),
  "section-description": muted,
  "section-description-sticky": true,
)

#let sheet-facts(data, held, width) = {
  block(width: 100%, {
    set par(justify: false, leading: 0.55em)
    let label-face = text.with(font: mono, size: 7.5pt, tracking: 0.6pt)
    let value-face = text.with(size: 10pt, weight: "bold")
    for (index, fact) in held.facts.enumerate() {
      if index > 0 {
        v(6pt)
        line(length: 100%, stroke: 0.5pt + rule)
        v(6pt)
      }
      text(
        font: mono,
        size: 7.5pt,
        fill: label(data),
        tracking: 0.6pt,
        whole-words(upper(fact.label), label-face, width),
      )
      v(5pt)
      text(size: 10pt, weight: "bold", fill: ink, whole-words(fact.value, value-face, width))
    }
  })
}

#let sheet-headline(data, held, width) = {
  block(width: width, {
    set par(justify: false, leading: 0.55em)
    if held.title != "" {
      text(font: mono, size: 8pt, fill: label(data), tracking: 0.6pt)[#upper(held.title)]
      v(12pt)
    }
    let number-face = text.with(font: "Lato", size: 54pt, weight: "bold")
    let factor = calc.min(1, width / measure(number-face(held.printed)).width)
    text(
      font: "Lato",
      size: 54pt * factor,
      weight: "bold",
      fill: label(data),
      top-edge: "cap-height",
      bottom-edge: "baseline",
    )[#held.printed]
    if held.unit != none {
      v(10pt)
      let unit-face = text.with(font: "Lato", size: 15pt, weight: "bold")
      text(font: "Lato", size: 15pt, weight: "bold", fill: ink)[#whole-words(held.unit, unit-face, width)]
    }
    if held.per != "" {
      v(8pt)
      text(size: 10pt, fill: ink)[#held.per]
    }
    if held.separate != "" or held.taken != "" {
      headline-quiet-lines(held, 6pt, 9pt, muted)
    }
    if held.case != "" {
      v(6pt)
      text(size: 10pt, weight: "semibold", fill: ink)[#held.case]
    }
    if held.method != "" {
      v(6pt)
      text(size: 9pt, fill: muted)[#held.method]
    }
  })
}

#let dot-ground = tiling(
  size: (10pt, 10pt),
  box(width: 10pt, height: 10pt, align(center + horizon, circle(radius: 0.6pt, fill: rule))),
)

#let sheet-model(data, held, drawing, unit) = {
  let style = (
    ..graph-style(data, ink),
    unit: unit, arrow: ink, weight: 1.1pt, fill: white, band-fill: tint,
    stroke: 0.8pt + ink,
    dashed: (paint: ink, thickness: 1pt, dash: "dashed"),
    band-label: 13.8pt, band-figure: 16.4pt,
    band-stroke: 0.8pt + ink, band-weight: "bold",
    inset: 12pt, padding: 10pt, gutter: 3pt,
    spaced: false,
  )
  block(width: 100%, breakable: drawing == none, {
    graph-heading(
      text(font: mono, size: 9pt, fill: ink, tracking: 0.6pt, upper(held.title)),
      text(font: mono, size: 8pt, fill: muted, held.counts),
    )
    v(6pt)
    line(length: 100%, stroke: 0.8pt + ink)
    v(8pt)
    if drawing == none {
      graph-list(data, held)
    } else {
      layout(space => {
        let sizes = box-sizes(held, drawing, space.width, style)
        block(width: 100%, height: drawing.height * style.unit, {
          place(
            left + top,
            dy: -10pt,
            rect(
              width: 100%,
              height: drawing.height * style.unit + 20pt,
              fill: dot-ground,
              stroke: none,
            ),
          )
          graph-drawn(data, held, drawing, style + sizes)
        })
      })
    }
    v(8pt)
    line(length: 100%, stroke: 0.8pt + ink)
    v(4pt)
    text(size: 9pt, fill: muted, held.note)
  })
}

#let sheet-cells(data, result, photo) = {
  let headline-present = result != none
  let image-present = photo != none
  if not headline-present and not image-present { return () }
  let held = if headline-present { data.report.blocks.at(result.id) } else { none }
  let facts-present = headline-present and held.facts.len() > 0
  if headline-present and facts-present and image-present {
    return (("headline", 38.0), ("facts", 32.0), ("image", 30.0))
  }
  if headline-present and facts-present { return (("headline", 54.0), ("facts", 46.0)) }
  if headline-present and image-present { return (("headline", 56.0), ("image", 44.0)) }
  if headline-present { return (("headline", 100.0),) }
  (("image", 100.0),)
}

#let sheet-row(data, result, photo) = {
  let cells = sheet-cells(data, result, photo)
  if cells == () { return [] }
  let held = if result != none { data.report.blocks.at(result.id) } else { none }
  let total = cells.fold(0.0, (sum, cell) => sum + cell.at(1))
  let margin = margin-of(data)
  let body-width = paper-of(data).width - 2 * margin.x
  let frame-width = body-width + 25pt
  let pad-x = 12pt
  let pad-y = 10pt
  let widths = cells.map(cell => frame-width * cell.at(1) / total)
  let contents = cells.enumerate().map(pair => {
    let index = pair.at(0)
    let kind = pair.at(1).at(0)
    let inner = widths.at(index) - 2 * pad-x
    if kind == "headline" {
      sheet-headline(data, held, inner)
    } else if kind == "facts" {
      sheet-facts(data, held, inner)
    } else {
      image-of(data, data.report.blocks.at(photo.id), maximum: 120mm)
    }
  })
  let heights = contents.enumerate().map(pair => {
    let index = pair.at(0)
    let inner = widths.at(index) - 2 * pad-x
    measure(block(width: inner, pair.at(1)), width: inner).height
  })
  let row-height = calc.max(..heights) + 2 * pad-y
  block(width: 100%, height: row-height, breakable: false, {
    let x = 0pt
    for (index, cell) in cells.enumerate() {
      let kind = cell.at(0)
      let cell-width = widths.at(index)
      place(
        left + top,
        dx: -12.5pt + x,
        rect(
          width: cell-width,
          height: row-height,
          fill: if kind == "headline" { tint } else { white },
          stroke: none,
        ),
      )
      x += cell-width
    }
    place(left + top, dx: -12.5pt, line(length: frame-width, stroke: 0.8pt + ink))
    place(
      left + top,
      dy: row-height,
      dx: -12.5pt,
      line(length: frame-width, stroke: 0.8pt + ink),
    )
    x = 0pt
    for (index, cell) in cells.enumerate() {
      if index > 0 {
        place(
          left + top,
          dx: -12.5pt + x,
          line(angle: 90deg, length: row-height, stroke: 0.8pt + ink),
        )
      }
      x += widths.at(index)
    }
    x = 0pt
    for (index, cell) in cells.enumerate() {
      let kind = cell.at(0)
      let cell-width = widths.at(index)
      let inner = cell-width - 2 * pad-x
      place(
        left + top,
        dx: -12.5pt + x,
        dy: 0pt,
        [#metadata((
          sheet_cell: kind,
          width: cell-width.pt(),
          height: row-height.pt(),
          content_height: heights.at(index).pt(),
        )) <ecosemantic-sheet-cell>],
      )
      place(
        left + top,
        dx: -12.5pt + x + pad-x,
        dy: pad-y,
        block(width: inner, contents.at(index)),
      )
      x += cell-width
    }
  })
}

#let sheet-heading(data, body) = context {
  let frame-width = page.width - 2 * margin-of(data).x + 25pt
  block(
    above: space-of(data, 18pt),
    below: 8pt,
    sticky: true,
    breakable: false,
    width: 100%,
    height: 28pt,
    {
      place(left + top, dx: -12.5pt, rect(width: frame-width, height: 28pt, fill: ink, stroke: none))
      place(left + horizon, dx: 0pt, text(size: 12pt, weight: "bold", fill: rgb("#ffffff"), body))
    },
  )
}

#let sheet-frame-lines(data) = context {
  let page-width = if page.flipped { page.height } else { page.width }
  let page-height = if page.flipped { page.width } else { page.height }
  let margin = margin-of(data)
  let frame-left = margin.x - 12.5pt
  let frame-right = page-width - margin.x + 12.5pt
  let frame-top = 27pt
  let frame-bottom = page-height - 27pt
  let frame-width = frame-right - frame-left
  let head-height = 41pt
  place(
    left + top,
    dx: frame-left,
    dy: frame-top,
    rect(width: frame-width, height: frame-bottom - frame-top, fill: none, stroke: 0.8pt + ink),
  )
  place(
    left + top,
    dx: frame-left,
    dy: frame-top + head-height,
    line(length: frame-width, stroke: 0.8pt + ink),
  )
  place(
    left + top,
    dx: frame-left,
    dy: frame-bottom - 38pt,
    line(length: frame-width, stroke: 0.8pt + ink),
  )
}

#let sheet-background(data, stated-primary, stated-accent) = context {
  let page-width = if page.flipped { page.height } else { page.width }
  let page-height = if page.flipped { page.width } else { page.height }
  let margin = margin-of(data)
  let frame-left = margin.x - 12.5pt
  let frame-right = page-width - margin.x + 12.5pt
  let frame-top = 27pt
  let frame-bottom = page-height - 27pt
  let frame-width = frame-right - frame-left
  let head-height = 41pt
  let logo = data.logo != none
  let named = data.brand.name != ""
  let first = if logo or named { 160pt } else { 24pt }
  let third = 74pt
  let number = counter(page).get().first()
  let whole = counter(page).final().first()
  place(
    left + top,
    dx: frame-left,
    dy: frame-top,
    rect(
      width: first,
      height: head-height,
      fill: if logo { white } else { stated-primary },
      stroke: none,
    ),
  )
  if logo or named {
    if logo {
      place(
        left + top,
        dx: frame-left,
        dy: frame-top,
        box(width: first, height: head-height, inset: (x: 10pt, y: 0pt), {
          align(left + horizon, grid(
            columns: (auto, 1fr),
            column-gutter: 8pt,
            align: horizon,
            image(data.logo, width: 30pt, height: 27pt, fit: "contain"),
            if named {
              text(size: 13pt, weight: "bold", fill: ink, data.brand.name)
            },
          ))
        }),
      )
    } else {
      place(
        left + top,
        dx: frame-left,
        dy: frame-top,
        box(
          width: first,
          height: head-height,
          inset: (x: 10pt, y: 0pt),
          align(
            left + horizon,
            text(
              size: 13pt,
              weight: "bold",
              fill: rgb(data.brand.on_primary),
              data.brand.name,
            ),
          ),
        ),
      )
    }
  }
  place(
    left + top,
    dx: frame-left + frame-width - third,
    dy: frame-top,
    rect(width: third, height: head-height, fill: stated-accent, stroke: none),
  )
  place(
    left + top,
    dx: frame-left + frame-width - third,
    dy: frame-top,
    box(width: third, height: head-height, align(center + horizon, text(
      font: mono,
      size: 9.5pt,
      fill: rgb(data.brand.on_accent),
      str(number) + " / " + str(whole),
    ))),
  )
  place(
    left + top,
    dx: frame-left + first,
    dy: frame-top,
    box(width: frame-width - first - third, height: head-height, layout(size => {
      let width = size.width - 20pt
      let middle = if number == 1 { about-of(data) } else { running-title-at(data, number) }
      let face8 = text.with(font: mono, size: 8pt)
      let face7 = text.with(font: mono, size: 7pt)
      let chosen = if measure(face8(middle)).width <= width { face8 } else { face7 }
      let wrapped = whole-words(middle, chosen, width)
      let content = block(width: width, {
        set par(justify: false, leading: 0.55em)
        set text(hyphenate: false)
        chosen(wrapped)
      })
      let height = measure(content).height
      place(
        left + top,
        dx: 10pt,
        dy: calc.max(4pt, (size.height - height) / 2),
        content,
      )
    })),
  )
  let foot-top = frame-bottom - 38pt
  let draft = data.report.draft != none
  let held = data.report.words
  let stamp = (if draft { held.draft_version } else { held.version }) + " " + str(data.report.seq)
  let body-width = page-width - 2 * margin.x
  let stamp-width = measure(text(font: mono, size: 8pt, stamp)).width
  let title-face = text.with(font: "Lato", size: 9pt, weight: "bold")
  let title-text = ellipsized(title-of(data), title-face, body-width - stamp-width - 12pt)
  let version = [
    #if draft [#metadata("draft") <ecosemantic-draft-mark>]
    #text(font: mono, size: 8pt, fill: muted)[#stamp] <ecosemantic-version>
  ]
  place(
    left + top,
    dx: margin.x,
    dy: foot-top,
    box(
      width: body-width,
      height: 38pt,
      align(
        horizon,
        grid(
          columns: (1fr, auto),
          column-gutter: 12pt,
          align: (left + horizon, right + horizon),
          text(font: "Lato", size: 9pt, weight: "bold", fill: ink, title-text),
          version,
        ),
      ),
    ),
  )
  if number == 1 {
    let fields = block(width: body-width, cover-fields-row(data, mono, label(data), ink))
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

#let sheet-lead(data, description) = context {
  let margin = margin-of(data)
  let width = page.width - 2 * margin.x
  draft-box(data)
  title-block(
    title-of(data),
    width,
    sizes: (30pt, 24pt, 20pt),
    font: "Lato",
    weight: "bold",
    tracking: 0em,
  )
  if description != none {
    v(12pt)
    page-description(description, 12pt, muted)
  }
}

#let sheet-cover(data) = context {
  let written = data.report.document.description
  sheet-lead(data, if written != "" { written } else { none })
}

#let sheet-opening-front(data, result, photo, graph, rest) = context {
  let margin = margin-of(data)
  let width = page.width - 2 * margin.x
  let written = data.report.document.description
  let description = page-description(written, 12pt, muted)
  let defer = measure(description, width: width).height > 3 * 17pt
  let lead = gas-glyphs({
    sheet-lead(data, if not defer and written != "" { written } else { none })
    if result != none or photo != none {
      v(16pt)
      sheet-row(data, result, photo)
    }
  })
  lead
  let continued-graph = none
  if graph != none {
    let held = data.report.blocks.at(graph.id)
    let fields-height = measure(
      cover-fields-row(data, mono, label(data), ink),
      width: width,
    ).height
    let reserved = if fields-height > 0pt { fields-height + 14pt } else { 0pt }
    let room = page.height - margin.top - margin.bottom - measure(lead, width: width).height - 24pt - reserved
    let chosen = opening-graph(data, held, width, room, photo != none, sheet-model)
    if chosen.held == none {
      continued-graph = chosen.continued
    }
    if chosen.held != none {
      v(24pt)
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
  let stated-primary = rgb(data.brand.primary)
  let stated-accent = rgb(data.brand.accent)
  data.brand.primary = data.brand.label_on_tint
  set document(title: title-of(data), date: none)
  set page(
    paper: paper-of(data).name,
    fill: paper,
    margin: margin-of(data),
    background: sheet-background(data, stated-primary, stated-accent),
    foreground: sheet-frame-lines(data),
  )
  set figure(gap: 4pt)
  set text(font: "Lato",
    size: body-size,
    lang: data.report.document.language,
    fill: ink,
    hyphenate: false,
  )
  set par(justify: false, leading: 0.6em)
  show heading.where(level: 1): it => sheet-heading(data, it.body)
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
        sheet-cover(data)
      } else {
        sheet-opening-front(data, result, photo, graph, rest)
      }
    }
    if data.report.opening == none {
      if data.report.sections != () {
        pagebreak()
        if has-contents(data) {
          v(18pt, weak: true)
          outline(title: [#data.report.words.contents], depth: 1)
        }
      }
      draw-report(data, chart-style(data))
    } else {
      items-of(data, rest, chart-style(data))
      if data.report.sections != () {
        if has-contents(data) {
          v(18pt, weak: true)
          outline(title: [#data.report.words.contents], depth: 1)
        }
        draw-report(data, chart-style(data))
      }
    }
  }))
}
