/* B-15: Ops page (DESIGN.md §5.3). Health cards from /health + /api/v1/system; failure toggles
   through /api/v1/admin/* with the admin token entered once per session (sessionStorage only);
   latest load-test summary from /api/v1/system/loadtest. */
(function () {
  "use strict";

  var ROLE_TEXT = {
    temporal: "night flow, CUSUM onset, loss trend",
    hydraulic: "pressure events vs demand",
    reports: "citizen reports, dedup and clusters",
    impact: "population and critical sites"
  };

  function opsApp() {
    return NH.compose(NH.shell("ops"), {
      health: null,
      runs: [],
      loadtest: null,
      loadtestError: "",
      token: sessionStorage.getItem("nh.adminToken") || "",
      tokenInput: "",
      busy: "",
      roleText: ROLE_TEXT,

      init: function () {
        var self = this;
        this.refresh();
        this.loadLoadtest();
        setInterval(function () { self.refresh(); }, 3000);
      },
      refresh: async function () {
        await this.loadShell();
        try { this.health = await API.health(); } catch (error) { this.health = null; }
        try { this.runs = await API.get("/ingest/runs"); } catch (error) { /* keep */ }
      },
      loadLoadtest: async function () {
        try { this.loadtest = await API.get("/system/loadtest"); this.loadtestError = ""; } catch (error) {
          this.loadtest = null;
          this.loadtestError = error.message;
        }
      },

      saveToken: function () {
        this.token = this.tokenInput.trim();
        this.tokenInput = "";
        sessionStorage.setItem("nh.adminToken", this.token);
      },
      forgetToken: function () { this.token = ""; sessionStorage.removeItem("nh.adminToken"); },

      get toggles() { return (this.health && this.health.toggles) || (this.system && this.system.toggles) || []; },
      isOff: function (target) { return this.toggles.indexOf(target) >= 0; },
      get adminState() { return (this.health && this.health.admin_token) || (this.system && this.system.admin_token) || "—"; },
      get lastRun() { return this.runs[0] || null; },

      admin: async function (path, label) {
        if (!this.token) { this.notify("Enter the admin token first.", "warn"); return; }
        this.busy = path;
        try {
          var r = await API.post("/admin/" + path, undefined, this.token);
          this.notify(label + " · mode " + r.mode + " · snapshot v" + r.snapshot_version, "info", { href: "/", text: "See it on Command →" });
        } catch (error) {
          if (error.status === 401) this.forgetToken();
          this.notify(label + " failed: " + error.message, "warn");
        } finally {
          this.busy = "";
          this.refresh();
        }
      },
      toggle: function (target, label) {
        if (this.isOff(target)) {
          this.notify("Use Restore all to bring " + label + " back.", "warn");
          return;
        }
        this.admin("fail/" + encodeURIComponent(target), "Disabled " + label);
      },
      reset: function () {
        if (!confirm("Reset to the seeded baseline? Replays, uploads and case actions since startup are discarded.")) return;
        this.admin("reset", "Reset to baseline");
      },

      ms: function (v) { return v === null || v === undefined ? "—" : Number(v).toFixed(0); },
      levels: function (block) { return (block && block.levels) || []; }
    });
  }

  window.opsApp = opsApp;
})();
