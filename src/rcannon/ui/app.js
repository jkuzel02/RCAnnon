(() => {
  "use strict";

  const THEME_STORAGE_KEY = "rcannon-theme";
  const themeToggle = document.getElementById("theme-toggle");

  function readStoredTheme() {
    try {
      const value = window.localStorage.getItem(THEME_STORAGE_KEY);
      return value === "light" || value === "dark" ? value : null;
    } catch (_err) {
      return null;
    }
  }

  function writeStoredTheme(theme) {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch (_err) {
      // Optional local preference; ignore blocked or unavailable storage.
    }
  }

  function getSystemTheme() {
    if (typeof window.matchMedia !== "function") {
      return "light";
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function getActiveTheme() {
    const explicit = document.documentElement.dataset.theme;
    if (explicit === "light" || explicit === "dark") {
      return explicit;
    }
    return getSystemTheme();
  }

  function syncThemeButton() {
    if (!themeToggle) {
      return;
    }
    const isDark = getActiveTheme() === "dark";
    const actionLabel = isDark
      ? "Switch to light mode"
      : "Switch to dark mode";
    themeToggle.setAttribute("aria-label", actionLabel);
    themeToggle.title = actionLabel;
  }

  const storedTheme = readStoredTheme();
  if (storedTheme) {
    document.documentElement.dataset.theme = storedTheme;
  }
  syncThemeButton();

  if (typeof window.matchMedia === "function") {
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    if (typeof mediaQuery.addEventListener === "function") {
      mediaQuery.addEventListener("change", () => {
        if (!document.documentElement.dataset.theme) {
          syncThemeButton();
        }
      });
    }
  }

  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const nextTheme = getActiveTheme() === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = nextTheme;
      writeStoredTheme(nextTheme);
      syncThemeButton();
    });
  }

  const inputPanel = document.getElementById("input-panel");
  const incidentSummary = document.getElementById("incident-summary");
  const summaryNamespace = document.getElementById("summary-namespace");
  const summaryWorkflow = document.getElementById("summary-workflow");
  const summaryIncident = document.getElementById("summary-incident");
  const editIncidentBtn = document.getElementById("edit-incident-btn");

  const form = document.getElementById("analyze-form");
  const namespaceSelect = document.getElementById("namespace");
  const workflowSelect = document.getElementById("workflow");
  const incidentInput = document.getElementById("incident");
  const submitBtn = document.getElementById("submit-btn");

  const pendingPanel = document.getElementById("pending-panel");
  const pendingMessage = document.getElementById("pending-message");
  const errorPanel = document.getElementById("error-panel");
  const errorMessage = document.getElementById("error-message");
  const errorNextStep = document.getElementById("error-next-step");
  const errorDetails = document.getElementById("error-details");
  const errorStatusRow = document.getElementById("error-status-row");
  const errorStatus = document.getElementById("error-status");
  const errorCodeRow = document.getElementById("error-code-row");
  const errorCode = document.getElementById("error-code");
  const reportPanel = document.getElementById("report-panel");
  const reportHeading = document.getElementById("report-heading");
  const baselineReport = document.getElementById("baseline-report");
  const baselineText = document.getElementById("baseline-text");
  const structuredReport = document.getElementById("structured-report");
  const fieldCause = document.getElementById("field-cause");
  const fieldCausalChain = document.getElementById("field-causal-chain");
  const fieldSupportingEvidence = document.getElementById(
    "field-supporting-evidence"
  );
  const fieldRemediation = document.getElementById("field-remediation");
  const fieldRecoveryCheck = document.getElementById("field-recovery-check");

  if (!form) {
    return;
  }

  const WORKFLOW_SHORT_LABELS = Object.freeze({
    base: "Quick",
    optimal: "Balanced",
    mas: "Deep",
  });

  function formatWorkflowLabel(workflow) {
    if (
      typeof workflow === "string"
      && Object.prototype.hasOwnProperty.call(WORKFLOW_SHORT_LABELS, workflow)
    ) {
      return WORKFLOW_SHORT_LABELS[workflow];
    }
    return workflow;
  }

  let isSubmitting = false;

  const COMPOSE_RELOAD_STEP =
    "If running with Docker Compose, rerun the same docker compose up -d "
    + "command with the same -f files used to launch it.";

  const INVALID_MODEL_ERROR = Object.freeze({
    code: "invalid_model",
    cause: "The model provider rejected OPENAI_MODEL.",
    nextStep:
      "Set OPENAI_MODEL to a model ID supported by your provider. "
      + COMPOSE_RELOAD_STEP,
  });

  const HTTP_STATUS_ERRORS = Object.freeze({
    400: {
      code: "invalid_input",
      cause: "Invalid analysis request.",
      nextStep: "Check your inputs and try again.",
    },
    401: {
      code: "unauthorized",
      cause: "API authentication failed.",
      nextStep: "Check RCANNON_API_TOKEN. " + COMPOSE_RELOAD_STEP,
    },
    403: {
      code: "forbidden",
      cause: "Access to this namespace or origin was denied.",
      nextStep:
        "Select an allowlisted namespace or open RCAnnon from its "
        + "configured local address.",
    },
    415: {
      code: "unsupported_media_type",
      cause: "Unsupported request format.",
      nextStep: "Reload the page and try again.",
    },
    422: {
      code: "validation_failed",
      cause: "Incomplete or invalid request.",
      nextStep:
        "Provide a namespace, workflow, and incident description, then "
        + "try again.",
    },
    502: {
      code: "upstream_error",
      cause: "Cluster or model provider request failed.",
      nextStep: "Check provider settings, cluster access, and server logs.",
    },
    503: {
      code: "configuration_error",
      cause: "Server configuration is missing or invalid.",
      nextStep: "Update the required settings. " + COMPOSE_RELOAD_STEP,
    },
  });

  const FALLBACK_HTTP_ERROR = Object.freeze({
    code: "request_failed",
    cause: "The analysis request failed.",
    nextStep: "Check server logs and try again.",
  });

  function describeHttpError(status, payload) {
    const rawCode = (
      payload
      && typeof payload === "object"
      && typeof payload.code === "string"
    )
      ? payload.code
      : null;

    if (status === 502 && rawCode === INVALID_MODEL_ERROR.code) {
      return { ...INVALID_MODEL_ERROR, status };
    }

    const key = Number.isInteger(status) ? String(status) : "";
    const mapped = Object.prototype.hasOwnProperty.call(
      HTTP_STATUS_ERRORS,
      key
    )
      ? HTTP_STATUS_ERRORS[key]
      : FALLBACK_HTTP_ERROR;

    return { ...mapped, status };
  }

  function showError(input) {
    const info = typeof input === "string"
      ? { cause: input, nextStep: "", status: null, code: null }
      : input;

    pendingPanel.hidden = true;
    reportPanel.hidden = true;
    if (incidentSummary && inputPanel) {
      incidentSummary.hidden = true;
      inputPanel.hidden = false;
    }
    errorMessage.textContent = info.cause;

    if (errorNextStep) {
      if (info.nextStep) {
        errorNextStep.textContent = info.nextStep;
        errorNextStep.hidden = false;
      } else {
        errorNextStep.textContent = "";
        errorNextStep.hidden = true;
      }
    }

    if (errorDetails) {
      const hasStatus = (
        typeof info.status === "number" && Number.isInteger(info.status)
      );
      const hasCode = typeof info.code === "string" && info.code.length > 0;

      if (errorStatusRow && errorStatus) {
        errorStatus.textContent = hasStatus ? String(info.status) : "";
        errorStatusRow.hidden = !hasStatus;
      }
      if (errorCodeRow && errorCode) {
        errorCode.textContent = hasCode ? info.code : "";
        errorCodeRow.hidden = !hasCode;
      }
      errorDetails.open = false;
      errorDetails.hidden = !(hasStatus || hasCode);
    }

    errorPanel.hidden = false;
  }

  function setPending(pending, workflowName) {
    isSubmitting = pending;
    const namespaceDisabledByConfig = namespaceSelect.options.length === 1
      && namespaceSelect.options[0].value === "";

    submitBtn.disabled = pending;
    workflowSelect.disabled = pending;
    incidentInput.disabled = pending;
    namespaceSelect.disabled = pending || namespaceDisabledByConfig;

    if (pending) {
      submitBtn.textContent = "Analyzing...";
      pendingMessage.textContent =
        "Collecting read-only cluster evidence and running "
        + formatWorkflowLabel(workflowName)
        + " analysis...";
      errorPanel.hidden = true;
      if (errorDetails) {
        errorDetails.open = false;
      }
      reportPanel.hidden = true;
      pendingPanel.hidden = false;
      form.setAttribute("aria-busy", "true");
    } else {
      submitBtn.textContent = "Run Analysis";
      pendingPanel.hidden = true;
      form.removeAttribute("aria-busy");
    }
  }

  function renderStructuredReport(report) {
    if (
      !report
      || typeof report !== "object"
      || typeof report.cause !== "string"
      || typeof report.causal_chain !== "string"
      || !Array.isArray(report.supporting_evidence)
      || typeof report.remediation !== "string"
      || typeof report.recovery_check !== "string"
    ) {
      showError("Server returned an unexpected structured report format.");
      return false;
    }

    fieldCause.textContent = report.cause;
    fieldCausalChain.textContent = report.causal_chain;
    fieldRemediation.textContent = report.remediation;
    fieldRecoveryCheck.textContent = report.recovery_check;

    const evidenceItems = report.supporting_evidence.map((entry) => {
      const li = document.createElement("li");
      li.textContent = String(entry);
      return li;
    });
    fieldSupportingEvidence.replaceChildren(...evidenceItems);

    baselineReport.hidden = true;
    structuredReport.hidden = false;
    return true;
  }

  function renderReport(data, namespace, incident) {
    if (!data || typeof data !== "object" || typeof data.workflow !== "string") {
      showError("Server returned an invalid analysis response.");
      return;
    }

    if (typeof data.report === "string") {
      reportHeading.textContent = "Quick Report";
      baselineText.textContent = data.report;
      structuredReport.hidden = true;
      baselineReport.hidden = false;
    } else {
      const ok = renderStructuredReport(data.report);
      if (!ok) {
        return;
      }
      reportHeading.textContent = "Root Cause Analysis";
    }

    if (
      incidentSummary
      && inputPanel
      && summaryNamespace
      && summaryWorkflow
      && summaryIncident
    ) {
      summaryNamespace.textContent = namespace;
      summaryWorkflow.textContent = formatWorkflowLabel(data.workflow);
      summaryIncident.textContent = incident;
      inputPanel.hidden = true;
      incidentSummary.hidden = false;
    }

    errorPanel.hidden = true;
    reportPanel.hidden = false;
    reportHeading.focus();
  }

  if (editIncidentBtn && incidentSummary && inputPanel) {
    editIncidentBtn.addEventListener("click", () => {
      incidentSummary.hidden = true;
      inputPanel.hidden = false;
      incidentInput.focus();
    });
  }

  incidentInput.addEventListener("keydown", (event) => {
    if (
      event.key !== "Enter"
      || event.shiftKey
      || event.isComposing
      || event.altKey
      || event.ctrlKey
      || event.metaKey
    ) {
      return;
    }
    event.preventDefault();
    if (isSubmitting) {
      return;
    }
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit(submitBtn);
    } else {
      submitBtn.click();
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    const namespace = namespaceSelect.value.trim();
    const incident = incidentInput.value.trim();
    const workflow = workflowSelect.value.trim();
    const noAllowlist = namespaceSelect.options.length === 1
      && namespaceSelect.options[0].value === "";

    if (!incident) {
      showError("Enter an incident description before running analysis.");
      return;
    }
    if (!namespace && !noAllowlist) {
      showError("Select an allowlisted namespace before running analysis.");
      return;
    }

    const requestBody = {
      namespace,
      incident,
    };
    if (workflow) {
      requestBody.workflow = workflow;
    }

    setPending(true, workflow || "default");
    try {
      const response = await fetch("/ui/analyze", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json",
        },
        body: JSON.stringify(requestBody),
      });

      let payload = null;
      try {
        payload = await response.json();
      } catch (_err) {
        payload = null;
      }

      if (!response.ok) {
        showError(describeHttpError(response.status, payload));
        return;
      }

      renderReport(payload, namespace, incident);
    } catch (_err) {
      showError({
        cause: "Unable to reach the RCAnnon server.",
        nextStep:
          "Verify the RCAnnon service is running and reachable, then try "
          + "again.",
        status: null,
        code: null,
      });
    } finally {
      setPending(false, workflow || "default");
    }
  });
})();
