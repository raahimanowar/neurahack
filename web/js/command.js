/* B-12: Command page component (Alpine.js, no build step). */
(function () {
  "use strict";

  var ROLES = ["temporal", "hydraulic", "reports", "impact"];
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
    crew_lead: { acknowledged: "Acknowledge", in_progress: "Start", resolved: "Resolve" },
    nrw_analyst: { resolved: "Resolve", closed: "Close", escalated: "Escalate" }
  };
  var CODES = ["leak_repaired", "no_leak_found", "false_positive_reports",
    "data_artifact", "demand_surge", "referred"];

  function confidenceSegments(label) {
    return label === "high" ? 3 : (label === "medium" ? 2 : 1);
  }

  function commandApp() {
    return {
      snapshot: null,
      system: null,
      cases: [],
      selectedDma: null,
      audit: [],
      actingAs: "coordinator",
      actorName: "R. Ahmed",
      alertLang: "en",
      resolutionCode: "leak_repaired",
      note: "",
      toast: "",
      roles: ROLES,
      codes: CODES,

      init: function () {
        var self = this;
        this.load();
        setInterval(function () { self.load(); }, 3000);
      },

      load: async function () {
        try {
          this.snapshot = await API.get("/queue");
          this.system = await API.get("/system");
          this.cases = await API.get("/cases");
          var dma = this.selectedDma || (this.items[0] && this.items[0].dma_id);
          if (dma) await this.select(dma);
        } catch (error) {
          this.snapshot = this.snapshot || null;
        }
      },

      get items() { return (this.snapshot && this.snapshot.items) || []; },
      get unranked() { return (this.snapshot && this.snapshot.unranked) || []; },

      get selected() {
        var dma = this.selectedDma;
        return this.items.concat(this.unranked).find(function (item) {
          return item.dma_id === dma;
        }) || null;
      },

      get selectedCase() {
        var dma = this.selectedDma;
        return this.cases.find(function (item) { return item.dma_id === dma; }) || null;
      },

      get rolesOk() {
        if (!this.snapshot) return 0;
        return ROLES.filter(function (role) {
          return this.snapshot.roles[role] === "ok";
        }, this).length;
      },

      get degradedFeeds() {
        if (!this.system) return 0;
        return this.system.feeds.filter(function (feed) {
          return feed.feed_status !== "live";
        }).length;
      },

      get crewSummary() {
        if (!this.system || !this.system.crews.length) return "";
        var crew = this.system.crews[0];
        return crew.crew_id + " 0/" + crew.max_jobs_per_shift;
      },

      select: async function (dma) {
        this.selectedDma = dma;
        var selectedCase = this.selectedCase;
        if (selectedCase) {
          try {
            this.audit = await API.get("/cases/" + selectedCase.case_id + "/audit");
          } catch (error) { this.audit = []; }
        } else {
          this.audit = [];
        }
      },

      factorWidth: function (role) {
        var item = this.selected;
        if (!item || !item.factors[role]) return 0;
        return Math.round(item.factors[role].score * 100);
      },

      factorHatched: function (role) {
        var item = this.selected;
        return !!(item && item.factors[role] && item.factors[role].status !== "ok");
      },

      segments: function (item) {
        return confidenceSegments(item && item.confidence_label);
      },

      alertText: function () {
        var item = this.selected;
        if (!item) return "";
        if (this.alertLang === "bn") return item.alert_bn || "";
        if (this.alertLang === "banglish") return item.alert_banglish || "";
        return item.alert_en || "";
      },

      actions: function () {
        var current = this.selectedCase;
        if (!current) return [];
        var allowed = ROLE_ACTIONS[this.actingAs] || {};
        return (NEXT[current.state] || []).filter(function (state) {
          return allowed[state];
        }).map(function (state) {
          return { to: state, label: allowed[state] };
        });
      },

      needsCode: function (to) { return to === "resolved" || to === "closed"; },

      act: async function (to) {
        var current = this.selectedCase;
        if (!current) return;
        var body = {
          to: to, actor: this.actorName, actor_role: this.actingAs,
          note: this.note || null,
          resolution_code: this.needsCode(to) ? this.resolutionCode : null
        };
        try {
          await API.post("/cases/" + current.case_id + "/transition", body);
          this.note = "";
          this.notify("Case " + to);
          await this.load();
        } catch (error) {
          this.notify("Action rejected: " + error.message);
        }
      },

      notify: function (message) {
        var self = this;
        this.toast = message;
        setTimeout(function () { self.toast = ""; }, 4000);
      }
    };
  }

  window.commandApp = commandApp;
})();
