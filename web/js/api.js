/* Thin wrapper around the versioned API. No external URLs, no CDN. */
(function () {
  "use strict";
  var BASE = "/api/v1";

  async function request(path, options) {
    options = options || {};
    var headers = { "Content-Type": "application/json" };
    if (options.token) headers["X-Admin-Token"] = options.token;
    var response = await fetch(BASE + path, {
      method: options.method || "GET",
      headers: headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
    if (!response.ok) {
      var message = response.status + " " + response.statusText;
      throw new Error(message);
    }
    return response.json();
  }

  window.API = {
    get: function (path) { return request(path); },
    post: function (path, body, token) { return request(path, { method: "POST", body: body, token: token }); },
    poll: function (path, callback, ms) {
      var interval = ms || 3000;
      var tick = function () {
        request(path).then(callback).catch(function () { /* keep polling */ });
      };
      tick();
      return setInterval(tick, interval);
    },
  };
})();
