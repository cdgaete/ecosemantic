#let primary(data) = rgb(data.brand.primary)
#let accent(data) = rgb(data.brand.accent)
#let quiet = luma(115)
#let faint = luma(215)
#let half-gutter = 6mm

#let unbreakable(body) = block(breakable: false, body)

#let overflows-body(whole, width, room) = measure(whole, width: width).height > room

#let title-of(data) = data.report.document.title
#let about-of(data) = data.report.about

#let setting-of(data, key) = data.report.look.settings.at(key)
#let paper-of(data) = if setting-of(data, "paper") == "letter" {
  (name: "us-letter", width: 8.5in, height: 11in)
} else {
  (name: "a4", width: 210mm, height: 297mm)
}
#let margin-step = (narrow: -5mm, normal: 0mm, wide: 5mm)
#let widest-side = 25mm

#let ends-of(data, own) = {
  let margins = setting-of(data, "margins")
  if margins == none { own } else { own + margin-step.at(margins) }
}

#let side-of(data, own) = calc.min(widest-side, ends-of(data, own))

#let prose-size-of(data, own) = {
  let size = setting-of(data, "text_size")
  if size == "small" { own - 1pt } else if size == "large" { own + 1pt } else { none }
}

#let space-of(data, own) = {
  let spacing = setting-of(data, "spacing")
  if spacing == "narrow" { own * 0.7 } else if spacing == "wide" { own * 1.4 } else { own }
}

#let has-contents(data) = setting-of(data, "contents") != false
#let starts-page(data) = setting-of(data, "section_page") == true

#let opens-appendix(data, index) = {
  let sections = data.report.sections
  let section = sections.at(index)
  section.appendix and (index == 0 or not sections.at(index - 1).appendix)
}

#let breaks-before-section(data, index) = {
  index > 0 and (starts-page(data) or opens-appendix(data, index))
}

#let running-title-at(data, at) = {
  let marks = query(<ecosemantic-appendix>)
  if marks.len() > 0 and at >= marks.first().location().page() {
    data.report.words.appendix
  } else {
    title-of(data)
  }
}

#let running-title(data) = context {
  running-title-at(data, here().page())
}

#let plain-superscript = (
  "⁰": "0",
  "¹": "1",
  "²": "2",
  "³": "3",
  "⁴": "4",
  "⁵": "5",
  "⁶": "6",
  "⁷": "7",
  "⁸": "8",
  "⁹": "9",
  "⁻": "−",
)

#let with-exponents(body) = {
  show regex("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+"): run => {
    if run.text.contains("⁰") or run.text.contains("⁻") {
      let digits = run.text.clusters().map(c => plain-superscript.at(c, default: c)).join()
      super(typographic: false, digits)
    } else {
      run
    }
  }
  body
}

#let gases = (CO2: "CO₂", N2O: "N₂O", CH4: "CH₄")

#let gas-glyphs(body) = {
  show regex("[\\p{L}\\p{N}]*(CO2|N2O|CH4)[\\p{L}\\p{N}]*"): run => {
    if run.text in gases { gases.at(run.text) } else { run }
  }
  body
}

#let cover-fields(data) = {
  let held = data.report.document.cover
  let shown = ()
  for field in (held.client, held.author, held.version, held.date) {
    if field != "" { shown.push(field) }
  }
  shown
}

#let cover-fields-row(data, label-font, label-fill, value-fill) = {
  let fields = data.report.document.cover
  let keys = ("client", "author", "version", "date").filter(key => fields.at(key) != "")
  if keys == () { return [] }
  let widths = (client: 1.6fr, author: 3fr, version: 0.9fr, date: 1.25fr)
  block(width: 100%, {
    grid(
      columns: keys.map(key => widths.at(key)),
      column-gutter: 10pt,
      align: (..keys.map(key => left),),
      ..keys.map(key => block(width: 100%, {
        text(
          font: label-font,
          size: 7.5pt,
          fill: label-fill,
          tracking: 0.6pt,
          upper(data.cover_labels.at(key)),
        )
        v(4pt)
        text(size: 9.5pt, weight: "bold", fill: value-fill, fields.at(key))
      })),
    )
  })
}

#let field-text(field, size, font) = if font == "" {
  text(size: size)[#field]
} else {
  text(size: size, font: font)[#field]
}

#let cover-drawn(data, size: 10pt, font: "") = {
  let shown = cover-fields(data)
  if shown != () {
    [#block(width: 100%)[
      #for field in shown {
        field-text(field, size, font)
        linebreak()
      }
    ] <ecosemantic-cover>]
  }
}

#let running-header(data) = context {
  if counter(page).get().first() > 1 {
    align(right, text(size: 8pt, fill: quiet)[#running-title(data)])
  }
}

#let draft-box(data) = {
  let draft = data.report.draft
  if draft != none {
    [#block(
      width: 100%,
      above: 12pt,
      below: 14pt,
      fill: primary(data).lighten(92%),
      stroke: (left: 1.2pt + primary(data)),
      inset: (x: 5pt, y: 6pt),
      radius: 1pt,
    )[
      #set par(leading: 0.6em)
      #text(weight: "semibold", fill: primary(data))[#draft.heading]
      #for line in draft.lines { block(above: 0.8em, below: 0pt, width: 100%, text(line.text)) }
    ] <ecosemantic-draft>]
  }
}

#let page-footer(data) = context {
  let number = counter(page).get().first()
  let whole = counter(page).final().first()
  let draft = data.report.draft != none
  if draft { [#metadata("draft") <ecosemantic-draft-mark>] }
  let held = data.report.words
  let stamp = if draft {
    held.draft_version
  } else {
    held.version
  }
  let footer = stamp + " " + str(data.report.seq)
  grid(
    columns: (1fr, auto),
    [#text(size: 8pt, fill: quiet)[#footer] <ecosemantic-version>],
    text(size: 8pt, fill: quiet)[#number / #whole],
  )
}

#let printed-at(row, index) = if index < row.printed.len() { row.printed.at(index) } else { "" }

#let number-of(cell) = if type(cell) == int or type(cell) == float { cell } else { none }

#let column-at(block, key) = block.columns.position(column => column.key == key)

#let item-caption(data, item) = (
  if item.label == "figure" {
    data.report.words.figure + " "
  } else {
    data.report.words.table + " "
  }
) + item.number + " " + item.caption

#let drawn-as(data, item) = {
  let block = data.report.blocks.at(item.id)
  if block.form == "prose" { "prose" }
  else if block.form == "gate" { "gate" }
  else if block.form == "image" { "image" }
  else if block.state == "unavailable" or block.state == "not_available" { "gap" }
  else if block.form == "headline" { "headline" }
  else if block.form == "graph" { "graph" }
  else if block.kind == "source_table" { "table" }
  else if column-at(block, "level") != none { "indented" }
  else if block.form == "table" and block.drawn.len() > 0 {
    let form = block.drawn.at(0).form
    if form == "bars" or form == "interval" or form == "waterfall" or form == "steps" or form == "points" or form == "distribution" { form }
    else { panic("the block " + item.id + " holds a chart no function draws: " + form) }
  }
  else if item.layout.transposed { "transposed" }
  else { "table" }
}

#let gap-of(item) = if item.gap == none {
  panic("the block " + item.id + " draws no figure and states no reader's line")
} else { item.gap }

#let prose-of(block, item, style) = {
  if block.runs != none {
    let drawn = for run in block.runs { run.text }
    if style.prose-size == none {
      drawn
    } else {
      set text(size: style.prose-size)
      drawn
    }
  } else {
    gap-of(item)
  }
}

#let gate-of(block) = {
  for finding in block.findings {
    [ #text(weight: "semibold")[#finding.outcome_label] #finding.check_label — #finding.detail \ ]
  }
  for notice in block.notices { [ #notice \ ] }
}

#let credit-hatch(data) = tiling(
  size: (4pt, 4pt),
  rotate(45deg, line(length: 150%, stroke: 0.5pt + primary(data))),
)

#let narrow-width = 300pt

#let whole-words(words, face, width) = words.replace(regex("\\S+"), word => {
  if measure(face(word.text)).width > width { word.text.clusters().join("\u{200b}") } else { word.text }
})

#let ellipsized(value, face, width) = {
  if measure(face(value)).width <= width { return value }
  let clusters = value.clusters()
  let low = 0
  let high = clusters.len()
  while low < high {
    let mid = calc.floor((low + high + 1) / 2)
    let candidate = clusters.slice(0, mid).join() + "…"
    if measure(face(candidate)).width <= width { low = mid } else { high = mid - 1 }
  }
  clusters.slice(0, low).join() + "…"
}

#let label-text(label, size, weight, width) = {
  let face = text.with(size: size, weight: weight)
  face(whole-words(label, face, width))
}

#let title-block(
  title,
  width,
  sizes: (44pt, 38pt, 30pt),
  font: "Liberation Serif",
  weight: "regular",
  tracking: -0.018em,
  first-lines: 1,
  next-lines: 2,
) = context {
  for (at, size) in sizes.enumerate() {
    let face = text.with(font: font, size: size, weight: weight, tracking: tracking)
    let wrapped = whole-words(title, face, width)
    let candidate = block(width: width, {
      set par(leading: 0.35em)
      face(wrapped)
    })
    let height = measure(candidate).height
    if at == sizes.len() - 1 or height <= (if at == 0 { first-lines } else { next-lines }) * size {
      return candidate
    }
  }
}

#let page-description(words, size, fill, leading: 0.59em) = block(width: 100%, {
  set par(leading: leading)
  text(size: size, fill: fill)[#words]
})

#let chart-style(data) = (
  ink: primary(data),
  "graph-ink": black,
  ring: false,
  muted: quiet,
  track: faint,
  rule: faint,
  axis: quiet,
  bar: primary(data),
  credit: credit-hatch(data),
  credit-stroke: 0.5pt + primary(data),
  separate-stroke: (paint: primary(data), thickness: 0.5pt, dash: "dashed"),
  separate-fill: faint.lighten(60%),
  interval-band: primary(data).lighten(70%),
  interval-mark: primary(data),
  rise: primary(data),
  fall: primary(data),
  fall-fill: credit-hatch(data),
  label-size: 8.5pt,
  figure-size: 8.5pt,
  axis-size: 7.5pt,
  heading-size: 8pt,
  bar-height: 5pt,
  bar-radius: 1pt,
  bar-track-height: 5pt,
  bar-track-radius: 1pt,
  interval-height: 6pt,
  radius: 1pt,
  line-weight: 0.5pt,
  mark-weight: 0.8pt,
  grid-weight: 0.4pt,
  gutter: 3mm,
  label-weight: "regular",
  figure-weight: "regular",
  header-weight: "semibold",
  strong-weight: "bold",
  share-fill: quiet,
  bar-min: 0.5pt,
  connector: (paint: quiet, thickness: 0.5pt, dash: "dashed"),
  fall-stroke: 0.5pt + primary(data),
  paper: white,
  base-fill: faint.lighten(50%),
  marker-radius: 2.8pt,
  point-stroke: 0.9pt + primary(data),
  bin: primary(data),
  reported-line: (paint: primary(data), thickness: 0.5pt, dash: "dashed"),
  halo: 1.8pt + white,
  caption-above: false,
  caption-title-font: "Liberation Serif",
  caption-title-size: 20pt,
  caption-title-fill: primary(data),
  caption-title-weight: "regular",
  caption-line-size: 8pt,
  caption-line-fill: primary(data),
  "section-description": quiet,
  "section-description-sticky": false,
  prose-size: none,
)

#let bar-gutter = 4pt

#let bar-plot(data, panel, panel-index, bar, style, row-height, reach) = box(width: 100%, height: row-height, align(left + top, layout(size => {
  let width = size.width
  let middle = row-height / 2
  let credited = panel.bars.any(one => one.credit) or panel.separate.any(one => one.credit)
  let separate = panel.separate.any(one => one.key == bar.key)
  place(left + top, dx: 0pt, dy: middle - style.bar-track-height / 2, box(width: width, height: style.bar-track-height, fill: style.track, radius: style.bar-track-radius))
  place(left + top, dx: 0pt, dy: middle, metadata((chart_part: "plot_left", chart_panel: panel-index, chart_key: bar.key)))
  place(left + top, dx: width, dy: middle, metadata((chart_part: "plot_right", chart_panel: panel-index, chart_key: bar.key)))
  if credited and panel.scale.zero != none {
    let zero-x = panel.scale.zero * width
    place(left + top, dx: zero-x, dy: -reach, line(angle: 90deg, length: row-height + 2 * reach, stroke: style.line-weight + style.axis))
    place(left + top, dx: zero-x, dy: -reach, metadata((chart_part: "zero", chart_panel: panel-index, chart_key: bar.key)))
    place(left + top, dx: zero-x, dy: row-height + reach, metadata((chart_part: "zero_end", chart_panel: panel-index, chart_key: bar.key)))
  }
  if bar.end != bar.start {
    let first = if bar.end < bar.start { bar.end } else { bar.start }
    let span = if bar.end < bar.start { bar.start - bar.end } else { bar.end - bar.start }
    let x = first * width
    let bar-width = calc.max(span * width, style.bar-min)
    let filled = if bar.credit { style.credit } else if separate { style.separate-fill } else { style.bar }
    let outline = if separate { style.separate-stroke } else if bar.credit { style.credit-stroke } else { none }
    place(left + top, dx: x, dy: middle - style.bar-height / 2, rect(width: bar-width, height: style.bar-height, fill: filled, stroke: outline, radius: style.bar-radius))
    place(left + top, dx: x, dy: middle, metadata((chart_part: "bar", chart_panel: panel-index, chart_key: bar.key, chart_credit: bar.credit)))
    place(left + top, dx: x + bar-width, dy: middle, metadata((chart_part: "bar_end", chart_panel: panel-index, chart_key: bar.key)))
  }
})))

#let bar-widths(panel, total, prints-share, gutter, width, narrow) = {
  let widest(texts) = calc.max(0pt, ..texts.map(one => measure(one).width))
  let all-bars = panel.bars + panel.separate
  let figure = widest(all-bars.map(bar => text(size: 8.5pt)[#bar.printed]) + (text(size: 8.5pt, weight: "bold")[#total],))
  let share = if prints-share { widest(all-bars.map(bar => text(size: 8.5pt)[#bar.share])) } else { none }
  if narrow {
    let name = if share == none { width - figure - gutter } else { width - figure - share - 2 * gutter }
    return (label: name, plot: width, figure: figure, share: share)
  }
  let kept = if share == none { width - figure - 2 * gutter } else { width - figure - share - 3 * gutter }
  (label: kept * 1.4 / 4.6, plot: kept * 3.2 / 4.6, figure: figure, share: share)
}

#let bar-row-cells(data, panel, panel-index, bar, style, row-height, prints-share, name-width, reach) = {
  let cells = ()
  cells.push([
    #place(top + left, metadata((chart_part: "row_top", chart_panel: panel-index, chart_key: bar.key)))
    #label-text(bar.label, style.label-size, style.label-weight, name-width)
    #place(bottom + left, metadata((chart_part: "row_bot", chart_panel: panel-index, chart_key: bar.key)))
  ])
  cells.push(bar-plot(data, panel, panel-index, bar, style, row-height, reach))
  cells.push([
    #place(left + horizon, metadata((chart_part: "figure_start", chart_panel: panel-index, chart_key: bar.key)))
    #text(size: style.figure-size, weight: style.figure-weight)[#bar.printed]
    #place(right + horizon, metadata((chart_part: "figure_end", chart_panel: panel-index, chart_key: bar.key)))
  ])
  if prints-share {
    cells.push([
      #place(left + horizon, metadata((chart_part: "share_start", chart_panel: panel-index, chart_key: bar.key)))
      #text(size: style.figure-size, fill: style.share-fill)[#bar.share]
    ])
  }
  cells
}

#let bar-total-cells(data, total, prints-share, style, narrow) = {
  let count = (if prints-share { 4 } else { 3 }) - (if narrow { 1 } else { 0 })
  let cells = ()
  if total != "" {
    cells.push(grid.cell(colspan: count, line(length: 100%, stroke: style.grid-weight + style.rule)))
    cells.push(text(size: style.figure-size, weight: "bold")[#data.report.words.total])
    if not narrow { cells.push([]) }
    cells.push(text(size: style.figure-size, weight: "bold")[#total])
    if prints-share { cells.push([]) }
  }
  cells
}

#let ring-point(centre, radius, turns) = {
  let angle = turns * 360deg
  (
    (centre.at(0) + radius * calc.sin(angle)) * 1pt,
    (centre.at(1) - radius * calc.cos(angle)) * 1pt,
  )
}

#let ring-arc-commands(commands, centre, radius, from, to) = {
  let span = to - from
  let steps = calc.max(1, calc.ceil(calc.abs(span) / (1 / 12)))
  let step = span / steps
  for index in range(steps) {
    let a0 = from + step * index
    let a1 = a0 + step
    let p0 = ring-point(centre, radius, a0)
    let p3 = ring-point(centre, radius, a1)
    let k = 4 / 3 * calc.tan(step * 360deg / 4)
    let angle0 = a0 * 360deg
    let angle1 = a1 * 360deg
    let p1 = (
      p0.at(0) + k * radius * calc.cos(angle0) * 1pt,
      p0.at(1) + k * radius * calc.sin(angle0) * 1pt,
    )
    let p2 = (
      p3.at(0) - k * radius * calc.cos(angle1) * 1pt,
      p3.at(1) - k * radius * calc.sin(angle1) * 1pt,
    )
    commands.push(curve.cubic(p1, p2, p3))
  }
  commands
}

#let ring-face(ring, style, key) = {
  let strongs = ring.slices.filter(piece => piece.strong)
  let found = ring.slices.filter(piece => piece.key == key)
  let strong = found.len() > 0 and found.at(0).strong
  let rank = if strong { strongs.position(one => one.key == key) } else { none }
  let colour = if not strong { style.rule } else if rank == 0 { style.bar } else if rank == 1 { style.ink } else { style.bar.lighten(55%) }
  let ink = if not strong { style.muted } else if rank == 0 or rank == 1 { white } else { style.ink }
  (strong: strong, colour: colour, ink: ink)
}

#let ring-of(data, ring, style, width) = {
  let diameter = width.pt()
  let radius = diameter / 2
  let inner = radius * 0.62
  let centre = (radius, radius)
  box(width: width, height: width, {
    for piece in ring.slices {
      let commands = ()
      commands.push(curve.move(ring-point(centre, radius, piece.start)))
      commands = ring-arc-commands(commands, centre, radius, piece.start, piece.end)
      commands.push(curve.line(ring-point(centre, inner, piece.end)))
      commands = ring-arc-commands(commands, centre, inner, piece.end, piece.start)
      commands.push(curve.close(mode: "straight"))
      let colours = ring-face(ring, style, piece.key)
      place(top + left, curve(fill: colours.colour, stroke: 1.2pt + style.paper, ..commands))
      let arc-length = (piece.end - piece.start) * 2 * calc.pi * ((radius + inner) / 2)
      if piece.strong and arc-length > 14.0 {
        let point = ring-point(centre, (radius + inner) / 2, (piece.start + piece.end) / 2)
        let face = text.with(size: 8.5pt, weight: "bold", fill: colours.ink)
        place(top + left, dx: point.at(0), dy: point.at(1), box(width: 0pt, height: 0pt, {
          place(center + horizon, face(str(piece.number)))
        }))
      }
    }
    place(center + horizon, box({
      set align(center)
      stack(dir: ttb, spacing: 10pt, text(size: 24pt, weight: "bold", fill: style.ink, ring.printed), text(size: 9.5pt, fill: style.muted, ring.note))
    }))
  })
}


#let ring-row(ring, style, columns, aligns, between, number-width, name-width, index, bar, separate) = {
  let face = if separate { (strong: false, colour: style.rule, ink: style.muted) } else { ring-face(ring, style, bar.key) }
  let weight = if face.strong { "bold" } else { style.label-weight }
  let name-cell = block(width: 100%, {
    set text(fill: style.ink)
    label-text(bar.label, style.label-size, weight, name-width)
  })
  let number-cell = box(width: number-width, height: 14pt, {
    if face.strong {
      place(center + horizon, circle(radius: 7pt, fill: face.colour, stroke: none))
    }
    place(center + horizon, text(size: 8.5pt, weight: if face.strong { "bold" } else { "regular" }, fill: face.ink, str(index + 1)))
  })
  block(width: 100%, above: 0pt, below: 4pt, breakable: false, grid(
    columns: columns,
    column-gutter: between,
    align: aligns,
    if separate { box(width: number-width, height: 14pt, []) } else { number-cell },
    name-cell,
    text(size: style.figure-size, weight: style.figure-weight, fill: style.ink, [#bar.printed]),
    if separate { [] } else { text(size: style.figure-size, weight: weight, fill: style.ink, [#bar.share]) },
  ))
}

#let ring-rows(data, chart, panel, style, prints-share, size) = {
  let ring = chart.ring
  let ring-size = calc.min(size.width * 0.34, 170pt)
  let gutter-ring = 18pt
  let between = 6pt
  let share-gap = 14pt
  let number-width = 16pt
  let figure-face = text.with(size: style.figure-size, weight: style.figure-weight)
  let figure-texts = panel.bars.map(bar => figure-face([#bar.printed])) + panel.separate.map(bar => figure-face([#bar.printed])) + (figure-face([#chart.total]),)
  let figure-width = calc.max(0pt, ..figure-texts.map(one => measure(one).width))
  let share-width = if prints-share { calc.max(0pt, ..panel.bars.map(bar => measure(figure-face([#bar.share])).width)) + share-gap - between } else { 0pt }
  let name-width = size.width - ring-size - gutter-ring - number-width - figure-width - share-width - 3 * between
  let columns = (number-width, name-width, figure-width, share-width)
  let aligns = (center + horizon, left + horizon, right + horizon, right + horizon)
  let rows = ()
  for (index, bar) in panel.bars.enumerate() {
    rows.push(ring-row(ring, style, columns, aligns, between, number-width, name-width, index, bar, false))
  }
  if chart.total != "" {
    rows.push(block(width: 100%, above: 6pt, below: 4pt, breakable: false, {
      place(top + left, line(length: 100%, stroke: style.grid-weight + style.rule))
      v(10pt)
      grid(
        columns: columns,
        column-gutter: between,
        align: aligns,
        grid.cell(colspan: 2, align: left + horizon, text(size: style.figure-size, weight: "bold", fill: style.ink, [#data.report.words.total])),
        text(size: style.figure-size, weight: "bold", fill: style.ink, [#chart.total]),
        [],
      )
    }))
  }
  for (index, bar) in panel.separate.enumerate() {
    rows.push(ring-row(ring, style, columns, aligns, between, number-width, name-width, index, bar, true))
  }
  let right = rows.fold([], (acc, row) => acc + row)
  grid(
    columns: (ring-size, 1fr),
    column-gutter: gutter-ring,
    align: (left + top, left + top),
    ring-of(data, ring, style, ring-size),
    right,
  )
}

#let bars-of(data, table, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  if table.drawn.len() == 0 or table.drawn.at(0).form != "bars" {
    panic("the table " + table.id + " holds no bars chart")
  }
  let chart = table.drawn.at(0)
  let share = table.columns.position(column => column.key == "share")
  let prints-share = share != none and not table.unprinted.contains("share")
  let gutter = 10pt
  for (panel-index, panel) in chart.panels.enumerate() {
    layout(size => {
      let narrow = size.width < narrow-width
      let ring-layout = style.at("ring") and chart.ring != none and size.width >= narrow-width
      if ring-layout {
        ring-rows(data, chart, panel, style, prints-share, size)
      } else {
      let widths = bar-widths(panel, chart.total, prints-share, gutter, size.width, narrow)
      let figures = if prints-share { (widths.figure, widths.share) } else { (widths.figure,) }
      let columns = if narrow { (widths.label, ..figures) } else { (widths.label, widths.plot, ..figures) }
      let aligns = columns.enumerate().map(pair => if pair.at(0) < columns.len() - figures.len() { left + horizon } else { right + horizon })
      let gap = if narrow { 3pt } else { bar-gutter / 2 }
      let row-height-of(bar) = {
        let label-height = measure(block(width: widths.label, label-text(bar.label, style.label-size, style.label-weight, widths.label))).height
        let printed-height = measure(text(size: style.figure-size, weight: style.figure-weight, bar.printed)).height
        let share-height = if prints-share { measure(text(size: style.figure-size, bar.share)).height } else { 0pt }
        calc.max(label-height, printed-height, share-height, 10pt)
      }
      let heading = if panel.heading != "" {
        block(width: 100%, above: if panel-index == 0 { 0pt } else { 8pt }, below: 3pt, align(left, text(size: style.heading-size, fill: style.muted)[#panel.heading]))
      } else { none }
      let credited = panel.bars.any(one => one.credit) or panel.separate.any(one => one.credit)
      let row-cells-of(bar) = {
        if narrow {
          let made = bar-row-cells(data, panel, panel-index, bar, style, 10pt, prints-share, widths.label, 0pt)
          (made.at(0), ..made.slice(2), grid.cell(colspan: columns.len(), made.at(1)))
        } else {
          bar-row-cells(data, panel, panel-index, bar, style, row-height-of(bar), prints-share, widths.label, bar-gutter / 2)
        }
      }
      let row-of(bar) = {
        grid(columns: columns, column-gutter: gutter, row-gutter: 2pt, align: aligns, ..row-cells-of(bar))
      }
      if breaks or narrow {
        [
          #heading
          #if panel.separate.len() == 0 {
            for (index, bar) in panel.bars.enumerate() {
              let row = row-of(bar)
              if index + 1 == panel.bars.len() {
                block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                  v(gap)
                  row
                  v(gap)
                  if chart.total != "" {
                    block(above: bar-gutter / 2, below: 0pt, grid(
                      columns: columns,
                      column-gutter: gutter,
                      row-gutter: bar-gutter,
                      align: aligns,
                      ..bar-total-cells(data, chart.total, prints-share, style, narrow),
                    ))
                  }
                })
              } else {
                block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                  v(gap)
                  row
                  v(gap)
                })
              }
            }
          } else {
            for bar in panel.bars {
              block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                v(gap)
                row-of(bar)
                v(gap)
              })
            }
            if narrow {
              block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                if chart.total != "" {
                  block(above: bar-gutter / 2, below: 0pt, grid(
                    columns: columns,
                    column-gutter: gutter,
                    row-gutter: bar-gutter,
                    align: aligns,
                    ..bar-total-cells(data, chart.total, prints-share, style, narrow),
                  ))
                  v(gap)
                }
                for bar in panel.separate {
                  block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                    v(gap)
                    row-of(bar)
                    v(gap)
                  })
                }
              })
            } else {
              let tail-cells = ()
              if chart.total != "" {
                for cell in bar-total-cells(data, chart.total, prints-share, style, narrow) {
                  tail-cells.push(cell)
                }
              }
              for bar in panel.separate {
                for cell in row-cells-of(bar) {
                  tail-cells.push(cell)
                }
              }
              let tail-grid = grid(
                columns: columns,
                column-gutter: gutter,
                row-gutter: bar-gutter,
                align: aligns,
                ..tail-cells,
              )
              let plot-x = widths.label + gutter
              let plot-width = widths.plot
              let overlay-start = gap + bar-gutter / 2
              block(width: 100%, above: 0pt, below: 0pt, breakable: false, {
                block(above: bar-gutter / 2, below: 0pt, {
                  tail-grid
                  if credited and panel.scale.zero != none {
                    place(top + left, dx: plot-x + panel.scale.zero * plot-width, dy: -overlay-start, line(angle: 90deg, length: measure(tail-grid, width: size.width).height + overlay-start, stroke: style.line-weight + style.axis))
                  }
                })
              })
            }
          }
        ]
      } else {
        let cells = ()
        let rows-height = 0pt
        for (index, bar) in panel.bars.enumerate() {
          let row-height = row-height-of(bar)
          rows-height += row-height + (if index > 0 { bar-gutter } else { 0pt })
          for cell in bar-row-cells(data, panel, panel-index, bar, style, row-height, prints-share, widths.label, bar-gutter / 2) {
            cells.push(cell)
          }
        }
        for cell in bar-total-cells(data, chart.total, prints-share, style, narrow) {
          cells.push(cell)
        }
        for bar in panel.separate {
          for cell in bar-row-cells(data, panel, panel-index, bar, style, row-height-of(bar), prints-share, widths.label, bar-gutter / 2) {
            cells.push(cell)
          }
        }
        let plot-x = widths.label + gutter
        let panel-grid = grid(
          columns: columns,
          column-gutter: gutter,
          row-gutter: bar-gutter,
          align: aligns,
          ..cells,
        )
        [
          #heading
          #block(width: 100%)[
            #place(top + left, dx: plot-x, dy: 0pt, metadata((chart_part: "rows_top", chart_panel: panel-index)))
            #place(top + left, dx: plot-x, dy: rows-height, metadata((chart_part: "rows_bottom", chart_panel: panel-index)))
            #panel-grid
            #if panel.separate.len() > 0 and credited and panel.scale.zero != none {
              place(top + left, dx: plot-x + panel.scale.zero * widths.plot, dy: 0pt, line(angle: 90deg, length: measure(panel-grid, width: size.width).height, stroke: style.line-weight + style.axis))
            }
          ]
        ]
      }
      }
    })
  }
}

#let waterfall-of(data, chart, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  [#block(width: 100%, above: 0pt, below: 0pt, layout(size => {
    let width = size.width
    let columns = chart.steps.len() + 2
    let column = width / columns
    let box-width = column * 0.62
    let plot-height = 110pt
    let figure-values = (chart.base.printed, chart.other.printed, ..chart.steps.map(step => step.printed))
    let figure-height = calc.max(
      0pt,
      ..figure-values.map(value => measure(block(width: column, align(center, text(size: style.figure-size, weight: style.strong-weight, value)))).height),
    )
    let top-band = figure-height + 4pt
    let bottom-band = figure-height + 4pt
    let plot-top = top-band
    let y-of(at) = plot-top + (1 - at) * plot-height
    let center-of(index) = (index + 0.5) * column
    let box-left(index) = center-of(index) - box-width / 2
    let box-right(index) = center-of(index) + box-width / 2
    let chart-height = plot-top + plot-height + bottom-band
    let label-data = (
      (key: "base", label: chart.base_label),
      ..chart.steps.map(step => (key: step.key, label: step.label)),
      (key: "other", label: chart.other_label),
    ).map(entry => (..entry, lines: chart.lines.at(entry.label)))
    let label-block(entry) = block(width: column, align(center, {
      set par(justify: false, leading: 3pt)
      for (line-index, line) in entry.lines.enumerate() {
        if line-index > 0 { linebreak() }
        metadata((chart_part: "label_line", chart_key: entry.key, chart_line: line-index))
        label-text(line, style.label-size, style.label-weight, column)
      }
    }))
    let label-height = calc.max(
      0pt,
      ..label-data.map(entry => measure(label-block(entry)).height),
    )
    let total-height = chart-height + 4pt + label-height
    block(width: width, height: total-height, {
      let marker = style.marker-radius
      if chart.steps.len() > 0 {
        let first = chart.steps.at(0)
        let base-y = y-of(chart.base.at)
        let first-left = box-left(1)
        place(top + left, dx: center-of(0), dy: base-y, metadata((chart_part: "connector_start", chart_key: first.key)))
        place(top + left, dx: first-left, dy: y-of(first.start), metadata((chart_part: "connector_end", chart_key: first.key)))
        place(top + left, dx: center-of(0), dy: base-y, line(length: first-left - center-of(0), stroke: style.connector))
        for (index, step) in chart.steps.enumerate() {
          if index + 1 < chart.steps.len() {
            let next = chart.steps.at(index + 1)
            let col = index + 1
            let start-x = box-right(col)
            let end-x = box-left(col + 1)
            let y = y-of(step.end)
            place(top + left, dx: start-x, dy: y, metadata((chart_part: "connector_start", chart_key: next.key)))
            place(top + left, dx: end-x, dy: y, metadata((chart_part: "connector_end", chart_key: next.key)))
            place(top + left, dx: start-x, dy: y, line(length: end-x - start-x, stroke: style.connector))
          }
        }
        let last-index = chart.steps.len() - 1
        let last-step = chart.steps.at(last-index)
        let last-col = last-index + 1
        let last-right = box-right(last-col)
        let other-x = center-of(columns - 1)
        let last-y = y-of(last-step.end)
        place(top + left, dx: last-right, dy: last-y, metadata((chart_part: "connector_start", chart_key: "other")))
        place(top + left, dx: other-x, dy: y-of(chart.other.at), metadata((chart_part: "connector_end", chart_key: "other")))
        place(top + left, dx: last-right, dy: last-y, line(length: other-x - last-right, stroke: style.connector))
      }
      place(
        top + left,
        dx: center-of(0),
        dy: y-of(chart.base.at),
        metadata((chart_part: "base_mark")),
      )
      place(
        top + left,
        dx: center-of(0) - marker,
        dy: y-of(chart.base.at) - marker,
        circle(radius: marker, fill: style.ink),
      )
      place(
        top + left,
        dx: center-of(columns - 1),
        dy: y-of(chart.other.at),
        metadata((chart_part: "other_mark")),
      )
      place(
        top + left,
        dx: center-of(columns - 1) - marker,
        dy: y-of(chart.other.at) - marker,
        circle(radius: marker, fill: style.ink),
      )
      let base-figure = block(width: column, align(center, text(size: style.figure-size, weight: style.strong-weight, fill: style.ink, chart.base.printed)))
      let other-figure = block(width: column, align(center, text(size: style.figure-size, weight: style.strong-weight, fill: style.ink, chart.other.printed)))
      place(
        top + left,
        dx: center-of(0) - column / 2,
        dy: y-of(chart.base.at) - measure(base-figure).height - marker - 3pt,
        base-figure,
      )
      place(
        top + left,
        dx: center-of(columns - 1) - column / 2,
        dy: y-of(chart.other.at) - measure(other-figure).height - marker - 3pt,
        other-figure,
      )
      for (index, step) in chart.steps.enumerate() {
        let col = index + 1
        let x = center-of(col) - box-width / 2
        let y-start = y-of(step.start)
        let y-end = y-of(step.end)
        let raw-top = calc.min(y-start, y-end)
        let raw-height = calc.abs(y-end - y-start)
        let box-height = calc.max(raw-height, style.bar-min)
        let box-top = if raw-height < style.bar-min { raw-top - (style.bar-min - raw-height) / 2 } else { raw-top }
        let filled = if step.rises { style.rise } else { style.fall-fill }
        let outline = if step.rises { none } else { style.fall-stroke }
        place(
          top + left,
          dx: x,
          dy: box-top,
          [
            #metadata((chart_part: "step", chart_key: step.key, chart_rises: step.rises, chart_width: box-width.pt(), chart_height: box-height.pt()))
            #rect(width: box-width, height: box-height, fill: filled, stroke: outline, radius: style.radius)
          ],
        )
        place(top + left, dx: center-of(col), dy: box-top + box-height / 2, metadata((chart_part: "step_middle", chart_key: step.key)))
        place(top + left, dx: x, dy: y-start, metadata((chart_part: "step_start", chart_key: step.key)))
        place(top + left, dx: x + box-width, dy: y-end, metadata((chart_part: "step_end", chart_key: step.key)))
        let figure = block(width: column, align(center, text(size: style.figure-size, weight: style.figure-weight, fill: if step.rises { style.rise } else { style.fall }, step.printed)))
        let figure-height = measure(figure).height
        let figure-y = if step.rises { box-top - figure-height - 3pt } else { box-top + box-height + 4pt }
        place(top + left, dx: center-of(col) - column / 2, dy: figure-y, figure)
      }
      for (index, entry) in label-data.enumerate() {
        let cell = label-block(entry)
        let cell-height = measure(cell).height
        place(top + left, dx: index * column, dy: chart-height + 4pt, cell)
        place(top + left, dx: index * column, dy: chart-height + 4pt, metadata((chart_part: "label", chart_key: entry.key)))
        place(top + left, dx: (index + 1) * column, dy: chart-height + 4pt, metadata((chart_part: "label_end", chart_key: entry.key)))
        place(top + left, dx: center-of(index), dy: chart-height + 4pt + cell-height / 2, metadata((chart_part: "label_middle", chart_key: entry.key)))
      }
    })
  })) <ecosemantic-waterfall>]
}


#let chart-rows(widths, head, rows, style) = {
  let columns = widths.len()
  let span-of(row) = if type(row) == array { 0 } else { row.at("span", default: 0) }
  let cells-of(row) = if type(row) == array { row } else { row.at("cells", default: ()) }
  let fill-of(row) = if type(row) == array { none } else { row.at("fill", default: none) }
  let rule-of(row) = if type(row) == array { false } else { row.at("rule", default: false) }
  let band-of(row) = if type(row) == array { false } else { row.at("band", default: false) }
  let content-of(row) = if type(row) == array { [] } else { row.at("content", default: []) }
  let span-width(span) = {
    let width = 0pt
    for index in range(calc.min(span, columns)) { width += widths.at(index) }
    width
  }
  let measure-row(row) = {
    let span = span-of(row)
    if span > 0 {
      let width = span-width(span)
      (measure(block(width: calc.max(0pt, width - 4pt), content-of(row))).height,)
    } else {
      cells-of(row).enumerate().map(pair => {
        let index = pair.at(0)
        let content = pair.at(1)
        measure(block(width: calc.max(0pt, widths.at(index) - 4pt), content)).height
      })
    }
  }
  let all-rows = head + rows
  let height-of(row) = if type(row) == dictionary and row.at("height", default: none) != none {
    row.at("height")
  } else {
    calc.max(0pt, ..measure-row(row)) + 10pt
  }
  let heights = all-rows.map(row => height-of(row))
  let drawn-cell(content, width, height, fill, rule, row-index, col-index) = box(width: width, height: height, {
    place(left + top, dx: 0pt, dy: 0pt, metadata((chart_part: "cell", chart_row: row-index, chart_column: col-index, chart_filled: fill != none)))
    place(left + top, dx: width, dy: 0pt, metadata((chart_part: "cell_end", chart_row: row-index, chart_column: col-index, chart_filled: fill != none)))
    place(left + top, dx: width / 2, dy: height / 2, metadata((chart_part: "cell_middle", chart_row: row-index, chart_column: col-index)))
    if fill != none {
      place(left + top, dx: 0pt, dy: 0pt, rect(width: width, height: height, fill: fill))
    }
    if rule {
      place(left + top, dx: 0pt, dy: height - style.grid-weight, line(length: width, stroke: style.grid-weight + style.rule))
    }
    let inner-width = calc.max(0pt, width - 4pt)
    let natural-height = measure(block(width: inner-width, content)).height
    if natural-height < 1pt {
      place(left + top, dx: 2pt, dy: 0pt, block(width: inner-width, height: height, content))
    } else {
      place(left + top, dx: 2pt, dy: 0pt, block(width: inner-width, height: height, align(horizon, content)))
    }
  })
  let head-cells = ()
  for (row-index, row) in head.enumerate() {
    let height = heights.at(row-index)
    let fill = fill-of(row)
    let rule = rule-of(row)
    let span = span-of(row)
    if span > 0 {
      head-cells.push(table.cell(
        colspan: span,
        drawn-cell(content-of(row), span-width(span), height, fill, rule, row-index, 0),
      ))
    } else {
      for (col-index, content) in cells-of(row).enumerate() {
        head-cells.push(table.cell(
          drawn-cell(content, widths.at(col-index), height, fill, rule, row-index, col-index),
        ))
      }
    }
  }
  let body-cells = ()
  for (row-index, row) in rows.enumerate() {
    let full-index = head.len() + row-index
    let height = heights.at(full-index)
    let fill = fill-of(row)
    let rule = rule-of(row)
    let span = span-of(row)
    let cells = if span > 0 {
      (
        table.cell(
          colspan: span,
          drawn-cell(content-of(row), span-width(span), height, fill, rule, full-index, 0),
        ),
      )
    } else {
      cells-of(row).enumerate().map(pair => table.cell(
        drawn-cell(pair.at(1), widths.at(pair.at(0)), height, fill, rule, full-index, pair.at(0)),
      ))
    }
    if band-of(row) {
      body-cells.push(table.header(level: 2, repeat: true, ..cells))
    } else {
      for cell in cells { body-cells.push(cell) }
    }
  }
  table(
    columns: widths,
    rows: heights,
    column-gutter: 0pt,
    row-gutter: 0pt,
    stroke: none,
    inset: 0pt,
    table.header(..head-cells, repeat: true),
    ..body-cells,
  )
}

#let chart-columns(width, figure-columns) = {
  let widest(contents) = calc.max(0pt, ..contents.map(content => measure(content).width))
  let fixed = figure-columns.enumerate().map(pair => widest(pair.at(1)) + (if pair.at(0) == 0 { 4pt } else { 10pt }))
  let fixed-total = 0pt
  for one in fixed { fixed-total += one }
  let rest = width - fixed-total
  let label = rest * 1.4 / 4.6
  let plot = rest * 3.2 / 4.6
  (label, plot, ..fixed)
}

#let chart-narrow-row(widths, name, figures, plot, fill, rule) = {
  let cells = (name,)
  for figure in figures { cells.push(figure) }
  let line = grid(
    columns: (1fr, widths.at(2), widths.at(3)),
    column-gutter: 0pt,
    align: (left + horizon, right + horizon, right + horizon),
    ..cells,
  )
  let row-width = 0pt
  for width in widths { row-width += width }
  let inner = calc.max(0pt, row-width - 4pt)
  let line-height = measure(block(width: inner, line)).height
  let height = 22pt + line-height
  let body = block(width: 100%, height: height, {
    place(left + top, dx: 0pt, dy: 3pt, block(width: inner, line))
    place(left + top, dx: 0pt, dy: 5pt + line-height, block(width: inner, height: 14pt, if plot != none { plot } else { [] }))
  })
  (
    span: widths.len(),
    content: body,
    height: height,
    fill: fill,
    rule: rule,
  )
}

#let narrow-plot(plot) = block(width: 100%, height: 14pt, plot)


#let name-width(widths, narrow) = if narrow {
  widths.at(0) + widths.at(1) - 4pt
} else {
  widths.at(0) - 4pt
}

#let steps-label-cell(key, label, style, width) = [
  #place(top + left, metadata((chart_part: "label", chart_key: key)))
  #label-text(label, style.label-size, style.label-weight, width)#metadata((chart_part: "label_end", chart_key: key))
]

#let steps-marker-cell(at, part, key, style) = box(width: 100%, height: 100%, layout(size => {
  let width = size.width
  let height = size.height
  let middle = height / 2
  place(left + top, dx: 0pt, metadata((chart_part: "plot_left", chart_key: key)))
  place(left + top, dx: width, metadata((chart_part: "plot_right", chart_key: key)))
  let x = at * width
  if part == "base_mark" {
    place(left + top, dx: x, dy: middle, line(angle: 90deg, length: height - middle, stroke: style.connector))
    place(left + top, dx: x, dy: height, metadata((chart_part: "run_bottom", chart_key: key)))
  } else {
    place(left + top, dx: x, dy: 0pt, line(angle: 90deg, length: middle, stroke: style.connector))
    place(left + top, dx: x, dy: 0pt, metadata((chart_part: "run_top", chart_key: key)))
  }
  place(left + top, dx: x, dy: middle, metadata((chart_part: "run_mid", chart_key: key)))
  place(left + top, dx: x, dy: middle, metadata((chart_part: part, chart_key: key)))
  let marker = style.marker-radius
  place(left + top, dx: x - marker, dy: middle - marker, rect(width: 2 * marker, height: 2 * marker, fill: style.ink, radius: 0.5pt))
}))

#let steps-plot-cell(step, style) = box(width: 100%, height: 100%, layout(size => {
  let width = size.width
  let height = size.height
  let middle = height / 2
  place(left + top, dx: 0pt, metadata((chart_part: "plot_left", chart_key: step.key)))
  place(left + top, dx: width, metadata((chart_part: "plot_right", chart_key: step.key)))
  let start-x = step.start * width
  let end-x = step.end * width
  place(left + top, dx: start-x, dy: 0pt, line(angle: 90deg, length: middle, stroke: style.connector))
  place(left + top, dx: end-x, dy: middle, line(angle: 90deg, length: height - middle, stroke: style.connector))
  place(left + top, dx: start-x, dy: 0pt, metadata((chart_part: "run_top", chart_key: step.key)))
  place(left + top, dx: end-x, dy: height, metadata((chart_part: "run_bottom", chart_key: step.key)))
  place(left + top, dx: start-x, dy: middle, metadata((chart_part: "run_start_mid", chart_key: step.key)))
  place(left + top, dx: end-x, dy: middle, metadata((chart_part: "run_end_mid", chart_key: step.key)))
  if step.start == step.end {
    let marker = style.marker-radius * 0.75
    place(left + top, dx: start-x, dy: middle, metadata((chart_part: "step_zero", chart_key: step.key)))
    place(left + top, dx: start-x - marker, dy: middle - marker, circle(radius: marker, fill: style.paper, stroke: style.line-weight + style.ink))
  } else {
    let first = calc.min(step.start, step.end)
    let span = calc.abs(step.end - step.start)
    let x = first * width
    let w = calc.max(span * width, style.bar-min)
    let filled = if step.rises { style.rise } else { style.fall-fill }
    let outline = if step.rises { none } else { style.fall-stroke }
    place(left + top, dx: x, dy: middle - 3pt, rect(width: w, height: 6pt, fill: filled, stroke: outline, radius: style.radius))
    place(left + top, dx: start-x, dy: middle, metadata((chart_part: "step_start", chart_key: step.key)))
    place(left + top, dx: end-x, dy: middle, metadata((chart_part: "step_end", chart_key: step.key)))
  }
}))

#let steps-of(data, chart, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  layout(size => {
    let change-head = text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.variation]
    let running-head = text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.running]
    let change-cell(step) = {
      let change-fill = if step.start == step.end { style.ink } else if step.rises { style.rise } else { style.fall }
      align(right, box({
        place(top + left, metadata((chart_part: "change_start", chart_key: step.key)))
        place(top + right, metadata((chart_part: "change_end", chart_key: step.key)))
        text(size: style.figure-size, fill: change-fill, step.printed)
      }))
    }
    let running-cell(key, value) = align(right, box({
      place(top + left, metadata((chart_part: "running_start", chart_key: key)))
      place(top + right, metadata((chart_part: "running_end", chart_key: key)))
      text(size: style.figure-size, weight: style.strong-weight, fill: style.ink, value)
    }))
    let change-texts = (change-head,) + chart.steps.map(step => text(size: style.figure-size, step.printed))
    let running-texts = (
      running-head,
      text(size: style.figure-size, weight: style.strong-weight, chart.base.printed),
      text(size: style.figure-size, weight: style.strong-weight, chart.other.printed),
      ..chart.steps.map(step => text(size: style.figure-size, weight: style.strong-weight, step.running)),
    )
    let widths = chart-columns(size.width, (change-texts, running-texts))
    let narrow = size.width < narrow-width
    let head = if narrow {
      (
        chart-narrow-row(
          widths,
          align(left, text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.stage]),
          (align(right, change-head), align(right, running-head)),
          none,
          none,
          false,
        ),
        chart-narrow-row(
          widths,
          steps-label-cell("base", chart.base_label, style, name-width(widths, narrow)),
          ([], running-cell("base", chart.base.printed)),
          narrow-plot(steps-marker-cell(chart.base.at, "base_mark", "base", style)),
          style.base-fill,
          true,
        ),
      )
    } else {
      (
        (
          cells: (
            align(left, text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.stage]),
            [],
            align(right, change-head),
            align(right, running-head),
          ),
          fill: none,
          rule: false,
        ),
        (
          cells: (
            steps-label-cell("base", chart.base_label, style, name-width(widths, narrow)),
            steps-marker-cell(chart.base.at, "base_mark", "base", style),
            [],
            running-cell("base", chart.base.printed),
          ),
          fill: style.base-fill,
          rule: true,
        ),
      )
    }
    let rows = ()
    for step in chart.steps {
      rows.push(if narrow {
        chart-narrow-row(
          widths,
          steps-label-cell(step.key, step.label, style, name-width(widths, narrow)),
          (change-cell(step), running-cell(step.key, step.running)),
          narrow-plot(steps-plot-cell(step, style)),
          none,
          true,
        )
      } else {
        (
          cells: (
            steps-label-cell(step.key, step.label, style, name-width(widths, narrow)),
            steps-plot-cell(step, style),
            change-cell(step),
            running-cell(step.key, step.running),
          ),
          fill: none,
          rule: true,
        )
      })
    }
    rows.push(if narrow {
      chart-narrow-row(
        widths,
        steps-label-cell("other", chart.other_label, style, name-width(widths, narrow)),
        ([], running-cell("other", chart.other.printed)),
        narrow-plot(steps-marker-cell(chart.other.at, "other_mark", "other", style)),
        style.base-fill,
        false,
      )
    } else {
      (
        cells: (
          steps-label-cell("other", chart.other_label, style, name-width(widths, narrow)),
          steps-marker-cell(chart.other.at, "other_mark", "other", style),
          [],
          running-cell("other", chart.other.printed),
        ),
        fill: style.base-fill,
        rule: false,
      )
    })
    if breaks {
      [ #chart-rows(widths, head, rows, style) ]
    } else {
      [ #block(width: 100%, breakable: false, chart-rows(widths, head, rows, style)) ]
    }
  })
}

#let points-axis-cell(panel, style) = layout(size => {
  let width = size.width
  let items = panel.scale.ticks.map(tick => {
    let label = text(size: style.axis-size, fill: style.muted, tick.printed)
    let label-width = measure(label).width
    let x = calc.max(0pt, calc.min(width - label-width, tick.at * width - label-width / 2))
    (tick: tick, label: label, width: label-width, x: x)
  })
  let last-top = -1000pt
  let last-bottom = -1000pt
  let placed = ()
  let two-lines = false
  for item in items {
    let row = 0
    if item.x < last-top + 2pt { row = 1 }
    if row == 1 and item.x < last-bottom + 2pt { row = 0 }
    let x = item.x
    if row == 0 {
      if x < last-top + 2pt { x = last-top + 2pt }
      if x + item.width > width { x = calc.max(0pt, width - item.width) }
      last-top = x + item.width
    } else {
      two-lines = true
      if x < last-bottom + 2pt { x = last-bottom + 2pt }
      if x + item.width > width { x = calc.max(0pt, width - item.width) }
      last-bottom = x + item.width
    }
    let y = if row == 0 { 2pt } else { 12pt }
    placed.push((x: x, y: y, label: item.label, tick: item.tick, width: item.width))
  }
  let height = if two-lines { 22pt } else { 12pt }
  box(width: width, height: height, {
    for one in placed {
      place(left + top, dx: one.x, dy: one.y, one.label)
      place(left + top, dx: one.x, dy: one.y, metadata((chart_part: "tick", chart_tick: one.tick.printed, chart_width: one.width.pt())))
    }
  })
})

#let points-plot-cell(panel, band, point, style) = box(width: 100%, height: 100%, layout(size => {
  let width = size.width
  let height = size.height
  let middle = height / 2
  place(left + top, dx: 0pt, metadata((chart_part: "plot_left", chart_key: point.key)))
  place(left + top, dx: width, metadata((chart_part: "plot_right", chart_key: point.key)))
  for tick in panel.scale.ticks {
    place(left + top, dx: tick.at * width, dy: 0pt, line(angle: 90deg, length: height, stroke: style.grid-weight + style.rule))
    place(left + top, dx: tick.at * width, dy: 0pt, metadata((chart_part: "grid_top", chart_tick: tick.printed, chart_key: point.key)))
    place(left + top, dx: tick.at * width, dy: height, metadata((chart_part: "grid_bottom", chart_tick: tick.printed, chart_key: point.key)))
  }
  place(left + top, dx: panel.base_at * width, dy: 0pt, line(angle: 90deg, length: height, stroke: style.connector))
  place(left + top, dx: panel.base_at * width, dy: 0pt, metadata((chart_part: "base_top", chart_key: point.key)))
  place(left + top, dx: panel.base_at * width, dy: height, metadata((chart_part: "base_bottom", chart_key: point.key)))
  if point.at != none {
    let at = point.at
    let marker = style.marker-radius
    let first = calc.min(panel.base_at, at)
    let span = calc.abs(at - panel.base_at)
    if point.change != "" {
      place(left + top, dx: first * width, dy: middle, line(length: span * width, stroke: style.line-weight + style.ink))
      place(left + top, dx: first * width, dy: middle, metadata((chart_part: "point_line", chart_key: point.key)))
    }
    place(left + top, dx: at * width, dy: middle, metadata((chart_part: "point", chart_key: point.key, chart_base: point.base, chart_mark: if point.base { "square" } else { band.mark })))
    if point.base {
      place(left + top, dx: at * width - marker, dy: middle - marker, rect(width: 2 * marker, height: 2 * marker, fill: style.ink, radius: 0.5pt))
    } else if band.mark == "dot" {
      place(left + top, dx: at * width - marker, dy: middle - marker, circle(radius: marker, fill: style.rise))
    } else if band.mark == "diamond" {
      place(left + top, dx: at * width - marker, dy: middle - marker, polygon((marker, 0pt), (2 * marker, marker), (marker, 2 * marker), (0pt, marker), fill: style.paper, stroke: style.point-stroke))
    } else {
      place(left + top, dx: at * width - marker, dy: middle - marker, polygon((marker, 0pt), (2 * marker, 2 * marker), (0pt, 2 * marker), fill: style.paper, stroke: style.point-stroke))
    }
  }
}))

#let points-row-cells(data, panel, band, point, style, width) = {
  let label = [
    #place(top + left, metadata((chart_part: "label", chart_key: point.key)))
    #label-text(point.label, style.label-size, style.label-weight, width)#metadata((chart_part: "label_end", chart_key: point.key))
  ]
  let plot = points-plot-cell(panel, band, point, style)
  let printed = align(right, box({
    place(top + left, metadata((chart_part: "value_start", chart_key: point.key)))
    place(top + right, metadata((chart_part: "value_end", chart_key: point.key)))
    text(size: style.figure-size, weight: style.figure-weight, fill: style.ink)[#point.printed]
  }))
  let change = if point.base {
    align(right, box({
      place(top + left, metadata((chart_part: "change_start", chart_key: point.key)))
      place(top + right, metadata((chart_part: "change_end", chart_key: point.key)))
      text(size: style.figure-size, weight: style.figure-weight, fill: style.ink)[#data.report.words.base]
    }))
  } else if point.change != "" {
    align(right, box({
      place(top + left, metadata((chart_part: "change_start", chart_key: point.key)))
      place(top + right, metadata((chart_part: "change_end", chart_key: point.key)))
      text(size: style.figure-size, weight: style.figure-weight, fill: style.ink)[#point.change]
    }))
  } else {
    []
  }
  (label, plot, printed, change)
}

#let points-of(data, chart, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  for (panel-index, panel) in chart.panels.enumerate() {
    if panel.heading != "" {
      block(width: 100%, above: if panel-index == 0 { 0pt } else { 8pt }, below: 3pt, align(left, text(size: style.heading-size, fill: style.muted)[#panel.heading]))
    }
    layout(size => {
      let value-head = panel.unit
      let value-head-content = text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#value-head]
      let change-head-content = text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.change]
      let all-points = ()
      for band in panel.bands {
        for point in band.points { all-points.push(point) }
      }
      let value-texts = (value-head-content,) + all-points.map(point => text(size: style.figure-size, weight: style.figure-weight, point.printed))
      let change-texts = (
        change-head-content,
        text(size: style.figure-size, weight: style.figure-weight, data.report.words.base),
        ..all-points.filter(point => point.change != "").map(point => text(size: style.figure-size, weight: style.figure-weight, point.change)),
      )
      let widths = chart-columns(size.width, (value-texts, change-texts))
      let narrow = size.width < narrow-width
      let point-row(cells, fill, rule) = if narrow {
        chart-narrow-row(
          widths,
          cells.at(0),
          (cells.at(2), cells.at(3)),
          narrow-plot(cells.at(1)),
          fill,
          rule,
        )
      } else {
        (cells: cells, fill: fill, rule: rule)
      }
      let head = if narrow {
        (
          chart-narrow-row(
            widths,
            align(left, text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.case]),
            (align(right, value-head-content), align(right, change-head-content)),
            points-axis-cell(panel, style),
            none,
            true,
          ),
        )
      } else {
        (
          (
            cells: (
              align(left, text(size: style.heading-size, weight: style.header-weight, fill: style.muted)[#data.report.words.case]),
              points-axis-cell(panel, style),
              align(right, value-head-content),
              align(right, change-head-content),
            ),
            fill: none,
            rule: true,
          ),
        )
      }
      let base-row = none
      for band in panel.bands {
        for point in band.points {
          if point.base and base-row == none {
            base-row = point-row(points-row-cells(data, panel, band, point, style, name-width(widths, narrow)), style.base-fill, true)
          }
        }
      }
      if breaks and base-row != none { head.push(base-row) }
      let rows = ()
      for band in panel.bands {
        if band.title != "" or band.note != "" {
          rows.push((
            span: 4,
            band: true,
            content: grid(
              columns: (1fr, auto),
              column-gutter: style.gutter,
              align: (left + horizon, right + horizon),
              text(size: style.heading-size, weight: style.header-weight, fill: style.rise, upper(band.title)),
              text(size: style.axis-size, fill: style.muted, band.note),
            ),
            fill: none,
            rule: false,
          ))
        }
        for point in band.points {
          if breaks and point.base { continue }
          rows.push(point-row(
            points-row-cells(data, panel, band, point, style, name-width(widths, narrow)),
            if point.base { style.base-fill } else { none },
            true,
          ))
        }
      }
      if breaks {
        [ #chart-rows(widths, head, rows, style) ]
      } else {
        [ #block(width: 100%, breakable: false, chart-rows(widths, head, rows, style)) ]
      }
    })
  }
}

#let distribution-of(data, chart, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  for (panel-index, panel) in chart.panels.enumerate() {
    let panel-heading = if panel.heading != "" {
      block(width: 100%, above: if panel-index == 0 { 0pt } else { 8pt }, below: 6pt, align(left, text(size: style.heading-size, fill: style.muted)[#panel.heading]))
    } else { none }
    let panel-plot = block(width: 100%, above: 0pt, below: 0pt, layout(size => {
      let width = size.width
      let count-labels = panel.counts.map(tick => text(size: style.axis-size, fill: style.muted, tick.printed))
      let count-width = calc.max(0pt, ..count-labels.map(label => measure(label).width))
      let plot-left = count-width + style.gutter
      let plot-width = calc.max(20pt, width - plot-left)
      let plot-height = 100pt
      let low-label = text(size: style.figure-size, weight: style.figure-weight, fill: style.ink, panel.low.printed)
      let high-label = text(size: style.figure-size, weight: style.figure-weight, fill: style.ink, panel.high.printed)
      let central-label = text(size: style.figure-size, weight: style.figure-weight, fill: style.ink, data.report.words.central)
      let low-width = measure(low-label).width
      let high-width = measure(high-label).width
      let central-width = measure(central-label).width
      let band-left = plot-left + panel.low.at * plot-width
      let band-right = plot-left + panel.high.at * plot-width
      let low-x = calc.max(0pt, calc.min(width - low-width, band-left - low-width / 2))
      let high-x = calc.max(0pt, calc.min(width - high-width, band-right - high-width / 2))
      let central-x = calc.max(0pt, calc.min(width - central-width, (band-left + band-right) / 2 - central-width / 2))
      let combined = band-right - band-left < low-width + central-width + high-width
      let combined-label = text(size: style.figure-size, weight: style.figure-weight, fill: style.ink, panel.low.printed + " – " + panel.high.printed + " · " + data.report.words.central)
      let combined-width = measure(combined-label).width
      let combined-x = calc.max(0pt, calc.min(width - combined-width, (band-left + band-right) / 2 - combined-width / 2))
      let band-label-height = if combined {
        measure(combined-label).height
      } else {
        calc.max(measure(low-label).height, measure(high-label).height, measure(central-label).height)
      }
      let band-line-y = band-label-height + 3pt
      let median-label = text(size: style.figure-size, weight: style.strong-weight, fill: style.ink, data.report.words.median + " " + panel.median.printed)
      let median-width = measure(median-label).width
      let median-label-height = measure(median-label).height
      let median-x = calc.max(plot-left, calc.min(plot-left + plot-width - median-width, plot-left + panel.median.at * plot-width - median-width / 2))
      let has-reported = panel.reported != none
      let reported-label = if has-reported {
        text(size: style.figure-size, weight: style.strong-weight, fill: style.rise, data.report.words.reported + " " + panel.reported.printed)
      } else {
        []
      }
      let reported-width = if has-reported { measure(reported-label).width } else { 0pt }
      let reported-height = if has-reported { measure(reported-label).height } else { 0pt }
      let reported-x = if has-reported {
        calc.max(plot-left, calc.min(plot-left + plot-width - reported-width, plot-left + panel.reported.at * plot-width - reported-width / 2))
      } else {
        plot-left
      }
      let meet = has-reported and reported-x < median-x + median-width + 6pt and median-x < reported-x + reported-width + 6pt
      let first-label-y = band-line-y + 4pt
      let reported-y = first-label-y
      let median-y = if meet { first-label-y + reported-height + 3pt } else { first-label-y }
      let labels-bottom = calc.max(median-y + median-label-height, if has-reported { reported-y + reported-height } else { 0pt })
      let plot-top = labels-bottom + 3pt
      let plot-bottom = plot-top + plot-height
      let tick-items = panel.scale.ticks.map(tick => {
        let label = text(size: style.axis-size, fill: style.muted, tick.printed)
        let label-width = measure(label).width
        let x = calc.max(plot-left, calc.min(plot-left + plot-width - label-width, plot-left + tick.at * plot-width - label-width / 2))
        (tick: tick, label: label, width: label-width, x: x)
      })
      let last-top = -1000pt
      let last-bottom = -1000pt
      let placed-ticks = ()
      let two-lines = false
      for item in tick-items {
        let row = 0
        if item.x < last-top + 2pt { row = 1 }
        if row == 1 and item.x < last-bottom + 2pt { row = 0 }
        let x = item.x
        if row == 0 {
          if x < last-top + 2pt { x = last-top + 2pt }
          if x + item.width > plot-left + plot-width { x = calc.max(plot-left, plot-left + plot-width - item.width) }
          last-top = x + item.width
        } else {
          two-lines = true
          if x < last-bottom + 2pt { x = last-bottom + 2pt }
          if x + item.width > plot-left + plot-width { x = calc.max(plot-left, plot-left + plot-width - item.width) }
          last-bottom = x + item.width
        }
        placed-ticks.push((x: x, row: row, label: item.label, tick: item.tick, width: item.width))
      }
      let axis-height = if two-lines { 26pt } else { 16pt }
      let total-height = plot-bottom + axis-height
      block(width: width, height: total-height, {
        if combined {
          place(left + top, dx: combined-x, dy: 0pt, combined-label)
          place(left + top, dx: combined-x, dy: 0pt, metadata((chart_part: "label", chart_key: "band")))
          place(left + top, dx: combined-x + combined-width, dy: 0pt, metadata((chart_part: "label_end", chart_key: "band")))
        } else {
          place(left + top, dx: low-x, dy: 0pt, low-label)
          place(left + top, dx: low-x, dy: 0pt, metadata((chart_part: "label", chart_key: "low")))
          place(left + top, dx: low-x + low-width, dy: 0pt, metadata((chart_part: "label_end", chart_key: "low")))
          place(left + top, dx: high-x, dy: 0pt, high-label)
          place(left + top, dx: high-x, dy: 0pt, metadata((chart_part: "label", chart_key: "high")))
          place(left + top, dx: high-x + high-width, dy: 0pt, metadata((chart_part: "label_end", chart_key: "high")))
          place(left + top, dx: central-x, dy: 0pt, central-label)
          place(left + top, dx: central-x, dy: 0pt, metadata((chart_part: "label", chart_key: "central")))
          place(left + top, dx: central-x + central-width, dy: 0pt, metadata((chart_part: "label_end", chart_key: "central")))
        }
        place(left + top, dx: band-left, dy: band-line-y, line(length: calc.max(band-right - band-left, 0.5pt), stroke: style.line-weight + style.ink))
        place(left + top, dx: band-left, dy: band-line-y - 3pt, line(angle: 90deg, length: 6pt, stroke: style.line-weight + style.ink))
        place(left + top, dx: band-right, dy: band-line-y - 3pt, line(angle: 90deg, length: 6pt, stroke: style.line-weight + style.ink))
        place(left + top, dx: band-left, dy: band-line-y, metadata((chart_part: "band_low")))
        place(left + top, dx: band-right, dy: band-line-y, metadata((chart_part: "band_high")))
        place(left + top, dx: 0pt, dy: band-label-height, metadata((chart_part: "band_label_bottom")))
        place(left + top, dx: median-x, dy: median-y, median-label)
        place(left + top, dx: median-x, dy: median-y, metadata((chart_part: "label", chart_key: "median")))
        place(left + top, dx: median-x, dy: median-y + median-label-height, metadata((chart_part: "label_bottom", chart_key: "median")))
        place(left + top, dx: median-x + median-width, dy: median-y, metadata((chart_part: "label_end", chart_key: "median")))
        if has-reported {
          place(left + top, dx: reported-x, dy: reported-y, reported-label)
          place(left + top, dx: reported-x, dy: reported-y, metadata((chart_part: "label", chart_key: "reported")))
          place(left + top, dx: reported-x, dy: reported-y + reported-height, metadata((chart_part: "label_bottom", chart_key: "reported")))
          place(left + top, dx: reported-x + reported-width, dy: reported-y, metadata((chart_part: "label_end", chart_key: "reported")))
        }
        for (tick-index, tick) in panel.counts.enumerate() {
          let y = plot-top + (1 - tick.at) * plot-height
          let stroke = if tick.at == 0 { style.line-weight + style.axis } else { style.grid-weight + style.rule }
          place(left + top, dx: plot-left, dy: y, line(length: plot-width, stroke: stroke))
          let label = text(size: style.axis-size, fill: style.muted, tick.printed)
          let label-width = measure(label).width
          let label-height = measure(label).height
          place(left + top, dx: 0pt, dy: y - label-height / 2, block(width: count-width, align(right, label)))
          place(left + top, dx: count-width - label-width, dy: y - label-height / 2, metadata((chart_part: "count_tick", chart_tick: tick.printed)))
        }
        for (bin-index, bin) in panel.bins.enumerate() {
          let start = bin.at(0)
          let end = bin.at(1)
          let height = bin.at(2)
          if height > 0 {
            let x = plot-left + start * plot-width
            let w = (end - start) * plot-width
            let drawn-width = if w > 3pt { w - 0.6pt } else { w }
            let h = height * plot-height
            place(left + top, dx: x, dy: plot-bottom - h, rect(width: drawn-width, height: h, fill: style.bin))
            place(left + top, dx: x, dy: plot-bottom - h, metadata((chart_part: "bin", chart_bin: bin-index, chart_width: drawn-width.pt(), chart_bin_width: w.pt())))
          }
        }
        place(left + top, dx: plot-left + panel.median.at * plot-width, dy: plot-top, line(angle: 90deg, length: plot-height, stroke: style.halo))
        place(left + top, dx: plot-left + panel.median.at * plot-width, dy: plot-top, line(angle: 90deg, length: plot-height, stroke: style.line-weight + style.ink))
        place(left + top, dx: plot-left + panel.median.at * plot-width, dy: plot-top, metadata((chart_part: "median")))
        place(left + top, dx: plot-left + panel.median.at * plot-width, dy: plot-bottom, metadata((chart_part: "median_bottom")))
        if has-reported {
          place(left + top, dx: plot-left + panel.reported.at * plot-width, dy: plot-top, line(angle: 90deg, length: plot-height, stroke: style.halo))
          place(left + top, dx: plot-left + panel.reported.at * plot-width, dy: plot-top, line(angle: 90deg, length: plot-height, stroke: style.reported-line))
          place(left + top, dx: plot-left + panel.reported.at * plot-width, dy: plot-top, metadata((chart_part: "reported")))
          place(left + top, dx: plot-left + panel.reported.at * plot-width, dy: plot-bottom, metadata((chart_part: "reported_bottom")))
        }
        place(left + top, dx: plot-left, dy: plot-bottom, line(length: plot-width, stroke: style.line-weight + style.axis))
        place(left + top, dx: plot-left, dy: plot-top, metadata((chart_part: "plot_left")))
        place(left + top, dx: plot-left + plot-width, dy: plot-top, metadata((chart_part: "plot_right")))
        place(left + top, dx: plot-left, dy: plot-bottom, metadata((chart_part: "plot_bottom")))
        place(left + top, dx: 0pt, dy: total-height, metadata((chart_part: "block_bottom")))
        for item in placed-ticks {
          let y = if item.row == 0 { plot-bottom + 3pt } else { plot-bottom + 13pt }
          place(left + top, dx: item.x, dy: y, item.label)
          place(left + top, dx: item.x, dy: y, metadata((chart_part: "tick", chart_tick: item.tick.printed, chart_width: item.width.pt())))
          place(left + top, dx: item.x, dy: y, metadata((chart_part: "label", chart_key: "tick-" + item.tick.printed)))
          place(left + top, dx: item.x + item.width, dy: y, metadata((chart_part: "label_end", chart_key: "tick-" + item.tick.printed)))
        }
      })
    }))
    let panel-note = block(width: 100%, above: 3pt, text(size: style.axis-size, fill: style.muted)[#panel.note])
    let panel-body = [#panel-heading#panel-plot#panel-note]
    if breaks {
      block(width: 100%, breakable: false, panel-body)
    } else {
      panel-body
    }
  }
}

#let interval-plot(data, row, style) = box(width: 100%, height: 10pt, {
  place(left + horizon, box(width: 100%, height: style.interval-height, fill: style.track, radius: style.radius))
  layout(size => {
    let width = size.width
    place(left + top, dx: 0pt, metadata((chart_part: "interval_plot_left", chart_key: row.key)))
    place(left + top, dx: width, metadata((chart_part: "interval_plot_right", chart_key: row.key)))
    place(left + horizon, dx: row.low * width, rect(
      width: (row.high - row.low) * width,
      height: style.interval-height,
      fill: style.interval-band,
      radius: style.radius,
    ))
    place(left + horizon, dx: row.mid * width, rect(width: style.mark-weight, height: style.interval-height, fill: style.interval-mark))
    place(left + top, dx: row.low * width, metadata((chart_part: "interval_low", chart_key: row.key)))
    place(left + top, dx: row.mid * width, metadata((chart_part: "interval_mid", chart_key: row.key)))
    place(left + top, dx: row.high * width, metadata((chart_part: "interval_high", chart_key: row.key)))
  })
})

#let interval-axis(scale, style) = box(width: 100%, height: 14pt, {
  layout(size => {
    let width = size.width
    let offset = -2pt
    place(left + top, dy: offset, line(length: 100%, stroke: style.grid-weight + style.axis))
    for tick in scale.ticks {
      let x = tick.at * width
      place(left + top, dx: x, dy: offset, line(angle: 90deg, length: 3pt, stroke: style.grid-weight + style.axis))
      let label = text(size: style.axis-size, fill: style.axis)[#tick.printed]
      let label-width = measure(label).width
      let label-x = calc.max(0pt, calc.min(width - label-width, x - label-width / 2))
      place(left + top, dx: label-x, dy: offset + 4pt, label)
      place(left + top, dx: label-x, dy: offset, metadata((chart_part: "tick", chart_tick: tick.printed, chart_width: label-width.pt())))
    }
  })
})

#let interval-heads(chart) = {
  let head = chart.heads
  let median-head = if chart.unit == none {
    text(size: 8pt, weight: "semibold")[#head.at(0)]
  } else {
    text(size: 8pt, weight: "semibold")[#head.at(0) \ #text(size: 0.85em, weight: "regular", fill: quiet)[#chart.unit]]
  }
  (
    median-head,
    text(size: 8pt, weight: "semibold")[#head.at(1)],
    text(size: 8pt, weight: "semibold")[#head.at(2)],
    text(size: 8pt, weight: "semibold")[#head.at(3)],
  )
}

#let interval-figures(row) = (
  [
    #place(left + horizon, metadata((chart_part: "figure_start", chart_key: row.key)))
    #text(size: 8.5pt)[#row.printed.at(0)]
  ],
  text(size: 8.5pt, fill: quiet)[#row.printed.at(1)],
  text(size: 8.5pt, fill: quiet)[#row.printed.at(2)],
  text(size: 8.5pt, fill: quiet)[#row.printed.at(3)],
)

#let interval-of(data, study, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  set par(justify: false)
  set text(hyphenate: false)
  if study.drawn.len() == 0 or study.drawn.at(0).form != "interval" {
    panic("the study " + study.id + " holds no interval chart")
  }
  let chart = study.drawn.at(0)
  let heads = interval-heads(chart)
  let gutter = 3mm
  [#block(width: 100%, above: 0pt, below: 0pt, layout(size => {
    let widest(texts) = calc.max(0pt, ..texts.map(one => measure(one).width))
    let figure-widths = (
      widest((heads.at(0),) + chart.rows.map(row => text(size: 8.5pt)[#row.printed.at(0)])),
      widest((heads.at(1),) + chart.rows.map(row => text(size: 8.5pt)[#row.printed.at(1)])),
      widest((heads.at(2),) + chart.rows.map(row => text(size: 8.5pt)[#row.printed.at(2)])),
      widest((heads.at(3),) + chart.rows.map(row => text(size: 8.5pt)[#row.printed.at(3)])),
    )
    let fixed = figure-widths.at(0) + figure-widths.at(1) + figure-widths.at(2) + figure-widths.at(3)
    let plot-width = (size.width - fixed - 5 * gutter) * 3.2 / 4.6
    let label-width = (size.width - fixed - 5 * gutter) * 1.4 / 4.6
    let head-cells = ()
    for cell in heads { head-cells.push(cell) }
    let wide-head-cells = ([], [])
    for cell in heads { wide-head-cells.push(cell) }
    let narrow-row(row) = {
      let cells = (
        grid.cell(colspan: 4, label-text(row.label, style.label-size, style.label-weight, size.width)),
        grid.cell(colspan: 4, interval-plot(data, row, style)),
      )
      for cell in interval-figures(row) { cells.push(cell) }
      cells
    }
    let wide-row(row) = {
      let cells = (
        label-text(row.label, style.label-size, style.label-weight, label-width),
        interval-plot(data, row, style),
      )
      for cell in interval-figures(row) { cells.push(cell) }
      cells
    }
    if plot-width < 120pt {
      let columns = (1fr, 1fr, 1fr, 1fr)
      let aligns = (left + horizon, right + horizon, right + horizon, right + horizon)
      if not breaks {
        let cells = ()
        for cell in head-cells { cells.push(cell) }
        for row in chart.rows {
          for cell in narrow-row(row) { cells.push(cell) }
        }
        cells.push(grid.cell(colspan: 4, interval-axis(chart.scale, style)))
        grid(
          columns: columns,
          column-gutter: gutter,
          row-gutter: 4pt,
          align: aligns,
          ..cells,
        )
      } else if chart.rows.len() == 0 {
        let cells = ()
        for cell in head-cells { cells.push(cell) }
        cells.push(grid.cell(colspan: 4, interval-axis(chart.scale, style)))
        block(width: 100%, breakable: false, grid(
          columns: columns,
          column-gutter: gutter,
          row-gutter: 4pt,
          align: aligns,
          ..cells,
        ))
      } else {
        for (index, row) in chart.rows.enumerate() {
          let cells = ()
          if index == 0 {
            for cell in head-cells { cells.push(cell) }
          }
          for cell in narrow-row(row) { cells.push(cell) }
          if index + 1 == chart.rows.len() {
            cells.push(grid.cell(colspan: 4, interval-axis(chart.scale, style)))
          }
          block(
            width: 100%,
            above: if index == 0 { 0pt } else { 4pt },
            breakable: false,
            grid(
              columns: columns,
              column-gutter: gutter,
              row-gutter: 4pt,
              align: aligns,
              ..cells,
            ),
          )
        }
      }
    } else {
      let aligns = (left + horizon, left + horizon, right + horizon, right + horizon, right + horizon, right + horizon)
      let wide-columns = (
        label-width,
        plot-width,
        figure-widths.at(0),
        figure-widths.at(1),
        figure-widths.at(2),
        figure-widths.at(3),
      )
      let axis-cells = ([], interval-axis(chart.scale, style), [], [], [], [])
      if not breaks {
        let cells = ()
        for cell in wide-head-cells { cells.push(cell) }
        for row in chart.rows {
          for cell in wide-row(row) { cells.push(cell) }
        }
        for cell in axis-cells { cells.push(cell) }
        grid(
          columns: (1.4fr, 3.2fr, auto, auto, auto, auto),
          column-gutter: gutter,
          row-gutter: 4pt,
          align: aligns,
          ..cells,
        )
      } else if chart.rows.len() == 0 {
        let cells = ()
        for cell in wide-head-cells { cells.push(cell) }
        for cell in axis-cells { cells.push(cell) }
        block(width: 100%, breakable: false, grid(
          columns: wide-columns,
          column-gutter: gutter,
          row-gutter: 4pt,
          align: aligns,
          ..cells,
        ))
      } else {
        for (index, row) in chart.rows.enumerate() {
          let cells = ()
          if index == 0 {
            for cell in wide-head-cells { cells.push(cell) }
          }
          for cell in wide-row(row) { cells.push(cell) }
          if index + 1 == chart.rows.len() {
            for cell in axis-cells { cells.push(cell) }
          }
          block(
            width: 100%,
            above: if index == 0 { 0pt } else { 4pt },
            breakable: false,
            grid(
              columns: wide-columns,
              column-gutter: gutter,
              row-gutter: 4pt,
              align: aligns,
              ..cells,
            ),
          )
        }
      }
    }
  })) <ecosemantic-interval>]
}

#let header-cell(column) = if column.unit == none {
  text(weight: "semibold")[#column.short_label]
} else {
  text(weight: "semibold")[#column.short_label \ #text(size: 0.85em, weight: "regular", fill: quiet)[#column.unit]]
}

#let parameter-table-of(data, block, part) = {
  set text(size: 7.5pt)
  set par(justify: false)
  set text(hyphenate: false)
  let key-index(key) = block.columns.position(column => column.key == key)
  let printed-index(key) = {
    let found = key-index(key)
    if found == none or block.unprinted.contains(key) { none } else { found }
  }
  let what-index = if block.unprinted.contains("what") { none } else { key-index("what") }
  let value-index = printed-index("value")
  let unit-index = printed-index("unit")
  let spread-index = printed-index("spread")
  let cases-index = printed-index("cases")
  let widths = (3fr,)
  let aligns = (left + top,)
  let head = ([],)
  if value-index != none {
    widths.push(auto)
    aligns.push(right + top)
    head.push(header-cell(block.columns.at(value-index)))
  }
  if unit-index != none {
    widths.push(auto)
    aligns.push(left + top)
    head.push(header-cell(block.columns.at(unit-index)))
  }
  if spread-index != none {
    widths.push(auto)
    aligns.push(left + top)
    head.push(header-cell(block.columns.at(spread-index)))
  }
  if cases-index != none {
    widths.push(1.4fr)
    aligns.push(left + top)
    head.push(header-cell(block.columns.at(cases-index)))
  }
  let body = ()
  for row in block.rows {
    let name = text(weight: "semibold")[#row.label.replace("_", "_\u{200b}")]
    let what = if what-index == none { "" } else { printed-at(row, what-index) }
    let first = if what == "" { name } else { [#name \ #what] }
    let cells = (first,)
    if value-index != none { cells.push(box(printed-at(row, value-index))) }
    if unit-index != none {
      cells.push(box(text(fill: quiet)[#printed-at(row, unit-index)]))
    }
    if spread-index != none { cells.push(printed-at(row, spread-index)) }
    if cases-index != none { cells.push(printed-at(row, cases-index)) }
    body.push(table.hline(stroke: 0.4pt + faint))
    for cell in cells { body.push(table.cell(breakable: false, cell)) }
  }
  table(
    columns: widths,
    align: aligns,
    stroke: none,
    inset: (x: 2pt, y: 3pt),
    column-gutter: 4pt,
    table.hline(stroke: 0.8pt + accent(data)),
    table.header(..head, repeat: true),
    table.hline(stroke: 0.5pt + faint),
    ..body,
  )
}

#let table-of(data, block, part, indented: false) = {
  set text(size: if block.columns.len() >= 6 { 7.5pt } else { 8.5pt })
  set par(justify: false)
  set text(hyphenate: false)
  let level = if indented { column-at(block, "level") } else { none }
  let indices = ()
  for index in part {
    if index != level and not block.unprinted.contains(block.columns.at(index).key) {
      indices.push(index)
    }
  }
  for (index, column) in block.columns.enumerate() {
    if column.unit == "%" and not part.contains(index) and not block.unprinted.contains(column.key) {
      indices.push(index)
    }
  }
  let unit-index = block.columns.position(column => column.key == "unit")
  let separate-column = none
  for (position, index) in indices.enumerate() {
    if separate-column == none and block.columns.at(index).separate {
      separate-column = position + 1
    }
  }
  let widths = (1.6fr,)
  let aligns = if unit-index == none { (left,) } else { (left + top,) }
  let head = ([],)
  for (position, index) in indices.enumerate() {
    let column = block.columns.at(index)
    widths.push(if index == unit-index { auto } else { 1fr })
    aligns.push(if unit-index == none { right } else if index == unit-index { left + top } else { right + top })
    let cell = header-cell(column)
    if position + 1 == separate-column {
      head.push(table.cell(stroke: (left: 0.8pt + accent(data)), cell))
    } else { head.push(cell) }
  }
  let body = ()
  let separated = false
  for row in block.rows {
    let cells = ()
    if indented and level != none {
      cells.push([#h(number-of(row.cells.at(level)) * 4mm)#row.label])
    } else { cells.push(row.label) }
    for (position, index) in indices.enumerate() {
      let printed = printed-at(row, index)
      let cell = if index < row.cells.len() and type(row.cells.at(index)) == str {
        text(fill: quiet)[#printed]
      } else { printed }
      if position + 1 == separate-column {
        cells.push(table.cell(stroke: (left: 0.8pt + accent(data)), cell))
      } else { cells.push(cell) }
    }
    if row.separate and not separated {
      body.push(table.hline(stroke: 0.8pt + accent(data)))
      separated = true
    } else {
      body.push(table.hline(stroke: 0.4pt + faint))
    }
    body += cells
  }
  let spacing = if unit-index == none { () } else { (column-gutter: 2pt) }
  table(
    ..spacing,
    columns: widths,
    align: aligns,
    stroke: none,
    inset: (x: 2pt, y: 3pt),
    table.hline(stroke: 0.8pt + accent(data)),
    table.header(..head, repeat: true),
    table.hline(stroke: 0.5pt + accent(data)),
    ..body,
  )
}

#let transposed-of(data, block, part) = {
  set text(size: if block.rows.len() >= 6 { 7.5pt } else { 8.5pt })
  set par(justify: false)
  set text(hyphenate: false)
  let rows = ()
  for index in part { rows.push(block.rows.at(index)) }
  let widths = (1.6fr,)
  let aligns = (left,)
  let head = ([],)
  for row in rows {
    widths.push(1fr)
    aligns.push(right)
    head.push(text(size: 8pt, weight: "semibold")[#row.label])
  }
  let body = ()
  for (index, column) in block.columns.enumerate() {
    if block.unprinted.contains(column.key) { continue }
    let cells = (header-cell(column),)
    for source in part { cells.push(printed-at(block.rows.at(source), index)) }
    body.push(table.hline(stroke: 0.4pt + faint))
    body += cells
  }
  table(
    columns: widths,
    align: aligns,
    stroke: none,
    inset: (x: 2pt, y: 3pt),
    table.hline(stroke: 0.8pt + accent(data)),
    table.header(..head, repeat: true),
    table.hline(stroke: 0.5pt + accent(data)),
    ..body,
  )
}

#let lead-of(held) = {
  if held.lead.len() > 0 {
    set par(justify: false)
    set text(hyphenate: false)
    set align(left)
    block(width: 100%, below: 6pt, par({
      for run in held.lead {
        if run.style == "strong" { strong[#run.text] }
        else if run.style == "code" { raw(run.text) }
        else { run.text }
      }
    }))
  }
}

#let source-table-grid(data, held) = {
  set text(size: if held.columns.len() >= 6 { 7.5pt } else { 8.5pt })
  set par(justify: false)
  set text(hyphenate: false)
  let widths = ()
  let aligns = ()
  let head = ()
  for column in held.columns {
    widths.push(if column.key == "number" { 0.35fr } else if column.key == "label" { 1.5fr } else { 1fr })
    aligns.push(left)
    head.push(header-cell(column))
  }
  let body = ()
  for row in held.rows {
    body.push(table.hline(stroke: 0.4pt + faint))
    for index in range(held.columns.len()) { body.push(printed-at(row, index)) }
  }
  table(
    columns: widths,
    align: aligns,
    stroke: none,
    inset: (x: 2pt, y: 3pt),
    table.hline(stroke: 0.8pt + accent(data)),
    table.header(..head, repeat: true),
    table.hline(stroke: 0.5pt + accent(data)),
    ..body,
  )
}

#let listed-of(table-block) = {
  set par(justify: false)
  set text(hyphenate: false)
  set align(left)
  for held in table-block.listed {
    block(width: 100%, above: 6pt, below: 2pt, text(weight: "semibold")[#(str(held.number) + " " + held.label)])
    let cells = ()
    for field in held.fields {
      cells.push(text(fill: quiet)[#field.key])
      cells.push([#field.value])
    }
    table(
      columns: (25%, 75%),
      align: (left, left),
      stroke: none,
      inset: (x: 2pt, y: 2pt),
      ..cells,
    )
  }
}

#let source-table-of(data, held) = {
  lead-of(held)
  source-table-grid(data, held)
  listed-of(held)
}

#let fact-line(fact) = [
  #text(fill: quiet)[#fact.label]
  #h(1.5mm)
  #fact.value
]

#let headline-quiet-lines(held, gap, size, fill) = {
  if held.separate == "" and held.taken == "" { return }
  v(gap)
  if held.separate != "" {
    text(size: size, fill: fill)[#held.separate]
  }
  if held.taken != "" {
    if held.separate != "" { linebreak() }
    text(size: size, fill: fill)[#held.taken]
  }
}

#let headline-of(data, held, breaks: false) = {
  set par(justify: false)
  set text(hyphenate: false)
  set align(left)
  block(width: 100%, above: 2pt, below: 2pt, breakable: breaks)[
    #text(size: 22pt, weight: "bold", fill: primary(data))[#held.printed]
    #if held.unit != none [
      #h(2mm)
      #text(size: 11pt, fill: quiet)[#held.unit]
    ]
    #if held.per != "" [
      #v(2pt)
      #text(size: 10pt)[#held.per]
    ]
    #headline-quiet-lines(held, 1pt, 9pt, quiet)
    #if held.case != "" [
      #v(1pt)
      #text(size: 9pt, fill: quiet)[#held.case]
    ]
    #if held.method != "" [
      #v(1pt)
      #text(size: 9pt, fill: quiet)[#held.method]
    ]
    #if held.facts.len() > 0 [
      #v(2pt)
      #for fact in held.facts [
        #fact-line(fact)
        #linebreak()
      ]
    ]
  ]
}

#let image-suffix = (png: "png", jpeg: "jpg")
#let graph-node(block, key) = block.graph.nodes.filter(node => node.key == key).at(0)

#let graph-style(data, ink) = (
  unit: 1pt,
  arrow: quiet,
  weight: 0.6pt,
  fill: faint.lighten(60%),
  "band-fill": faint.lighten(60%),
  "figure-fill": primary(data),
  "band-label-fill": ink,
  "band-figure-fill": primary(data),
  stroke: (paint: faint, thickness: 0.6pt, dash: "solid"),
  dashed: (paint: faint, thickness: 0.6pt, dash: "dashed"),
  label: 8.5pt,
  figure: 10.5pt,
  band-label: 8.5pt,
  band-figure: 10.5pt,
  band-stroke: (paint: faint, thickness: 0.6pt),
  band-weight: "regular",
  inset: 6pt,
  padding: 3pt,
  gutter: 3pt,
  spaced: false,
)

#let graph-text(size, value, fit) = {
  if not fit { return box(text(size: size, value)) }
  show box: it => layout(space => {
    let width = measure(it).width
    if width > space.width {
      text(size: size * (space.width / width), value)
    } else {
      it
    }
  })
  box(text(size: size, value))
}

#let graph-box(data, block, stage, style) = {
  let node = graph-node(block, stage.key)
  let lines = stage.lines
  let height = stage.height * style.unit
  let spaced = style.spaced
  let label = style.label
  let figure = style.figure
  let pad = if lines.len() == 3 { 3pt } else { style.padding }
  box(
    width: stage.width * 100%,
    height: height,
    fill: style.fill,
    stroke: if node.named and not node.separate { style.stroke } else { style.dashed },
    inset: (x: 3pt, y: pad),
    {
      set par(justify: false)
      set text(size: label, hyphenate: false, weight: "bold")
      place(
        top + center,
        dy: if not spaced { 0pt } else {
          calc.max(0pt, (height - 2 * pad - figure - lines.len() * (label + 1pt)) / 2)
        },
        [
          #metadata((graph_stage: node.key, graph_part: "lines"))
          #grid(
            rows: lines.len(),
            row-gutter: style.gutter,
            align: center,
            ..lines.map(line => graph-text(label, line, spaced)),
          )
        ],
      )
      place(
        bottom + center,
        [
          #metadata((graph_stage: node.key, graph_part: "figure"))
          #set text(fill: style.at("figure-fill"))
          #graph-text(figure, node.printed, spaced)
        ],
      )
    },
  )
}

#let graph-band(data, block, stage, style) = {
  let node = graph-node(block, stage.key)
  box(
    width: 100%,
    height: stage.height * style.unit,
    fill: style.at("band-fill"),
    stroke: if node.named and not node.separate { style.band-stroke } else { style.dashed },
    inset: (x: style.inset, y: 0pt),
    align(horizon, grid(
      columns: (1fr, auto),
      column-gutter: 6pt,
      align: (left + horizon, right + horizon),
      text(size: style.band-label, weight: "bold", hyphenate: false, fill: style.at("band-label-fill"))[#stage.lines.join(" ")],
      text(size: style.band-figure, weight: style.band-weight, fill: style.at("band-figure-fill"))[#node.printed],
    )),
  )
}

#let graph-point(point, unit) = (point.at(0) * 100%, point.at(1) * unit)

#let graph-line(arrow, style) = {
  let points = arrow.points
  curve(
    stroke: style.weight + style.arrow,
    curve.move(graph-point(points.at(0), style.unit)),
    ..points.slice(1).map(point => curve.line(graph-point(point, style.unit))),
  )
}

#let graph-head(arrow, style) = {
  let points = arrow.points
  let back = points.at(points.len() - 2)
  let tip = points.at(points.len() - 1)
  let long = 4.5pt
  let half = 1.9pt
  let held = if back.at(1) == tip.at(1) {
    if tip.at(0) > back.at(0) {
      (dx: -long, dy: -half, shape: polygon((0pt, 0pt), (0pt, 2 * half), (long, half), fill: style.arrow, stroke: none))
    } else {
      (dx: 0pt, dy: -half, shape: polygon((long, 0pt), (long, 2 * half), (0pt, half), fill: style.arrow, stroke: none))
    }
  } else if tip.at(1) > back.at(1) {
    (dx: -half, dy: -long, shape: polygon((0pt, 0pt), (2 * half, 0pt), (half, long), fill: style.arrow, stroke: none))
  } else {
    (dx: -half, dy: 0pt, shape: polygon((0pt, long), (2 * half, long), (half, 0pt), fill: style.arrow, stroke: none))
  }
  place(
    left + top,
    dx: tip.at(0) * 100%,
    dy: tip.at(1) * style.unit,
    box(width: 0pt, height: 0pt, place(left + top, dx: held.dx, dy: held.dy, held.shape)),
  )
}

#let graph-drawn(data, block, drawing, style) = box(
  width: 100%,
  height: drawing.height * style.unit,
  {
    place(left + top, [#metadata((graph_part: "origin"))])
    for arrow in drawing.arrows {
      place(left + top, graph-line(arrow, style))
      graph-head(arrow, style)
    }
    for stage in drawing.stages {
      place(
        left + top,
        dx: stage.x * 100%,
        dy: stage.y * style.unit,
        if stage.band { graph-band(data, block, stage, style) } else { graph-box(data, block, stage, style) },
      )
    }
  },
)

#let graph-list(data, block) = {
  let words = data.report.words
  let graph = block.graph
  let heading = if graph.shares {
    words.share
  } else {
    words.amount + " [" + graph.unit + "]"
  }
  let body = ()
  for node in graph.nodes {
    body.push(table.hline(stroke: 0.4pt + faint))
    body.push(node.label)
    body.push(node.listed)
    body.push(block.supplies.at(node.key))
  }
  table(
    columns: (1.4fr, 1fr, 1.6fr),
    align: (left, right, left),
    stroke: none,
    inset: (x: 2pt, y: 3pt),
    table.hline(stroke: 0.8pt + accent(data)),
    table.header(
      text(weight: "semibold")[#words.stage],
      text(weight: "semibold")[#heading],
      text(weight: "semibold")[#words.supplies],
    ),
    table.hline(stroke: 0.5pt + faint),
    ..body,
  )
}

#let graph-heading(title, counts) = layout(size => {
  if measure(title).width + measure(counts).width + 14pt <= size.width {
    grid(columns: (1fr, auto), align: bottom, title, counts)
  } else {
    title
    v(7pt)
    counts
  }
})

#let graph-of(data, block, ink, room: none, opening: false) = {
  let layout = block.layout
  let drawing = layout.roomy
  if layout.form == "drawn" and room != none and room < layout.roomy.height * 1pt {
    drawing = layout.close
  }
  [
    #set par(justify: false)
    #set text(hyphenate: false)
    #set align(left)
    #let counts = text(size: 8pt, fill: quiet)[#block.counts]
    #if opening {
      graph-heading(text(size: 10.5pt, weight: "semibold", fill: primary(data), block.title), counts)
    } else {
      align(right, counts)
    }
    #v(2pt)
    #if layout.form == "listed" {
      graph-list(data, block)
    } else {
      let style = if opening {
        (..graph-style(data, ink), spaced: true, gutter: 3pt, padding: 6pt)
      } else { graph-style(data, ink) }
      unbreakable(graph-drawn(data, block, drawing, style))
    }
    #if block.note != "" {
      v(2pt)
      text(size: 7.5pt, fill: quiet)[#block.note]
    }
  ]
}

#let image-maximum = 90mm

#let image-of(data, held, maximum: image-maximum, side: left) = {
  if held.image == none { return }
  let name = "image-" + held.image.sha256 + "." + image-suffix.at(held.image.kind)
  block(width: 100%, above: 0pt, below: 4pt, {
    set align(side)
    layout(size => {
      if size.width * held.image.height / held.image.width <= maximum {
        image(name, width: 100%, alt: held.alt)
      } else {
        image(name, width: auto, height: maximum, alt: held.alt)
      }
    })
    if held.title != "" [
      #v(3pt)
      #text(size: 10pt, weight: "semibold", fill: primary(data))[#held.title]
    ]
    if held.credit != "" [
      #v(1pt)
      #text(size: 8pt, fill: quiet)[#held.credit]
    ]
  })
}

#let chart-drawn(data, block, chart, breaks, style) = {
  if chart.form == "bars" { bars-of(data, block, breaks, style: style) }
  else if chart.form == "interval" { interval-of(data, block, breaks, style: style) }
  else if chart.form == "waterfall" { waterfall-of(data, chart, breaks, style: style) }
  else if chart.form == "steps" { steps-of(data, chart, breaks, style: style) }
  else if chart.form == "points" { points-of(data, chart, breaks, style: style) }
  else if chart.form == "distribution" { distribution-of(data, chart, breaks, style: style) }
  else { panic("the block " + block.id + " holds a chart no function draws: " + chart.form) }
}

#let charts-of(data, block, breaks, style) = {
  set par(justify: false)
  set text(hyphenate: false)
  for (index, chart) in block.drawn.enumerate() {
    if index > 0 { v(10pt) }
    chart-drawn(data, block, chart, breaks, style)
  }
}

#let drawn-body(data, item, block, drawn, part, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  if drawn == "prose" { prose-of(block, item, style) }
  else if drawn == "gate" { gate-of(block) }
  else if drawn == "gap" { gap-of(item) }
  else if drawn == "image" { image-of(data, block) }
  else if drawn == "headline" { headline-of(data, block, breaks: breaks) }
  else if drawn == "graph" {
    graph-of(data, block, style.at("graph-ink"), opening: item.number == none)
  }
  else if drawn == "bars" or drawn == "interval" or drawn == "waterfall" or drawn == "steps" or drawn == "points" or drawn == "distribution" {
    charts-of(data, block, breaks, style)
  }
  else if drawn == "indented" { table-of(data, block, part, indented: true) }
  else if drawn == "transposed" { transposed-of(data, block, part) }
  else if drawn == "table" and block.kind == "source_table" { source-table-of(data, block) }
  else if drawn == "table" and block.kind == "parameter_table" { parameter-table-of(data, block, part) }
  else { table-of(data, block, part) }
}

#let footnote-of(item) = if item.footnote != none {
  block(above: 4pt, text(size: 7.5pt, fill: quiet)[#item.footnote])
}

#let notes-of(table) = if table.form == "table" {
  for note in table.notes {
    block(above: 4pt, text(size: 7.5pt, fill: quiet)[#note])
  }
}

#let part-caption(data, item, at) = if at == 0 {
  item-caption(data, item)
} else if item.number == none {
  panic("the wide table " + item.id + " holds no number")
} else {
  data.report.words.table + " " + item.number + " (" + data.report.words.continued + ")"
}

#let drawn-item-content(data, item, held, body, breaks, style: none) = {
  let style = if style == none { chart-style(data) } else { style }
  let titled-chart = style.caption-above and item.chart != none and held.title != ""
  if item.number != none and titled-chart {
    let label = data.report.words.figure + " " + item.number
    let caption = block(width: 100%, above: 0pt, below: 0pt, align(left, [
      #block(width: 100%, below: 4pt, text(size: style.caption-line-size, weight: "semibold", tracking: 0.8pt, fill: style.caption-line-fill)[#smallcaps(upper(label))])
      #block(width: 100%, below: 0pt, {
        set par(leading: 0.35em, justify: false)
        text(font: style.caption-title-font, size: style.caption-title-size, weight: style.caption-title-weight, fill: style.caption-title-fill, item.caption)
      })
    ]))
    let drawn = figure(numbering: none, supplement: none, caption: caption, body)
    if breaks {
      [#show figure.caption: it => block(sticky: true, breakable: false, it)
      #set figure.caption(position: top)
      #set figure(gap: 10pt)
      #drawn]
    } else {
      block({
        set figure.caption(position: top)
        set figure(gap: 10pt)
        drawn
      })
    }
  } else if item.number != none {
    if breaks {
      figure(numbering: none, supplement: none, caption: [#block(sticky: true, item-caption(data, item))], body)
    } else {
      figure(numbering: none, supplement: none, caption: [#item-caption(data, item)], body)
    }
  } else if held.form == "image" or (held.form == "graph" and held.state == "ok") {
    body
  } else if item.caption != "" {
    let title = text(size: 10.5pt, weight: "semibold", fill: primary(data))[#item.caption]
    if type(item.caption) != str {
      block(sticky: true, above: 0pt, below: 5pt, title)
    } else if held.form == "headline" {
      block(sticky: true, above: 0pt, below: 4pt, title)
    } else {
      context {
        let gap = calc.max(12.6pt, 1.2em.to-absolute()) + 2pt
        block(sticky: true, above: 0pt, below: gap, title)
      }
    }
    body
  } else {
    body
  }
  if (held.form == "table" or held.form == "headline") and held.state == "partial" {
    block(above: 4pt, text(size: 7.5pt, fill: quiet)[#gap-of(item)])
  }
  footnote-of(item)
  notes-of(held)
}

#let wide-item-body(data, item, held, drawn, style) = {
  show figure: set block(breakable: true)
  for (at, part) in item.layout.parts.enumerate() {
    let body = drawn-body(data, item, held, drawn, part, true, style: style)
    if item.number == none {
      if at == 0 and item.caption != "" { strong(item.caption) }
      body
    } else {
      figure(
        numbering: none,
        supplement: none,
        caption: [#part-caption(data, item, at)],
        body,
      )
    }
  }
  if held.form == "table" and held.state == "partial" {
    block(above: 4pt, text(size: 7.5pt, fill: quiet)[#gap-of(item)])
  }
  footnote-of(item)
  notes-of(held)
}

#let is-wide(item) = item.table and item.layout != none and item.layout.wide

#let awaiting-image(data, item) = {
  let block = data.report.blocks.at(item.id)
  block.form == "image" and block.awaiting
}

#let draw-item(data, item, style, resume-portrait: false, after-heading: false, inside-pair: false, available: none) = {
  let held = data.report.blocks.at(item.id)
  let drawn = drawn-as(data, item)
  if is-wide(item) {
    pagebreak()
    set page(flipped: true)
    [#metadata((id: item.id, drawn: drawn)) <ecosemantic-item>]
    wide-item-body(data, item, held, drawn, style)
    if resume-portrait {
      pagebreak()
      set page(flipped: false)
    }
  } else {
    let item-layout = item.layout
    let part = if item-layout != none and item-layout.parts.len() > 0 { item-layout.parts.at(0) } else { () }
    let body-with(breaks) = [
      #metadata((id: item.id, drawn: drawn)) <ecosemantic-item>
      #drawn-body(data, item, held, drawn, part, breaks, style: style)
    ]
    let inner-with(breaks) = drawn-item-content(data, item, held, body-with(breaks), breaks, style: style)
    let titled = style.caption-above and item.chart != none and held.title != ""
    let above = if inside-pair { 0pt } else {
      space-of(data, if titled { if after-heading { 10pt } else { 18pt } } else { 7pt })
    }
    let column-width = if available == none { style.body-width } else { available }
    block(above: above, below: 3pt, width: 100%, breakable: true, {
      show figure: set block(breakable: true)
      if held.form == "graph" {
        block(breakable: false, inner-with(false))
      } else if held.form == "headline" {
        context {
          let whole = inner-with(false)
          if overflows-body(whole, column-width, style.room) {
            inner-with(true)
          } else {
            block(breakable: false, whole)
          }
        }
      } else if item.chart != none {
        let whole = inner-with(false)
        layout(size => {
          if measure(whole, width: size.width).height > style.room * 2 / 3 {
            inner-with(true)
          } else {
            block(breakable: false, whole)
          }
        })
      } else {
        inner-with(false)
      }
    })
  }
}

#let draw-section-heading(
  data,
  section,
  appendix: false,
  description-fill: quiet,
  description-sticky: false,
) = {
  if appendix { [#metadata("appendix") <ecosemantic-appendix>] }
  heading(level: 1, numbering: none, outlined: true)[#(section.number + " " + section.title)]
  if section.description != "" {
    if description-sticky {
      block(
        sticky: true,
        breakable: false,
        above: -2pt,
        below: 6pt,
        text(size: 9pt, fill: description-fill)[#section.description],
      )
    } else {
      block(above: -2pt, below: 6pt, text(size: 9pt, fill: description-fill)[#section.description])
    }
  }
}

#let draw-rows(data, rows, style, after-heading-first: false) = {
  let at = 0
  while at < rows.len() {
    let row = rows.at(at)
    if row.kind == "heading" {
      if breaks-before-section(data, row.index) { pagebreak(weak: true) }
      draw-section-heading(
        data,
        row.section,
        appendix: opens-appendix(data, row.index),
        description-fill: style.at("section-description"),
        description-sticky: style.at("section-description-sticky"),
      )
      at = at + 1
    } else {
      let item = row.item
      let next = if at + 1 < rows.len() { rows.at(at + 1) } else { none }
      let paired = (
        item.width == "half"
          and not is-wide(item)
          and next != none
          and next.kind == "item"
          and next.item.width == "half"
          and not is-wide(next.item)
      )
      let after-heading = if at == 0 { after-heading-first } else { rows.at(at - 1).kind == "heading" }
      if paired {
        let titled(item) = (
          style.caption-above
            and item.chart != none
            and data.report.blocks.at(item.id).title != ""
        )
        let pair = grid(
          columns: (1fr, 1fr),
          column-gutter: half-gutter,
          draw-item(data, item, style, after-heading: after-heading, inside-pair: titled(item) or titled(next.item), available: (style.body-width - half-gutter) / 2),
          draw-item(data, next.item, style, after-heading: after-heading, inside-pair: titled(item) or titled(next.item), available: (style.body-width - half-gutter) / 2),
        )
        if titled(item) or titled(next.item) {
          block(above: space-of(data, 18pt), width: 100%, pair)
        } else {
          pair
        }
        at = at + 2
      } else {
        let next-wide = next != none and next.kind == "item" and is-wide(next.item)
        draw-item(data, item, style, resume-portrait: next != none and not next-wide, after-heading: after-heading, available: style.body-width)
        at = at + 1
      }
    }
  }
}

#let items-of(data, items, style, after-heading: false) = {
  let rows = items.filter(item => not awaiting-image(data, item)).map(item => {
    if item.number == none and item.caption != "" {
      item.caption = block(
        sticky: true, breakable: false, inset: (top: 10pt), below: 3pt, item.caption,
      )
    }
    (kind: "item", item: item)
  })
  draw-rows(data, rows, style, after-heading-first: after-heading)
}

#let opening-brand(data, name) = {
  if data.logo != none {
    grid(columns: (auto, 1fr), column-gutter: 3mm, align: horizon,
      image(data.logo, width: 13mm, height: 13mm, fit: "contain"), name)
  } else if data.brand.name != "" {
    name
  }
  v(5mm)
}

#let opening-titled(data, item) = {
  let form = data.report.blocks.at(item.id).form
  form == "headline" or form == "graph" or form == "image"
}

#let opening-items(data) = {
  let opening = data.report.opening
  if opening == none { return () }
  opening.items.filter(item => not awaiting-image(data, item)).map(item => {
    if opening-titled(data, item) {
      (..item, caption: data.report.blocks.at(item.id).title, footnote: none)
    } else {
      item
    }
  })
}

#let opening-column(data, style) = {
  for item in opening-items(data) {
    v(14pt, weak: true)
    draw-item(data, item, style, resume-portrait: true, available: style.body-width)
  }
}

#let draw-report(data, style) = {
  let rows = ()
  for (index, section) in data.report.sections.enumerate() {
    rows.push((kind: "heading", section: section, index: index))
    for item in section.items {
      if not awaiting-image(data, item) { rows.push((kind: "item", item: item)) }
    }
  }
  draw-rows(data, rows, style)
}

#let box-sizes(held, drawing, width, style) = {
  let boxes = drawing.stages.filter(stage => not stage.band).map(stage => (
    lines: stage.lines,
    printed: graph-node(held, stage.key).printed,
    width: stage.width * width - 6pt,
    height: stage.height * style.unit - 2 * (if stage.lines.len() == 3 { 3pt } else { style.padding }),
  ))
  let bold = text.with(weight: "bold")
  for label-tenths in range(100, 84, step: -1) {
    let label = label-tenths / 10 * 1pt
    let line = bold.with(size: label)
    if boxes.any(b => b.lines.any(s => measure(line(s)).width > b.width)) { continue }
    let stacks = boxes.map(b => {
      let height = 0pt
      for (index, s) in b.lines.enumerate() {
        height += if index + 1 == b.lines.len() {
          measure(line(bottom-edge: "bounds", s)).height
        } else {
          measure(line(s)).height + style.gutter
        }
      }
      (..b, stack: height)
    })
    for figure-tenths in range(140, 104, step: -1) {
      let figure = figure-tenths / 10 * 1pt
      let fits = stacks.all(b => {
        let value = measure(bold(size: figure, top-edge: "bounds", b.printed))
        if value.width > b.width { return false }
        let count = b.lines.len()
        let offset = calc.max(0pt, (b.height - figure - count * (label + 1pt)) / 2)
        offset + b.stack + 1pt + value.height <= b.height
      })
      if fits { return (label: label, figure: figure) }
    }
  }
  panic("the stage drawing does not fit at its minimum type sizes")
}

#let opening-graph(data, held, width, room, photo, model) = {
  let unit = if photo { 1.14pt } else { 1.42pt }
  let drawing = model(data, held, held.layout.roomy, unit)
  if held.layout.form == "drawn" and measure(drawing, width: width).height > room {
    drawing = model(data, held, held.layout.close, 1.175pt)
  }
  if measure(drawing, width: width).height > room {
    (held: none, continued: drawing)
  } else {
    (held: drawing, continued: none)
  }
}
