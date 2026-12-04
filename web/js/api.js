/* Thin wrapper around the versioned API. No external URLs, no CDN.
   The UI never writes to the DB directly: every change goes through /api/v1. */
(function () {
  "use strict";
  var BASE = "/api/v1";

  async function request(path, options) {
    options = options || {};
    var headers = {};
    if (options.token) headers["X-Admin-Token"] = options.token;
    var body = options.body;
    if (body !== undefined && !(body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    var response = await fetch(BASE + path, { method: options.method || "GET", headers: headers, body: body });
    var data = null;
    try { data = await response.json(); } catch (ignored) { data = null; }
    if (!response.ok) {
      var detail = data && (data.detail || data.message);
      if (Array.isArray(detail)) detail = detail.map(function (d) { return d.msg; }).join("; ");
      var error = new Error(detail || (response.status + " " + response.statusText));
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  window.API = {
    get: function (path) { return request(path); },
    post: function (path, body, token) { return request(path, { method: "POST", body: body, token: token }); },
    upload: function (path, file) {
      var form = new FormData();
      form.append("file", file, file.name);
      return request(path, { method: "POST", body: form });
    },
    health: function () {
      return fetch("/health").then(function (r) { return r.json(); });
    },
    poll: function (path, callback, ms) {
      var tick = function () { request(path).then(callback).catch(function () { /* keep polling */ }); };
      tick();
      return setInterval(tick, ms || 3000);
    }
  };
})();
