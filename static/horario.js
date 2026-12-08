(function () {
  var backButtons = document.querySelectorAll("[data-back]");
  for (var b = 0; b < backButtons.length; b++) {
    backButtons[b].addEventListener("click", function () {
      window.history.back();
    });
  }

  var pastillero = document.querySelector(".pastillero");
  if (pastillero) {
    var doseButtons = pastillero.querySelectorAll(".dose-toggle");
    var takenCountEl = document.getElementById("taken-count");
    var progressTrack = document.getElementById("taken-progress");
    var progressFill = document.getElementById("taken-progress-fill");
    var allDoneEl = document.getElementById("all-done");

    function updateProgress() {
      var total = doseButtons.length;
      var taken = 0;
      for (var k = 0; k < total; k++) {
        if (doseButtons[k].getAttribute("aria-pressed") === "true") {
          taken += 1;
        }
      }
      if (takenCountEl) {
        takenCountEl.textContent = String(taken);
      }
      if (progressTrack) {
        progressTrack.setAttribute("aria-valuenow", String(taken));
      }
      if (progressFill) {
        var pct = total > 0 ? Math.round((taken / total) * 100) : 0;
        progressFill.style.width = pct + "%";
      }
      if (allDoneEl) {
        allDoneEl.hidden = !(total > 0 && taken === total);
      }
    }

    for (var i = 0; i < doseButtons.length; i++) {
      doseButtons[i].addEventListener("click", function (event) {
        var btn = event.currentTarget;
        var isTaken = btn.getAttribute("aria-pressed") === "true";
        var nextState = !isTaken;

        btn.setAttribute("aria-pressed", nextState ? "true" : "false");
        btn.classList.toggle("is-taken", nextState);

        var slot = btn.closest(".slot-section");
        if (slot) {
          var slotButtons = slot.querySelectorAll(".dose-toggle");
          var allTaken = slotButtons.length > 0;
          for (var j = 0; j < slotButtons.length; j++) {
            if (slotButtons[j].getAttribute("aria-pressed") !== "true") {
              allTaken = false;
              break;
            }
          }
          slot.classList.toggle("is-filled", allTaken);
        }

        updateProgress();
      });
    }

    updateProgress();
  }

  var phoneForm = document.getElementById("download-phone-form");
  if (
    phoneForm &&
    typeof navigator !== "undefined" &&
    typeof navigator.canShare === "function" &&
    typeof navigator.share === "function" &&
    typeof File === "function" &&
    typeof fetch === "function"
  ) {
    var shareFilename = phoneForm.getAttribute("data-share-filename") || "schedule.png";
    var shareTitle = phoneForm.getAttribute("data-share-title") || "";

    var canSharePng = false;
    try {
      var probe = new File([""], shareFilename, { type: "image/png" });
      canSharePng = navigator.canShare({ files: [probe] });
    } catch (_err) {
      canSharePng = false;
    }

    if (canSharePng) {
      phoneForm.addEventListener("submit", function (event) {
        event.preventDefault();
        var submitBtn = phoneForm.querySelector('button[type="submit"]');
        if (submitBtn) {
          submitBtn.disabled = true;
        }

        fetch(phoneForm.action, {
          method: "POST",
          body: new FormData(phoneForm)
        })
          .then(function (resp) {
            if (!resp.ok) {
              throw new Error("HTTP " + resp.status);
            }
            return resp.blob();
          })
          .then(function (blob) {
            var file = new File([blob], shareFilename, { type: "image/png" });
            return navigator.share({
              files: [file],
              title: shareTitle
            });
          })
          .catch(function (err) {
            if (err && err.name === "AbortError") {
              return;
            }
            phoneForm.submit();
          })
          .finally(function () {
            if (submitBtn) {
              submitBtn.disabled = false;
            }
          });
      });
    }
  }
})();
