(function () {
  var form = document.getElementById("review-form");
  var pendingEl = document.getElementById("pending");
  var submitBtn = document.getElementById("review-submit");

  if (!form || !pendingEl || !submitBtn) {
    return;
  }

  var pendingTemplate = pendingEl.getAttribute("data-pending-template") || "";
  var doneText = pendingEl.getAttribute("data-done-text") || "";

  var requiredChecks = Array.prototype.slice.call(
    form.querySelectorAll('input[type="checkbox"][data-required-check="1"]')
  );
  var reviewInputs = Array.prototype.slice.call(
    form.querySelectorAll("input[data-review-input]")
  );

  function updateState() {
    var remaining = 0;
    for (var i = 0; i < requiredChecks.length; i++) {
      var check = requiredChecks[i];
      var row = typeof check.closest === "function" ? check.closest(".field-row--review") : null;
      if (row) {
        row.classList.toggle("is-confirmed", check.checked);
      }
      if (!check.checked) {
        remaining += 1;
      }
    }

    if (remaining > 0) {
      if (pendingTemplate) {
        pendingEl.textContent = pendingTemplate.replace("{n}", String(remaining));
      }
      submitBtn.disabled = true;
      submitBtn.setAttribute("aria-disabled", "true");
    } else {
      if (doneText) {
        pendingEl.textContent = doneText;
      }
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
