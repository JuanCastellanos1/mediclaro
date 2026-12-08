(function () {
  var formulaInput = document.getElementById("input-formula");
  var cajasInput = document.getElementById("input-cajas");
  var formulaFeedback = document.getElementById("formula-feedback");
  var cajasFeedback = document.getElementById("cajas-feedback");
  var formulaThumbs = document.getElementById("formula-thumbs");
  var cajasThumbs = document.getElementById("cajas-thumbs");
  var form = document.getElementById("upload-form");
  var submitButton = document.getElementById("submit-button");
  var exampleForm = document.getElementById("example-form");
  var exampleButton = document.getElementById("example-button");
  var readingPanel = document.getElementById("reading-panel");
  var readingPreview = document.getElementById("reading-preview");
  var readingThumb = document.getElementById("reading-thumb");
  var statusEl = document.getElementById("form-status");

  var previewUrl = null;
  var thumbUrls = { formula: [], cajas: [] };
  var stepTimer = null;
  var MAX_THUMBS = 4;

  function canUseObjectUrl() {
    return (
      typeof window !== "undefined" &&
      window.URL &&
      typeof URL.createObjectURL === "function"
    );
  }

  function revokeUrl(url) {
    if (url && window.URL && typeof URL.revokeObjectURL === "function") {
      URL.revokeObjectURL(url);
    }
  }

  function clearPreviewUrl() {
    if (previewUrl) {
      revokeUrl(previewUrl);
      previewUrl = null;
    }
  }

  function clearThumbUrls(bucket) {
    var list = thumbUrls[bucket] || [];
    for (var i = 0; i < list.length; i++) {
      revokeUrl(list[i]);
    }
    thumbUrls[bucket] = [];
  }

  function formatPhotoCount(count) {
    if (!form || count <= 0) {
      return "";
    }
    if (count === 1) {
      return form.getAttribute("data-photo-one") || "";
    }
    var tmpl = form.getAttribute("data-photo-many") || "";
    return tmpl.replace("{n}", String(count));
  }

  function getBaseReadingSteps() {
    if (!readingPanel) {
      return [];
    }
    var keys = [
      "data-step-names",
      "data-step-strengths",
      "data-step-frequencies",
      "data-step-invima"
    ];
    var steps = [];
    for (var i = 0; i < keys.length; i++) {
      var val = readingPanel.getAttribute(keys[i]);
      if (val) {
        steps.push(val);
      }
    }
    return steps;
  }

  function buildReadingSteps() {
    var baseSteps = getBaseReadingSteps();
    var formulaCount = formulaInput && formulaInput.files ? formulaInput.files.length : 0;
    var boxCount = cajasInput && cajasInput.files ? cajasInput.files.length : 0;
    var totalPhotos = formulaCount + boxCount;
    var photoTmpl = readingPanel ? readingPanel.getAttribute("data-step-photo") : "";

    if (totalPhotos <= 1 || !photoTmpl) {
      return baseSteps;
    }

    var steps = [];
    for (var p = 1; p <= totalPhotos; p++) {
      steps.push(
        photoTmpl
          .replace("{i}", String(p))
          .replace("{total}", String(totalPhotos))
      );
    }
    for (var s = 0; s < baseSteps.length; s++) {
      steps.push(baseSteps[s]);
    }
    return steps;
  }

  function appendReadingLine(text) {
    if (!statusEl || !text) {
      return;
    }
    var line = document.createElement("p");
    line.className = "reading-line";
    line.textContent = text;
    statusEl.appendChild(line);
  }

  function revealReadingPanel() {
    if (!readingPanel) {
      return;
    }
    readingPanel.hidden = false;
    if (typeof readingPanel.scrollIntoView === "function") {
      var reduce =
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      readingPanel.scrollIntoView({
        behavior: reduce ? "auto" : "smooth",
        block: "nearest"
      });
    }
  }

  function startReadingLog(steps) {
    if (!statusEl || !steps || steps.length === 0) {
      return;
    }
    if (stepTimer !== null) {
      window.clearInterval(stepTimer);
      stepTimer = null;
    }
    statusEl.textContent = "";
    var idx = 0;
    appendReadingLine(steps[idx]);
    idx += 1;

    stepTimer = window.setInterval(function () {
      if (idx >= steps.length) {
        window.clearInterval(stepTimer);
        stepTimer = null;
        return;
      }
      appendReadingLine(steps[idx]);
      idx += 1;
    }, 1200);
  }

  function updateDropzone(inputEl, feedbackEl, thumbsEl, bucket) {
    var files = inputEl && inputEl.files ? inputEl.files : null;
    var count = files ? files.length : 0;
    var dropzone =
      inputEl && typeof inputEl.closest === "function"
        ? inputEl.closest(".dropzone")
        : null;

    if (dropzone) {
      dropzone.classList.toggle("is-selected", count > 0);
    }

    if (feedbackEl) {
      feedbackEl.textContent = formatPhotoCount(count);
    }

    clearThumbUrls(bucket);
    if (!thumbsEl) {
      return;
    }
    thumbsEl.textContent = "";

    if (count === 0 || !canUseObjectUrl()) {
      return;
    }

    var shown = Math.min(count, MAX_THUMBS);
    for (var i = 0; i < shown; i++) {
      var url = URL.createObjectURL(files[i]);
      thumbUrls[bucket].push(url);
      var img = document.createElement("img");
      img.className = "dropzone-thumb";
      img.src = url;
      img.alt = "";
      thumbsEl.appendChild(img);
    }

    if (count > MAX_THUMBS) {
      var more = document.createElement("span");
      more.className = "dropzone-thumb-more";
      more.textContent = "+" + (count - MAX_THUMBS);
      thumbsEl.appendChild(more);
    }
  }

  if (formulaInput) {
    formulaInput.addEventListener("change", function () {
      updateDropzone(formulaInput, formulaFeedback, formulaThumbs, "formula");
    });
  }

  if (cajasInput) {
    cajasInput.addEventListener("change", function () {
      updateDropzone(cajasInput, cajasFeedback, cajasThumbs, "cajas");
    });
  }

  if (form && submitButton && statusEl) {
    form.addEventListener("submit", function () {
      submitButton.disabled = true;
      submitButton.setAttribute("aria-disabled", "true");
      if (exampleButton) {
        exampleButton.disabled = true;
        exampleButton.setAttribute("aria-disabled", "true");
      }

      revealReadingPanel();

      clearPreviewUrl();
      var chosenFile = null;
      if (formulaInput && formulaInput.files && formulaInput.files.length > 0) {
        chosenFile = formulaInput.files[0];
      } else if (cajasInput && cajasInput.files && cajasInput.files.length > 0) {
        chosenFile = cajasInput.files[0];
      }

      if (chosenFile && readingPreview && readingThumb && canUseObjectUrl()) {
        previewUrl = URL.createObjectURL(chosenFile);
        readingThumb.src = previewUrl;
        readingPreview.hidden = false;
      } else if (readingPreview) {
        readingPreview.hidden = true;
      }

      startReadingLog(buildReadingSteps());
    });
  }

  if (exampleForm && statusEl) {
    exampleForm.addEventListener("submit", function () {
      var btn = exampleButton || exampleForm.querySelector('button[type="submit"]');
      if (btn) {
        btn.disabled = true;
        btn.setAttribute("aria-disabled", "true");
      }
      if (submitButton) {
        submitButton.disabled = true;
        submitButton.setAttribute("aria-disabled", "true");
      }

      clearPreviewUrl();
      if (readingPreview) {
        readingPreview.hidden = true;
      }
      revealReadingPanel();

      var exampleFirst = readingPanel
        ? readingPanel.getAttribute("data-step-example")
        : "";
      var steps = exampleFirst
        ? [exampleFirst].concat(getBaseReadingSteps())
        : getBaseReadingSteps();
      startReadingLog(steps);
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
      if (exampleButton) {
        exampleButton.disabled = false;
        exampleButton.removeAttribute("aria-disabled");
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
