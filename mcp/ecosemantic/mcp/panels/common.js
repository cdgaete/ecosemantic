  const PROTOCOL_VERSION = "2026-01-26";
  const APP_INFO = { name: "ecosemantic", version: "__ECOSEMANTIC_VERSION__" };
  const PANEL_KEY = "ecosemantic/panel";
  const DISPLAY_MODES = ["inline", "fullscreen"];
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  let nextId = 1;
  const INIT_ID = nextId++;
  const pending = new Map();
  const send = (message) => window.parent.postMessage(message, "*");
  const request = (method, params) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    send({ jsonrpc: "2.0", id, method, params });
  });
  const openLink = (url) => send({ jsonrpc: "2.0", id: nextId++, method: "ui/open-link", params: { url } });
  const askHost = (text) => send({ jsonrpc: "2.0", id: nextId++, method: "ui/message", params: { role: "user", content: [{ type: "text", text }] } });
  const call = (name, args) => request("tools/call", { name, arguments: args }).then((result) => {
    if (result.isError) throw new Error(failed(result));
    return result;
  });
  const context = (text) => send({ jsonrpc: "2.0", method: "ui/update-model-context", params: { content: [{ type: "text", text }] } });
  const host = { availableDisplayModes: null, displayMode: null };
  let onHost = () => {};
  const hostFonts = (css) => {
    let style = document.getElementById("host-fonts");
    if (style === null) {
      style = document.createElement("style");
      style.id = "host-fonts";
      document.head.append(style);
    }
    style.textContent = css;
  };
  const applyHost = (hostContext) => {
    if (hostContext === undefined || hostContext === null) return;
    const root = document.documentElement;
    if (hostContext.theme) {
      root.setAttribute("data-theme", hostContext.theme);
      root.style.colorScheme = hostContext.theme;
    }
    const styles = hostContext.styles;
    if (styles !== undefined && styles !== null) {
      for (const [name, value] of Object.entries(styles.variables || {})) if (value !== undefined && value !== null) root.style.setProperty(name, value);
      const fonts = styles.css === undefined || styles.css === null ? undefined : styles.css.fonts;
      if (fonts) hostFonts(fonts);
    }
    if (hostContext.availableDisplayModes) host.availableDisplayModes = hostContext.availableDisplayModes;
    if (hostContext.displayMode) host.displayMode = hostContext.displayMode;
    onHost();
  };
  const requestDisplayMode = async (mode) => {
    const answer = await request("ui/request-display-mode", { mode });
    host.displayMode = answer.mode;
    onHost();
    return answer.mode;
  };
  const say = (text) => {
    const line = document.getElementById("status");
    line.innerHTML = text === null ? "" : esc(text);
    line.hidden = text === null;
  };
  const cancelled = (params) => params.reason === undefined ? "The call was cancelled" : "The call was cancelled: " + params.reason;
  const failureText = (text) => {
    let held;
    try {
      held = JSON.parse(text);
    } catch {
      return text;
    }
    return held !== null && typeof held === "object" && typeof held.message === "string" ? held.message : text;
  };
  const failed = (params) => {
    const content = Array.isArray(params.content) ? params.content : [];
    const texts = content.filter((block) => block.type === "text").map((block) => block.text);
    return texts.length === 0 ? "The call failed" : texts.map(failureText).join("\n");
  };
  const received = (params) => {
    if (params.isError) {
      say(failed(params));
      return;
    }
    say(null);
    const meta = params._meta;
    const panel = meta === undefined || meta === null ? null : meta[PANEL_KEY];
    render(params.structuredContent, panel === undefined ? null : panel);
  };
  const openInBrowser = (viewUrl) => viewUrl === null ? null : { words: "Open in browser", press: () => openLink(viewUrl) };
  const addToReport = (panel) => {
    if (panel === null || panel.result === null || !panel.reports) return null;
    return { words: "Add to a report", press: () => askHost(`Add this result to a report: ${panel.result}. Ask me which report and which section, or offer to start a new one.`) };
  };
  const foot = (panel, actions) => {
    const footer = document.getElementById("footer");
    const shown = actions.filter((action) => action !== null);
    const place = panel === null ? "This answer does not say where it comes from" : `Calculated on: ${panel.place}`;
    footer.innerHTML = `<span class="place">${esc(place)}</span>` +
      shown.map((action) => `<button type="button">${esc(action.words)}</button>`).join("");
    Array.from(footer.querySelectorAll("button")).forEach((button, index) => { button.onclick = shown[index].press; });
  };
  const headlineOf = (body) => {
    if (body.headline === null) return "";
    return `<p class="headline-figure"><span class="headline-number">${esc(body.headline.printed)}</span>` +
      `<span class="headline-unit">${esc(body.headline.unit)}</span></p>`;
  };
  const named = (label) => {
    const cuts = [label.indexOf("; "), label.lastIndexOf(" [")].filter((at) => at > 0);
    if (cuts.length === 0) return esc(label);
    const at = Math.min(...cuts);
    return `${esc(label.slice(0, at))}<span class="detail">${esc(label.slice(at))}</span>`;
  };
  const factsOf = (body) => {
    if (body.facts.length === 0) return "";
    const spans = (facts) => facts.map((fact, at) =>
      `<span style="display: inline-block">${esc(fact)}${at === facts.length - 1 ? "" : "\u00a0·"}</span>`).join(" ");
    if (body.headline === null) return `<p class="headline-method">${spans(body.facts)}</p>`;
    const first = `<p class="headline-per">${esc(body.facts[0])}</p>`;
    const rest = body.facts.slice(1);
    return rest.length === 0 ? first : first + `<p class="headline-method">${spans(rest)}</p>`;
  };
  const warningsOf = (body) => {
    if (body.warnings.length === 0) return "";
    const shown = body.warnings.slice(0, 2).map((warning) => `<p>${esc(warning)}</p>`).join("");
    const hidden = body.warnings.slice(2);
    const folded = hidden.length === 0 ? "" :
      `<details><summary>Details</summary>${hidden.map((warning) => `<p>${esc(warning)}</p>`).join("")}</details>`;
    return `<div class="warnings" role="note">${shown}${folded}</div>`;
  };
  const chartsOf = (body) => body.charts.map((chart) => {
    if (chart.form === "bars") return bars(chart, body.words);
    if (chart.form === "distribution") return distribution(chart, body.words);
    throw new Error("the panel draws no chart of form " + chart.form);
  }).join("");
  const rowsOf = (body, first) => {
    if (body.rows.length === 0) return "";
    const rows = body.rows.slice(0, first);
    const hasShare = rows.some((row) => row.share !== "");
    let separateSeen = false;
    const cells = rows.map((row) => {
      const separate = row.separate && !separateSeen;
      if (row.separate) separateSeen = true;
      const under = row.under === "" ? "" : `<span class="under">${esc(row.under)}</span>`;
      const share = hasShare ? `<td class="share">${esc(row.share)}</td>` : "";
      const unit = row.unit.length > 12 ? "unit long" : "unit";
      return `<tr${separate ? ' class="separate"' : ""}>` +
        `<th scope="row" tabindex="-1"${row.level > 0 ? ' class="nested"' : ""} style="--level:${esc(row.level)};padding-left:${esc(row.level * 12)}px">${named(row.label)}${under}</th>` +
        `<td class="num"><span class="figure">${esc(row.printed)}</span> <span class="${unit}">${esc(row.unit)}</span></td>${share}</tr>`;
    }).join("");
    const line = body.rows_line === "" ? "" : `<span class="line">${esc(body.rows_line)}</span>`;
    const caption = body.rows_heading === "" ? "" : `<caption><span class="heading">${esc(body.rows_heading)}</span>${line}</caption>`;
    return `<table class="rows">${caption}${cells}</table>`;
  };
  const notesOf = (body) => body.notes.map((note) => `<p class="note">${esc(note)}</p>`).join("");
  const actionsOf = (actions, held) => {
    const shown = actions.filter((action) => action !== null);
    const disabled = (action) => action.disabled ? " disabled" : "";
    const primary = shown.length === 0 ? "" : `<button type="button" class="primary"${disabled(shown[0])}>${esc(shown[0].words)}</button>`;
    const more = shown.slice(1);
    const buttons = `<div class="more-actions">${more.map((action) => `<button type="button"${disabled(action)}>${esc(action.words)}</button>`).join("")}</div>`;
    const folded = more.length === 0 && held === "" ? "" :
      `<details class="more"><summary>More</summary>${buttons}${held}</details>`;
    const element = document.getElementById("actions");
    element.innerHTML = primary + folded;
    Array.from(element.querySelectorAll("button")).slice(0, shown.length).forEach((button, index) => {
      button.onclick = shown[index].press;
    });
  };
  const drawnOf = (panel, content, parts) => {
    const view = document.getElementById("view");
    if (panel === null || panel.body === null || panel.body === undefined) {
      view.innerHTML = '<p class="note">This server sends this panel no drawing</p>';
      actionsOf([openInBrowser(content.view_url)], "");
      foot(panel, []);
      return false;
    }
    document.getElementById("title").innerHTML = esc(panel.body.title);
    view.innerHTML = parts(panel.body);
    foot(panel, []);
    return true;
  };
  function percentText(fraction) {
    return esc(fraction * 100 + "%");
  }

  function placeOf(start, end) {
    const low = start < end ? start : end;
    const high = start < end ? end : start;
    return { left: percentText(low), width: percentText(high - low) };
  }

  function tickStyle(at) {
    if (at >= 0.06 && at <= 0.94) return "translateX(-50%)";
    return "translateX(" + -100 * at + "%)";
  }

  function tickOf(tick) {
    const align = tickStyle(tick.at);
    return `<span class="tick" style="left:${percentText(tick.at)}">` +
      `<span class="tick-mark"></span>` +
      `<span class="tick-figure" style="transform:${esc(align)}">${esc(tick.printed)}</span></span>`;
  }

  function ticksOf(scale) {
    return scale.ticks.map(tickOf).join("");
  }

  function barsRowsName(bars) {
    return bars.map((bar) => {
      const parts = [bar.printed, bar.share].filter((part) => part !== "");
      return bar.label + ": " + parts.join(", ");
    }).join("; ");
  }

  function barsPanelName(heading, rows) {
    if (rows === "") return "";
    return heading === "" ? rows : heading + ": " + rows;
  }

  function barName(chart, words) {
    const panels = chart.panels.map((panel) => barsPanelName(panel.heading, barsRowsName(panel.bars))).join("; ");
    const separate = chart.panels.map((panel) => barsPanelName(panel.heading, barsRowsName(panel.separate))).filter((part) => part !== "").join("; ");
    const held = chart.total === "" ? panels : panels === "" ? words.total + ": " + chart.total : panels + "; " + words.total + ": " + chart.total;
    if (separate === "") return held;
    return held === "" ? separate : held + "; " + separate;
  }

  function barPanel(panel, last, chart, words) {
    const bars = panel.bars.concat(panel.separate);
    const hasCredit = bars.some((bar) => bar.credit);
    const hasShare = bars.some((bar) => bar.share !== "");
    const columns = "minmax(0, 1fr) minmax(0, 2.5fr) auto" + (hasShare ? " auto" : "");
    const narrowColumns = "minmax(0, 1fr) auto" + (hasShare ? " auto" : "");
    const showsTotal = last && chart.total !== "";
    const barRow = (bar, row, separateRow) => {
      const place = placeOf(bar.start, bar.end);
      const separate = separateRow !== null;
      const style = separate ? `--row:${esc(row)};--separate-row:${esc(separateRow)}` : `--row:${esc(row)}`;
      const fill = bar.start !== bar.end
        ? `<span class="fill bar-min${bar.credit ? " credit-mark" : ""}${separate ? " separate-mark" : ""}" style="left:${place.left};width:${place.width}"></span>`
        : "";
      const zeroLine = hasCredit && panel.scale.zero !== null
        ? `<span class="zero-line" style="left:${percentText(panel.scale.zero)}"></span>`
        : "";
      return `<div class="bar-row${separate ? " bar-separate-row" : ""}" style="display:contents">` +
        `<span class="label" style="${style}">${named(bar.label)}</span>` +
        `<span class="bar" style="${style}"><span class="bar-track">${fill}</span>${zeroLine}</span>` +
        `<span class="value" style="${style}">${esc(bar.printed)}</span>` +
        (hasShare ? `<span class="share" style="${style}">${esc(bar.share)}</span>` : "") +
        `</div>`;
    };
    const rows = panel.bars.map((bar, rowAt) => barRow(bar, rowAt + 1, null)).join("");
    const total = showsTotal
      ? `<div class="total" style="display:contents">` +
        `<span class="total-rule"></span>` +
        `<span class="total-word">${esc(words.total)}</span>` +
        `<span class="total-value">${esc(chart.total)}</span></div>`
      : "";
    const separateRows = panel.separate.map((bar, separateAt) =>
      barRow(bar, panel.bars.length + (showsTotal ? 3 : 1) + separateAt, panel.bars.length + (showsTotal ? 2 : 1) + separateAt)).join("");
    const heading = panel.heading === "" ? "" : `<p class="column">${esc(panel.heading)}</p>`;
    return `<div class="bar-panel">${heading}<div class="bar-grid" style="grid-template-columns:${esc(columns)};--rows:${esc(panel.bars.length)};--narrow-columns:${esc(narrowColumns)}">${rows}${total}${separateRows}</div></div>`;
  }

  function bars(chart, words) {
    const panels = chart.panels.map((panel, panelAt) =>
      barPanel(panel, panelAt === chart.panels.length - 1, chart, words)).join("");
    return `<div class="bars chart" role="img" aria-label="${esc(barName(chart, words))}">${panels}</div>`;
  }

  function distributionName(chart, words) {
    return chart.panels.map((panel) => {
      const parts = [
        words.median + ' ' + panel.median.printed,
        panel.low.printed + ' – ' + panel.high.printed + ' · ' + words.central,
      ];
      if (panel.reported !== null) parts.push(words.reported + ' ' + panel.reported.printed);
      parts.push(panel.note);
      return (panel.heading === '' ? '' : panel.heading + ': ') + parts.join('; ');
    }).join('; ');
  }

  function distribution(chart, words) {
    const panels = chart.panels.map((panel) => {
      const heading = panel.heading === '' ? '' : '<p class="column">' + esc(panel.heading) + '</p>';
      const reported = panel.reported;
      const distance = reported === null ? 1 : (panel.median.at > reported.at ? panel.median.at - reported.at : reported.at - panel.median.at);
      const meet = reported !== null && distance < 0.3;
      const place = placeOf(panel.low.at, panel.high.at);
      const narrowBand = panel.high.at - panel.low.at < 0.3;
      const middle = (panel.low.at + panel.high.at) / 2;
      const transformOf = (at) => "translateX(" + -100 * at + "%)";
      const bandOne = esc(panel.low.printed + ' – ' + panel.high.printed + ' · ' + words.central);
      const labels = '<div class="distribution-labels" style="height:' + (meet ? '56px' : '40px') + '">' +
        (narrowBand ? '' : '<span class="distribution-band-separate">' +
          '<span class="distribution-band-low" style="left:' + percentText(panel.low.at) + ';transform:' + transformOf(panel.low.at) + '">' + esc(panel.low.printed) + '</span>' +
          '<span class="distribution-band-high" style="left:' + percentText(panel.high.at) + ';transform:' + transformOf(panel.high.at) + '">' + esc(panel.high.printed) + '</span>' +
          '<span class="distribution-band-central" style="left:' + percentText(middle) + ';transform:translateX(-50%)">' + esc(words.central) + '</span></span>') +
        '<span class="distribution-band-one' + (narrowBand ? ' distribution-band-alone' : '') + '" style="left:' + percentText(middle) + ';transform:' + transformOf(middle) + '">' + bandOne + '</span>' +
        '<span class="distribution-band-mark" style="left:' + place.left + ';width:' + place.width + '">' +
        '<span class="distribution-band-end low"></span><span class="distribution-band-end high"></span></span>' +
        (reported === null ? '' : '<span class="distribution-reported-label" style="left:' + percentText(reported.at) + ';transform:' + transformOf(reported.at) + ';top:24px">' + esc(words.reported + ' ' + reported.printed) + '</span>') +
        '<span class="distribution-median-label" style="left:' + percentText(panel.median.at) + ';transform:' + transformOf(panel.median.at) + ';top:' + (meet ? '40px' : '24px') + '">' + esc(words.median + ' ' + panel.median.printed) + '</span></div>';
      const sizer = '<span class="distribution-count-sizer" aria-hidden="true">' + panel.counts.map((tick) => '<span>' + esc(tick.printed) + '</span>').join('') + '</span>';
      const countTicks = panel.counts.map((tick) => '<span class="distribution-count-tick" style="bottom:' + percentText(tick.at) + '">' + esc(tick.printed) + '</span>').join('');
      const countLines = panel.counts.map((tick) => '<span class="distribution-count-line" style="bottom:' + percentText(tick.at) + '"></span>').join('');
      const bins = panel.bins.map((bin) => bin[2] > 0 ?
        '<span class="distribution-bin bar-min" style="left:' + percentText(bin[0]) + ';width:' + percentText(bin[1] - bin[0]) + ';height:' + percentText(bin[2]) + '"></span>' : '').join('');
      const median = '<span class="distribution-median" style="left:' + percentText(panel.median.at) + '"></span>';
      const reportedLine = reported === null ? '' : '<span class="distribution-reported" style="left:' + percentText(reported.at) + '"></span>';
      const axis = '<span class="distribution-axis">' + ticksOf(panel.scale) + '</span>';
      const note = '<p class="note">' + esc(panel.note) + '</p>';
      return '<div class="distribution-panel">' + heading + '<div class="distribution-grid">' +
        '<div style="display:contents">' + labels + '</div>' +
        '<div style="display:contents"><div class="distribution-counts">' + sizer + countTicks + '</div>' +
        '<div class="distribution-plot">' + countLines + bins + median + reportedLine + '</div></div>' +
        '<div style="display:contents">' + axis + '</div>' +
        '</div>' + note + '</div>';
    }).join('');
    return '<div class="distribution chart" role="img" aria-label="' + esc(distributionName(chart, words)) + '">' + panels + '</div>';
  }

  send({ jsonrpc: "2.0", id: INIT_ID, method: "ui/initialize", params: { appInfo: APP_INFO, appCapabilities: { availableDisplayModes: DISPLAY_MODES }, protocolVersion: PROTOCOL_VERSION } });
  const sizeChanged = () => send({ jsonrpc: "2.0", method: "ui/notifications/size-changed", params: { width: Math.ceil(document.documentElement.scrollWidth), height: Math.ceil(document.documentElement.scrollHeight) } });
  new ResizeObserver(sizeChanged).observe(document.documentElement);
  window.addEventListener("message", (event) => {
    const message = event.data;
    if (!message || message.jsonrpc !== "2.0") return;
    const waiting = pending.get(message.id);
    if (waiting) {
      pending.delete(message.id);
      if (message.error) waiting.reject(new Error(message.error.message));
      else waiting.resolve(message.result);
      return;
    }
    if (message.id === INIT_ID && message.result) {
      applyHost(message.result.hostContext);
      send({ jsonrpc: "2.0", method: "ui/notifications/initialized" });
      return;
    }
    if (message.method === "ui/notifications/host-context-changed") applyHost(message.params);
    else if (message.method === "ui/notifications/tool-input") say("Working\u2026");
    else if (message.method === "ui/notifications/tool-cancelled") say(cancelled(message.params));
    else if (message.method === "ui/notifications/tool-result") received(message.params);
  });
