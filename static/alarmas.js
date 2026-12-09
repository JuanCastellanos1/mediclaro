(function () {
  "use strict";

  var KEY_SCHEDULE = "mediclaro.schedule";
  var KEY_ALARMS = "mediclaro.alarms";
  var KEY_SNOOZE = "mediclaro.snooze";
  var PREFIX_TAKEN = "mediclaro.taken.";
  var PREFIX_NOTIFIED = "mediclaro.notified.";
  var PREFIX_ALL = "mediclaro.";
  var WINDOW_MS = 15 * 60 * 1000;
  var SNOOZE_MS = 10 * 60 * 1000;
  var TICK_MS = 30 * 1000;

  var audioCtx = null;

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function formatLocalDate(date) {
    return (
      date.getFullYear() +
      "-" +
      pad2(date.getMonth() + 1) +
      "-" +
      pad2(date.getDate())
    );
  }

  function todayStr(now) {
    return formatLocalDate(now || new Date());
  }

  function parseTimeHHMM(timeStr) {
    if (typeof timeStr !== "string") {
      return null;
    }
    var parts = timeStr.split(":");
    if (parts.length < 2) {
      return null;
    }
    var h = parseInt(parts[0], 10);
    var m = parseInt(parts[1], 10);
    if (isNaN(h) || isNaN(m) || h < 0 || h > 23 || m < 0 || m > 59) {
      return null;
    }
    return { h: h, m: m };
  }

  function dateAtTime(baseDate, timeStr) {
    var parsed = parseTimeHHMM(timeStr);
    if (!parsed) {
      return null;
    }
    return new Date(
      baseDate.getFullYear(),
      baseDate.getMonth(),
      baseDate.getDate(),
      parsed.h,
      parsed.m,
      0,
      0
    );
  }

  function formatDisplayTime(timeStr, lang) {
    var parsed = parseTimeHHMM(timeStr);
    if (!parsed) {
      return String(timeStr || "");
    }
    var locale = (lang || "es") + "-CO";
    try {
      var d = new Date(2000, 0, 1, parsed.h, parsed.m, 0, 0);
      return d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" });
    } catch (_err) {
      return timeStr;
    }
  }

  function formatRelativeTime(diffMs, strings) {
    var totalMin = diffMs > 0 ? Math.ceil(diffMs / 60000) : 0;
    var hours = Math.floor(totalMin / 60);
    var mins = totalMin % 60;
    var hUnit = (strings && strings["alarm.hours"]) || "h";
    var mUnit = (strings && strings["alarm.minutes"]) || "min";
    var timePart = "";
    if (hours > 0 && mins > 0) {
      timePart = hours + " " + hUnit + " " + mins + " " + mUnit;
    } else if (hours > 0) {
      timePart = hours + " " + hUnit;
    } else {
      timePart = mins + " " + mUnit;
    }
    var tmpl = (strings && strings["alarm.next_in"]) || "{time}";
    return tmpl.replace("{time}", timePart);
  }

  function readJsonScript(id) {
    var el = document.getElementById(id);
    if (!el) {
      return null;
    }
    try {
      return JSON.parse(el.textContent || el.innerText || "");
    } catch (_err) {
      return null;
    }
  }

  function lsGet(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function lsSet(key, value) {
    try {
      window.localStorage.setItem(key, value);
      return true;
    } catch (_err) {
      return false;
    }
  }

  function lsRemove(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (_err) {}
  }

  function lsGetJson(key, fallback) {
    var raw = lsGet(key);
    if (!raw) {
      return fallback;
    }
    try {
      var parsed = JSON.parse(raw);
      return parsed !== null && typeof parsed !== "undefined" ? parsed : fallback;
    } catch (_err) {
      return fallback;
    }
  }

  function lsSetJson(key, value) {
    try {
      return lsSet(key, JSON.stringify(value));
    } catch (_err) {
      return false;
    }
  }

  function getTakenList(dateKey) {
    var list = lsGetJson(PREFIX_TAKEN + dateKey, []);
    return Object.prototype.toString.call(list) === "[object Array]" ? list : [];
  }

  function setTakenList(dateKey, list) {
    lsSetJson(PREFIX_TAKEN + dateKey, list);
  }

  function addTakenKeys(dateKey, keys) {
    var list = getTakenList(dateKey);
    var changed = false;
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      if (k && list.indexOf(k) === -1) {
        list.push(k);
        changed = true;
      }
    }
    if (changed) {
      setTakenList(dateKey, list);
    }
    clearSnoozeKeys(keys);
    return list;
  }

  function removeTakenKeys(dateKey, keys) {
    var list = getTakenList(dateKey);
    var next = [];
    for (var i = 0; i < list.length; i++) {
      if (keys.indexOf(list[i]) === -1) {
        next.push(list[i]);
      }
    }
    setTakenList(dateKey, next);
    return next;
  }

  function getSnoozeMap() {
    var map = lsGetJson(KEY_SNOOZE, {});
    return map && typeof map === "object" ? map : {};
  }

  function setSnoozeKeys(keys, targetMs) {
    var map = getSnoozeMap();
    for (var i = 0; i < keys.length; i++) {
      if (keys[i]) {
        map[keys[i]] = targetMs;
      }
    }
    lsSetJson(KEY_SNOOZE, map);
  }

  function clearSnoozeKeys(keys) {
    var map = getSnoozeMap();
    var changed = false;
    for (var i = 0; i < keys.length; i++) {
      if (keys[i] && Object.prototype.hasOwnProperty.call(map, keys[i])) {
        delete map[keys[i]];
        changed = true;
      }
    }
    if (changed) {
      lsSetJson(KEY_SNOOZE, map);
    }
  }

  function getNotifiedList(dateKey) {
    var list = lsGetJson(PREFIX_NOTIFIED + dateKey, []);
    return Object.prototype.toString.call(list) === "[object Array]" ? list : [];
  }

  function addNotifiedSlot(dateKey, slotId) {
    var list = getNotifiedList(dateKey);
    if (list.indexOf(slotId) === -1) {
      list.push(slotId);
      lsSetJson(PREFIX_NOTIFIED + dateKey, list);
    }
  }

  function isDoseActiveOn(dose, dateStr) {
    if (!dose) {
      return false;
    }
    if (!dose.until) {
      return true;
    }
    return dateStr <= dose.until;
  }

  function groupDosesByTime(doses, dateStr) {
    var map = {};
    var order = [];
    for (var i = 0; i < doses.length; i++) {
      var d = doses[i];
      if (!isDoseActiveOn(d, dateStr)) {
        continue;
      }
      var parsed = parseTimeHHMM(d.time);
      if (!parsed) {
        continue;
      }
      var tKey = d.time;
      if (!Object.prototype.hasOwnProperty.call(map, tKey)) {
        map[tKey] = {
          time: tKey,
          minutes: parsed.h * 60 + parsed.m,
          doses: [],
          keys: []
        };
        order.push(map[tKey]);
      }
      map[tKey].doses.push(d);
      map[tKey].keys.push(d.key);
    }
    order.sort(function (a, b) {
      return a.minutes - b.minutes;
    });
    return order;
  }

  function getUntakenDoses(group, takenList) {
    var result = [];
    for (var i = 0; i < group.doses.length; i++) {
      if (takenList.indexOf(group.doses[i].key) === -1) {
        result.push(group.doses[i]);
      }
    }
    return result;
  }

  function collectUniqueNames(doseList) {
    var names = [];
    for (var i = 0; i < doseList.length; i++) {
      var n = doseList[i] && doseList[i].name;
      if (n && names.indexOf(n) === -1) {
        names.push(n);
      }
    }
    return names;
  }

  function computeNextDose(doses, takenList, now) {
    var ref = now || new Date();
    var today = formatLocalDate(ref);
    var todayGroups = groupDosesByTime(doses, today);
    var nowMs = ref.getTime();
    var allTodayTaken = todayGroups.length > 0;

    for (var i = 0; i < todayGroups.length; i++) {
      var g = todayGroups[i];
      var untaken = getUntakenDoses(g, takenList);
      if (untaken.length > 0) {
        allTodayTaken = false;
        var due = dateAtTime(ref, g.time);
        if (due && due.getTime() >= nowMs) {
          return {
            group: g,
            doses: untaken,
            dueDate: due,
            allTodayTaken: false
          };
        }
      }
    }

    var tomDate = new Date(ref.getFullYear(), ref.getMonth(), ref.getDate() + 1, 0, 0, 0, 0);
    var tomorrow = formatLocalDate(tomDate);
    var tomGroups = groupDosesByTime(doses, tomorrow);
    if (tomGroups.length > 0) {
      var firstTom = tomGroups[0];
      return {
        group: firstTom,
        doses: firstTom.doses,
        dueDate: dateAtTime(tomDate, firstTom.time),
        allTodayTaken: allTodayTaken
      };
    }

    return {
      group: null,
      doses: [],
      dueDate: null,
      allTodayTaken: allTodayTaken
    };
  }

  function renderNextDoseEl(container, doses, takenList, lang, strings, hideWhenNone) {
    if (!container) {
      return;
    }
    var now = new Date();
    var next = computeNextDose(doses, takenList, now);
    container.innerHTML = "";

    if (!next.group || !next.dueDate) {
      if (next.allTodayTaken && strings["alarm.all_taken"]) {
        var doneP = document.createElement("p");
        doneP.className = "next-dose-done";
        doneP.textContent = strings["alarm.all_taken"];
        container.appendChild(doneP);
        container.hidden = false;
      } else if (hideWhenNone) {
        container.hidden = true;
      }
      return;
    }

    if (next.allTodayTaken && strings["alarm.all_taken"]) {
      var allDoneNote = document.createElement("p");
      allDoneNote.className = "next-dose-done";
      allDoneNote.textContent = strings["alarm.all_taken"];
      container.appendChild(allDoneNote);
    }

    var line = document.createElement("p");
    line.className = "next-dose-line";

    var labelSpan = document.createElement("span");
    labelSpan.className = "next-dose-label";
    labelSpan.textContent = (strings["alarm.next"] || "") + ": ";
    line.appendChild(labelSpan);

    var timeSpan = document.createElement("span");
    timeSpan.className = "next-dose-time mono";
    timeSpan.textContent = formatDisplayTime(next.group.time, lang);
    line.appendChild(timeSpan);

    var names = collectUniqueNames(next.doses);
    if (names.length > 0) {
      var sep1 = document.createElement("span");
      sep1.className = "next-dose-sep";
      sep1.textContent = " · ";
      line.appendChild(sep1);

      var namesSpan = document.createElement("span");
      namesSpan.className = "next-dose-names";
      namesSpan.textContent = names.join(", ");
      line.appendChild(namesSpan);
    }

    var diffMs = next.dueDate.getTime() - now.getTime();
    var relText = formatRelativeTime(diffMs, strings);
    if (relText) {
      var sep2 = document.createElement("span");
      sep2.className = "next-dose-sep";
      sep2.textContent = " · ";
      line.appendChild(sep2);

      var relSpan = document.createElement("span");
      relSpan.className = "next-dose-rel";
      relSpan.textContent = relText;
      line.appendChild(relSpan);
    }

    container.appendChild(line);
    container.hidden = false;
  }

  function findDoseToggle(target) {
    var el = target;
    while (el && el !== document) {
      if (el.classList && el.classList.contains("dose-toggle")) {
        return el;
      }
      el = el.parentNode;
    }
    return null;
  }

  function initSchedulePage(config) {
    var strings = (config && config.strings) || {};
    var doses = (config && config.doses) || [];
    var lang = (config && config.lang) || document.documentElement.lang || "es";
    var saveBtn = document.getElementById("alarm-save");
    var nextDoseEl = document.getElementById("next-dose");

    if (saveBtn) {
      saveBtn.addEventListener("click", function () {
        var payload = {
          lang: lang,
          created: (config && config.created) || todayStr(),
          doses: doses
        };
        lsSetJson(KEY_SCHEDULE, payload);
        window.location.href = "/alarmas";
      });
    }

    function refreshNext() {
      if (nextDoseEl) {
        renderNextDoseEl(nextDoseEl, doses, getTakenList(todayStr()), lang, strings, true);
      }
    }

    var initialTaken = getTakenList(todayStr());
    if (initialTaken.length > 0) {
      var keyButtons = document.querySelectorAll("[data-dose-key]");
      for (var i = 0; i < keyButtons.length; i++) {
        var btn = keyButtons[i];
        var dk = btn.getAttribute("data-dose-key");
        if (dk && initialTaken.indexOf(dk) !== -1 && btn.getAttribute("aria-pressed") !== "true") {
          btn.click();
        }
      }
    }

    document.addEventListener("click", function (event) {
      var toggle = findDoseToggle(event.target);
      if (!toggle) {
        return;
      }
      var dk = toggle.getAttribute("data-dose-key");
      if (!dk) {
        return;
      }
      window.setTimeout(function () {
        var pressed = toggle.getAttribute("aria-pressed") === "true";
        var today = todayStr();
        if (pressed) {
          addTakenKeys(today, [dk]);
        } else {
          removeTakenKeys(today, [dk]);
        }
        refreshNext();
      }, 0);
    });

    if (nextDoseEl) {
      refreshNext();
      window.setInterval(refreshNext, TICK_MS);
    }
  }

  function warmAudioContext() {
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) {
        return null;
      }
      if (!audioCtx) {
        audioCtx = new Ctx();
      }
      if (audioCtx.state === "suspended" && typeof audioCtx.resume === "function") {
        audioCtx.resume().catch(function () {});
      }
      return audioCtx;
    } catch (_err) {
      return null;
    }
  }

  function playBeepPattern() {
    try {
      var ctx = warmAudioContext();
      if (!ctx) {
        return;
      }
      var now = ctx.currentTime;
      for (var i = 0; i < 3; i++) {
        var osc = ctx.createOscillator();
        var gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = 880;
        var start = now + i * 0.28;
        var stop = start + 0.16;
        gain.gain.setValueAtTime(0.001, start);
        gain.gain.linearRampToValueAtTime(0.18, start + 0.02);
        gain.gain.linearRampToValueAtTime(0.001, stop);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(start);
        osc.stop(stop + 0.02);
      }
    } catch (_err) {}
  }

  function parseQueryParams(search) {
    var out = {};
    if (!search || search.length <= 1) {
      return out;
    }
    var query = search.charAt(0) === "?" ? search.substring(1) : search;
    var pairs = query.split("&");
    for (var i = 0; i < pairs.length; i++) {
      if (!pairs[i]) {
        continue;
      }
      var idx = pairs[i].indexOf("=");
      var rawK = idx === -1 ? pairs[i] : pairs[i].substring(0, idx);
      var rawV = idx === -1 ? "" : pairs[i].substring(idx + 1);
      try {
        out[decodeURIComponent(rawK.replace(/\+/g, " "))] = decodeURIComponent(
          rawV.replace(/\+/g, " ")
        );
      } catch (_err) {}
    }
    return out;
  }

  function clearAllAlarmStorage() {
    try {
      var toRemove = [];
      for (var i = 0; i < window.localStorage.length; i++) {
        var k = window.localStorage.key(i);
        if (k && k.indexOf(PREFIX_ALL) === 0) {
          toRemove.push(k);
        }
      }
      for (var j = 0; j < toRemove.length; j++) {
        window.localStorage.removeItem(toRemove[j]);
      }
    } catch (_err) {}
    lsRemove(KEY_SCHEDULE);
    lsRemove(KEY_ALARMS);
    lsRemove(KEY_SNOOZE);
    lsRemove(PREFIX_TAKEN + todayStr());
    lsRemove(PREFIX_NOTIFIED + todayStr());
  }

  function initAlarmsPage() {
    var strings = readJsonScript("alarm-strings") || {};
    var emptyEl = document.getElementById("alarm-empty");
    var appEl = document.getElementById("alarm-app");
    var nextDoseEl = document.getElementById("next-dose");
    var todayListEl = document.getElementById("alarm-today");
    var enableBtn = document.getElementById("alarm-enable");
    var disableBtn = document.getElementById("alarm-disable");
    var statusEl = document.getElementById("alarm-status");
    var installBtn = document.getElementById("alarm-install");
    var clearBtn = document.getElementById("alarm-clear");
    var dialogEl = document.getElementById("alarm-due");
    var dialogTitleEl = document.getElementById("alarm-due-title");
    var dialogListEl = document.getElementById("alarm-due-list");
    var dialogTakenBtn = document.getElementById("alarm-taken");
    var dialogSnoozeBtn = document.getElementById("alarm-snooze");

    var hasNotifications = typeof window !== "undefined" && "Notification" in window;
    var hasSW = typeof navigator !== "undefined" && "serviceWorker" in navigator;
    var activeDialogKeys = [];
    var deferredInstallPrompt = null;

    function setStatus(text) {
      if (statusEl) {
        statusEl.textContent = text || "";
      }
    }

    function applyActionKeys(action, keys) {
      if (!keys || !keys.length) {
        return;
      }
      var clean = [];
      for (var i = 0; i < keys.length; i++) {
        if (keys[i]) {
          clean.push(String(keys[i]));
        }
      }
      if (!clean.length) {
        return;
      }
      if (action === "taken") {
        addTakenKeys(todayStr(), clean);
      } else if (action === "snooze") {
        setSnoozeKeys(clean, Date.now() + SNOOZE_MS);
      }
    }

    function handleQueryAction() {
      var params = parseQueryParams(window.location.search || "");
      var action = params.action;
      var rawKeys = params.keys;
      if ((action === "taken" || action === "snooze") && rawKeys) {
        var keys = rawKeys.split(",");
        applyActionKeys(action, keys);
        if (window.history && typeof window.history.replaceState === "function") {
          try {
            window.history.replaceState(null, "", "/alarmas");
          } catch (_err) {}
        }
      }
    }

    function loadSchedule() {
      var data = lsGetJson(KEY_SCHEDULE, null);
      if (
        !data ||
        typeof data !== "object" ||
        Object.prototype.toString.call(data.doses) !== "[object Array]" ||
        data.doses.length === 0
      ) {
        return null;
      }
      return data;
    }

    function closeDueDialog() {
      activeDialogKeys = [];
      if (!dialogEl) {
        return;
      }
      dialogEl.classList.remove("is-open");
      if (typeof dialogEl.close === "function" && dialogEl.open) {
        try {
          dialogEl.close();
        } catch (_err) {}
      }
    }

    function openDueDialog(doses) {
      if (!dialogEl || !doses || !doses.length) {
        return;
      }
      activeDialogKeys = [];
      if (dialogTitleEl) {
        dialogTitleEl.textContent = strings["alarm.due_title"] || "";
      }
      if (dialogListEl) {
        dialogListEl.innerHTML = "";
        for (var i = 0; i < doses.length; i++) {
          activeDialogKeys.push(doses[i].key);
          var li = document.createElement("li");
          li.className = "alarm-due-item";
          var lineText = doses[i].name || "";
          if (doses[i].dose) {
            lineText = lineText ? lineText + " — " + doses[i].dose : doses[i].dose;
          }
          li.textContent = lineText;
          dialogListEl.appendChild(li);
        }
      }
      if (typeof dialogEl.showModal === "function") {
        try {
          if (!dialogEl.open) {
            dialogEl.showModal();
          }
        } catch (_err) {
          dialogEl.classList.add("is-open");
        }
      } else {
        dialogEl.classList.add("is-open");
      }
      playBeepPattern();
    }

    function renderAll() {
      var schedule = loadSchedule();
      if (!schedule) {
        if (emptyEl) {
          emptyEl.hidden = false;
        }
        if (appEl) {
          appEl.hidden = true;
        }
        return;
      }

      if (emptyEl) {
        emptyEl.hidden = true;
      }
      if (appEl) {
        appEl.hidden = false;
      }

      var lang = document.documentElement.lang || schedule.lang || "es";
      var today = todayStr();
      var takenList = getTakenList(today);
      var doses = schedule.doses;

      renderNextDoseEl(nextDoseEl, doses, takenList, lang, strings, false);

      if (todayListEl) {
        todayListEl.innerHTML = "";
        var groups = groupDosesByTime(doses, today);
        for (var i = 0; i < groups.length; i++) {
          var g = groups[i];
          var untaken = getUntakenDoses(g, takenList);
          var isAllTaken = g.doses.length > 0 && untaken.length === 0;

          var li = document.createElement("li");
          li.className = "alarm-today-item" + (isAllTaken ? " is-taken" : "");

          var meta = document.createElement("div");
          meta.className = "alarm-today-meta";

          var timeEl = document.createElement("span");
          timeEl.className = "alarm-today-time mono";
          timeEl.textContent = formatDisplayTime(g.time, lang);
          meta.appendChild(timeEl);

          var medsWrap = document.createElement("ul");
          medsWrap.className = "alarm-today-meds";
          for (var j = 0; j < g.doses.length; j++) {
            var d = g.doses[j];
            var medLi = document.createElement("li");
            medLi.className = "alarm-today-med";

            var nameSpan = document.createElement("span");
            nameSpan.className = "alarm-today-med-name";
            nameSpan.textContent = d.name || "";
            medLi.appendChild(nameSpan);

            if (d.dose) {
              var doseSpan = document.createElement("span");
              doseSpan.className = "alarm-today-med-dose mono";
              doseSpan.textContent = d.dose;
              medLi.appendChild(doseSpan);
            }
            medsWrap.appendChild(medLi);
          }
          meta.appendChild(medsWrap);
          li.appendChild(meta);

          var toggleBtn = document.createElement("button");
          toggleBtn.type = "button";
          toggleBtn.className = "alarm-today-toggle" + (isAllTaken ? " is-taken" : "");
          toggleBtn.setAttribute("aria-pressed", isAllTaken ? "true" : "false");
          toggleBtn.textContent = isAllTaken
            ? strings["horario.taken_chip"] || ""
            : strings["alarm.taken"] || "";

          (function (groupKeys, currentlyTaken) {
            toggleBtn.addEventListener("click", function () {
              var dKey = todayStr();
              if (currentlyTaken) {
                removeTakenKeys(dKey, groupKeys);
              } else {
                addTakenKeys(dKey, groupKeys);
              }
              renderAll();
            });
          })(g.keys, isAllTaken);

          li.appendChild(toggleBtn);
          todayListEl.appendChild(li);
        }
      }
    }

    function sendSwNotification(title, options) {
      if (!hasSW) {
        return;
      }
      try {
        var showWithReg = function (reg) {
          if (reg && typeof reg.showNotification === "function") {
            reg.showNotification(title, options).catch(function () {});
          }
        };
        if (typeof navigator.serviceWorker.getRegistration === "function") {
          navigator.serviceWorker
            .getRegistration()
            .then(function (reg) {
              if (reg) {
                showWithReg(reg);
              } else if (navigator.serviceWorker.ready) {
                navigator.serviceWorker.ready.then(showWithReg, function () {});
              }
            }, function () {});
        } else if (navigator.serviceWorker.ready) {
          navigator.serviceWorker.ready.then(showWithReg, function () {});
        }
      } catch (_err) {}
    }

    function checkDueDoses() {
      // System notifications need the user's permission; the in-page alarm (dialog + beep)
      // works whenever this screen is open, with or without that permission.
      var canNotify =
        hasNotifications &&
        hasSW &&
        lsGet(KEY_ALARMS) === "on" &&
        window.Notification.permission === "granted";
      var pageVisible = document.visibilityState === "visible";
      if (!canNotify && !pageVisible) {
        return;
      }
      var schedule = loadSchedule();
      if (!schedule) {
        return;
      }

      var now = new Date();
      var nowMs = now.getTime();
      var today = formatLocalDate(now);
      var takenList = getTakenList(today);
      var snoozeMap = getSnoozeMap();
      var notifiedList = getNotifiedList(today);
      var groups = groupDosesByTime(schedule.doses, today);

      for (var i = 0; i < groups.length; i++) {
        var g = groups[i];
        var untaken = getUntakenDoses(g, takenList);
        if (!untaken.length) {
          continue;
        }

        var dueDate = dateAtTime(now, g.time);
        if (!dueDate) {
          continue;
        }
        var dueMs = dueDate.getTime();

        var snoozeDueDoses = [];
        var snoozeLatestMs = 0;
        var allSnoozedFuture = true;
        for (var j = 0; j < untaken.length; j++) {
          var uKey = untaken[j].key;
          var sTime = snoozeMap[uKey];
          if (typeof sTime === "number") {
            if (sTime <= nowMs) {
              snoozeDueDoses.push(untaken[j]);
              if (sTime > snoozeLatestMs) {
                snoozeLatestMs = sTime;
              }
              allSnoozedFuture = false;
            }
          } else {
            allSnoozedFuture = false;
          }
        }

        var triggerDoses = null;
        var slotId = null;

        if (snoozeDueDoses.length > 0) {
          slotId = g.time + "@snooze@" + snoozeLatestMs;
          if (notifiedList.indexOf(slotId) === -1) {
            triggerDoses = snoozeDueDoses;
          }
        } else if (!allSnoozedFuture && nowMs >= dueMs && nowMs - dueMs <= WINDOW_MS) {
          slotId = g.time + "@scheduled";
          if (notifiedList.indexOf(slotId) === -1) {
            triggerDoses = untaken;
          }
        }

        if (!triggerDoses || !slotId) {
          continue;
        }

        addNotifiedSlot(today, slotId);
        notifiedList.push(slotId);

        var triggerKeys = [];
        for (var k = 0; k < triggerDoses.length; k++) {
          triggerKeys.push(triggerDoses[k].key);
        }
        if (snoozeDueDoses.length > 0) {
          clearSnoozeKeys(triggerKeys);
        }

        var namesStr = collectUniqueNames(triggerDoses).join(", ");
        var title = strings["alarm.due_title"] || "";
        var body = (strings["alarm.due_body"] || "").replace("{names}", namesStr);

        if (canNotify) sendSwNotification(title, {
          body: body,
          tag: g.time,
          requireInteraction: true,
          vibrate: [300, 150, 300, 150, 600],
          data: { keys: triggerKeys, url: "/alarmas" },
          actions: [
            { action: "taken", title: strings["alarm.taken"] || "" },
            { action: "snooze", title: strings["alarm.snooze"] || "" }
          ]
        });

        if (document.visibilityState === "visible") {
          openDueDialog(triggerDoses);
        }
      }
    }

    function syncReminderControls() {
      if (!hasNotifications || !hasSW) {
        if (enableBtn) {
          enableBtn.disabled = true;
          enableBtn.hidden = false;
        }
        if (disableBtn) {
          disableBtn.hidden = true;
        }
        setStatus(strings["alarm.unsupported"] || "");
        return;
      }

      var alarmsOn = lsGet(KEY_ALARMS) === "on";
      var perm = window.Notification.permission;

      if (alarmsOn && perm === "granted") {
        if (enableBtn) {
          enableBtn.hidden = true;
        }
        if (disableBtn) {
          disableBtn.hidden = false;
        }
        setStatus(strings["alarm.enabled"] || "");
        try {
          navigator.serviceWorker.register("/sw.js").catch(function () {});
        } catch (_err) {}
      } else {
        if (enableBtn) {
          enableBtn.hidden = false;
          enableBtn.disabled = false;
        }
        if (disableBtn) {
          disableBtn.hidden = true;
        }
        if (perm === "denied") {
          setStatus(strings["alarm.denied"] || "");
        } else {
          setStatus("");
        }
      }
    }

    if (enableBtn) {
      enableBtn.addEventListener("click", function () {
        if (!hasNotifications || !hasSW) {
          return;
        }
        warmAudioContext();
        var handled = false;
        function onPermission(perm) {
          if (handled) {
            return;
          }
          handled = true;
          if (perm === "granted") {
            lsSet(KEY_ALARMS, "on");
            try {
              navigator.serviceWorker.register("/sw.js").catch(function () {});
            } catch (_err) {}
            if (enableBtn) {
              enableBtn.hidden = true;
            }
            if (disableBtn) {
              disableBtn.hidden = false;
            }
            setStatus(strings["alarm.enabled"] || "");
            checkDueDoses();
          } else if (perm === "denied") {
            lsSet(KEY_ALARMS, "off");
            setStatus(strings["alarm.denied"] || "");
          }
        }

        try {
          var req = window.Notification.requestPermission(onPermission);
          if (req && typeof req.then === "function") {
            req.then(onPermission, function () {});
          }
        } catch (_err) {
          try {
            window.Notification.requestPermission().then(onPermission, function () {});
          } catch (_err2) {}
        }
      });
    }

    if (disableBtn) {
      disableBtn.addEventListener("click", function () {
        lsSet(KEY_ALARMS, "off");
        disableBtn.hidden = true;
        if (enableBtn) {
          enableBtn.hidden = false;
        }
        setStatus("");
      });
    }

    if (dialogTakenBtn) {
      dialogTakenBtn.addEventListener("click", function () {
        applyActionKeys("taken", activeDialogKeys);
        closeDueDialog();
        renderAll();
      });
    }

    if (dialogSnoozeBtn) {
      dialogSnoozeBtn.addEventListener("click", function () {
        applyActionKeys("snooze", activeDialogKeys);
        closeDueDialog();
        renderAll();
      });
    }

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        closeDueDialog();
        clearAllAlarmStorage();
        syncReminderControls();
        renderAll();
      });
    }

    window.addEventListener("beforeinstallprompt", function (event) {
      event.preventDefault();
      deferredInstallPrompt = event;
      if (installBtn) {
        installBtn.hidden = false;
      }
    });

    if (installBtn) {
      installBtn.addEventListener("click", function () {
        if (!deferredInstallPrompt) {
          return;
        }
        var promptEvent = deferredInstallPrompt;
        deferredInstallPrompt = null;
        installBtn.hidden = true;
        try {
          if (typeof promptEvent.prompt === "function") {
            promptEvent.prompt();
          }
        } catch (_err) {}
      });
    }

    if (hasSW && typeof navigator.serviceWorker.addEventListener === "function") {
      navigator.serviceWorker.addEventListener("message", function (event) {
        var data = event && event.data;
        if (!data || (data.type !== "taken" && data.type !== "snooze")) {
          return;
        }
        if (Object.prototype.toString.call(data.keys) !== "[object Array]") {
          return;
        }
        applyActionKeys(data.type, data.keys);
        if (activeDialogKeys.length > 0) {
          var remaining = false;
          for (var i = 0; i < activeDialogKeys.length; i++) {
            if (data.keys.indexOf(activeDialogKeys[i]) === -1) {
              remaining = true;
              break;
            }
          }
          if (!remaining) {
            closeDueDialog();
          }
        }
        renderAll();
      });
    }

    handleQueryAction();
    syncReminderControls();
    renderAll();
    checkDueDoses();

    window.setInterval(function () {
      renderAll();
      checkDueDoses();
    }, TICK_MS);
  }

  var config = readJsonScript("alarm-config");
  if (config) {
    initSchedulePage(config);
  }

  if (document.getElementById("alarm-app")) {
    initAlarmsPage();
  }
})();
