/* B-07: Ops page — health, failure toggles, restore and reset.
   The admin token is entered by the operator (never baked into the page): the
   admin routes answer 503 without ADMIN_TOKEN and 401 with a wrong one. */
(function () {
  "use strict";

  var ROLES = ["temporal", "hydraulic", "reports", "impact"];
  var ROLE_LABEL = {
    temporal: "R1 temporal", hydraulic: "R2 hydraulic",
    reports: "R3 reports", impact: "R4 impact"
  };

  function opsApp() {
    return {
      system: null,
      token: "",
      busy: false,
      toast: "",
      roles: ROLES,
      roleLabel: ROLE_LABEL,

      init: function () {
        this.load();
        setInterval(this.load.bind(this), 3000);
      },

      load: async function () {
        try {
          this.system = await API.get("/system");
        } catch (error) {
          this.system = this.system || null;
        }
      },

      get mode() { return this.system ? this.system.mode : "—"; },
      get toggles() { return (this.system && this.system.toggles) || []; },
      get rolesOk() {
        if (!this.system) return 0;
        return ROLES.filter(function (role) {
          return this.system.roles[role] === "ok";
        }, this).length;
      },
      get feedsDown() {
        if (!this.system) return 0;
        return this.system.feeds.filter(function (feed) {
          return feed.feed_status !== "live";
        }).length;
      },
      get crewsOnShift() {
        if (!this.system) return 0;
        return this.system.crews.filter(function (crew) {
          return crew.status === "on_shift";
        }).length;
      },
      get adminEnabled() {
        return !!(this.system && this.system.admin_token === "ok");
      },

      isDown: function (role) {
        return this.toggles.indexOf("role:" + role) >= 0;
      },
      isIntelDown: function () {
        return this.toggles.indexOf("intel") >= 0;
      },
      isReadOnly: function () {
        return this.toggles.indexOf("db_readonly") >= 0;
      },

      roleStatus: function (role) {
        if (!this.system) return "—";
        if (this.isDown(role)) return "disabled";
        return this.system.roles[role];
      },

      call: async function (path, body) {
        this.busy = true;
        try {
          await API.post(path, body, this.token);
          this.toast = "Applied · " + path;
          await this.load();
        } catch (error) {
          this.toast = "Rejected · " + error.message;
        } finally {
          this.busy = false;
          setTimeout(function () { this.toast = ""; }.bind(this), 4000);
        }
      },

      disableRole: function (role) {
        this.call("/admin/fail/role:" + role, {});
      },
      disableIntel: function () {
        this.call("/admin/fail/intel", {});
      },
      readOnly: function () {
        this.call("/admin/fail/db_readonly", {});
      },
      restore: function () {
        this.call("/admin/restore", {});
      },
      reset: function () {
        this.call("/admin/reset", {});
      },

      notify: function (message) {
        this.toast = message;
        setTimeout(function () { this.toast = ""; }.bind(this), 4000);
      }
    };
  }

  window.opsApp = opsApp;
})();
