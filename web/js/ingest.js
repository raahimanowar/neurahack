/* B-13: Ingest page (DESIGN.md §5.2). Upload goes through POST /ingest/upload, which runs the
   single ingest_file() entry point; replays go through POST /scenarios/{id}/replay.
   The page only shows what the server returns: detected entity, counts, reject codes. */
(function () {
  "use strict";

  var SCENARIOS = [
    { id: "a", title: "Replay A", text: "billing spike" },
    { id: "b", title: "Replay B", text: "report flood · Dhanmondi" },
    { id: "c", title: "Replay C", text: "stale pressure feed" },
    { id: "d", title: "Replay D", text: "combined stress" },
    { id: "e", title: "Replay E", text: "work-order closure" }
  ];
  var MAX = 5 * 1024 * 1024;

  function ingestApp() {
    return NH.compose(NH.shell("ingest"), {
      scenarios: SCENARIOS,
      last: null,
      runs: [],
      over: false,
      busy: "",
      clockNote: {},

      init: function () {
        var self = this;
        this.refresh();
        setInterval(function () { self.refresh(); }, 5000);
      },
      refresh: async function () {
        await this.loadShell();
        try { this.runs = await API.get("/ingest/runs"); } catch (error) { /* keep last */ }
      },

      pick: function (event) {
        var file = event.target.files && event.target.files[0];
        event.target.value = "";
        if (file) this.upload(file);
      },
      drop: function (event) {
        this.over = false;
        var file = event.dataTransfer.files && event.dataTransfer.files[0];
        if (file) this.upload(file);
      },
      upload: async function (file) {
        if (!/\.(csv|json)$/i.test(file.name)) { this.notify("Only .csv and .json files are accepted.", "warn"); return; }
        if (file.size > MAX) { this.notify("File exceeds 5 MB.", "warn"); return; }
        this.busy = "upload";
        try {
          this.last = await API.upload("/ingest/upload", file);
          var r = this.last;
          this.notify(r.file + " · " + r.accepted + " accepted · " + r.unchanged + " unchanged · " + r.rejected + " rejected",
            r.rejected || r.error ? "warn" : "info");
        } catch (error) {
          this.notify("Upload failed: " + error.message, "warn");
        } finally {
          this.busy = "";
          this.refresh();
        }
      },

      replay: async function (s) {
        this.busy = s.id;
        try {
          var r = await API.post("/scenarios/" + s.id + "/replay");
          var files = r.files || [];
          var sum = function (k) { return files.reduce(function (n, f) { return n + (f[k] || 0); }, 0); };
          var clock = r.as_of_before !== r.as_of_after
            ? "clock → " + this.day(r.as_of_after) + " " + this.hhmm(r.as_of_after) + "Z" : "clock unchanged";
          this.clockNote[s.id] = clock;
          this.last = files.length ? files[files.length - 1] : null;
          var msg = "Scenario " + s.id.toUpperCase() + (r.unchanged_only ? " already applied · " + sum("unchanged") + " unchanged" :
            " applied · " + sum("accepted") + " accepted, " + sum("unchanged") + " unchanged, " + sum("rejected") + " rejected") +
            " · " + clock + " · rank updated";
          this.notify(msg, "info", { href: "/", text: "Back to Command →" });
        } catch (error) {
          this.notify("Replay " + s.id.toUpperCase() + " failed: " + error.message, "warn");
        } finally {
          this.busy = "";
          this.refresh();
        }
      },

      runStatus: function (run) {
        if (run.error) return "error";
        if (run.rejected) return run.rejected + " rejected";
        return "ok";
      }
    });
  }

  window.ingestApp = ingestApp;
})();
