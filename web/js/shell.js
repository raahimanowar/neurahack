/* Shared page shell: status strip, "Acting as" switcher, toasts, formatting.
   Every page composes its Alpine component as  NH.compose(NH.shell("command"), {...}).
   Wording is safe by construction: chips come from a fixed pattern → label map. */
(function () {
  "use strict";

  var ROLES = ["temporal", "hydraulic", "reports", "impact"];
  var ROLE_LABEL = { temporal: "R1 temporal", hydraulic: "R2 hydraulic", reports: "R3 reports", impact: "R4 impact" };
  var ACTOR_ROLES = [
    { id: "coordinator", label: "Coordinator", name: "R. Ahmed" },
    { id: "crew_lead", label: "Crew lead", name: "S. Karim" },
    { id: "nrw_analyst", label: "NRW analyst", name: "N. Islam" }
  ];

  /* pattern code → [label, tone]; the only words the UI shows for patterns. */
  var PATTERN = {
    night_flow_uplift: ["Suspected loss", "loss"],
    apparent_loss_widening: ["Suspected loss", "loss"],
    multi_cause: ["Demand surge", "artifact"],
    demand_surge: ["Demand surge", "artifact"],
    billing_artifact: ["Billing artifact", "artifact"],
    report_driven: ["Needs verification", "review"],
    report_cluster: ["Report cluster", "review"],
    pressure_stress: ["Unusual pattern", "neutral"]
  };
  var PATTERN_TEXT = {
    night_flow_uplift: "night-flow uplift", apparent_loss_widening: "apparent-loss widening",
    multi_cause: "demand surge and suspected loss", demand_surge: "demand surge",
    billing_artifact: "billing artifact", report_driven: "reports only", report_cluster: "report cluster",
    pressure_stress: "pressure stress"
  };

  function compose(base, extra) {
    var out = {};
    [base, extra].forEach(function (src) {
      Object.defineProperties(out, Object.getOwnPropertyDescriptors(src));
    });
    return out;
  }

  function hhmm(iso) { return iso ? String(iso).slice(11, 16) : "—"; }
  function day(iso) { return iso ? String(iso).slice(0, 10) : "—"; }
  function bdt(iso) {
    if (!iso) return "—";
    var d = new Date(iso);
    d = new Date(d.getTime() + 6 * 3600 * 1000);
    return d.toISOString().slice(11, 16);
  }

  function chips(item) {
    if (!item) return [];
    var seen = {};
    var out = [];
    var push = function (label, tone) {
      if (seen[label]) return;
      seen[label] = true;
      out.push({ label: label, tone: tone });
    };
    var p = item.pattern || [];
    if (p.indexOf("multi_cause") >= 0) push("Suspected loss", "loss");
    p.forEach(function (code) {
      var m = PATTERN[code];
      if (m) push(m[0], m[1]);
    });
    if (item.rank === null && p.indexOf("billing_artifact") >= 0) push("not ranked", "artifact");
    if (!out.length && item.review_required) push("Needs verification", "review");
    return out;
  }

  function shell(page) {
    return {
      page: page,
      snapshot: null,
      system: null,
      offline: false,
      toasts: [],
      toastSeq: 0,
      actorRoles: ACTOR_ROLES,
      actingAs: sessionStorage.getItem("nh.actingAs") || "coordinator",
      actorName: sessionStorage.getItem("nh.actorName") || "R. Ahmed",
      roles: ROLES,
      roleLabel: ROLE_LABEL,

      setActing: function (role) {
        var meta = ACTOR_ROLES.find(function (r) { return r.id === role; });
        var known = ACTOR_ROLES.some(function (r) { return r.name === this.actorName; }, this);
        this.actingAs = role;
        if (meta && known) this.actorName = meta.name;
        sessionStorage.setItem("nh.actingAs", this.actingAs);
        sessionStorage.setItem("nh.actorName", this.actorName);
      },
      saveName: function () { sessionStorage.setItem("nh.actorName", this.actorName); },

      loadShell: async function () {
        try {
          var both = await Promise.all([API.get("/queue").catch(function () { return null; }), API.get("/system")]);
          this.snapshot = both[0];
          this.system = both[1];
          this.offline = false;
        } catch (error) {
          this.offline = true;
        }
      },

      /* ── status strip ── */
      get asOf() {
        var iso = (this.system && this.system.as_of) || (this.snapshot && this.snapshot.as_of);
        return iso ? day(iso).slice(5) + " " + hhmm(iso) + "Z · " + bdt(iso) + " BDT" : "—";
      },
      get fallback() { return !!(this.snapshot && this.snapshot.mode === "fallback"); },
      get rolesUp() {
        var roles = (this.snapshot && this.snapshot.roles) || {};
        return ROLES.filter(function (r) { return roles[r] && roles[r] !== "unavailable"; }).length;
      },
      get rolesDown() {
        var roles = (this.snapshot && this.snapshot.roles) || {};
        return ROLES.filter(function (r) { return roles[r] === "unavailable"; });
      },
      get degradedFeeds() {
        return ((this.system && this.system.feeds) || []).filter(function (f) { return f.feed_status !== "live"; });
      },
      get metricsDegraded() {
        return (this.items || []).filter(function (i) {
          return i.factors && i.factors.temporal && i.factors.temporal.status !== "ok" && i.evidence_frozen_at;
        }).length;
      },
      get crew() {
        var crews = (this.system && this.system.crews) || [];
        var avail = crews.filter(function (c) { return c.status === "available"; });
        return avail[0] || crews[0] || null;
      },
      get policy() { return (this.snapshot && this.snapshot.policy_version) || (this.system && this.system.policy_version) || "—"; },
      get items() { return (this.snapshot && this.snapshot.items) || []; },
      get unranked() { return (this.snapshot && this.snapshot.unranked) || []; },

      /* ── helpers ── */
      hhmm: hhmm,
      day: day,
      chips: chips,
      patternText: function (item) {
        return ((item && item.pattern) || []).map(function (c) { return PATTERN_TEXT[c] || c.replace(/_/g, " "); }).join(" + ") || "no unusual pattern";
      },
      num: function (v, digits) {
        if (v === null || v === undefined || v === "") return "—";
        var n = Number(v);
        if (!isFinite(n)) return String(v);
        var s = Number.isInteger(n) ? String(n) : n.toFixed(digits === undefined ? 1 : digits);
        return /^-0(\.0+)?$/.test(s) ? s.slice(1) : s; // never show "-0"
      },
      signed: function (v) {
        if (v === null || v === undefined) return "—";
        var n = Number(v);
        return (n > 0 ? "+" : "") + (Number.isInteger(n) ? n : n.toFixed(1));
      },
      feedFor: function (dmaId) {
        return ((this.system && this.system.feeds) || []).find(function (f) { return f.dma_id === dmaId; }) || null;
      },
      degradedLabel: function (item) {
        if (!item) return "";
        var feed = this.feedFor(item.dma_id);
        if (feed && feed.feed_status !== "live") {
          return feed.feed_status + " since " + hhmm(feed.last_live_at || item.evidence_frozen_at);
        }
        return item.evidence_frozen_at ? "stale since " + hhmm(item.evidence_frozen_at) : "";
      },
      /* "High is never rendered when any input is stale" (DESIGN.md §4). */
      confWord: function (item) {
        if (!item) return "low";
        var w = item.confidence_label;
        if (w === "high" && (item.evidence_frozen_at || this.degradedLabel(item))) return "medium";
        return w;
      },
      confLevel: function (item) {
        var w = this.confWord(item);
        return w === "high" ? 3 : (w === "medium" ? 2 : 1);
      },

      notify: function (message, kind, link) {
        var id = ++this.toastSeq;
        this.toasts.push({ id: id, message: message, kind: kind || "info", link: link || null });
        var self = this;
        setTimeout(function () { self.dismiss(id); }, link ? 8000 : 4000);
      },
      dismiss: function (id) { this.toasts = this.toasts.filter(function (t) { return t.id !== id; }); }
    };
  }

  window.NH = { compose: compose, shell: shell, ROLES: ROLES, ROLE_LABEL: ROLE_LABEL, hhmm: hhmm };
})();
