#let primary(data) = rgb(data.brand.primary)
#let accent(data) = rgb(data.brand.accent)
#let quiet = luma(115)
#let faint = luma(215)
#let half-gutter = 6mm

#let title-of(data) = data.report.document.title
#let about-of(data) = data.report.about

#let cover-fields(data) = {
  let held = data.report.document.cover
  let shown = ()
  for field in (held.client, held.author, held.version, held.date) {
    if field != "" { shown.push(field) }
  }
  shown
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
    align(right, text(size: 8pt, fill: quiet)[#title-of(data)])
  }
}

#let page-footer(data) = context {
  let number = counter(page).get().first()
  let whole = counter(page).final().first()
  grid(
    columns: (1fr, auto),
    text(size: 8pt, fill: quiet)[version #data.report.seq],
    text(size: 8pt, fill: quiet)[#number / #whole],
  )
}

#let printed-at(row, index) = if index < row.printed.len() { row.printed.at(index) } else { "" }

#let number-of(cell) = if type(cell) == int or type(cell) == float { cell } else { none }

#let size-of(value) = if value == none { 0 } else if value < 0 { -value } else { value }

#let column-at(block, key) = block.columns.position(column => column.key == key)

#let value-columns(block) = {
  let held = ()
  for (index, column) in block.columns.enumerate() {
    if column.unit != "%" { held.push(index) }
  }
  held
}

#let item-caption(item) = (
  if item.label == "figure" { "Figure " } else { "Table " }
) + item.number + " " + item.caption

#let drawn-as(data, item) = {
  let block = data.report.blocks.at(item.id)
  if block.form == "prose" { "prose" }
  else if block.form == "gate" { "gate" }
  else if block.state == "unavailable" or block.state == "not_available" { "reason" }
  else if column-at(block, "level") != none { "indented" }
  else if item.chart == "interval" { "interval" }
  else if item.chart == "bars" { "bars" }
  else if (
    block.kind == "comparison_matrix"
      and block.columns.len() >= 7
      and block.rows.len() < block.columns.len()
  ) { "transposed" }
  else if value-columns(block).len() >= 7 { "stacked" }
  else { "table" }
}

#let prose-of(block) = {
  if block.runs != none {
    for run in block.runs { run.text }
  } else {
    for point in block.check.open_points { [#point \ ] }
  }
}

#let gate-of(block) = {
  for finding in block.findings {
    [ #text(weight: "semibold")[#finding.outcome] #finding.check — #finding.detail \ ]
  }
  for notice in block.notices { [ #notice \ ] }
}

#let reason-of(block) = if block.reason == none {
  panic("the block " + block.id + " answers no figure and no reason")
} else { block.reason }

#let bars-of(data, block) = {
  let indices = value-columns(block)
  if indices.len() == 0 {
    panic("the table " + block.id + " holds no value column to draw a bar from")
  }
  let share = block.columns.position(column => column.unit == "%")
  for index in indices {
    let column = block.columns.at(index)
    if indices.len() > 1 { text(size: 8pt, fill: quiet)[#column.short_label] }
    let top = 0
    for row in block.rows {
      let value = size-of(number-of(row.cells.at(index)))
      if top < value { top = value }
    }
    for row in block.rows {
      let value = size-of(number-of(row.cells.at(index)))
      grid(
        columns: (1.4fr, 3.2fr, auto, auto),
        column-gutter: 3mm,
        align: (left + horizon, left + horizon, right + horizon, right + horizon),
        text(size: 8.5pt)[#row.label],
        box(width: 100%, height: 5pt, fill: faint, radius: 1pt, {
          if top > 0 and value > 0 {
            place(left, rect(width: 100% * value / top, height: 5pt, fill: primary(data), radius: 1pt))
          }
        }),
        text(size: 8.5pt)[#printed-at(row, index)],
        text(size: 8.5pt, fill: quiet)[#if share != none { printed-at(row, share) }],
      )
    }
    v(3pt)
  }
}

#let interval-of(data, block) = {
  let median = column-at(block, "median")
  let low = column-at(block, "p2_5")
  let high = column-at(block, "p97_5")
  if median == none or low == none or high == none {
    panic("the study " + block.id + " holds no median and no percentiles")
  }
  let below = none
  let above = none
  for row in block.rows {
    let lo = number-of(row.cells.at(low))
    let hi = number-of(row.cells.at(high))
    if lo != none and (below == none or lo < below) { below = lo }
    if hi != none and (above == none or hi > above) { above = hi }
  }
  if below == none or above == none {
    panic("the study " + block.id + " holds no interval to draw")
  }
  let span = if above == below { 1 } else { above - below }
  for row in block.rows {
    let lo = number-of(row.cells.at(low))
    let hi = number-of(row.cells.at(high))
    let mid = number-of(row.cells.at(median))
    grid(
      columns: (1.4fr, 3.2fr, auto, auto, auto),
      column-gutter: 3mm,
      align: (left + horizon, left + horizon, right + horizon, right + horizon, right + horizon),
      text(size: 8.5pt)[#row.label],
      box(width: 100%, height: 6pt, fill: faint, radius: 1pt, {
        if lo != none and hi != none {
          place(left, rect(width: 100% * (hi - lo) / span, height: 6pt, fill: primary(data).lighten(70%), radius: 1pt))
        }
        if mid != none {
          place(left, dx: 100% * (mid - below) / span, rect(width: 0.8pt, height: 6pt, fill: primary(data)))
        }
      }),
      text(size: 8.5pt)[#printed-at(row, median)],
      text(size: 8.5pt, fill: quiet)[#printed-at(row, low)],
      text(size: 8.5pt, fill: quiet)[#printed-at(row, high)],
    )
  }
}

#let header-cell(column) = if column.unit == none {
  text(weight: "semibold")[#column.short_label]
} else {
  text(weight: "semibold")[#column.short_label \ #text(size: 0.85em, weight: "regular", fill: quiet)[#column.unit]]
}

#let table-of(data, block, indented: false) = {
  set text(size: if block.columns.len() >= 6 { 7.5pt } else { 8.5pt })
  let level = if indented { column-at(block, "level") } else { none }
  let indices = ()
  for (index, column) in block.columns.enumerate() {
    if index != level { indices.push(index) }
  }
  let widths = (1.6fr,)
  let aligns = (left,)
  let head = ([],)
  for index in indices {
    let column = block.columns.at(index)
    widths.push(1fr)
    aligns.push(right)
    head.push(header-cell(column))
  }
  let body = ()
  for row in block.rows {
    let cells = ()
    if indented and level != none {
      cells.push([#h(number-of(row.cells.at(level)) * 4mm)#row.label])
    } else { cells.push(row.label) }
    for index in indices { cells.push(printed-at(row, index)) }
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

#let transposed-of(data, block) = {
  set text(size: if block.rows.len() >= 6 { 7.5pt } else { 8.5pt })
  let widths = (1.6fr,)
  let aligns = (left,)
  let head = ([],)
  for row in block.rows {
    widths.push(1fr)
    aligns.push(right)
    head.push(text(size: 8pt, weight: "semibold")[#row.label])
  }
  let body = ()
  for (index, column) in block.columns.enumerate() {
    let cells = (header-cell(column),)
    for row in block.rows { cells.push(printed-at(row, index)) }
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

#let stacked-of(data, table) = {
  set text(size: if table.columns.len() >= 10 { 7pt } else { 8.5pt })
  for row in table.rows {
    block(above: 4pt, below: 2pt, width: 100%, align(left, {
      text(weight: "semibold")[#row.label]
      linebreak()
      for (index, column) in table.columns.enumerate() {
        if printed-at(row, index) != "" {
          [#text(fill: quiet)[#column.short_label]: #printed-at(row, index) \ ]
        }
      }
      line(length: 100%, stroke: 0.3pt + faint)
    }))
  }
}

#let drawn-body(data, item, block, drawn) = {
  if drawn == "prose" { prose-of(block) }
  else if drawn == "gate" { gate-of(block) }
  else if drawn == "reason" { reason-of(block) }
  else if drawn == "bars" { bars-of(data, block) }
  else if drawn == "interval" { interval-of(data, block) }
  else if drawn == "indented" { table-of(data, block, indented: true) }
  else if drawn == "transposed" { transposed-of(data, block) }
  else if drawn == "stacked" { stacked-of(data, block) }
  else { table-of(data, block) }
}

#let footnote-of(item) = if item.footnote != none {
  block(above: 4pt, text(size: 7.5pt, fill: quiet)[#item.footnote])
}

#let draw-item(data, item) = {
  let held = data.report.blocks.at(item.id)
  let drawn = drawn-as(data, item)
  let body = [
    #metadata((id: item.id, drawn: drawn)) <ecosemantic-item>
    #drawn-body(data, item, held, drawn)
  ]
  block(above: 7pt, below: 3pt, width: 100%, {
    show figure: set block(breakable: true)
    if item.number != none {
      figure(numbering: none, supplement: none, caption: [#item-caption(item)], body)
    } else if item.caption != "" {
      text(size: 10.5pt, weight: "semibold", fill: primary(data))[#item.caption]
      v(2pt)
      body
    } else {
      body
    }
    footnote-of(item)
  })
}

#let draw-items(data, items) = {
  let index = 0
  while index < items.len() {
    let item = items.at(index)
    let paired = (
      item.width == "half"
        and index + 1 < items.len()
        and items.at(index + 1).width == "half"
    )
    if paired {
      grid(
        columns: (1fr, 1fr),
        column-gutter: half-gutter,
        draw-item(data, item),
        draw-item(data, items.at(index + 1)),
      )
      index = index + 2
    } else {
      draw-item(data, item)
      index = index + 1
    }
  }
}

#let draw-section(data, section) = {
  heading(level: 1, numbering: none, outlined: true)[#(section.number + " " + section.title)]
  if section.description != "" {
    block(above: -2pt, below: 6pt, text(size: 9pt, fill: quiet)[#section.description])
  }
  draw-items(data, section.items)
}

#let draw-report(data) = {
  for section in data.report.sections { draw-section(data, section) }
}
