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
  const reportDiagramSection = document.getElementById(
    "report-diagram-section"
  );
  const fieldDiagram = document.getElementById("field-diagram");
  const fieldSupportingEvidence = document.getElementById(
    "field-supporting-evidence"
  );
  const fieldRemediation = document.getElementById("field-remediation");
  const fieldRecoveryCheck = document.getElementById("field-recovery-check");

  const SVG_NS = "http://www.w3.org/2000/svg";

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

  function parseSafeHttpUrl(rawUrl) {
    if (typeof rawUrl !== "string") {
      return null;
    }
    const trimmed = rawUrl.trim();
    if (!trimmed || /[\s\u0000-\u001f]/.test(trimmed)) {
      return null;
    }
    try {
      const parsed = new URL(trimmed);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
      return null;
    } catch (_err) {
      return null;
    }
  }

  function renderInlineMarkdown(text, allowLinks = true) {
    const fragment = document.createDocumentFragment();
    const source = String(text ?? "");
    let index = 0;
    let plainBuffer = "";

    function flushPlain() {
      if (plainBuffer) {
        fragment.appendChild(document.createTextNode(plainBuffer));
        plainBuffer = "";
      }
    }

    while (index < source.length) {
      const ch = source[index];

      // Inline code: `code`
      if (ch === "`") {
        const end = source.indexOf("`", index + 1);
        if (end > index + 1 && source.slice(index + 1, end).indexOf("\n") === -1) {
          flushPlain();
          const codeEl = document.createElement("code");
          codeEl.textContent = source.slice(index + 1, end);
          fragment.appendChild(codeEl);
          index = end + 1;
          continue;
        }
      }

      // Safe line break: <br>, <br/>, <br /> (all other HTML stays literal)
      if (ch === "<") {
        const brMatch = /^<br\s*\/?>/i.exec(source.slice(index));
        if (brMatch) {
          flushPlain();
          fragment.appendChild(document.createElement("br"));
          index += brMatch[0].length;
          continue;
        }
      }

      // Safe link: [label](url)
      if (allowLinks && ch === "[") {
        const closeBracket = source.indexOf("]", index + 1);
        if (
          closeBracket > index + 1
          && source[closeBracket + 1] === "("
        ) {
          const closeParen = source.indexOf(")", closeBracket + 2);
          if (closeParen > closeBracket + 2) {
            const label = source.slice(index + 1, closeBracket);
            const rawUrl = source.slice(closeBracket + 2, closeParen);
            if (label.indexOf("\n") === -1 && rawUrl.indexOf("\n") === -1) {
              const safeUrl = parseSafeHttpUrl(rawUrl);
              if (safeUrl) {
                flushPlain();
                const link = document.createElement("a");
                link.href = safeUrl;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.appendChild(renderInlineMarkdown(label, false));
                fragment.appendChild(link);
              } else {
                plainBuffer += source.slice(index, closeParen + 1);
              }
              index = closeParen + 1;
              continue;
            }
          }
        }
      }

      // Bold: **text**
      if (ch === "*" && source[index + 1] === "*") {
        const end = source.indexOf("**", index + 2);
        if (end > index + 2) {
          const inner = source.slice(index + 2, end);
          if (
            inner.indexOf("\n") === -1
            && inner.trim().length > 0
            && !/^\s/.test(inner)
            && !/\s$/.test(inner)
          ) {
            flushPlain();
            const strong = document.createElement("strong");
            strong.appendChild(renderInlineMarkdown(inner, allowLinks));
            fragment.appendChild(strong);
            index = end + 2;
            continue;
          }
        }
      }

      // Italic: *text*
      if (ch === "*" && source[index + 1] !== "*") {
        const end = source.indexOf("*", index + 1);
        if (end > index + 1) {
          const inner = source.slice(index + 1, end);
          if (
            inner.indexOf("\n") === -1
            && inner.trim().length > 0
            && !/^\s/.test(inner)
            && !/\s$/.test(inner)
          ) {
            flushPlain();
            const em = document.createElement("em");
            em.appendChild(renderInlineMarkdown(inner, allowLinks));
            fragment.appendChild(em);
            index = end + 1;
            continue;
          }
        }
      }

      plainBuffer += ch;
      index += 1;
    }

    flushPlain();
    return fragment;
  }

  function splitTableRow(line) {
    const trimmed = String(line ?? "").trim();
    if (!trimmed || trimmed.indexOf("|") === -1) {
      return null;
    }
    let body = trimmed;
    if (body.startsWith("|")) {
      body = body.slice(1);
    }
    if (body.endsWith("|") && !body.endsWith("\\|")) {
      body = body.slice(0, -1);
    }
    const cells = [];
    let current = "";
    let inCode = false;
    for (let idx = 0; idx < body.length; idx += 1) {
      const ch = body[idx];
      if (ch === "\\" && body[idx + 1] === "|") {
        current += "|";
        idx += 1;
        continue;
      }
      if (ch === "`") {
        inCode = !inCode;
        current += ch;
        continue;
      }
      if (ch === "|" && !inCode) {
        cells.push(current.trim());
        current = "";
        continue;
      }
      current += ch;
    }
    cells.push(current.trim());
    return cells;
  }

  function parseTableAlignments(line, expectedCount) {
    const cells = splitTableRow(line);
    if (!cells || cells.length !== expectedCount) {
      return null;
    }
    const alignments = [];
    for (let idx = 0; idx < cells.length; idx += 1) {
      const cell = cells[idx];
      if (!/^:?-{1,}:?$/.test(cell)) {
        return null;
      }
      if (cell.startsWith(":") && cell.endsWith(":")) {
        alignments.push("center");
      } else if (cell.endsWith(":")) {
        alignments.push("right");
      } else if (cell.startsWith(":")) {
        alignments.push("left");
      } else {
        alignments.push("");
      }
    }
    return alignments;
  }

  function isTableStart(line, nextLine) {
    if (typeof nextLine !== "string") {
      return false;
    }
    const headers = splitTableRow(line);
    if (!headers || headers.length === 0) {
      return false;
    }
    return parseTableAlignments(nextLine, headers.length) !== null;
  }

  function isMarkdownBlockStarter(line, nextLine) {
    return (
      /^\s*```/.test(line)
      || /^#{1,6}\s+/.test(line)
      || /^\s*(?:[-*_]\s*){3,}$/.test(line)
      || /^\s*>\s?/.test(line)
      || /^\s*[-*+]\s+/.test(line)
      || /^\s*\d+\.\s+/.test(line)
      || isTableStart(line, nextLine)
    );
  }

  function renderMarkdown(markdown, depth = 0) {
    const fragment = document.createDocumentFragment();
    const lines = String(markdown ?? "").replace(/\r\n?/g, "\n").split("\n");
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];

      if (!line.trim()) {
        i += 1;
        continue;
      }

      // Fenced code block: ```[lang]
      if (/^\s*```/.test(line)) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
          codeLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) {
          i += 1;
        }
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        code.textContent = codeLines.join("\n");
        pre.appendChild(code);
        fragment.appendChild(pre);
        continue;
      }

      // Headings: #..#### -> h3..h6 (clamped at h6 under <h2>)
      const headingMatch = /^(#{1,6})\s+(.+?)\s*#*$/.exec(line);
      if (headingMatch) {
        const level = Math.min(6, headingMatch[1].length + 2);
        const heading = document.createElement("h" + String(level));
        heading.appendChild(renderInlineMarkdown(headingMatch[2].trim()));
        fragment.appendChild(heading);
        i += 1;
        continue;
      }

      // Horizontal rule: --- / *** / ___
      if (/^\s*(?:[-*_]\s*){3,}$/.test(line)) {
        fragment.appendChild(document.createElement("hr"));
        i += 1;
        continue;
      }

      // Blockquote: > ...
      if (/^\s*>\s?/.test(line)) {
        const quoteLines = [];
        while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
          quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
          i += 1;
        }
        const blockquote = document.createElement("blockquote");
        if (depth < 4) {
          blockquote.appendChild(
            renderMarkdown(quoteLines.join("\n"), depth + 1)
          );
        } else {
          const p = document.createElement("p");
          p.textContent = quoteLines.join("\n");
          blockquote.appendChild(p);
        }
        fragment.appendChild(blockquote);
        continue;
      }

      // Unordered list: - item / * item / + item
      if (/^\s*[-*+]\s+/.test(line)) {
        const ul = document.createElement("ul");
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          const itemText = lines[i].replace(/^\s*[-*+]\s+/, "");
          const li = document.createElement("li");
          li.appendChild(renderInlineMarkdown(itemText));
          ul.appendChild(li);
          i += 1;
        }
        fragment.appendChild(ul);
        continue;
      }

      // Ordered list: 1. item
      if (/^\s*\d+\.\s+/.test(line)) {
        const ol = document.createElement("ol");
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          const itemText = lines[i].replace(/^\s*\d+\.\s+/, "");
          const li = document.createElement("li");
          li.appendChild(renderInlineMarkdown(itemText));
          ol.appendChild(li);
          i += 1;
        }
        fragment.appendChild(ol);
        continue;
      }

      // GFM pipe table
      if (isTableStart(line, lines[i + 1])) {
        const headers = splitTableRow(line);
        const alignments = parseTableAlignments(lines[i + 1], headers.length);
        i += 2;

        const wrapper = document.createElement("div");
        wrapper.className = "report-table-wrap";
        const table = document.createElement("table");
        const thead = document.createElement("thead");
        const headRow = document.createElement("tr");

        headers.forEach((cellText, colIdx) => {
          const th = document.createElement("th");
          if (alignments[colIdx] === "center") {
            th.className = "report-table-align-center";
          } else if (alignments[colIdx] === "right") {
            th.className = "report-table-align-right";
          }
          th.appendChild(renderInlineMarkdown(cellText));
          headRow.appendChild(th);
        });
        thead.appendChild(headRow);
        table.appendChild(thead);

        const tbody = document.createElement("tbody");
        while (
          i < lines.length
          && lines[i].trim()
          && lines[i].indexOf("|") !== -1
          && !/^\s*```/.test(lines[i])
          && !/^#{1,6}\s+/.test(lines[i])
          && !/^\s*>\s?/.test(lines[i])
        ) {
          const rowCells = splitTableRow(lines[i]);
          if (!rowCells) {
            break;
          }
          const tr = document.createElement("tr");
          for (let colIdx = 0; colIdx < headers.length; colIdx += 1) {
            const td = document.createElement("td");
            if (alignments[colIdx] === "center") {
              td.className = "report-table-align-center";
            } else if (alignments[colIdx] === "right") {
              td.className = "report-table-align-right";
            }
            td.appendChild(renderInlineMarkdown(rowCells[colIdx] ?? ""));
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
          i += 1;
        }

        if (tbody.childNodes.length > 0) {
          table.appendChild(tbody);
        }
        wrapper.appendChild(table);
        fragment.appendChild(wrapper);
        continue;
      }

      // Paragraph
      const paraLines = [];
      while (
        i < lines.length
        && lines[i].trim()
        && !isMarkdownBlockStarter(lines[i], lines[i + 1])
      ) {
        paraLines.push(lines[i]);
        i += 1;
      }
      if (paraLines.length > 0) {
        const p = document.createElement("p");
        paraLines.forEach((paraLine, idx) => {
          if (idx > 0) {
            p.appendChild(document.createElement("br"));
          }
          p.appendChild(renderInlineMarkdown(paraLine));
        });
        fragment.appendChild(p);
      }
    }

    return fragment;
  }

  function createSvgElement(tagName, attributes) {
    const el = document.createElementNS(SVG_NS, tagName);
    if (attributes) {
      Object.entries(attributes).forEach(([key, value]) => {
        el.setAttribute(key, String(value));
      });
    }
    return el;
  }

  function parseCausalChainSteps(causalChain) {
    if (typeof causalChain !== "string") {
      return [];
    }
    return causalChain
      .split(/\s*(?:->|→)\s*/)
      .map((step) => step.trim())
      .filter((step) => step.length > 0);
  }

  function wrapDiagramText(text, maxChars, maxLines) {
    const normalized = String(text || "").replace(/\s+/g, " ").trim();
    if (!normalized) {
      return [];
    }

    const words = normalized.split(" ");
    const lines = [];
    let current = "";
    let truncated = false;

    for (let i = 0; i < words.length; i += 1) {
      let word = words[i];
      if (word.length > maxChars) {
        if (current) {
          lines.push(current);
          current = "";
          if (lines.length === maxLines) {
            truncated = true;
            break;
          }
        }
        while (word.length > maxChars && lines.length < maxLines) {
          if (lines.length === maxLines - 1) {
            lines.push(word.slice(0, maxChars - 1) + "…");
            word = "";
            truncated = true;
            break;
          }
          lines.push(word.slice(0, maxChars));
          word = word.slice(maxChars);
        }
        if (truncated) {
          break;
        }
        if (word) {
          current = word;
        }
        continue;
      }

      const candidate = current ? current + " " + word : word;
      if (candidate.length <= maxChars) {
        current = candidate;
      } else {
        lines.push(current);
        if (lines.length === maxLines) {
          truncated = true;
          current = "";
          break;
        }
        current = word;
      }
    }

    if (current && lines.length < maxLines) {
      lines.push(current);
    } else if (current) {
      truncated = true;
    }

    if (truncated && lines.length > 0) {
      const lastIdx = lines.length - 1;
      if (!lines[lastIdx].endsWith("…")) {
        const trimmed = lines[lastIdx].slice(0, Math.max(1, maxChars - 1));
        lines[lastIdx] = trimmed.replace(/\s+$/, "") + "…";
      }
    }

    return lines;
  }

  function buildCausalDiagramNodes(report) {
    const steps = parseCausalChainSteps(report.causal_chain);
    const causeText = String(report.cause || "").trim();
    const remediationText = String(report.remediation || "").trim();
    const nodes = [];

    if (steps.length >= 2) {
      steps.forEach((stepText, idx) => {
        if (idx === 0) {
          nodes.push({
            badge: "Root Cause",
            text: stepText,
            variant: "cause",
          });
        } else if (idx === steps.length - 1) {
          nodes.push({
            badge: "Impact",
            text: stepText,
            variant: "impact",
          });
        } else {
          nodes.push({
            badge: "Step " + (idx + 1),
            text: stepText,
            variant: "step",
          });
        }
      });
      if (remediationText) {
        nodes.push({
          badge: "Remediation",
          text: remediationText,
          variant: "remediation",
        });
      }
    } else {
      const rootText = causeText || steps[0] || "";
      if (rootText) {
        nodes.push({
          badge: "Root Cause",
          text: rootText,
          variant: "cause",
        });
      }
      if (remediationText) {
        nodes.push({
          badge: "Remediation",
          text: remediationText,
          variant: "remediation",
        });
      }
    }

    return nodes;
  }

  function clearCausalDiagram() {
    if (fieldDiagram) {
      fieldDiagram.replaceChildren();
    }
    if (reportDiagramSection) {
      reportDiagramSection.hidden = true;
    }
  }

  function renderCausalDiagram(report) {
    if (!fieldDiagram || !reportDiagramSection) {
      return;
    }

    const nodes = buildCausalDiagramNodes(report);
    if (nodes.length === 0) {
      clearCausalDiagram();
      return;
    }

    const svgWidth = 680;
    const padX = 24;
    const padY = 18;
    const nodeWidth = svgWidth - padX * 2;
    const nodePadX = 18;
    const badgeOffsetY = 22;
    const textStartY = 44;
    const lineHeight = 20;
    const nodePadBottom = 16;
    const arrowGap = 30;
    const maxChars = 68;
    const maxLines = 3;

    const layoutNodes = nodes.map((node) => {
      const lines = wrapDiagramText(node.text, maxChars, maxLines);
      const safeLines = lines.length > 0 ? lines : [node.text];
      const height =
        textStartY + (safeLines.length - 1) * lineHeight + nodePadBottom;
      return {
        ...node,
        lines: safeLines,
        height,
      };
    });

    const totalNodesHeight = layoutNodes.reduce(
      (sum, item) => sum + item.height,
      0
    );
    const totalGapsHeight = Math.max(0, layoutNodes.length - 1) * arrowGap;
    const totalHeight = padY * 2 + totalNodesHeight + totalGapsHeight;

    const ariaSummary = nodes
      .map((node) => node.badge + ": " + node.text)
      .join(" -> ");

    const svg = createSvgElement("svg", {
      class: "causal-diagram-svg",
      viewBox: "0 0 " + svgWidth + " " + totalHeight,
      role: "img",
    });
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Root cause diagram: " + ariaSummary);

    const centerX = svgWidth / 2;
    let cursorY = padY;

    layoutNodes.forEach((node, index) => {
      const group = createSvgElement("g", {
        class: "diagram-node diagram-node-" + node.variant,
      });

      const rect = createSvgElement("rect", {
        class: "diagram-node-rect",
        x: padX,
        y: cursorY,
        width: nodeWidth,
        height: node.height,
        rx: 8,
        ry: 8,
      });
      group.appendChild(rect);

      const badge = createSvgElement("text", {
        class: "diagram-node-badge",
        x: padX + nodePadX,
        y: cursorY + badgeOffsetY,
      });
      badge.textContent = node.badge;
      group.appendChild(badge);

      const textEl = createSvgElement("text", {
        class: "diagram-node-text",
        x: padX + nodePadX,
        y: cursorY + textStartY,
      });

      node.lines.forEach((line, lineIndex) => {
        const tspan = createSvgElement("tspan", {
          x: padX + nodePadX,
          dy: lineIndex === 0 ? 0 : lineHeight,
        });
        tspan.textContent = line;
        textEl.appendChild(tspan);
      });
      group.appendChild(textEl);
      svg.appendChild(group);

      const nodeBottomY = cursorY + node.height;
      if (index < layoutNodes.length - 1) {
        const lineStartY = nodeBottomY + 2;
        const arrowTipY = nodeBottomY + arrowGap - 2;
        const arrowBaseY = arrowTipY - 8;

        const connector = createSvgElement("line", {
          class: "diagram-connector-line",
          x1: centerX,
          y1: lineStartY,
          x2: centerX,
          y2: arrowBaseY,
        });
        svg.appendChild(connector);

        const arrow = createSvgElement("polygon", {
          class: "diagram-connector-arrow",
          points:
            centerX + "," + arrowTipY
            + " " + (centerX - 6) + "," + arrowBaseY
            + " " + (centerX + 6) + "," + arrowBaseY,
        });
        svg.appendChild(arrow);
      }

      cursorY = nodeBottomY + arrowGap;
    });

    fieldDiagram.replaceChildren(svg);
    reportDiagramSection.hidden = false;
  }

  function renderStructuredReport(report, workflow) {
    if (
      !report
      || typeof report !== "object"
      || typeof report.cause !== "string"
      || typeof report.causal_chain !== "string"
      || !Array.isArray(report.supporting_evidence)
      || typeof report.remediation !== "string"
      || typeof report.recovery_check !== "string"
    ) {
      clearCausalDiagram();
      showError("Server returned an unexpected structured report format.");
      return false;
    }

    fieldCause.replaceChildren(renderInlineMarkdown(report.cause));
    fieldCausalChain.replaceChildren(
      renderInlineMarkdown(report.causal_chain)
    );
    fieldRemediation.replaceChildren(
      renderInlineMarkdown(report.remediation)
    );
    fieldRecoveryCheck.replaceChildren(
      renderInlineMarkdown(report.recovery_check)
    );

    const evidenceItems = report.supporting_evidence.map((entry) => {
      const li = document.createElement("li");
      li.appendChild(renderInlineMarkdown(String(entry)));
      return li;
    });
    fieldSupportingEvidence.replaceChildren(...evidenceItems);

    if (workflow === "optimal" || workflow === "mas") {
      renderCausalDiagram(report);
    } else {
      clearCausalDiagram();
    }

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
      clearCausalDiagram();
      reportHeading.textContent = "Quick Report";
      baselineText.replaceChildren(renderMarkdown(data.report));
      structuredReport.hidden = true;
      baselineReport.hidden = false;
    } else {
      const ok = renderStructuredReport(data.report, data.workflow);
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
