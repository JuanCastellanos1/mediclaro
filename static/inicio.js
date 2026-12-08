(function () {
  var formulaInput = document.getElementById("input-formula");
  var cajasInput = document.getElementById("input-cajas");
  var formulaFeedback = document.getElementById("formula-feedback");
  var cajasFeedback = document.getElementById("cajas-feedback");
  var form = document.getElementById("upload-form");
  var submitButton = document.getElementById("submit-button");
  var readingPanel = document.getElementById("reading-panel");
  var readingPreview = document.getElementById("reading-preview");
  var readingThumb = document.getElementById("reading-thumb");
  var statusEl = document.getElementById("form-status");

  var previewUrl = null;
  var stepTimer = null;

  var baseReadingSteps = [
    "Leyendo nombres…",
    "Leyendo concentraciones…",
    "Leyendo frecuencias…",
    "Buscando en el registro INVIMA…"
  ];

  function clearPreviewUrl() {
    if (previewUrl && window.URL && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
  }

  function appendReadingLine(text) {
    if (!statusEl) {
      return;
    }
    var line = document.createElement("p");
    line.className = "reading-line";
    line.textContent = text;
    statusEl.appendChild(line);
  }

  function buildReadingSteps() {
    var boxCount = cajasInput && cajasInput.files ? cajasInput.files.length : 0;
    var totalPhotos = 1 + boxCount;
    if (totalPhotos <= 1) {
      return baseReadingSteps.slice();
    }
    var steps = [];
    for (var p = 1; p <= totalPhotos; p++) {
      steps.push("Leyendo la fórmula… " + p + " de " + totalPhotos + " fotos");
    }
    for (var s = 0; s < baseReadingSteps.length; s++) {
      steps.push(baseReadingSteps[s]);
    }
    return steps;
  }

  if (formulaInput && formulaFeedback) {
    formulaInput.addEventListener("change", function () {
      if (formulaInput.files && formulaInput.files.length > 0) {
        formulaFeedback.textContent = "Seleccionada: " + formulaInput.files[0].name;
      } else {
        formulaFeedback.textContent = "";
      }
    });
  }

  if (cajasInput && cajasFeedback) {
    cajasInput.addEventListener("change", function () {
      var files = cajasInput.files;
      if (!files || files.length === 0) {
        cajasFeedback.textContent = "";
        return;
      }
      var names = [];
      for (var i = 0; i < files.length; i++) {
        names.push(files[i].name);
      }
      cajasFeedback.textContent =
        files.length === 1
          ? "1 caja: " + names[0]
          : files.length + " cajas: " + names.join(", ");
    });
  }

  if (form && submitButton && statusEl) {
    form.addEventListener("submit", function () {
      submitButton.disabled = true;
      submitButton.setAttribute("aria-disabled", "true");

      if (readingPanel) {
        readingPanel.hidden = false;
        // On a phone the panel opens below the fold: bring it into view so the
        // user sees that the photo is being read.
        if (typeof readingPanel.scrollIntoView === "function") {
          var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          readingPanel.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
        }
      }

      clearPreviewUrl();
      var chosenFile = null;
      if (formulaInput && formulaInput.files && formulaInput.files.length > 0) {
        chosenFile = formulaInput.files[0];
      } else if (cajasInput && cajasInput.files && cajasInput.files.length > 0) {
        chosenFile = cajasInput.files[0];
      }

      if (
        chosenFile &&
        readingPreview &&
        readingThumb &&
        window.URL &&
        typeof URL.createObjectURL === "function"
      ) {
        previewUrl = URL.createObjectURL(chosenFile);
        readingThumb.src = previewUrl;
        readingPreview.hidden = false;
      } else if (readingPreview) {
        readingPreview.hidden = true;
      }

      if (stepTimer !== null) {
        window.clearInterval(stepTimer);
        stepTimer = null;
      }

      var readingSteps = buildReadingSteps();
      statusEl.textContent = "";
      var idx = 0;
      appendReadingLine(readingSteps[idx]);
      idx += 1;

      stepTimer = window.setInterval(function () {
        if (idx >= readingSteps.length) {
          window.clearInterval(stepTimer);
          stepTimer = null;
          return;
        }
        appendReadingLine(readingSteps[idx]);
        idx += 1;
      }, 1200);
    });
  }

  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      if (stepTimer !== null) {
        window.clearInterval(stepTimer);
        stepTimer = null;
      }
      clearPreviewUrl();
      if (submitButton) {
        submitButton.disabled = false;
        submitButton.removeAttribute("aria-disabled");
      }
      if (readingPanel) {
        readingPanel.hidden = true;
      }
      if (readingPreview) {
        readingPreview.hidden = true;
      }
      if (statusEl) {
        statusEl.textContent = "";
      }
    }
  });
})();
