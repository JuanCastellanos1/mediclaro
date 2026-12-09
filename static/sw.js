self.addEventListener("install", function () {
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();

  var action = event.action || "";
  var data = event.notification.data || {};
  var keys = Array.isArray(data.keys) ? data.keys : [];
  var baseUrl = data.url || "/alarmas";
  var isDoseAction = action === "taken" || action === "snooze";

  event.waitUntil(
    self.clients
      .matchAll({ type: "window", includeUncontrolled: true })
      .then(function (clientList) {
        var alarmClient = null;

        for (var i = 0; i < clientList.length; i++) {
          var client = clientList[i];
          if (isDoseAction && typeof client.postMessage === "function") {
            client.postMessage({ type: action, keys: keys });
          }
          if (!alarmClient && client.url && client.url.indexOf("/alarmas") !== -1) {
            alarmClient = client;
          }
        }

        if (alarmClient && typeof alarmClient.focus === "function") {
          return alarmClient.focus();
        }

        if (isDoseAction && clientList.length === 0) {
          var actionUrl =
            "/alarmas?action=" +
            encodeURIComponent(action) +
            "&keys=" +
            encodeURIComponent(keys.join(","));
          return self.clients.openWindow(actionUrl);
        }

        return self.clients.openWindow(baseUrl);
      })
  );
});
