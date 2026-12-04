/* B-12 / frontend-ui port: Command page component (Alpine.js, no build step).
   Reads /queue, /system, /cases, /dma/{id}; writes only via POST /cases/{id}/transition.
   No client-side scoring: every number shown comes from the server snapshot. */
(function () {
  "use strict";

  /* Mirrors app/cases/states.py (ARCHITECTURE.md §8.1); the server stays the authority. */
  var NEXT = {
    new: ["assigned", "escalated"],
    assigned: ["acknowledged", "escalated"],
    acknowledged: ["in_progress", "escalated"],
    in_progress: ["resolved", "escalated"],
    resolved: ["closed", "escalated"],
    escalated: ["assigned", "closed"],
    closed: []
  };
  var ROLE_ACTIONS = {
    coordinator: { assigned: "Assign", escalated: "Escalate", closed: "Close" },
    crew_lead: { acknowledged: "Acknowledge", in_progress: "Start work", resolved: "Resolve" },
    nrw_analyst: { resolved: "Resolve", closed: "Close", escalated: "Escalate" }
  };
  var ROLE_CODES = {
    coordinator: ["leak_repaired", "no_leak_found", "false_positive_reports", "data_artifact", "demand_surge", "referred"],
    crew_lead: ["leak_repaired", "no_leak_found", "referred"],
    nrw_analyst: ["false_positive_reports", "data_artifact", "demand_surge", "no_leak_found"]
  };
  var WHO = { coordinator: "Coordinator", crew_lead: "Crew lead", nrw_analyst: "NRW analyst" };

  function commandApp() {
    return NH.compose(NH.shell("command"), {
      cases: [],
      detail: null,
      selectedDma: null,
      audit: [],
      alertLang: "en",
      resolutionCode: "",
      assignee: "",
      note: "",
      busy: false,
      prevRanks: {},
      pulsing: {},
      map: null,
      centerTab: "map",
      rainfallByDma: {},
      schedule: null,
      assetGraph: null,

      init: function () {
        var self = this;
        this.load();
        setInterval(function () { self.load(); }, 3000);
        if (window.NHMap) {
          this.map = NHMap.mount("map", function (dma) { self.select(dma); });
        }
      },

      load: async function () {
        await this.loadShell();
        if (!this.snapshot) return;
        this.trackRanks();
        try { this.cases = await API.get("/cases"); } catch (error) { /* keep last */ }
        try {
          var rf = await API.get("/rainfall");
          var byDma = {};
          (rf.items || []).forEach(function (it) { byDma[it.dma_id] = it; });
          this.rainfallByDma = byDma;
        } catch (error) { /* keep last */ }
        if (this.centerTab === "schedule") {
          try { this.schedule = await API.get("/schedule"); } catch (error) { /* keep last */ }
        }
        var dma = this.selectedDma || (this.items[0] && this.items[0].dma_id);
        if (dma) await this.select(dma, true);
        if (this.map) this.map.refresh(this.selectedDma);
      },

      setCenterTab: async function (tab) {
        this.centerTab = tab;
        if (tab === "schedule") {
          try { this.schedule = await API.get("/schedule"); } catch (error) { /* keep last */ }
        } else if (tab === "assets" && this.selectedDma) {
          try { this.assetGraph = await API.get("/assets/graph?dma_id=" + encodeURIComponent(this.selectedDma)); } catch (error) { /* keep last */ }
        } else if (tab === "map" && this.map) {
          this.map.refresh(this.selectedDma);
        }
      },

      get selectedRainfall() {
        return this.selectedDma ? (this.rainfallByDma[this.selectedDma] || null) : null;
      },

      get assetLayout() {
        var g = this.assetGraph;
        if (!g || !g.nodes || !g.nodes.length) return null;
        var w = 680, h = 250;
        var sources = g.nodes.filter(function (n) { return n.kind === "source"; });
        var valves = g.nodes.filter(function (n) { return n.kind === "valve"; });
        var dmas = g.nodes.filter(function (n) { return n.kind === "dma"; });
        var leaves = g.nodes.filter(function (n) { return n.kind === "sensor" || n.kind === "critical_site"; });
        var pos = {};
        var place = function (list, x) {
          var step = h / (list.length + 1);
          list.forEach(function (n, i) { pos[n.id] = { x: x, y: Math.round(step * (i + 1)) }; });
        };
        place(sources, 96);
        place(valves, 260);
        place(dmas, 424);
        place(leaves, 586);
        var nodes = g.nodes.filter(function (n) { return pos[n.id]; }).map(function (n) {
          var p = pos[n.id];
          var meta = n.meta || {};
          var tone = "neutral";
          var sub = n.kind.replace("_", " ");
          if (n.kind === "dma") {
            tone = meta.degraded ? "stale" : (meta.rank && meta.rank <= 2 ? "loss" : "accent");
            sub = (meta.rank ? "rank #" + meta.rank : "unranked") + " · " + (meta.pipe_km_est || "—") + " km";
          } else if (n.kind === "sensor") {
            tone = meta.feed_status === "live" ? "resolved" : "stale";
            sub = "sensor · " + (meta.feed_status || "unknown");
          } else if (n.kind === "valve") {
            sub = "inlet · read-only";
          } else if (n.kind === "critical_site") {
            sub = meta.site_type || "critical site";
          } else if (n.kind === "source") {
            sub = "supply header";
          }
          return { id: n.id, x: p.x, y: p.y, title: n.id, sub: sub, tone: tone };
        });
        var edges = (g.edges || []).filter(function (e) { return pos[e.from] && pos[e.to]; }).map(function (e) {
          var a = pos[e.from], b = pos[e.to];
          return {
            x1: a.x + 78, y1: a.y, x2: b.x - 78, y2: b.y,
            mx: Math.round((a.x + b.x) / 2), my: Math.round((a.y + b.y) / 2),
            kind: e.kind, label: e.kind === "monitored_by" ? "pressure" : (e.kind === "serves" ? e.label : "")
          };
        });
        return { w: w, h: h, nodes: nodes, edges: edges };
      },

      assetNodeSummary: function (n) {
        var m = n.meta || {};
        if (n.kind === "dma") return n.label + " · pop " + (m.population_est || "—") + " · " + (m.pipe_km_est || "—") + " km";
        if (n.kind === "sensor") return "feed " + (m.feed_status || "unknown") + (m.last_live_at ? " · last live " + NH.hhmm(m.last_live_at) : "");
        if (n.kind === "valve") return "district boundary valve · manual field only (no remote control)";
        if (n.kind === "critical_site") return n.label + " (" + (m.site_type || "site") + ")";
        return n.label + (m.trunk ? " · " + m.trunk : "");
      },

      trackRanks: function () {
        var prev = this.prevRanks;
        var next = {};
        var pulsing = {};
        this.items.forEach(function (item) {
          next[item.dma_id] = item.rank;
          if (prev[item.dma_id] !== undefined && prev[item.dma_id] !== item.rank) pulsing[item.dma_id] = true;
        });
        this.deltas = {};
        var self = this;
        Object.keys(next).forEach(function (id) {
          if (prev[id] !== undefined && prev[id] !== next[id]) self.deltas[id] = prev[id] - next[id];
        });
        this.prevRanks = next;
        this.pulsing = pulsing;
      },
      deltas: {},
      delta: function (item) {
        var d = this.deltas[item.dma_id];
        if (!d) return "";
        return (d > 0 ? "↑" : "↓") + Math.abs(d);
      },

      get selected() {
        var dma = this.selectedDma;
        return this.items.concat(this.unranked).find(function (item) { return item.dma_id === dma; }) || null;
      },
      get selectedCase() {
        var sel = this.selected;
        var dma = this.selectedDma;
        var byId = sel && sel.case_id;
        var open = this.cases.filter(function (c) { return c.dma_id === dma; });
        return open.find(function (c) { return c.case_id === byId; }) ||
          open.find(function (c) { return c.state !== "closed"; }) || open[0] || null;
      },

      select: async function (dma, quiet) {
        var changed = dma !== this.selectedDma;
        this.selectedDma = dma;
        if (changed) {
          this.alertLang = "en";
          this.note = "";
          this.resolutionCode = "";
          if (this.map) this.map.refresh(dma);
        }
        try { this.detail = await API.get("/dma/" + encodeURIComponent(dma)); } catch (error) { if (changed) this.detail = null; }
        if (this.centerTab === "assets") {
          try { this.assetGraph = await API.get("/assets/graph?dma_id=" + encodeURIComponent(dma)); } catch (error) { if (changed) this.assetGraph = null; }
        }
        var current = this.selectedCase;
        if (current) {
          try { this.audit = await API.get("/cases/" + current.case_id + "/audit"); } catch (error) { if (!quiet) this.audit = []; }
          if (changed || !this.assignee) this.assignee = current.assignee || (this.selected && this.selected.suggested_crew) || "";
        } else {
          this.audit = [];
        }
      },

      /* ── queue row helpers ── */
      factorWidth: function (item, role) {
        var f = item && item.factors && item.factors[role];
        if (!f || f.status === "unavailable") return 0;
        return Math.max(4, Math.round(f.score * 100));
      },
      factorClass: function (item, role) {
        var f = item && item.factors && item.factors[role];
        if (!f || f.status === "unavailable") return role + " na";
        return role + (f.status !== "ok" || f.confidence < 1 ? " hatched" : "");
      },
      factorTitle: function (item, role) {
        var f = item && item.factors && item.factors[role];
        if (!f) return this.roleLabel[role] + " · n/a";
        return this.roleLabel[role] + " · score " + this.num(f.score, 2) + " · conf " + this.num(f.confidence, 2) + " · " + f.status;
      },
      evidenceLine: function (item) {
        var e = (item && item.evidence) || {};
        var parts = [];
        if (e.nf_uplift_pct !== undefined && e.nf_uplift_pct !== null) parts.push(this.signed(e.nf_uplift_pct) + "% night flow");
        if (e.excess_loss_kl >= 0.5) parts.push(this.num(e.excess_loss_kl, 0) + " kL excess loss");
        if (e.reports_unique) parts.push(e.reports_unique + " unique reports");
        if (e.pressure_event) parts.push("pressure " + (e.pressure_severity || "event"));
        if (e.wo) parts.push("WO " + e.wo);
        return parts.length ? parts.join(" · ") : "metrics only";
      },

      /* ── case card ── */
      alertText: function () {
        var item = this.selected;
        if (!item) return "";
        if (this.alertLang === "bn") return item.alert_bn || "";
        if (this.alertLang === "banglish") return item.alert_banglish || "";
        return item.alert_en || "";
      },
      evidenceRows: function () {
        var e = (this.selected && this.selected.evidence) || {};
        var rows = [];
        var add = function (k, v) { if (v !== null && v !== undefined && v !== "" && v !== false) rows.push([k, v]); };
        add("night flow", e.nf_kl_h !== undefined ? this.num(e.nf_kl_h) + " kL/h (base " + this.num(e.nf_baseline_kl_h) + ", " + this.signed(e.nf_uplift_pct) + "%)" : null);
        add("loss", e.loss_kl !== undefined ? this.num(e.loss_kl, 0) + " kL (base " + this.num(e.baseline_loss_kl, 0) + ")" : null);
        add("consumption", e.consumption_pct !== undefined && e.consumption_pct !== null ? this.signed(e.consumption_pct) + "%" : null);
        add("onset", e.cusum_onset ? NH.hhmm(e.cusum_onset) + " " + this.day(e.cusum_onset) : null);
        add("pressure", e.pressure_event ? (e.pressure_severity || "event") + (e.pressure_kpa ? " · " + this.num(e.pressure_kpa) + " kPa" : "") + (e.pressure_open ? " · open" : "") : e.pressure_note);
        add("reports", e.reports_raw !== undefined ? e.reports_unique + " unique of " + e.reports_raw + " raw" + (e.report_clusters ? " · " + e.report_clusters + " cluster(s)" : "") : null);
        add("work order", e.wo ? e.wo + " · " + (e.wo_type || "") + " · " + (e.wo_status || "") + (e.wo_age_d !== undefined ? " · " + e.wo_age_d + " d" : "") : null);
        add("sensor", e.sensor_id ? e.sensor_id + " · " + (e.feed_status || "") + (e.last_live_at ? " · last live " + NH.hhmm(e.last_live_at) : "") : null);
        add("flags", (e.effective_flags || []).filter(function (f) { return f !== "ok"; }).join(", "));
        return rows;
      },
      impactText: function () {
        var item = this.selected;
        if (!item) return "";
        var e = item.evidence || {};
        var parts = ["score " + this.num(item.factors && item.factors.impact ? item.factors.impact.score : null, 2)];
        if (e.population) parts.push("pop. " + Number(e.population).toLocaleString("en-US"));
        (e.critical_sites_detail || []).slice(0, 3).forEach(function (s) {
          parts.push(s.name + " (" + s.type + ", " + Math.round(s.distance_m) + " m)");
        });
        return parts.join(" · ");
      },

      /* Sparkline of the last 14 night-flow points: real rows solid, generated dashed, baseline dashed. */
      get spark() {
        var series = ((this.detail && this.detail.series) || []).filter(function (r) {
          return r.night_flow_kl_h !== null && r.night_flow_kl_h !== undefined;
        }).slice(-14);
        if (series.length < 2) return null;
        var base = this.detail.baseline && this.detail.baseline.night_flow_kl_h_median;
        var values = series.map(function (r) { return r.night_flow_kl_h; });
        if (base) values.push(base);
        var lo = Math.min.apply(null, values);
        var hi = Math.max.apply(null, values);
        var span = hi - lo || 1;
        var w = 360, h = 34;
        var pt = function (v, i) {
          return [Math.round(i * (w / (series.length - 1)) * 10) / 10, Math.round((h - 3 - ((v - lo) / span) * (h - 6)) * 10) / 10];
        };
        var real = "", gen = "";
        for (var i = 1; i < series.length; i++) {
          var a = pt(series[i - 1].night_flow_kl_h, i - 1), b = pt(series[i].night_flow_kl_h, i);
          var seg = "M" + a[0] + "," + a[1] + "L" + b[0] + "," + b[1];
          if (series[i].source === "generated") gen += seg; else real += seg;
        }
        var last = pt(series[series.length - 1].night_flow_kl_h, series.length - 1);
        return {
          w: w, h: h, real: real, gen: gen,
          base: base ? pt(base, 0)[1] : null,
          last: last,
          from: this.day(series[0].ts), to: this.day(series[series.length - 1].ts)
        };
      },

      get frozenCaveat() { return !!(this.selected && this.selected.evidence_frozen_at); },

      actions: function () {
        var current = this.selectedCase;
        if (!current) return [];
        var allowed = ROLE_ACTIONS[this.actingAs] || {};
        return (NEXT[current.state] || []).filter(function (s) { return allowed[s]; })
          .map(function (s) { return { to: s, label: allowed[s] }; });
      },
      /* Which role could move this case next, for the hint line. */
      hint: function () {
        var current = this.selectedCase;
        if (!current || this.actions().length) return "";
        if (current.state === "closed") return "Case closed.";
        var next = NEXT[current.state] || [];
        var roles = Object.keys(ROLE_ACTIONS).filter(function (r) {
          return next.some(function (s) { return ROLE_ACTIONS[r][s]; });
        });
        return roles.length ? "Switch to " + roles.map(function (r) { return WHO[r]; }).join(" or ") + " to " +
          ROLE_ACTIONS[roles[0]][next.find(function (s) { return ROLE_ACTIONS[roles[0]][s]; })].toLowerCase() + "." : "";
      },
      get codes() { return ROLE_CODES[this.actingAs] || []; },
      needsCode: function () {
        return this.actions().some(function (a) { return a.to === "resolved" || a.to === "closed"; });
      },
      needsAssignee: function () {
        return this.actions().some(function (a) { return a.to === "assigned"; });
      },
      get crewIds() { return ((this.system && this.system.crews) || []).map(function (c) { return c.crew_id; }); },

      act: async function (to) {
        var current = this.selectedCase;
        if (!current || this.busy) return;
        var closing = to === "resolved" || to === "closed";
        if (closing && !this.resolutionCode) {
          this.notify("Pick a resolution code first.", "warn");
          return;
        }
        var body = {
          to: to, actor: this.actorName || WHO[this.actingAs], actor_role: this.actingAs,
          note: this.note || null,
          resolution_code: closing ? this.resolutionCode : null,
          assignee: to === "assigned" ? (this.assignee || null) : null
        };
        this.busy = true;
        try {
          await API.post("/cases/" + current.case_id + "/transition", body);
          this.note = "";
          this.resolutionCode = "";
          this.notify(current.case_id + " → " + to.replace("_", " ") + " by " + body.actor + " (" + WHO[this.actingAs] + ")");
          await this.load();
        } catch (error) {
          this.notify("Not allowed: " + error.message, "warn");
        } finally {
          this.busy = false;
        }
      },

      auditText: function (entry) {
        var t = (entry.from_state ? entry.from_state.replace("_", " ") + " → " : "opened · ") + entry.to_state.replace("_", " ");
        return t + " · " + entry.actor + " (" + entry.actor_role.replace("_", " ") + ")";
      }
    });
  }

  window.commandApp = commandApp;
})();
