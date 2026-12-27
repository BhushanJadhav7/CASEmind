/* CaseMind RAG Studio — SSE Streaming, Sanitised Markdown, Citation Side Panel, I18N */

const I18N = {
  en: {
    newChat: "New chat",
    uploadPdf: "Upload PDF",
    addUrl: "Add URL",
    knowledgeBase: "Knowledge base",
    noDocs: "No documents yet. Upload PDFs or add URLs.",
    dropHint: "Drop PDFs to index into your knowledge base",
    offlineBanner: "Ollama or backend API is offline. Start Ollama and the API server to chat.",
    retry: "Retry",
    localTag: "Local RAG",
    welcomeTitle: "Ask your documents anything",
    welcomeSub: "Local, private Q&A over your indexed PDFs and web pages with streaming answers and source passages.",
    starter1Title: "Summarize the PDF",
    starter1Desc: "Structured overview of the whole document",
    starter2Title: "Key findings & numbers",
    starter2Desc: "Pull metrics, dates, and main results",
    starter3Title: "Limitations & gaps",
    starter3Desc: "Highlight missing details and next steps",
    footnote: "Enter to send · Shift+Enter for new line · Drag PDFs anywhere to index",
    copy: "Copy",
    copied: "Copied",
    regenerate: "Regenerate",
    edit: "Edit",
    stop: "Stopped.",
    copyPassage: "Copy passage",
    urlModalTitle: "Add web pages",
    urlModalDesc: "Paste one URL per line to fetch and index.",
    cancel: "Cancel",
    indexUrls: "Index URLs",
    stageRetrieving: "Searching documents",
    stageSummarising: "Summarising whole document",
    stageGenerating: "Writing answer",
    pageLabel: "Page",
    scoreLabel: "Score",
    deletedOk: "Source removed",
    deleteConfirm: "Remove this source from the knowledge base?",
  },
};
const t = (key) => (I18N.en[key] || key);

const appShell = document.getElementById("app-shell");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const sidebarCollapseBtn = document.getElementById("sidebar-collapse-btn");
const sidebarExpandBtn = document.getElementById("sidebar-expand-btn");
const messagesEl = document.getElementById("messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const sendBtn = document.getElementById("send-btn");
const pdfInput = document.getElementById("pdf-input");
const openPdfBtn = document.getElementById("open-pdf-btn");
const attachPdfBtn = document.getElementById("attach-pdf-btn");
const uploadProgress = document.getElementById("upload-progress");
const uploadProgressLabel = document.getElementById("upload-progress-label");
const uploadProgressPct = document.getElementById("upload-progress-pct");
const uploadProgressFill = document.getElementById("upload-progress-fill");
const openUrlBtn = document.getElementById("open-url-btn");
const composerUrlBtn = document.getElementById("composer-url-btn");
const urlModal = document.getElementById("url-modal");
const closeUrlModal = document.getElementById("close-url-modal");
const cancelUrlModal = document.getElementById("cancel-url-modal");
const urlForm = document.getElementById("url-form");
const urlInput = document.getElementById("url-input");
const urlSubmit = document.getElementById("url-submit");
const sourcesList = document.getElementById("sources-list");
const sourceSearch = document.getElementById("source-search");
const chunkCount = document.getElementById("chunk-count");
const kbIndicator = document.getElementById("kb-indicator");
const resetBtn = document.getElementById("reset-btn");
const themeToggle = document.getElementById("theme-toggle");
const hljsTheme = document.getElementById("hljs-theme");
const dropOverlay = document.getElementById("drop-overlay");
const workspace = document.getElementById("workspace");
const toastContainer = document.getElementById("toast-container");
const offlineBanner = document.getElementById("offline-banner");
const healthRetryBtn = document.getElementById("health-retry-btn");
const statusDot = document.getElementById("status-dot");
const statusText = document.getElementById("status-text");
const sourceDrawer = document.getElementById("source-drawer");
const drawerTitle = document.getElementById("drawer-source-title");
const drawerMeta = document.getElementById("drawer-source-meta");
const drawerSnippet = document.getElementById("drawer-source-snippet");
const closeDrawerBtn = document.getElementById("close-drawer-btn");
const copySnippetBtn = document.getElementById("copy-snippet-btn");

let activeController = null;
let lastQuestion = "";
let allSources = [];
let userScrolledUp = false;
let currentSnippet = "";

/* Apply dictionary text */
document.querySelectorAll("[data-i18n]").forEach((el) => {
  const key = el.getAttribute("data-i18n");
  if (I18N.en[key]) el.textContent = t(key);
});

/* Theme */
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("rag_theme", theme);
  if (hljsTheme) {
    hljsTheme.href =
      theme === "light"
        ? "https://cdn.jsdelivr.net/npm/highlight.js@11.10.0/styles/github.min.css"
        : "https://cdn.jsdelivr.net/npm/highlight.js@11.10.0/styles/github-dark.min.css";
  }
}
applyTheme(localStorage.getItem("rag_theme") || "dark");
themeToggle.addEventListener("click", () => {
  applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
});

/* Sidebar */
const isMobile = () => window.innerWidth <= 860;
sidebarCollapseBtn.addEventListener("click", () => {
  if (isMobile()) appShell.classList.remove("sidebar-open");
  else {
    appShell.classList.add("sidebar-collapsed");
    localStorage.setItem("rag_sidebar_collapsed", "1");
  }
});
sidebarExpandBtn.addEventListener("click", () => {
  if (isMobile()) appShell.classList.add("sidebar-open");
  else {
    appShell.classList.remove("sidebar-collapsed");
    localStorage.setItem("rag_sidebar_collapsed", "0");
  }
});
sidebarBackdrop.addEventListener("click", () => appShell.classList.remove("sidebar-open"));
if (!isMobile() && localStorage.getItem("rag_sidebar_collapsed") === "1") {
  appShell.classList.add("sidebar-collapsed");
}

/* Smart auto-scroll */
messagesEl.addEventListener("scroll", () => {
  const distanceFromBottom = messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight;
  userScrolledUp = distanceFromBottom > 80;
});
function scrollToBottom(force = false) {
  if (force || !userScrolledUp) {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }
}

/* HTML escaping & sanitisation */
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
function sanitizeHtml(rawHtml) {
  const tpl = document.createElement("template");
  tpl.innerHTML = rawHtml;
  const blocked = tpl.content.querySelectorAll("script, iframe, object, embed, style");
  blocked.forEach((n) => n.remove());
  tpl.content.querySelectorAll("*").forEach((el) => {
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      if (name.startsWith("on")) el.removeAttribute(attr.name);
      if ((name === "href" || name === "src") && /^\s*javascript:/i.test(attr.value)) {
        el.removeAttribute(attr.name);
      }
    }
  });
  return tpl.innerHTML;
}
function renderMarkdown(text) {
  if (window.marked && typeof window.marked.parse === "function") {
    return sanitizeHtml(window.marked.parse(text, { breaks: true, gfm: true }));
  }
  return escapeHtml(text).replace(/\n/g, "<br>");
}
function enhanceCodeBlocks(container) {
  container.querySelectorAll("pre").forEach((pre) => {
    if (pre.parentElement && pre.parentElement.classList.contains("code-block")) return;
    const code = pre.querySelector("code");
    const langMatch = code ? code.className.match(/language-([\w-]+)/) : null;
    const lang = langMatch ? langMatch[1] : "code";
    if (code && window.hljs && typeof window.hljs.highlightElement === "function") {
      try { window.hljs.highlightElement(code); } catch (_) {}
    }
    const wrap = document.createElement("div");
    wrap.className = "code-block";
    const hdr = document.createElement("div");
    hdr.className = "code-header";
    hdr.innerHTML = `<span>${escapeHtml(lang)}</span>`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "code-copy-btn";
    btn.textContent = t("copy");
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(code ? code.textContent : pre.textContent);
      btn.textContent = t("copied");
      setTimeout(() => { btn.textContent = t("copy"); }, 1200);
    });
    hdr.appendChild(btn);
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(hdr);
    wrap.appendChild(pre);
  });
}

/* Toasts with optional Retry */
function showToast(message, type = "info", retryFn = null) {
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  const span = document.createElement("span");
  span.textContent = message;
  toast.appendChild(span);
  if (retryFn) {
    const rbtn = document.createElement("button");
    rbtn.type = "button";
    rbtn.className = "toast-retry";
    rbtn.textContent = t("retry");
    rbtn.addEventListener("click", () => { toast.remove(); retryFn(); });
    toast.appendChild(rbtn);
  }
  toastContainer.appendChild(toast);
  setTimeout(() => toast.remove(), retryFn ? 7000 : 3200);
}

/* Live health check */
async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    if (!res.ok) throw new Error("offline");
    offlineBanner.hidden = true;
    statusDot.className = "status-dot online";
    statusText.className = "status-text online";
    statusText.textContent = "Online";
  } catch (_) {
    offlineBanner.hidden = false;
    statusDot.className = "status-dot offline";
    statusText.className = "status-text offline";
    statusText.textContent = "Offline";
  }
}
healthRetryBtn.addEventListener("click", checkHealth);

/* Citation Side Panel */
function openPassageDrawer(detail) {
  currentSnippet = detail.snippet || detail.source || "";
  drawerTitle.textContent = detail.source || "Source";
  const parts = [];
  if (detail.page !== null && detail.page !== undefined) parts.push(`${t("pageLabel")} ${detail.page}`);
  if (detail.score !== undefined) parts.push(`${t("scoreLabel")}: ${detail.score}`);
  drawerMeta.textContent = parts.join(" · ");
  drawerSnippet.textContent = detail.snippet || "No passage preview stored for this source.";
  sourceDrawer.hidden = false;
}
closeDrawerBtn.addEventListener("click", () => { sourceDrawer.hidden = true; });
copySnippetBtn.addEventListener("click", () => {
  navigator.clipboard.writeText(currentSnippet);
  showToast(t("copied"), "ok");
});

/* Assistant footer actions & citation chips */
function buildAssistantFooter(answer, sourceDetails, timings, question) {
  const wrap = document.createElement("div");
  if (sourceDetails && sourceDetails.length) {
    const crow = document.createElement("div");
    crow.className = "citations-row";
    sourceDetails.forEach((d) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "source-pill";
      const pageTxt = d.page != null ? ` p.${d.page}` : "";
      chip.innerHTML = `<span>${escapeHtml(d.source + pageTxt)}</span>`;
      chip.addEventListener("click", () => openPassageDrawer(d));
      crow.appendChild(chip);
    });
    wrap.appendChild(crow);
  }
  const meta = document.createElement("div");
  meta.className = "msg-meta";
  const copyBtn = document.createElement("button");
  copyBtn.type = "button";
  copyBtn.className = "action-btn";
  copyBtn.textContent = t("copy");
  copyBtn.addEventListener("click", () => {
    navigator.clipboard.writeText(answer);
    copyBtn.textContent = t("copied");
    setTimeout(() => { copyBtn.textContent = t("copy"); }, 1200);
  });
  meta.appendChild(copyBtn);

  if (question) {
    const regenBtn = document.createElement("button");
    regenBtn.type = "button";
    regenBtn.className = "action-btn";
    regenBtn.textContent = t("regenerate");
    regenBtn.addEventListener("click", () => sendMessageStream(question));
    meta.appendChild(regenBtn);

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "action-btn";
    editBtn.textContent = t("edit");
    editBtn.addEventListener("click", () => {
      chatInput.value = question;
      chatInput.focus();
      sendBtn.disabled = false;
    });
    meta.appendChild(editBtn);
  }

  if (timings && timings.total_ms) {
    const lat = document.createElement("span");
    lat.className = "latency-pill";
    const sec = (timings.total_ms / 1000).toFixed(1);
    const tps = timings.tokens_per_sec ? ` · ${timings.tokens_per_sec} tok/s` : "";
    lat.textContent = `${sec}s${tps}`;
    meta.appendChild(lat);
  }
  wrap.appendChild(meta);
  return wrap;
}

function hydrateHistory() {
  document.querySelectorAll(".msg-row.assistant").forEach((row) => {
    const raw = row.dataset.raw || "";
    const contentEl = row.querySelector(".msg-content");
    const bodyEl = row.querySelector(".msg-body");
    if (contentEl && raw) {
      contentEl.innerHTML = renderMarkdown(raw);
      enhanceCodeBlocks(contentEl);
      if (bodyEl && !bodyEl.querySelector(".msg-meta")) {
        bodyEl.appendChild(buildAssistantFooter(raw, [], null, ""));
      }
    }
  });
  scrollToBottom(true);
}

function createMessageRow(role, text = "") {
  const welcome = document.getElementById("welcome-screen");
  if (welcome) welcome.remove();
  const row = document.createElement("article");
  row.className = `msg-row ${role}`;
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M12 2L14.8 9.2L22 12L14.8 14.8L12 22L9.2 14.8L2 12L9.2 9.2L12 2Z"/></svg>`;
    row.appendChild(avatar);
  }
  const body = document.createElement("div");
  body.className = "msg-body";
  const contentEl = document.createElement("div");
  contentEl.className = "msg-content";
  contentEl.textContent = text;
  body.appendChild(contentEl);
  row.appendChild(body);
  messagesEl.appendChild(row);
  scrollToBottom(role === "user");
  return { row, body, contentEl };
}

function setLoading(loading) {
  if (loading) {
    sendBtn.classList.add("is-loading");
    sendBtn.setAttribute("aria-label", "Stop generating");
    sendBtn.disabled = false;
    chatInput.disabled = true;
  } else {
    sendBtn.classList.remove("is-loading");
    sendBtn.setAttribute("aria-label", "Send message");
    chatInput.disabled = false;
    sendBtn.disabled = !chatInput.value.trim();
    chatInput.focus();
  }
}

/* SSE Streaming Chat */
async function sendMessageStream(question) {
  if (!question || activeController) return;
  lastQuestion = question;
  userScrolledUp = false;
  createMessageRow("user", question);
  chatInput.value = "";
  chatInput.style.height = "auto";

  const { body, contentEl } = createMessageRow("assistant", "");
  const stagePill = document.createElement("div");
  stagePill.className = "stage-pill";
  const spinner = document.createElement("span");
  spinner.className = "stage-spinner";
  const stageText = document.createElement("span");
  stageText.textContent = t("stageRetrieving");
  const elapsedEl = document.createElement("span");
  elapsedEl.textContent = "0.0s";
  stagePill.append(spinner, stageText, elapsedEl);
  body.insertBefore(stagePill, contentEl);

  const startedAt = performance.now();
  const timer = setInterval(() => {
    elapsedEl.textContent = `${((performance.now() - startedAt) / 1000).toFixed(1)}s`;
  }, 100);

  activeController = new AbortController();
  setLoading(true);
  contentEl.classList.add("streaming-caret");

  let rawAnswer = "";
  let sourceDetails = [];
  let timings = null;
  let renderPending = false;

  const scheduleRender = () => {
    if (renderPending) return;
    renderPending = true;
    requestAnimationFrame(() => {
      renderPending = false;
      contentEl.innerHTML = renderMarkdown(rawAnswer);
      enhanceCodeBlocks(contentEl);
      scrollToBottom(false);
    });
  };

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal: activeController.signal,
    });
    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        const lines = block.split("\n");
        let evtName = "message";
        let dataLine = "";
        for (const line of lines) {
          if (line.startsWith("event:")) evtName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
        }
        if (!dataLine) continue;
        const payload = JSON.parse(dataLine);
        if (evtName === "stage") {
          stageText.textContent = payload.label || payload.stage;
        } else if (evtName === "sources") {
          sourceDetails = payload.source_details || [];
        } else if (evtName === "token") {
          rawAnswer += payload.text || "";
          scheduleRender();
        } else if (evtName === "done") {
          rawAnswer = payload.answer || rawAnswer;
          sourceDetails = payload.source_details || sourceDetails;
          timings = payload.timings || null;
        } else if (evtName === "error") {
          throw new Error(payload.detail || "Streaming error");
        }
      }
    }

    contentEl.innerHTML = renderMarkdown(rawAnswer);
    enhanceCodeBlocks(contentEl);
    body.appendChild(buildAssistantFooter(rawAnswer, sourceDetails, timings, lastQuestion));
  } catch (err) {
    if (err.name === "AbortError") {
      rawAnswer = rawAnswer ? `${rawAnswer}\n\n*${t("stop")}*` : `*${t("stop")}*`;
      contentEl.innerHTML = renderMarkdown(rawAnswer);
      body.appendChild(buildAssistantFooter(rawAnswer, sourceDetails, null, lastQuestion));
    } else {
      contentEl.textContent = `Error: ${err.message}`;
      showToast(err.message, "err", () => sendMessageStream(question));
      checkHealth();
    }
  } finally {
    clearInterval(timer);
    stagePill.remove();
    contentEl.classList.remove("streaming-caret");
    activeController = null;
    setLoading(false);
  }
}

/* Composer events */
chatInput.addEventListener("input", () => {
  chatInput.style.height = "auto";
  chatInput.style.height = `${Math.min(chatInput.scrollHeight, 180)}px`;
  if (!activeController) sendBtn.disabled = !chatInput.value.trim();
});
chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessageStream(chatInput.value.trim());
  }
});
chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  if (activeController) {
    activeController.abort();
    return;
  }
  sendMessageStream(chatInput.value.trim());
});
sendBtn.disabled = true;

document.querySelectorAll(".starter-card").forEach((card) => {
  card.addEventListener("click", () => sendMessageStream(card.dataset.prompt));
});

/* Sources list + per-source delete */
function renderSources(filter = "") {
  const q = filter.trim().toLowerCase();
  const filtered = q ? allSources.filter((s) => s.toLowerCase().includes(q)) : allSources;
  sourcesList.innerHTML = "";
  if (!filtered.length) {
    sourcesList.innerHTML = `<li class="source-empty">${escapeHtml(t("noDocs"))}</li>`;
    return;
  }
  filtered.forEach((src) => {
    const li = document.createElement("li");
    li.className = "source-item";
    li.dataset.source = src;
    const sel = document.createElement("button");
    sel.type = "button";
    sel.className = "source-select-btn";
    sel.title = src;
    sel.innerHTML = `<span class="source-name">${escapeHtml(src)}</span>`;
    sel.addEventListener("click", () => openPassageDrawer({ source: src, snippet: src }));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "source-del-btn";
    del.setAttribute("aria-label", `Delete ${src}`);
    del.textContent = "×";
    del.addEventListener("click", async () => {
      if (!confirm(t("deleteConfirm"))) return;
      try {
        const res = await fetch(`/api/sources/${encodeURIComponent(src)}`, { method: "DELETE" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        showToast(t("deletedOk"), "ok");
        await refreshSources();
      } catch (err) {
        showToast(err.message, "err");
      }
    });
    li.append(sel, del);
    sourcesList.appendChild(li);
  });
}

async function refreshSources() {
  try {
    const res = await fetch("/api/sources");
    if (!res.ok) return;
    const data = await res.json();
    allSources = data.sources || [];
    chunkCount.textContent = `${data.total_chunks} chunks`;
    kbIndicator.textContent = `${allSources.length} source${allSources.length === 1 ? "" : "s"}`;
    renderSources(sourceSearch.value);
  } catch (_) {}
}
sourceSearch.addEventListener("input", () => renderSources(sourceSearch.value));

allSources = Array.from(sourcesList.querySelectorAll(".source-item")).map((li) => li.dataset.source);
sourcesList.querySelectorAll(".source-del-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const src = btn.dataset.source;
    if (!confirm(t("deleteConfirm"))) return;
    const res = await fetch(`/api/sources/${encodeURIComponent(src)}`, { method: "DELETE" });
    if (res.ok) { showToast(t("deletedOk"), "ok"); await refreshSources(); }
  });
});

/* Async PDF Upload with progress polling */
async function uploadPdfAsync(files) {
  const pdfs = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
  if (!pdfs.length) { showToast("Please select PDF files only.", "err"); return; }

  const formData = new FormData();
  pdfs.forEach((f) => formData.append("files", f));
  uploadProgress.hidden = false;
  uploadProgressLabel.textContent = `Uploading ${pdfs.length} PDF(s)...`;
  uploadProgressPct.textContent = "10%";
  uploadProgressFill.style.width = "10%";

  try {
    const res = await fetch("/api/ingest/pdf/async", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    const jobId = data.job_id;
    let done = false;
    while (!done) {
      await new Promise((r) => setTimeout(r, 800));
      const sr = await fetch(`/api/ingest/status/${jobId}`);
      const job = await sr.json();
      const pct = job.files_total ? Math.round((job.files_done / job.files_total) * 100) : 50;
      uploadProgressLabel.textContent = `Indexing (${job.files_done}/${job.files_total})...`;
      uploadProgressPct.textContent = `${pct}%`;
      uploadProgressFill.style.width = `${Math.max(15, pct)}%`;
      if (job.status === "done") {
        done = true;
        showToast(`Indexed ${job.files_done} PDF(s) (${job.chunks_added} chunks)`, "ok");
        await refreshSources();
      } else if (job.status === "error") {
        throw new Error(job.error || "Ingestion failed");
      }
    }
  } catch (err) {
    showToast(err.message, "err", () => uploadPdfAsync(pdfs));
  } finally {
    setTimeout(() => { uploadProgress.hidden = true; }, 1200);
    pdfInput.value = "";
  }
}

openPdfBtn.addEventListener("click", () => pdfInput.click());
attachPdfBtn.addEventListener("click", () => pdfInput.click());
pdfInput.addEventListener("change", () => { if (pdfInput.files.length) uploadPdfAsync(pdfInput.files); });

let dragDepth = 0;
workspace.addEventListener("dragenter", (e) => {
  if (!e.dataTransfer || !Array.from(e.dataTransfer.types).includes("Files")) return;
  e.preventDefault(); dragDepth += 1; dropOverlay.classList.add("active");
});
workspace.addEventListener("dragover", (e) => { if (e.dataTransfer) e.preventDefault(); });
workspace.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) dropOverlay.classList.remove("active");
});
workspace.addEventListener("drop", (e) => {
  e.preventDefault(); dragDepth = 0; dropOverlay.classList.remove("active");
  if (e.dataTransfer && e.dataTransfer.files.length) uploadPdfAsync(e.dataTransfer.files);
});

/* URL modal */
openUrlBtn.addEventListener("click", () => { urlModal.hidden = false; urlInput.focus(); });
composerUrlBtn.addEventListener("click", () => { urlModal.hidden = false; urlInput.focus(); });
closeUrlModal.addEventListener("click", () => { urlModal.hidden = true; });
cancelUrlModal.addEventListener("click", () => { urlModal.hidden = true; });
urlForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const urls = urlInput.value.split("\n").map((u) => u.trim()).filter(Boolean);
  if (!urls.length) return;
  urlSubmit.disabled = true;
  try {
    const res = await fetch("/api/ingest/urls", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ urls }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to index URLs");
    showToast(`Indexed ${urls.length} URL(s)`, "ok");
    urlInput.value = "";
    urlModal.hidden = true;
    await refreshSources();
  } catch (err) {
    showToast(err.message, "err");
  } finally {
    urlSubmit.disabled = false;
  }
});

/* Reset */
resetBtn.addEventListener("click", async () => {
  if (activeController) activeController.abort();
  const res = await fetch("/api/reset", { method: "POST" });
  if (res.ok) location.reload();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { urlModal.hidden = true; sourceDrawer.hidden = true; }
});

hydrateHistory();
