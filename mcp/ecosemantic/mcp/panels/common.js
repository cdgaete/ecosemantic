  const PROTOCOL_VERSION = "2026-01-26";
  const APP_INFO = { name: "ecosemantic", version: "__ECOSEMANTIC_VERSION__" };
  const DISPLAY_MODES = ["inline", "fullscreen"];
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  const fmt = (x) => Number(x).toLocaleString(undefined, { maximumSignificantDigits: 4 });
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
  const call = (name, args) => request("tools/call", { name, arguments: args });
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
  const failed = (params) => {
    const content = Array.isArray(params.content) ? params.content : [];
    const texts = content.filter((block) => block.type === "text").map((block) => block.text);
    return texts.length === 0 ? "The call failed" : texts.join("\n");
  };
  const received = (params) => {
    if (params.isError) {
      say(failed(params));
      return;
    }
    say(null);
    render(params.structuredContent);
  };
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
  const option = (value, label) => `<option value="${esc(value)}">${esc(label)}</option>`;
  const proposedAlias = (productSystemId) => "s_" + productSystemId.replaceAll("-", "").slice(0, 8);
  const pinsOf = (result) => {
    const value = result.value;
    if (Array.isArray(value.sources)) {
      return value.sources.map((source) => ({ key: source.alias, product_system_id: source.product_system_id, at_hash: source.content_hash, variant: source.variant }));
    }
    return [{ key: null, product_system_id: value.product_system_id, at_hash: value.at_hash, variant: value.variant === undefined ? null : value.variant }];
  };
  const pinFields = (pins) => `<label>Report <select class="pin-report"><option value="">a new report</option></select></label>` +
    `<input class="pin-report-title" placeholder="title of a new report">` +
    `<label>Group <select class="pin-group"><option value="">a new group</option></select></label>` +
    `<input class="pin-group-title" placeholder="title of a new group">` +
    pins.map((one, index) => `<label>${esc(one.key === null ? "Alias" : one.key)} <input class="pin-alias" data-pin="${index}" value="${esc(proposedAlias(one.product_system_id))}"></label>`).join("") +
    `<button type="button" class="pin-go">Pin</button><p class="pin-status"></p>`;
  const pin = (footer, result, blockFor) => {
    const pins = pinsOf(result);
    if (!pins.length || pins.some((one) => !one.at_hash)) return;
    let reports = [];
    const reveal = document.createElement("button");
    reveal.type = "button";
    reveal.textContent = "Pin to group…";
    const form = document.createElement("div");
    form.className = "pin";
    form.hidden = true;
    form.innerHTML = pinFields(pins);
    footer.append(reveal, form);
    const field = (selector) => form.querySelector(selector);
    const say = (text) => { field(".pin-status").textContent = text; };
    const summaryOf = (reportId) => reports.find((report) => report.id === reportId);
    const fillGroups = (summary) => {
      const groups = summary === undefined ? [] : summary.groups;
      field(".pin-group").innerHTML = `<option value="">a new group</option>` + groups.map((group) => option(group.id, group.title)).join("");
    };
    const currentReport = async () => {
      const held = field(".pin-report").value;
      if (held !== "") return summaryOf(held);
      const title = field(".pin-report-title").value.trim();
      if (title === "") throw new Error("pick a report or name the title of a new one");
      const made = (await call("create_report", { title })).structuredContent.value;
      const summary = { id: made.id, title: made.title, groups: [], sources: [] };
      reports = reports.concat([summary]);
      return summary;
    };
    const currentGroup = async (summary) => {
      const held = field(".pin-group").value;
      if (held !== "") return summary.groups.find((group) => group.id === held);
      const title = field(".pin-group-title").value.trim();
      if (title === "") throw new Error("pick a group or name the title of a new one");
      const groupId = "g_" + Date.now().toString(36);
      await call("create_report_group", { report_id: summary.id, group_id: groupId, title });
      return { id: groupId, title };
    };
    const pinnedAs = async (summary, one, alias) => {
      const held = summary.sources.find((source) => source.product_system_id === one.product_system_id &&
        source.content_hash === one.at_hash && (source.variant === undefined ? null : source.variant) === one.variant);
      if (held !== undefined) return held.alias;
      await call("create_report_source", {
        report_id: summary.id, alias, product_system_id: one.product_system_id, content_hash: one.at_hash, variant: one.variant,
      });
      return alias;
    };
    const submitted = async () => {
      say("pinning…");
      const summary = await currentReport();
      const group = await currentGroup(summary);
      const aliases = [];
      const sourcesByAlias = {};
      for (const [index, one] of pins.entries()) {
        const alias = await pinnedAs(summary, one, field(`.pin-alias[data-pin="${index}"]`).value.trim());
        aliases.push(alias);
        sourcesByAlias[one.key === null ? alias : one.key] = alias;
      }
      await call("create_report_block", {
        report_id: summary.id,
        group_id: group.id,
        block: { ...blockFor(aliases[0], sourcesByAlias), id: "b_" + Date.now().toString(36) },
      });
      say(`pinned ${pins.map((one) => one.at_hash).join(", ")} in report ${summary.title}, group ${group.title}`);
    };
    reveal.onclick = () => {
      reveal.hidden = true;
      form.hidden = false;
      call("list_reports", {}).then((answer) => {
        reports = answer.structuredContent.value;
        field(".pin-report").innerHTML = `<option value="">a new report</option>` + reports.map((report) => option(report.id, report.title)).join("");
        fillGroups(undefined);
      }).catch((error) => say(error.message));
    };
    field(".pin-report").onchange = () => fillGroups(summaryOf(field(".pin-report").value));
    field(".pin-go").onclick = () => {
      field(".pin-go").disabled = true;
      submitted().catch((error) => say(error.message)).finally(() => { field(".pin-go").disabled = false; });
    };
  };
