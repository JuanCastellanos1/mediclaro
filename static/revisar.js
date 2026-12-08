(function () {
  var form = document.getElementById("review-form");
  var pendingEl = document.getElementById("pending");
  var submitBtn = document.getElementById("review-submit");

  if (!form || !pendingEl || !submitBtn) {
    return;
  }

  var requiredChecks = Array.prototype.slice.call(
    form.querySelectorAll('input[type="checkbox"][data-required-check="1"]')
  );
  var reviewInputs = Array.prototype.slice.call(
    form.querySelectorAll("input[data-review-input]")
  );

  function updateState() {
    var remaining = 0;
    for (var i = 0; i < requiredChecks.length; i++) {
      if (!requiredChecks[i].checked) {
        remaining += 1;
      }
    }

    if (remaining > 0) {
      pendingEl.textContent = "Faltan " + remaining + " por revisar";
      submitBtn.disabled = true;
      submitBtn.setAttribute("aria-disabled", "true");
    } else {
      pendingEl.textContent = "Todo revisado";
      submitBtn.disabled = false;
      submitBtn.setAttribute("aria-disabled", "false");
    }
  }

  for (var i = 0; i < requiredChecks.length; i++) {
    requiredChecks[i].addEventListener("change", updateState);
  }

  for (var j = 0; j < reviewInputs.length; j++) {
    reviewInputs[j].addEventListener("input", function (event) {
      var targetId = event.currentTarget.getAttribute("data-review-input");
      if (!targetId) {
        return;
      }
      var check = document.getElementById(targetId);
      if (check && !check.checked) {
        check.checked = true;
      }
      updateState();
    });
  }

  updateState();
})();

if (document.querySelector(".pastillero")) {
  (function () {
    var buttons = document.querySelectorAll(".pastillero .dose-toggle");

    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function (event) {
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
      });
    }
  })();
}
