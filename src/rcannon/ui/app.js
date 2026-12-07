(() => {
  "use strict";

  const form = document.getElementById("analyze-form");
  const namespaceSelect = document.getElementById("namespace");
  const workflowSelect = document.getElementById("workflow");
  const incidentInput = document.getElementById("incident");
  const submitBtn = document.getElementById("submit-btn");
  const submitBtnLabel = document.getElementById("submit-btn-label");
  const btnIconRun = document.getElementById("btn-icon-run");
  const btnIconRerun = document.getElementById("btn-icon-rerun");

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
  const copyReportBtn = document.getElementById("copy-report-btn");
  const copyReportLabel = document.getElementById("copy-report-label");
  const baselineReport = document.getElementById("baseline-report");
  const baselineText = document.getElementById("baseline-text");
  const structuredReport = document.getElementById("structured-report");
  const fieldCause = document.getElementById("field-cause");
  const fieldCausalChain = document.getElementById("field-causal-chain");
  const reportDiagramSection = document.getElementById(
    "report-diagram-section"
  );
  const fieldDiagram = document.getElementById("field-diagram");
  const fieldSupportingEvidenceTable = document.getElementById(
    "field-supporting-evidence-table"
  );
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
    quick: "Quick",
    balanced: "Balanced",
    deep: "Deep",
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

  function formatNamespaceLabel(namespace) {
    return namespace === "all" ? "All namespaces" : namespace;
  }

  let isSubmitting = false;
  let hasReport = false;
  let lastReportMarkdown = "";
  let copyResetTimer = null;

  function formatReportAsMarkdown(data) {
    if (!data || typeof data !== "object") {
      return "";
    }
    if (typeof data.report === "string") {
      return data.report;
    }
    const r = data.report;
    if (!r || typeof r !== "object") {
      return "";
    }
    const sections = [];
    if (typeof r.cause === "string" && r.cause.trim()) {
      sections.push("## Cause\n\n" + r.cause.trim());
    }
    if (typeof r.causal_chain === "string" && r.causal_chain.trim()) {
      sections.push("## Causal Chain\n\n" + r.causal_chain.trim());
    }
    if (Array.isArray(r.supporting_evidence) && r.supporting_evidence.length) {
      const bullets = r.supporting_evidence
        .filter((item) => typeof item === "string" && item.trim())
        .map((item) => "- " + item.trim());
      if (bullets.length) {
        sections.push("## Supporting Evidence\n\n" + bullets.join("\n"));
      }
    }
    if (typeof r.remediation === "string" && r.remediation.trim()) {
      sections.push("## Remediation\n\n" + r.remediation.trim());
    }
    if (typeof r.recovery_check === "string" && r.recovery_check.trim()) {
      sections.push("## Recovery Check\n\n" + r.recovery_check.trim());
    }
    return sections.join("\n\n");
  }

  function resetCopyButton() {
    if (copyResetTimer !== null) {
      window.clearTimeout(copyResetTimer);
      copyResetTimer = null;
    }
    if (copyReportBtn) {
      copyReportBtn.removeAttribute("data-copied");
    }
    if (copyReportLabel) {
      copyReportLabel.textContent = "Copy";
    }
  }

  if (copyReportBtn) {
    copyReportBtn.addEventListener("click", async () => {
      if (!lastReportMarkdown) {
        return;
      }
      let copied = false;
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        try {
          await navigator.clipboard.writeText(lastReportMarkdown);
          copied = true;
        } catch {
          copied = false;
        }
      }
      if (!copied) {
        const helper = document.createElement("textarea");
        helper.value = lastReportMarkdown;
        helper.setAttribute("readonly", "");
        helper.style.position = "fixed";
        helper.style.opacity = "0";
        document.body.appendChild(helper);
        helper.select();
        try {
          copied = document.execCommand("copy");
        } catch {
          copied = false;
        }
        document.body.removeChild(helper);
      }
      if (copied) {
        copyReportBtn.setAttribute("data-copied", "true");
        if (copyReportLabel) {
          copyReportLabel.textContent = "Copied";
        }
        if (copyResetTimer !== null) {
          window.clearTimeout(copyResetTimer);
        }
        copyResetTimer = window.setTimeout(resetCopyButton, 2000);
      }
    });
  }

  function syncSubmitButton() {
    const label = isSubmitting
      ? "Analyzing..."
      : (hasReport ? "Rerun Analysis" : "Run Analysis");
    if (submitBtnLabel) {
      submitBtnLabel.textContent = label;
    } else {
      submitBtn.textContent = label;
    }
    if (btnIconRun && btnIconRerun) {
      btnIconRun.hidden = hasReport;
      btnIconRerun.hidden = !hasReport;
    }
  }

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
      nextStep: "",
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
    hasReport = false;
    syncSubmitButton();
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
      syncSubmitButton();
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
      syncSubmitButton();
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

  const K8S_KIND_ICONS = Object.freeze({
    pod: "pod",
    deployment: "deploy",
    replicaset: "rs",
    service: "svc",
    ingress: "ing",
    networkpolicy: "netpol",
    configmap: "cm",
    secret: "secret",
    persistentvolumeclaim: "pvc",
    serviceaccount: "sa",
    role: "role",
    rolebinding: "rb",
    clusterrole: "role",
    clusterrolebinding: "rb",
    node: "node",
    namespace: "ns",
  });

  function resolveK8sIconHref(kind) {
    const key = String(kind ?? "").trim().toLowerCase();
    const stem = Object.prototype.hasOwnProperty.call(K8S_KIND_ICONS, key)
      ? K8S_KIND_ICONS[key]
      : "k8s";
    return "/ui/icons/" + stem + ".svg";
  }

  function normalizeTopologyStatus(status) {
    if (status === "fault" || status === "warning" || status === "healthy") {
      return status;
    }
    return "healthy";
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

  function computeTopologyColumns(nodes, edges) {
    const colById = new Map();
    const order = [];
    nodes.forEach((node) => {
      colById.set(node.id, 0);
      order.push(node.id);
    });

    if (edges.length === 0) {
      const maxPerRow = 4;
      nodes.forEach((node, idx) => {
        colById.set(node.id, idx % maxPerRow);
      });
      return colById;
    }

    const maxRank = Math.max(0, nodes.length - 1);
    for (let pass = 0; pass < nodes.length; pass += 1) {
      let changed = false;
      edges.forEach((edge) => {
        const srcCol = colById.get(edge.source);
        const dstCol = colById.get(edge.target);
        if (
          typeof srcCol === "number"
          && typeof dstCol === "number"
          && dstCol < srcCol + 1
          && srcCol + 1 <= maxRank
        ) {
          colById.set(edge.target, srcCol + 1);
          changed = true;
        }
      });
      if (!changed) {
        break;
      }
    }

    return colById;
  }

  function appendStatusBadge(group, cx, cy, status) {
    if (status !== "fault" && status !== "warning") {
      return;
    }
    const badgeGroup = createSvgElement("g", {
      class: "topology-status-badge topology-status-" + status,
    });
    const circle = createSvgElement("circle", {
      class: "topology-status-circle",
      cx,
      cy,
      r: 10,
    });
    badgeGroup.appendChild(circle);

    if (status === "fault") {
      badgeGroup.appendChild(
        createSvgElement("line", {
          class: "topology-status-glyph",
          x1: cx - 3.5,
          y1: cy - 3.5,
          x2: cx + 3.5,
          y2: cy + 3.5,
        })
      );
      badgeGroup.appendChild(
        createSvgElement("line", {
          class: "topology-status-glyph",
          x1: cx + 3.5,
          y1: cy - 3.5,
          x2: cx - 3.5,
          y2: cy + 3.5,
        })
      );
    } else {
      badgeGroup.appendChild(
        createSvgElement("line", {
          class: "topology-status-glyph",
          x1: cx,
          y1: cy - 4.5,
          x2: cx,
          y2: cy + 1,
        })
      );
      badgeGroup.appendChild(
        createSvgElement("circle", {
          class: "topology-status-dot",
          cx,
          cy: cy + 4.2,
          r: 1.25,
        })
      );
    }

    group.appendChild(badgeGroup);
  }

  function clearTopologyDiagram() {
    if (fieldDiagram) {
      fieldDiagram.replaceChildren();
    }
    if (reportDiagramSection) {
      reportDiagramSection.hidden = true;
    }
  }

  function renderTopologyDiagram(topology) {
    if (!fieldDiagram || !reportDiagramSection) {
      return;
    }
    if (
      !topology
      || typeof topology !== "object"
      || !Array.isArray(topology.nodes)
      || topology.nodes.length === 0
    ) {
      clearTopologyDiagram();
      return;
    }

    const validNodes = [];
    const nodeMap = new Map();
    topology.nodes.forEach((rawNode) => {
      if (!rawNode || typeof rawNode !== "object") {
        return;
      }
      const id = String(rawNode.id ?? "").trim();
      const name = String(rawNode.name ?? "").trim();
      if (!id || !name || nodeMap.has(id)) {
        return;
      }
      const node = {
        id,
        kind: String(rawNode.kind ?? "").trim(),
        name,
        status: normalizeTopologyStatus(rawNode.status),
      };
      nodeMap.set(id, node);
      validNodes.push(node);
    });

    if (validNodes.length === 0) {
      clearTopologyDiagram();
      return;
    }

    const rawEdges = Array.isArray(topology.edges) ? topology.edges : [];
    const validEdges = [];
    rawEdges.forEach((rawEdge) => {
      if (!rawEdge || typeof rawEdge !== "object") {
        return;
      }
      const source = String(rawEdge.source ?? "").trim();
      const target = String(rawEdge.target ?? "").trim();
      if (
        !source
        || !target
        || source === target
        || !nodeMap.has(source)
        || !nodeMap.has(target)
      ) {
        return;
      }
      validEdges.push({
        source,
        target,
        status: normalizeTopologyStatus(rawEdge.status),
      });
    });

    const colById = computeTopologyColumns(validNodes, validEdges);
    const columns = [];
    validNodes.forEach((node) => {
      const col = colById.get(node.id) ?? 0;
      if (!columns[col]) {
        columns[col] = [];
      }
      columns[col].push(node);
    });
    const compactedColumns = columns.filter((col) => Array.isArray(col));

    const nodeWidth = 136;
    const nodeHeight = 96;
    const colGap = 68;
    const rowGap = 24;
    const padX = 24;
    const padY = 22;

    const maxRows = compactedColumns.reduce(
      (max, col) => Math.max(max, col.length),
      1
    );
    const contentHeight =
      maxRows * nodeHeight + Math.max(0, maxRows - 1) * rowGap;
    const contentWidth =
      compactedColumns.length * nodeWidth
      + Math.max(0, compactedColumns.length - 1) * colGap;
    const svgWidth = Math.max(320, padX * 2 + contentWidth);
    const svgHeight = padY * 2 + contentHeight;

    const positions = new Map();
    compactedColumns.forEach((colNodes, colIdx) => {
      const colHeight =
        colNodes.length * nodeHeight + Math.max(0, colNodes.length - 1) * rowGap;
      const startY = padY + (contentHeight - colHeight) / 2;
      const x = padX + colIdx * (nodeWidth + colGap);
      colNodes.forEach((node, rowIdx) => {
        positions.set(node.id, {
          x,
          y: startY + rowIdx * (nodeHeight + rowGap),
          colIdx,
          node,
        });
      });
    });

    const ariaParts = validNodes.map(
      (n) => (n.kind ? n.kind + " " : "") + n.name + " (" + n.status + ")"
    );
    const svg = createSvgElement("svg", {
      class: "topology-diagram-svg",
      viewBox: "0 0 " + svgWidth + " " + svgHeight,
      role: "img",
    });
    svg.setAttribute("role", "img");
    svg.setAttribute(
      "aria-label",
      "Kubernetes topology diagram: " + ariaParts.join(", ")
    );

    const edgesLayer = createSvgElement("g", { class: "topology-edges" });
    validEdges.forEach((edge) => {
      const src = positions.get(edge.source);
      const dst = positions.get(edge.target);
      if (!src || !dst) {
        return;
      }

      const edgeGroup = createSvgElement("g", {
        class: "topology-edge topology-edge-" + edge.status,
      });

      let pathD = "";
      let arrowPoints = "";
      let midX = 0;
      let midY = 0;

      if (dst.colIdx > src.colIdx) {
        const x1 = src.x + nodeWidth;
        const y1 = src.y + nodeHeight / 2;
        const x2 = dst.x;
        const y2 = dst.y + nodeHeight / 2;
        const tipX = x2 - 2;
        const baseX = tipX - 8;
        const dx = Math.max(24, (baseX - x1) * 0.5);
        pathD =
          "M " + x1 + " " + y1
          + " C " + (x1 + dx) + " " + y1 + ", "
          + (baseX - dx) + " " + y2 + ", "
          + baseX + " " + y2;
        arrowPoints =
          tipX + "," + y2
          + " " + baseX + "," + (y2 - 5)
          + " " + baseX + "," + (y2 + 5);
        midX = (x1 + baseX) / 2;
        midY = (y1 + y2) / 2;
      } else if (dst.colIdx < src.colIdx) {
        const x1 = src.x;
        const y1 = src.y + nodeHeight / 2;
        const x2 = dst.x + nodeWidth;
        const y2 = dst.y + nodeHeight / 2;
        const tipX = x2 + 2;
        const baseX = tipX + 8;
        const dx = Math.max(24, (x1 - baseX) * 0.5);
        pathD =
          "M " + x1 + " " + y1
          + " C " + (x1 - dx) + " " + y1 + ", "
          + (baseX + dx) + " " + y2 + ", "
          + baseX + " " + y2;
        arrowPoints =
          tipX + "," + y2
          + " " + baseX + "," + (y2 - 5)
          + " " + baseX + "," + (y2 + 5);
        midX = (x1 + baseX) / 2;
        midY = (y1 + y2) / 2;
      } else {
        const downward = dst.y >= src.y;
        const x1 = src.x + nodeWidth / 2;
        const y1 = downward ? src.y + nodeHeight : src.y;
        const y2 = downward ? dst.y : dst.y + nodeHeight;
        const tipY = downward ? y2 - 2 : y2 + 2;
        const baseY = downward ? tipY - 8 : tipY + 8;
        pathD = "M " + x1 + " " + y1 + " L " + x1 + " " + baseY;
        arrowPoints =
          x1 + "," + tipY
          + " " + (x1 - 5) + "," + baseY
          + " " + (x1 + 5) + "," + baseY;
        midX = x1;
        midY = (y1 + baseY) / 2;
      }

      edgeGroup.appendChild(
        createSvgElement("path", {
          class: "topology-edge-path",
          d: pathD,
        })
      );
      edgeGroup.appendChild(
        createSvgElement("polygon", {
          class: "topology-edge-arrow",
          points: arrowPoints,
        })
      );

      if (edge.status === "fault") {
        appendStatusBadge(edgeGroup, midX, midY, "fault");
      }

      edgesLayer.appendChild(edgeGroup);
    });
    svg.appendChild(edgesLayer);

    const nodesLayer = createSvgElement("g", { class: "topology-nodes" });
    validNodes.forEach((node) => {
      const pos = positions.get(node.id);
      if (!pos) {
        return;
      }
      const group = createSvgElement("g", {
        class: "topology-node topology-node-" + node.status,
      });

      const titleEl = createSvgElement("title");
      titleEl.textContent = (node.kind ? node.kind + "/" : "") + node.name;
      group.appendChild(titleEl);

      group.appendChild(
        createSvgElement("rect", {
          class: "topology-node-rect",
          x: pos.x,
          y: pos.y,
          width: nodeWidth,
          height: nodeHeight,
          rx: 10,
          ry: 10,
        })
      );

      const iconSize = 36;
      group.appendChild(
        createSvgElement("image", {
          class: "topology-node-icon",
          href: resolveK8sIconHref(node.kind),
          x: pos.x + (nodeWidth - iconSize) / 2,
          y: pos.y + 12,
          width: iconSize,
          height: iconSize,
          preserveAspectRatio: "xMidYMid meet",
        })
      );

      const nameLines = wrapDiagramText(node.name, 16, 2);
      const safeLines = nameLines.length > 0 ? nameLines : [node.name];
      const textStartY = safeLines.length === 1 ? pos.y + 72 : pos.y + 66;
      const textEl = createSvgElement("text", {
        class: "topology-node-name",
        x: pos.x + nodeWidth / 2,
        y: textStartY,
        "text-anchor": "middle",
      });
      safeLines.forEach((line, idx) => {
        const tspan = createSvgElement("tspan", {
          x: pos.x + nodeWidth / 2,
          dy: idx === 0 ? 0 : 15,
        });
        tspan.textContent = line;
        textEl.appendChild(tspan);
      });
      group.appendChild(textEl);

      appendStatusBadge(group, pos.x + nodeWidth - 4, pos.y + 4, node.status);
      nodesLayer.appendChild(group);
    });
    svg.appendChild(nodesLayer);

    fieldDiagram.replaceChildren(svg);
    reportDiagramSection.hidden = false;
  }

  const EVIDENCE_EXCERPT_PREVIEW_LIMIT = 120;
  const EVIDENCE_EXCERPT_MIN_HIDDEN = 60;

  function createEvidenceExcerptCell(rawExcerpt) {
    const td = document.createElement("td");
    td.className = "evidence-excerpt-cell";

    const fullText = String(rawExcerpt ?? "");
    const lines = fullText.split("\n");
    const firstNewline = fullText.indexOf("\n");

    let preview = firstNewline !== -1
      ? fullText.slice(0, firstNewline)
      : fullText;
    if (preview.length > EVIDENCE_EXCERPT_PREVIEW_LIMIT) {
      preview = preview.slice(0, EVIDENCE_EXCERPT_PREVIEW_LIMIT).trimEnd();
    }

    const hiddenChars = fullText.length - preview.length;
    const needsTruncate = (
      hiddenChars >= EVIDENCE_EXCERPT_MIN_HIDDEN
      || lines.length >= 4
    );

    const textSpan = document.createElement("span");
    textSpan.className = "evidence-excerpt-text";

    if (!needsTruncate) {
      textSpan.textContent = fullText;
      td.appendChild(textSpan);
      return td;
    }

    preview += "…";

    let expanded = false;
    textSpan.textContent = preview;

    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "evidence-expand-btn";
    toggleBtn.setAttribute("aria-expanded", "false");

    const chevron = document.createElementNS(SVG_NS, "svg");
    chevron.setAttribute("class", "evidence-expand-icon");
    chevron.setAttribute("viewBox", "0 0 24 24");
    chevron.setAttribute("width", "14");
    chevron.setAttribute("height", "14");
    chevron.setAttribute("fill", "none");
    chevron.setAttribute("stroke", "currentColor");
    chevron.setAttribute("stroke-width", "2.25");
    chevron.setAttribute("stroke-linecap", "round");
    chevron.setAttribute("stroke-linejoin", "round");
    chevron.setAttribute("aria-hidden", "true");
    chevron.setAttribute("focusable", "false");
    const chevronPath = document.createElementNS(SVG_NS, "polyline");
    chevronPath.setAttribute("points", "6 9 12 15 18 9");
    chevron.appendChild(chevronPath);

    const toggleLabel = document.createElement("span");
    toggleLabel.textContent = "Show more";

    toggleBtn.appendChild(chevron);
    toggleBtn.appendChild(toggleLabel);

    toggleBtn.addEventListener("click", () => {
      expanded = !expanded;
      textSpan.textContent = expanded ? fullText : preview;
      toggleLabel.textContent = expanded ? "Show less" : "Show more";
      toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    });

    td.appendChild(textSpan);
    td.appendChild(toggleBtn);
    return td;
  }

  function renderSupportingEvidence(evidenceRows, fallbackItems) {
    const validRows = Array.isArray(evidenceRows)
      ? evidenceRows.filter(
        (row) => row && typeof row === "object"
          && (
            typeof row.type === "string"
            || typeof row.resource === "string"
            || typeof row.excerpt === "string"
          )
      )
      : [];

    if (fieldSupportingEvidenceTable && validRows.length > 0) {
      const table = document.createElement("table");
      table.className = "evidence-table";

      const thead = document.createElement("thead");
      const headRow = document.createElement("tr");
      ["Type", "Resource", "Excerpt"].forEach((label) => {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = label;
        headRow.appendChild(th);
      });
      thead.appendChild(headRow);
      table.appendChild(thead);

      const tbody = document.createElement("tbody");
      validRows.forEach((row) => {
        const tr = document.createElement("tr");

        const typeTd = document.createElement("td");
        typeTd.className = "evidence-type-cell";
        const badge = document.createElement("span");
        badge.className = "evidence-type-badge";
        badge.textContent = String(row.type ?? "");
        typeTd.appendChild(badge);
        tr.appendChild(typeTd);

        const resourceTd = document.createElement("td");
        resourceTd.className = "evidence-resource-cell";
        const resourceCode = document.createElement("code");
        resourceCode.textContent = String(row.resource ?? "");
        resourceTd.appendChild(resourceCode);
        tr.appendChild(resourceTd);

        tr.appendChild(createEvidenceExcerptCell(row.excerpt));
        tbody.appendChild(tr);
      });

      table.appendChild(tbody);
      fieldSupportingEvidenceTable.replaceChildren(table);
      fieldSupportingEvidenceTable.hidden = false;
      fieldSupportingEvidence.replaceChildren();
      fieldSupportingEvidence.hidden = true;
      return;
    }

    if (fieldSupportingEvidenceTable) {
      fieldSupportingEvidenceTable.replaceChildren();
      fieldSupportingEvidenceTable.hidden = true;
    }

    const evidenceItems = fallbackItems.map((entry) => {
      const li = document.createElement("li");
      li.appendChild(renderInlineMarkdown(String(entry)));
      return li;
    });
    fieldSupportingEvidence.replaceChildren(...evidenceItems);
    fieldSupportingEvidence.hidden = false;
  }

  function renderStructuredReport(report, workflow, topology, evidenceRows) {
    if (
      !report
      || typeof report !== "object"
      || typeof report.cause !== "string"
      || typeof report.causal_chain !== "string"
      || !Array.isArray(report.supporting_evidence)
      || typeof report.remediation !== "string"
      || typeof report.recovery_check !== "string"
    ) {
      clearTopologyDiagram();
      if (fieldSupportingEvidenceTable) {
        fieldSupportingEvidenceTable.replaceChildren();
        fieldSupportingEvidenceTable.hidden = true;
      }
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

    renderSupportingEvidence(evidenceRows, report.supporting_evidence);

    if (workflow === "balanced" || workflow === "deep") {
      renderTopologyDiagram(topology);
    } else {
      clearTopologyDiagram();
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
      clearTopologyDiagram();
      if (fieldSupportingEvidenceTable) {
        fieldSupportingEvidenceTable.replaceChildren();
        fieldSupportingEvidenceTable.hidden = true;
      }
      reportHeading.textContent = "Quick Report";
      baselineText.replaceChildren(renderMarkdown(data.report));
      structuredReport.hidden = true;
      baselineReport.hidden = false;
    } else {
      const ok = renderStructuredReport(
        data.report,
        data.workflow,
        data.topology,
        data.evidence_rows
      );
      if (!ok) {
        return;
      }
      reportHeading.textContent = "Root Cause Analysis";
    }

    hasReport = true;
    lastReportMarkdown = formatReportAsMarkdown(data);
    resetCopyButton();
    syncSubmitButton();
    errorPanel.hidden = true;
    reportPanel.hidden = false;
    if (typeof reportPanel.scrollIntoView === "function") {
      reportPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    reportHeading.focus({ preventScroll: true });
  }

  function autoResizeIncidentInput() {
    incidentInput.style.height = "auto";
    const maxHeight = parseFloat(
      window.getComputedStyle(incidentInput).maxHeight
    );
    const nextHeight = Number.isFinite(maxHeight)
      ? Math.min(incidentInput.scrollHeight, maxHeight)
      : incidentInput.scrollHeight;
    incidentInput.style.height = nextHeight + "px";
  }

  incidentInput.addEventListener("input", autoResizeIncidentInput);
  autoResizeIncidentInput();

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
