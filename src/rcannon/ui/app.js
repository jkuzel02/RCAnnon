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

  let isSubmitting = false;

  function showError(message) {
    pendingPanel.hidden = true;
    reportPanel.hidden = true;
    if (incidentSummary && inputPanel) {
      incidentSummary.hidden = true;
      inputPanel.hidden = false;
    }
    errorMessage.textContent = message;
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
        + workflowName
        + " analysis...";
      errorPanel.hidden = true;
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
      reportHeading.textContent = "Baseline Report";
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
      summaryWorkflow.textContent = data.workflow;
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
        const detail = (
          payload
          && typeof payload === "object"
          && typeof payload.detail === "string"
        )
          ? payload.detail
          : "Request failed with status " + response.status + ".";
        showError("HTTP " + response.status + ": " + detail);
        return;
      }

      renderReport(payload, namespace, incident);
    } catch (_err) {
      showError(
        "Unable to reach the RCAnnon server. Verify the service is running."
      );
    } finally {
      setPending(false, workflow || "default");
    }
  });
})();
