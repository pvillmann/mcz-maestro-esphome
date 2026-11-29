/*
 * MCZ Maestro panel: the MCZ Maestro app inside Home Assistant.
 * Draws the pages of catalog.py, talks to the integration over the websocket API
 * (mcz_maestro/*). No build step, no dependencies.
 */

const TEXT = {
  de: {
    home: "Start", fans: "Lüfter", menu: "Menü", tech: "Technik", info: "Info",
    offline: "Keine Verbindung zum Ofen", technician: "Techniker-Modus", pin: "PIN eingeben",
    unlock: "Entsperren", lock: "Sperren", cancel: "Abbrechen", ok: "OK", send: "Senden",
    confirm: "Wirklich ausführen?", confirmDanger: "Achtung: Diese Aktion kann die Einstellungen des Ofens überschreiben. Zum Bestätigen JA eingeben.",
    readonly: "Nur lesen: Einheit dieser Seite noch nicht am Ofen geprüft.", adaptive: "adaptiv",
    noData: "Noch keine Daten", refresh: "Neu lesen", saved: "Gesendet", until: "bis",
    day: ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"], dayLong: ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"],
    save: "Speichern", copy: "Kopieren nach …", paint: "Pinsel", parameters: "Parameter",
    selected: "aktiv", database: "Datenbank", load: "Laden", noAlarms: "Keine Alarme gespeichert",
    terminal: "Rohbefehl, z. B. C|RecuperoInfo", log: "Letzte Rahmen", lastFrame: "Letzter Rahmen",
    brazier: { 0: "Sauber", 100: "Schließt …", 101: "Öffnet …", dirty: "Reinigen" },
  },
  en: {
    home: "Home", fans: "Fans", menu: "Menu", tech: "Technician", info: "Info",
    offline: "No connection to the stove", technician: "Technician mode", pin: "Enter PIN",
    unlock: "Unlock", lock: "Lock", cancel: "Cancel", ok: "OK", send: "Send",
    confirm: "Really do this?", confirmDanger: "Warning: this can overwrite the stove's settings. Type YES to confirm.",
    readonly: "Read-only: the unit of this page is not verified on a stove yet.", adaptive: "adaptive",
    noData: "No data yet", refresh: "Read again", saved: "Sent", until: "until",
    day: ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"], dayLong: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
    save: "Save", copy: "Copy to …", paint: "Brush", parameters: "Parameters",
    selected: "active", database: "Database", load: "Load", noAlarms: "No alarms stored",
    terminal: "Raw command, e.g. C|RecuperoInfo", log: "Last frames", lastFrame: "Last frame",
    brazier: { 0: "Clean", 100: "Closing …", 101: "Opening …", dirty: "Needs cleaning" },
  },
};

const BURNING = new Set([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 31, 42, 43]);
const LEVEL_COLORS = ["var(--mcz-off)", "#4fc3f7", "#ffb74d", "#ef5350"];

class McZMaestroPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._view = { tab: "home", path: [] };
    this._state = null;
    this._catalog = null;
    this._toast = null;
    this._brush = 1;
    this._chronoEdit = null;
    this._unsub = null;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._lang = (hass.language || "en").startsWith("de") ? "de" : "en";
    this.t = TEXT[this._lang];
    if (first) this._connect();
  }

  set panel(panel) {
    this._entry = panel?.config?.entry_id;
  }

  disconnectedCallback() {
    if (this._unsub) this._unsub.then((u) => u()).catch(() => {});
    this._unsub = null;
    clearInterval(this._timer);
  }

  async _connect() {
    try {
      this._catalog = await this._ws({ type: "mcz_maestro/catalog" });
    } catch (e) {
      this._error = e.message;
    }
    this._unsub = this._hass.connection.subscribeMessage((msg) => {
      this._state = msg;
      if (!this._editing()) this._render();
    }, this._msg({ type: "mcz_maestro/subscribe" }));
    this._timer = setInterval(() => this._tick(), 1000);
    this._render();
  }

  _msg(m) {
    return this._entry ? { ...m, entry_id: this._entry } : m;
  }

  _ws(m) {
    return this._hass.callWS(this._msg(m));
  }

  _editing() {
    const a = this.shadowRoot.activeElement;
    return a && (a.tagName === "INPUT" || a.tagName === "SELECT");
  }

  _tick() {
    const el = this.shadowRoot.querySelector(".countdown");
    if (el && this._state?.technician_until) {
      const s = Math.max(0, Math.round((new Date(this._state.technician_until) - new Date()) / 1000));
      el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    }
  }

  // ------------------------------------------------------------------ data helpers
  L(text) {
    if (text == null) return "";
    if (typeof text === "string") return text;
    return text[this._lang] || text.de || text.en || text.it || "";
  }

  value(source) {
    if (!source || !this._state) return undefined;
    let v = this._state.data;
    for (const part of source.split(".")) {
      if (v == null) return undefined;
      v = Array.isArray(v) ? v[Number(part)] : v[part];
    }
    return v;
  }

  stateText(code) {
    const s = this._catalog?.states?.[code];
    return s ? s[this._lang] || s.en : code == null ? "–" : `Code ${code}`;
  }

  fmt(v, unit) {
    if (v === undefined || v === null) return "–";
    if (typeof v === "boolean") return v ? "✓" : "–";
    if (typeof v === "number" && !Number.isInteger(v)) v = v.toFixed(1);
    return unit ? `${v} ${unit}` : `${v}`;
  }

  toast(text, error = false) {
    this._toast = { text, error };
    this._render();
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toast = null;
      this._render();
    }, 3500);
  }

  async run(fn) {
    try {
      await fn();
      this.toast(this.t.saved);
    } catch (e) {
      this.toast(e.message || String(e), true);
    }
  }

  async confirm(danger) {
    if (danger) return (window.prompt(this.t.confirmDanger) || "").trim().toUpperCase() === (this._lang === "de" ? "JA" : "YES");
    return window.confirm(this.t.confirm);
  }

  // ------------------------------------------------------------------ navigation
  go(tab, path = []) {
    this._view = { tab, path };
    this._chronoEdit = null;
    this._render();
    this.shadowRoot.querySelector(".content")?.scrollTo(0, 0);
  }

  async openPage(pageId, technician) {
    if (technician && !this._state?.technician) {
      if (!(await this.unlock())) return;
    }
    this.go(this._view.tab, [...this._view.path, pageId]);
    const refresh = { chrono: "chrono", alarms: "alarms", versions: "versions", database: "versions" }[pageId];
    if (pageId.startsWith("param:")) this._ws({ type: "mcz_maestro/refresh", what: `page.${pageId.split(":")[1]}` }).catch(() => {});
    else if (refresh) this._ws({ type: "mcz_maestro/refresh", what: refresh }).catch(() => {});
  }

  async unlock() {
    const pin = window.prompt(`${this.t.technician}: ${this.t.pin}`);
    if (!pin) return false;
    try {
      await this._ws({ type: "mcz_maestro/unlock", pin });
      return true;
    } catch (e) {
      this.toast(e.message, true);
      return false;
    }
  }

  // ------------------------------------------------------------------ rendering
  _render() {
    if (!this._hass) return;
    const t = this.t;
    const info = this._state?.data?.info || {};
    const state = info.state;
    const burning = BURNING.has(state);
    const alarm = state >= 50 && state <= 69 && state !== 69;
    const tech = this._state?.technician;
    const tabs = [
      ["home", "mdi:fireplace", t.home],
      ["fans", "mdi:fan", t.fans],
      ["menu", "mdi:menu", t.menu],
      ["tech", tech ? "mdi:lock-open-variant" : "mdi:lock", t.tech],
      ["info", "mdi:information-outline", t.info],
    ];

    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="app ${burning ? "burning" : ""} ${alarm ? "alarm" : ""}">
        <header>
          <div class="top">
            <ha-icon class="menu-btn" icon="mdi:menu"></ha-icon>
            <div class="title">MCZ <b>Maestro</b></div>
            <div class="clock">${this.fmt(info.clock)}</div>
          </div>
          <div class="hero">
            <div class="flame"><ha-icon icon="${alarm ? "mdi:alert-octagon" : burning ? "mdi:fire" : "mdi:fire-off"}"></ha-icon></div>
            <div class="hero-text">
              <div class="state">${this.stateText(state)}</div>
              <div class="sub">${burning && info.power_level ? `P${info.power_level} · ` : ""}${info.minutes_to_shutdown ? `${info.minutes_to_shutdown} min` : ""}</div>
            </div>
          </div>
          <div class="chips">
            ${this.chip("mdi:water-boiler", "Puffer", info.puffer_temperature, info.puffer_setpoint)}
            ${this.chip("mdi:thermometer", this._lang === "de" ? "Kessel" : "Boiler", info.boiler_temperature, info.boiler_setpoint)}
            ${this.chip("mdi:smoke", this._lang === "de" ? "Abgas" : "Flue", info.fume_temperature)}
            ${this.chip("mdi:home-thermometer", this._lang === "de" ? "Raum" : "Room", info.room_temperature)}
          </div>
          ${tech ? `<div class="techbar"><ha-icon icon="mdi:account-hard-hat"></ha-icon>${t.technician} · <span class="countdown"></span><button class="link" data-act="lock">${t.lock}</button></div>` : ""}
          ${this._state && !this._state.available ? `<div class="offline"><ha-icon icon="mdi:lan-disconnect"></ha-icon>${t.offline}</div>` : ""}
        </header>
        <main class="content">${this._error ? `<div class="hint danger">${this._error}</div>` : this.renderView()}</main>
        <nav>${tabs.map(([id, icon, label]) => `<button class="tab ${this._view.tab === id ? "active" : ""}" data-tab="${id}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`).join("")}</nav>
        ${this._toast ? `<div class="toast ${this._toast.error ? "error" : ""}">${this._toast.text}</div>` : ""}
      </div>`;
    this.bind();
    this._tick();
  }

  chip(icon, label, value, setpoint) {
    return `<div class="chip"><ha-icon icon="${icon}"></ha-icon><div><div class="chip-v">${this.fmt(value, "°")}</div><div class="chip-l">${label}${setpoint != null ? ` · ${this.fmt(setpoint, "°")}` : ""}</div></div></div>`;
  }

  renderView() {
    if (!this._catalog || !this._state) return `<div class="loading"><ha-icon icon="mdi:loading"></ha-icon></div>`;
    const { tab, path } = this._view;
    if (path.length) return this.renderPage(path[path.length - 1]);
    if (tab === "home") return this.renderControls("home");
    if (tab === "fans") return this.renderControls("fans");
    if (tab === "info") return this.renderControls("info");
    if (tab === "menu") return this.renderMenu(this._catalog.menu.filter((m) => m.items && !m.technician));
    if (tab === "tech") return this.renderMenu(this._catalog.menu.filter((m) => m.technician), true);
    return "";
  }

  renderMenu(groups, technician = false) {
    return groups
      .map((g) => `
        <section class="card">
          <h3><ha-icon icon="${g.icon}"></ha-icon>${this.L(g.label)}</h3>
          ${g.items.map((id) => this.menuItem(id, technician || g.technician)).join("")}
        </section>`)
      .join("");
  }

  menuItem(id, technician) {
    if (id === "parameters") {
      return Object.entries(this._catalog.parameter_pages)
        .map(([no, pg]) => `<button class="item" data-open="param:${no}" data-tech="1"><ha-icon icon="${pg.icon}"></ha-icon><span>${this.t.parameters}: ${this.L(pg.label)}</span><ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>`)
        .join("");
    }
    const page = this._catalog.pages[id];
    if (!page) return "";
    const tech = technician || page.technician;
    return `<button class="item ${page.danger ? "danger" : ""}" data-open="${id}" data-tech="${tech ? 1 : ""}"><ha-icon icon="${page.icon}"></ha-icon><span>${this.L(page.label)}</span>${tech && !this._state.technician ? `<ha-icon class="lock" icon="mdi:lock"></ha-icon>` : ""}<ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>`;
  }

  renderPage(id) {
    const back = `<button class="back" data-act="back"><ha-icon icon="mdi:chevron-left"></ha-icon></button>`;
    if (id.startsWith("param:")) return back + this.renderParameterPage(Number(id.split(":")[1]));
    const page = this._catalog.pages[id];
    return `${back}<h2><ha-icon icon="${page.icon}"></ha-icon>${this.L(page.label)}</h2>${this.renderControls(id)}`;
  }

  renderControls(pageId) {
    const page = this._catalog.pages[pageId];
    const rows = page.controls.map((c) => this.renderControl(pageId, c)).filter(Boolean);
    return `<section class="card controls">${rows.join("")}</section>`;
  }

  renderControl(pageId, c) {
    const t = this.t;
    if (c.available && !this.value(c.available)) return "";
    const v = c.source ? this.value(c.source) : undefined;
    // null = not fitted on this stove (probe 255, no sanitary circuit ...), as the app hides it
    if (v === null && ["value", "number"].includes(c.type) && !(c.write && "diag" in c.write)) return "";
    const id = `${pageId}:${c.id}`;
    switch (c.type) {
      case "state":
        return "";
      case "value":
        return `<div class="row"><span>${this.L(c.label)}</span><b>${this.fmt(v, c.unit)}</b></div>`;
      case "hint":
        return `<div class="hint ${c.danger ? "danger" : ""}"><ha-icon icon="${c.danger ? "mdi:alert" : "mdi:information"}"></ha-icon>${this.L(c.label)}</div>`;
      case "toggle": {
        const on = c.on_states === "on" ? BURNING.has(v) || [45, 46].includes(v) : !!v && v !== 255;
        return `<div class="row"><span>${this.L(c.label)}</span><label class="switch"><input type="checkbox" data-toggle="${id}" ${on ? "checked" : ""}><i></i></label></div>`;
      }
      case "select":
        return `<div class="row col"><span>${this.L(c.label)}</span><div class="seg">${c.options.map((o) => `<button class="${o.value === Number(v) ? "on" : ""}" data-select="${id}" data-value="${o.value}">${this.L(o.label)}</button>`).join("")}</div></div>`;
      case "number":
        return `<div class="row"><span>${this.L(c.label)}<small>${c.min}–${c.max}${c.unit ? " " + c.unit : ""}</small></span>
          <div class="num"><button data-step="${id}" data-dir="-1">−</button><input type="number" data-num="${id}" min="${c.min}" max="${c.max}" step="${c.step}" value="${v ?? ""}"><button data-step="${id}" data-dir="1">+</button><button class="ok" data-numok="${id}">${t.ok}</button></div></div>`;
      case "button":
        return `<div class="row"><button class="action ${c.danger ? "danger" : ""}" data-button="${id}">${this.L(c.label)}</button></div>`;
      case "brazier": {
        const b = this.value("info.brazier");
        const text = b == null ? "–" : t.brazier[b] ?? t.brazier.dirty;
        return `<div class="brazier ${b === 100 || b === 101 ? "moving" : ""}"><ha-icon icon="mdi:fire-circle"></ha-icon><b>${text}</b></div>`;
      }
      case "chrono":
        return this.renderChrono();
      case "alarms":
        return this.renderAlarms();
      case "versions":
        return this.renderTable(this._state.data.versions);
      case "info":
        return this.renderTable(this._state.data.info, true);
      case "database":
        return this.renderDatabase();
      case "terminal":
        return this.renderTerminal();
      default:
        return "";
    }
  }

  renderTable(obj, info = false) {
    if (!obj || !Object.keys(obj).length) return `<div class="row">${this.t.noData}</div>`;
    return Object.entries(obj)
      .filter(([k]) => k !== "raw" && k !== "access_point")
      .map(([k, v]) => `<div class="row"><span>${k}</span><b>${info && k === "state" ? this.stateText(v) : Array.isArray(v) ? v.map((x) => this.fmt(x)).join(" / ") : this.fmt(v)}</b></div>`)
      .join("") + `<div class="row"><span>${this.t.lastFrame}</span><b>${this._state.last_frame ? new Date(this._state.last_frame).toLocaleTimeString() : "–"}</b></div>`;
  }

  renderAlarms() {
    const alarms = this._state.data.alarms || [];
    if (!alarms.length) return `<div class="row">${this.t.noAlarms}</div>`;
    return alarms.map((a) => `<div class="row alarmrow"><ha-icon icon="mdi:alert-circle"></ha-icon><span>${this.stateText(a.code)}</span><small>${new Date(a.time).toLocaleString()}</small></div>`).join("");
  }

  renderDatabase() {
    const names = this._state.data.database_names?.names || [];
    const current = this._state.data.info?.database;
    return `<div class="hint danger"><ha-icon icon="mdi:alert"></ha-icon>${this._lang === "de" ? "Eine Datenbank laden setzt alle Parameter auf deren Werkswerte (WriteParametri|46)." : "Loading a database resets every parameter to its factory values (WriteParametri|46)."}</div>` +
      (names.length ? names.map((n, i) => `<div class="row"><span>${i + 1}. ${n}${i + 1 === current ? ` <em>${this.t.selected}</em>` : ""}</span><button class="action danger" data-db="${i + 1}">${this.t.load}</button></div>`).join("") : `<div class="row">${this.t.noData}</div>`);
  }

  renderTerminal() {
    const log = this._state.log || [];
    return `<div class="row"><input class="term" type="text" placeholder="${this.t.terminal}"><button class="ok" data-act="term">${this.t.send}</button></div>
      <pre class="termout">${this._termOut || ""}</pre>
      <h4>${this.t.log}</h4>
      <pre class="log">${log.slice().reverse().map((l) => `${l.time.slice(11, 19)}  ${l.command}\n          ${l.frame}`).join("\n")}</pre>`;
  }

  renderParameterPage(no) {
    const page = this._catalog.parameter_pages[no];
    const values = this._state.data.pages?.[no] || [];
    let section = null;
    const rows = page.fields.map((f) => {
      const head = this.L(f.section);
      const title = head && head !== section ? `<h4>${head}${f.adaptive ? ` · ${this.t.adaptive}` : ""}</h4>` : "";
      section = head;
      const v = values[f.index];
      const shown = page.divisor > 1 && v != null ? `${v} <small>(${(v / page.divisor).toFixed(1)})</small>` : this.fmt(v);
      const edit = page.read_only ? `<b>${shown}</b>` : `<div class="num"><input type="number" data-param="${no}:${f.index}" min="${f.min}" max="${f.max}" value="${v ?? ""}"><button class="ok" data-paramok="${no}:${f.index}">${this.t.ok}</button></div>`;
      return `${title}<div class="row"><span>${this.L(f.label)}${f.adaptive ? ` <em>${this.t.adaptive}</em>` : ""}<small>${this._lang === "de" ? "Zelle" : "cell"} ${f.cell} · ${f.min}–${f.max}</small></span>${edit}</div>`;
    });
    return `<h2><ha-icon icon="${page.icon}"></ha-icon>${this.t.parameters}: ${this.L(page.label)}</h2>
      ${page.read_only ? `<div class="hint"><ha-icon icon="mdi:eye"></ha-icon>${this.t.readonly}</div>` : ""}
      <section class="card controls">${rows.join("")}<div class="row"><button class="action" data-refresh="page.${no}">${this.t.refresh}</button></div></section>`;
  }

  renderChrono() {
    const chrono = this._state.data.chrono || {};
    const days = this._chronoEdit || (chrono.days ? chrono.days.map((d) => [...d]) : null);
    if (!days) return `<div class="row">${this.t.noData}</div>`;
    const hours = Array.from({ length: 25 }, (_, h) => (h % 3 === 0 ? `<span style="left:${(h / 24) * 100}%">${h}</span>` : "")).join("");
    const grid = days
      .map((slots, d) => `<div class="cday"><b>${this.t.day[d]}</b><div class="cslots">${slots.map((s, i) => `<i data-slot="${d}:${i}" style="background:${LEVEL_COLORS[s]}" title="${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"} T${s}"></i>`).join("")}</div><button class="mini" data-cday="${d}">${this.t.save}</button></div>`)
      .join("");
    return `<div class="chrono">
      <div class="brush">${this.t.paint}: ${["OFF", "T1", "T2", "T3"].map((l, i) => `<button class="${this._brush === i ? "on" : ""}" data-brush="${i}" style="border-color:${LEVEL_COLORS[i]}">${l}${i ? ` ${this.fmt(chrono["t" + i], "°")}` : ""}</button>`).join("")}</div>
      <div class="chours">${hours}</div>${grid}</div>`;
  }

  // ------------------------------------------------------------------ events
  bind() {
    const root = this.shadowRoot;
    const control = (key) => {
      const [pageId, cid] = key.split(":");
      return [pageId, this._catalog.pages[pageId].controls.find((c) => c.id === cid)];
    };
    const write = (pageId, cid, value) => this.run(() => this._ws({ type: "mcz_maestro/write", page: pageId, control: cid, value }));

    root.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => this.go(b.dataset.tab)));
    root.querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => this.openPage(b.dataset.open, !!b.dataset.tech)));
    root.querySelectorAll("[data-act=back]").forEach((b) => (b.onclick = () => this.go(this._view.tab, this._view.path.slice(0, -1))));
    root.querySelectorAll("[data-act=lock]").forEach((b) => (b.onclick = () => this.run(() => this._ws({ type: "mcz_maestro/lock" }))));
    root.querySelectorAll("[data-toggle]").forEach((el) => (el.onchange = () => {
      const [pageId, c] = control(el.dataset.toggle);
      write(pageId, c.id, el.checked);
    }));
    root.querySelectorAll("[data-select]").forEach((el) => (el.onclick = () => {
      const [pageId, c] = control(el.dataset.select);
      write(pageId, c.id, Number(el.dataset.value));
    }));
    root.querySelectorAll("[data-step]").forEach((el) => (el.onclick = () => {
      const [, c] = control(el.dataset.step);
      const input = root.querySelector(`[data-num="${el.dataset.step}"]`);
      const next = (Number(input.value) || c.min) + Number(el.dataset.dir) * c.step;
      input.value = Math.min(c.max, Math.max(c.min, Math.round(next * 100) / 100));
    }));
    root.querySelectorAll("[data-numok]").forEach((el) => (el.onclick = () => {
      const [pageId, c] = control(el.dataset.numok);
      const input = root.querySelector(`[data-num="${el.dataset.numok}"]`);
      write(pageId, c.id, Number(input.value));
    }));
    root.querySelectorAll("[data-button]").forEach((el) => (el.onclick = async () => {
      const [pageId, c] = control(el.dataset.button);
      if (c.confirm && !(await this.confirm(c.danger))) return;
      write(pageId, c.id, null);
    }));
    root.querySelectorAll("[data-paramok]").forEach((el) => (el.onclick = () => {
      const [page, index] = el.dataset.paramok.split(":").map(Number);
      const input = root.querySelector(`[data-param="${el.dataset.paramok}"]`);
      this.run(() => this._ws({ type: "mcz_maestro/page_write", page, index, value: Number(input.value) }));
    }));
    root.querySelectorAll("[data-refresh]").forEach((el) => (el.onclick = () => this.run(() => this._ws({ type: "mcz_maestro/refresh", what: el.dataset.refresh }))));
    root.querySelectorAll("[data-db]").forEach((el) => (el.onclick = async () => {
      if (!(await this.confirm(true))) return;
      this.run(() => this._ws({ type: "mcz_maestro/command", command: `C|WriteParametri|46|${el.dataset.db}` }));
    }));
    root.querySelectorAll("[data-act=term]").forEach((el) => (el.onclick = async () => {
      const cmd = root.querySelector("input.term").value.trim();
      try {
        const res = await this._ws({ type: "mcz_maestro/command", command: cmd });
        this._termOut = res ? `${res.type}|${res.fields.join("|")}` : "(keine Antwort)";
      } catch (e) {
        this._termOut = e.message;
      }
      this._render();
    }));
    // chrono painter
    root.querySelectorAll("[data-brush]").forEach((el) => (el.onclick = () => {
      this._brush = Number(el.dataset.brush);
      this._render();
    }));
    let painting = false;
    const paint = (el) => {
      if (!el?.dataset?.slot) return;
      const [d, i] = el.dataset.slot.split(":").map(Number);
      if (!this._chronoEdit) this._chronoEdit = this._state.data.chrono.days.map((x) => [...x]);
      this._chronoEdit[d][i] = this._brush;
      el.style.background = LEVEL_COLORS[this._brush];
    };
    root.querySelectorAll("[data-slot]").forEach((el) => {
      el.onpointerdown = (e) => {
        painting = true;
        paint(el);
        e.preventDefault();
      };
      el.onpointerenter = () => painting && paint(el);
    });
    root.onpointerup = () => (painting = false);
    root.querySelectorAll("[data-cday]").forEach((el) => (el.onclick = () => {
      const day = Number(el.dataset.cday);
      const slots = (this._chronoEdit || this._state.data.chrono.days)[day];
      this.run(async () => {
        await this._ws({ type: "mcz_maestro/chrono_write", day, slots });
        this._chronoEdit = null;
      });
    }));
  }
}

const STYLE = `
  :host { --mcz-red: #c8102e; --mcz-dark: #1b1b1f; --mcz-off: rgba(127,127,127,.18); display:block; height:100%; }
  * { box-sizing: border-box; }
  .app { display:flex; flex-direction:column; height:100vh; background: var(--primary-background-color); color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
  header { background: linear-gradient(160deg, #26262b 0%, #121214 100%); color:#fff; padding: 12px 16px 14px; box-shadow: 0 2px 10px rgba(0,0,0,.35); }
  .app.burning header { background: linear-gradient(160deg, #3a1d12 0%, #160b08 100%); }
  .app.alarm header { background: linear-gradient(160deg, #5a0b16 0%, #1d0307 100%); }
  .top { display:flex; align-items:center; gap:10px; }
  .title { flex:1; font-size:18px; letter-spacing:.5px; } .title b { color: var(--mcz-red); }
  .clock { opacity:.7; font-size:13px; }
  .menu-btn { opacity:.0; width:0; }
  .hero { display:flex; align-items:center; gap:14px; margin:12px 0; }
  .flame { width:64px; height:64px; border-radius:50%; display:grid; place-items:center; background: rgba(255,255,255,.06); }
  .flame ha-icon { --mdc-icon-size: 40px; color:#777; }
  .burning .flame ha-icon { color:#ff7a18; filter: drop-shadow(0 0 10px #ff5a00); animation: flicker 1.6s infinite alternate; }
  .alarm .flame ha-icon { color:#ff4b5c; }
  @keyframes flicker { 0%{transform:scale(1) rotate(-2deg)} 50%{transform:scale(1.06) rotate(2deg)} 100%{transform:scale(.97) rotate(-1deg)} }
  .state { font-size:20px; font-weight:500; } .sub { opacity:.7; font-size:13px; margin-top:2px; }
  .chips { display:grid; grid-template-columns: repeat(4, 1fr); gap:8px; }
  .chip { display:flex; gap:6px; align-items:center; background: rgba(255,255,255,.07); border-radius:12px; padding:8px; }
  .chip ha-icon { --mdc-icon-size:20px; color:#ff9a3c; } .chip-v { font-size:16px; font-weight:500; } .chip-l { font-size:11px; opacity:.7; }
  .techbar, .offline { margin-top:10px; display:flex; align-items:center; gap:8px; font-size:13px; border-radius:10px; padding:6px 10px; }
  .techbar { background: rgba(255,193,7,.18); color:#ffd54f; } .offline { background: rgba(244,67,54,.25); }
  .link { margin-left:auto; background:none; border:1px solid currentColor; color:inherit; border-radius:8px; padding:2px 10px; cursor:pointer; }
  main { flex:1; overflow:auto; padding: 12px 12px 90px; max-width: 760px; width:100%; margin:0 auto; }
  nav { position:fixed; bottom:0; left:0; right:0; display:flex; background: var(--card-background-color); border-top:1px solid var(--divider-color); padding-bottom: env(safe-area-inset-bottom); }
  .tab { flex:1; background:none; border:none; color: var(--secondary-text-color); padding:8px 0; display:flex; flex-direction:column; align-items:center; font-size:11px; cursor:pointer; }
  .tab.active { color: var(--mcz-red); } .tab ha-icon { --mdc-icon-size:24px; }
  .card { background: var(--card-background-color); border-radius:16px; margin-bottom:12px; overflow:hidden; box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0,0,0,.15)); }
  .card h3 { margin:0; padding:12px 16px 4px; font-size:13px; text-transform:uppercase; letter-spacing:.6px; color: var(--secondary-text-color); display:flex; gap:8px; align-items:center; }
  .card h3 ha-icon { --mdc-icon-size:18px; }
  h2 { display:flex; gap:10px; align-items:center; font-size:20px; margin: 4px 4px 12px; font-weight:500; }
  h4 { margin: 14px 16px 4px; font-size:12px; text-transform:uppercase; color: var(--mcz-red); letter-spacing:.5px; }
  .item { width:100%; display:flex; align-items:center; gap:14px; padding:14px 16px; background:none; border:none; border-top:1px solid var(--divider-color); color:inherit; font-size:15px; text-align:left; cursor:pointer; }
  .item:hover { background: var(--secondary-background-color); } .item span { flex:1; } .item .chev { opacity:.4; } .item .lock { opacity:.5; --mdc-icon-size:16px; }
  .item.danger ha-icon:first-child { color: var(--error-color); }
  .row { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 16px; border-top:1px solid var(--divider-color); }
  .controls > .row:first-child { border-top:none; }
  .row.col { flex-direction:column; align-items:stretch; } .row span { display:flex; flex-direction:column; } .row small { color: var(--secondary-text-color); font-size:11px; margin-top:2px; }
  .row em { align-self:flex-start; font-style:normal; font-size:10px; background: var(--mcz-red); color:#fff; border-radius:6px; padding:1px 6px; margin-left:4px; }
  .seg { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
  .seg button, .brush button { flex:1; min-width:52px; padding:8px; border-radius:10px; border:1px solid var(--divider-color); background: var(--secondary-background-color); color:inherit; cursor:pointer; }
  .seg button.on { background: var(--mcz-red); color:#fff; border-color: var(--mcz-red); }
  .num { display:flex; align-items:center; gap:4px; }
  .num input { width:84px; padding:7px; border-radius:8px; border:1px solid var(--divider-color); background: var(--secondary-background-color); color:inherit; text-align:right; font-size:15px; }
  .num button { width:34px; height:34px; border-radius:8px; border:1px solid var(--divider-color); background: var(--secondary-background-color); color:inherit; font-size:18px; cursor:pointer; }
  .num .ok, .ok { width:auto; padding:0 12px; height:34px; background: var(--mcz-red); color:#fff; border:none; border-radius:8px; font-size:14px; cursor:pointer; }
  .action { width:100%; padding:12px; border-radius:12px; border:none; background: var(--mcz-red); color:#fff; font-size:15px; cursor:pointer; }
  .action.danger { background: var(--error-color, #db4437); }
  .mini { padding:4px 8px; border-radius:8px; border:none; background: var(--mcz-red); color:#fff; font-size:11px; cursor:pointer; }
  .switch { position:relative; width:48px; height:28px; } .switch input { opacity:0; width:0; height:0; }
  .switch i { position:absolute; inset:0; background: var(--mcz-off); border-radius:20px; transition:.2s; cursor:pointer; }
  .switch i::before { content:""; position:absolute; width:22px; height:22px; left:3px; top:3px; background:#fff; border-radius:50%; transition:.2s; }
  .switch input:checked + i { background: var(--mcz-red); } .switch input:checked + i::before { transform: translateX(20px); }
  .hint { display:flex; gap:10px; padding:12px 16px; font-size:13px; background: var(--secondary-background-color); border-radius:12px; margin:8px; }
  .hint.danger { background: rgba(219,68,55,.15); color: var(--error-color); }
  .brazier { display:flex; flex-direction:column; align-items:center; gap:8px; padding:24px; }
  .brazier ha-icon { --mdc-icon-size:64px; color:#ff7a18; } .brazier.moving ha-icon { animation: spin 2s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .chrono { padding: 8px 12px 14px; } .brush { display:flex; gap:6px; align-items:center; margin-bottom:10px; font-size:13px; }
  .brush button { border-width:2px; } .brush button.on { background: var(--secondary-text-color); color: var(--card-background-color); }
  .chours { position:relative; height:16px; margin-left:30px; margin-right:58px; font-size:10px; color: var(--secondary-text-color); }
  .chours span { position:absolute; transform:translateX(-50%); }
  .cday { display:flex; align-items:center; gap:6px; margin:4px 0; } .cday b { width:24px; font-size:12px; }
  .cslots { flex:1; display:grid; grid-template-columns: repeat(48, 1fr); gap:1px; touch-action:none; }
  .cslots i { height:26px; border-radius:2px; cursor:crosshair; }
  .cslots i:nth-child(2n) { margin-right:0; } .cslots i:nth-child(6n) { box-shadow: 1px 0 0 var(--divider-color); }
  .alarmrow ha-icon { color: var(--error-color); } .alarmrow span { flex:1; }
  .term { flex:1; padding:8px; border-radius:8px; border:1px solid var(--divider-color); background: var(--secondary-background-color); color:inherit; font-family:monospace; }
  pre { margin:0 16px 12px; padding:10px; background: var(--secondary-background-color); border-radius:10px; font-size:11px; overflow:auto; max-height:320px; white-space:pre-wrap; word-break:break-all; }
  .back { background:none; border:none; color:inherit; cursor:pointer; padding:0; margin-bottom:-4px; } .back ha-icon { --mdc-icon-size:30px; }
  .toast { position:fixed; bottom:76px; left:50%; transform:translateX(-50%); background:#323232; color:#fff; padding:10px 18px; border-radius:20px; font-size:14px; box-shadow:0 4px 12px rgba(0,0,0,.3); }
  .toast.error { background: var(--error-color, #db4437); }
  .loading { display:grid; place-items:center; height:200px; } .loading ha-icon { animation: spin 1s linear infinite; --mdc-icon-size:40px; }
  @media (max-width: 480px) { .chips { grid-template-columns: repeat(2, 1fr); } .num input { width:64px; } }
`;

customElements.define("mcz-maestro-panel", McZMaestroPanel);
