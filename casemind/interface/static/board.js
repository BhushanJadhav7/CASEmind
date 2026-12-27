/* CaseMind Case Board — fetches GET /api/cases/{id}/board and renders typed records only */

const I18N = {
  en: {
    newCase: "New Case",
    casesLabel: "Cases",
    noCasesYet: "No cases yet.",
    openChat: "← Chat Workspace",
    offlineBanner: "Local model or API is offline. Start Ollama and the API server to refresh case data.",
    selectOrCreateCase: "Case Board",
    staleAnalysis: "Analysis stale — rerun recommended",
    vaultStatus: "Local model, no external AI calls",
    simpleMode: "Simple",
    techMode: "Technical",
    emptyTitle: "No case selected",
    emptyBody: "Create a case to review stages, ingredient checklists, missing items, and four-voice findings.",
    nextBestStep: "Next Best Step",
    attachLog: "Attach Log",
    markUnavailable: "Mark Unavailable",
    markUnavailableHint: "This item will be saved as an explicit gap on the case and recorded in the audit log.",
    itemLabel: "Item or log name",
    reasonLabel: "Reason",
    cancel: "Cancel",
    saveGap: "Save Gap",
    createCase: "Create Case",
    caseTitleLabel: "Case title",
    ingredientsHeading: "Ingredient Checklist",
    gapsHeading: "What Is Missing",
    findingsHeading: "Structured Finding",
    viewOfficialSource: "Official source",
    officialSource: "Official Source",
    noSourceSelected: "No stored source linked",
    noSourceHint: "Only text stored in the local legal library is shown here. Model-generated text is never placed in this panel.",
    verifyIntegrity: "Verify Integrity",
    voice_allegation: "Allegation",
    voice_observation: "Observation",
    voice_ai: "AI Interpretation",
    voice_legal: "Legal Explanation",
    noIngredients: "No legal ingredient checklist items recorded yet.",
    noGaps: "No open gaps recorded.",
    noFindings: "No typed findings recorded yet.",
    retrievedAt: "Retrieved",
    officialUrl: "Source URL",
    integrityOk: "Integrity check passed for all registered items.",
    integrityEmpty: "No registered evidence items to verify.",
    integrityMismatch: "Integrity mismatch detected — inspect audit log.",
    gapSaved: "Unavailable item saved as a case gap.",
    attachHint: "Upload evidence logs via the Chat Workspace or API evidence registration.",
  },
  hi: {
    newCase: "नया केस",
    casesLabel: "केस",
    noCasesYet: "अभी कोई केस नहीं है।",
    openChat: "← चैट कार्यस्थल",
    offlineBanner: "स्थानीय मॉडल या API ऑफ़लाइन है।",
    selectOrCreateCase: "केस बोर्ड",
    staleAnalysis: "विश्लेषण पुराना है — पुनः चलाएं",
    vaultStatus: "स्थानीय मॉडल, कोई बाहरी AI कॉल नहीं",
    simpleMode: "सरल",
    techMode: "तकनीकी",
    emptyTitle: "कोई केस चयनित नहीं",
    emptyBody: "चरण, चेकलिस्ट और निष्कर्ष देखने के लिए नया केस बनाएं।",
    nextBestStep: "अगला सर्वोत्तम कदम",
    attachLog: "लॉग जोड़ें",
    markUnavailable: "अनुपलब्ध चिह्नित करें",
    markUnavailableHint: "यह आइटम केस में कमी (gap) के रूप में सहेजा जाएगा।",
    itemLabel: "आइटम या लॉग का नाम",
    reasonLabel: "कारण",
    cancel: "रद्द करें",
    saveGap: "कमी सहेजें",
    createCase: "केस बनाएं",
    caseTitleLabel: "केस का शीर्षक",
    ingredientsHeading: "तत्व चेकलिस्ट",
    gapsHeading: "क्या कमी है",
    findingsHeading: "संरचित निष्कर्ष",
    viewOfficialSource: "आधिकारिक स्रोत",
    officialSource: "आधिकारिक स्रोत",
    noSourceSelected: "कोई संग्रहित स्रोत नहीं",
    noSourceHint: "यहाँ केवल स्थानीय कानूनी लाइब्रेरी में सहेजा गया आधिकारिक पाठ दिखाया जाता है।",
    verifyIntegrity: "अखंडता जांचें",
    voice_allegation: "आरोप",
    voice_observation: "अवलोकन",
    voice_ai: "AI व्याख्या",
    voice_legal: "कानूनी व्याख्या",
    noIngredients: "अभी कोई तत्व दर्ज नहीं है।",
    noGaps: "कोई खुली कमी दर्ज नहीं है।",
    noFindings: "अभी कोई निष्कर्ष दर्ज नहीं है।",
    retrievedAt: "प्राप्ति तिथि",
    officialUrl: "स्रोत URL",
    integrityOk: "सभी पंजीकृत साक्ष्यों की अखंडता जांच सफल।",
    integrityEmpty: "जांच के लिए कोई पंजीकृत साक्ष्य नहीं है।",
    integrityMismatch: "अखंडता मिलान विफल — ऑडिट लॉग देखें।",
    gapSaved: "अनुपलब्ध आइटम केस में दर्ज किया गया।",
    attachHint: "साक्ष्य लॉग चैट कार्यस्थल या पंजीकरण API से जोड़ें।",
  },
};

const VOICE_ICONS = {
  allegation: "!",
  observation: "◉",
  ai: "✦",
  legal: "§",
};

let currentLang = localStorage.getItem("cb_lang") || "en";
const t = (k) => (I18N[currentLang] && I18N[currentLang][k]) || I18N.en[k] || k;

const shell = document.getElementById("cb-shell");
const backdrop = document.getElementById("cb-backdrop");
const caseId = document.body.dataset.selectedCase || "";
const emptyState = document.getElementById("cb-empty-state");
const skeleton = document.getElementById("cb-skeleton");
const boardContent = document.getElementById("cb-board-content");
const modeToggle = document.getElementById("cb-mode-toggle");
const langToggle = document.getElementById("cb-lang-toggle");
const unavailModal = document.getElementById("cb-unavail-modal");
const newCaseModal = document.getElementById("cb-new-case-modal");
const toastsEl = document.getElementById("cb-toasts");

function toast(msg, kind = "info") {
  const el = document.createElement("div");
  el.className = `cb-toast ${kind}`;
  el.textContent = msg;
  toastsEl.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function applyLang(lang) {
  currentLang = lang;
  localStorage.setItem("cb_lang", lang);
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const k = el.getAttribute("data-i18n");
    if (I18N.en[k]) el.textContent = t(k);
  });
  const isSimple = document.documentElement.getAttribute("data-mode") !== "technical";
  modeToggle.textContent = isSimple ? t("simpleMode") : t("techMode");
}

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function renderSourcePanel(source) {
  const titleEl = document.getElementById("cb-src-title");
  const bodyEl = document.getElementById("cb-source-body");
  const chipBtn = document.getElementById("cb-open-source-chip");
  if (!source) {
    titleEl.textContent = t("noSourceSelected");
    bodyEl.innerHTML = "";
    const p = document.createElement("p");
    p.className = "cb-muted";
    p.textContent = t("noSourceHint");
    bodyEl.appendChild(p);
    chipBtn.hidden = true;
    return;
  }
  chipBtn.hidden = false;
  titleEl.textContent = `${source.act} — Section ${source.section}`;
  bodyEl.innerHTML = "";

  const meta = document.createElement("div");
  meta.className = "cb-source-meta";
  if (source.retrieved_at) {
    const r = document.createElement("div");
    r.textContent = `${t("retrievedAt")}: ${source.retrieved_at}`;
    meta.appendChild(r);
  }
  if (source.url) {
    const a = document.createElement("a");
    a.href = source.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = source.url;
    meta.appendChild(a);
  }
  if (source.doc_hash) {
    const h = document.createElement("div");
    h.className = "cb-mono cb-tech-only";
    h.textContent = `SHA-256: ${source.doc_hash.slice(0, 16)}…`;
    meta.appendChild(h);
  }
  bodyEl.appendChild(meta);

  const quote = document.createElement("blockquote");
  quote.className = "cb-source-quote";
  quote.textContent = source.text;
  bodyEl.appendChild(quote);

  if (source.caveat) {
    const cav = document.createElement("p");
    cav.className = "cb-source-caveat";
    cav.textContent = source.caveat;
    bodyEl.appendChild(cav);
  }
}

function renderBoard(board) {
  document.getElementById("cb-case-id").textContent = board.case_id;
  document.getElementById("cb-case-title").textContent = board.title;
  document.getElementById("cb-review-status").textContent = board.review_status.replace("_", " ");
  document.getElementById("cb-model-name").textContent = board.model_name;
  document.getElementById("cb-vault-status").textContent = board.vault_status;
  document.getElementById("cb-stale-badge").hidden = !(board.stale_stages && board.stale_stages.length);

  // Stepper
  const stepperEl = document.getElementById("cb-stepper");
  stepperEl.innerHTML = "";
  const stages = board.stages || [];
  const curIdx = stages.indexOf(board.stage);
  const staleSet = new Set(board.stale_stages || []);
  stages.forEach((st, idx) => {
    const li = document.createElement("li");
    li.className = "cb-step";
    if (staleSet.has(st)) li.classList.add("stale");
    else if (idx < curIdx) li.classList.add("done");
    else if (idx === curIdx) li.classList.add("active");
    li.textContent = st.replace(/_/g, " ");
    stepperEl.appendChild(li);
  });

  // Next Best Step
  document.getElementById("cb-next-step-title").textContent = board.next_step.title;
  document.getElementById("cb-next-step-reason").textContent = board.next_step.reason;

  // Ingredients
  const ingList = document.getElementById("cb-ingredients-list");
  ingList.innerHTML = "";
  document.getElementById("cb-ingredients-count").textContent = String((board.ingredients || []).length);
  if (!board.ingredients || !board.ingredients.length) {
    const li = document.createElement("li");
    li.className = "cb-muted";
    li.textContent = t("noIngredients");
    ingList.appendChild(li);
  } else {
    board.ingredients.forEach((item) => {
      const li = document.createElement("li");
      li.className = "cb-list-item";
      const left = document.createElement("div");
      const title = document.createElement("div");
      title.className = "cb-item-title";
      title.textContent = item.name;
      left.appendChild(title);
      if (item.linked && item.linked.length) {
        const sub = document.createElement("div");
        sub.className = "cb-item-sub cb-mono";
        sub.textContent = item.linked.join(", ");
        left.appendChild(sub);
      }
      const badge = document.createElement("span");
      badge.className = `cb-ing-badge ${item.status}`;
      badge.textContent = item.status;
      li.append(left, badge);
      ingList.appendChild(li);
    });
  }

  // Gaps
  const gapList = document.getElementById("cb-gaps-list");
  gapList.innerHTML = "";
  document.getElementById("cb-gaps-count").textContent = String((board.gaps || []).length);
  if (!board.gaps || !board.gaps.length) {
    const li = document.createElement("li");
    li.className = "cb-muted";
    li.textContent = t("noGaps");
    gapList.appendChild(li);
  } else {
    board.gaps.forEach((g) => {
      const li = document.createElement("li");
      li.className = "cb-list-item";
      const box = document.createElement("div");
      const title = document.createElement("div");
      title.className = "cb-item-title";
      title.textContent = `#${g.rank} ${g.title}`;
      const why = document.createElement("div");
      why.className = "cb-item-sub";
      why.textContent = g.why;
      box.append(title, why);
      li.appendChild(box);
      gapList.appendChild(li);
    });
  }

  // Findings (four separated voices)
  document.getElementById("cb-result-status").textContent = board.result_status;
  document.getElementById("cb-limitations").textContent = board.limitations;
  const fList = document.getElementById("cb-findings-list");
  fList.innerHTML = "";
  if (!board.findings || !board.findings.length) {
    const li = document.createElement("li");
    li.className = "cb-muted";
    li.textContent = t("noFindings");
    fList.appendChild(li);
  } else {
    board.findings.forEach((f) => {
      const li = document.createElement("li");
      li.className = "cb-finding-row";
      const chip = document.createElement("span");
      chip.className = `cb-voice-chip ${f.voice}`;
      chip.textContent = `${VOICE_ICONS[f.voice] || "•"} ${t("voice_" + f.voice)}`;
      const txt = document.createElement("div");
      txt.className = "cb-finding-text";
      txt.textContent = f.text;
      const ref = document.createElement("div");
      ref.className = "cb-finding-ref cb-tech-only";
      ref.textContent = f.tool_version ? `${f.ref} · v${f.tool_version}` : f.ref;
      li.append(chip, txt, ref);
      fList.appendChild(li);
    });
  }

  // Footer
  if (board.footer) {
    document.getElementById("cb-storage-size").textContent = formatBytes(board.footer.storage_bytes);
    document.getElementById("cb-encryption-state").textContent = board.footer.encryption_state;
    document.getElementById("cb-evidence-count").textContent = `${board.footer.evidence_count} evidence item(s)`;
  }

  renderSourcePanel(board.source);
}

async function loadBoard() {
  if (!caseId) {
    emptyState.hidden = false;
    skeleton.hidden = true;
    boardContent.hidden = true;
    return;
  }
  emptyState.hidden = true;
  boardContent.hidden = true;
  skeleton.hidden = false;
  try {
    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/board`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderBoard(data);
    boardContent.hidden = false;
  } catch (err) {
    toast(err.message, "err");
    emptyState.hidden = false;
  } finally {
    skeleton.hidden = true;
  }
}

/* Controls */
modeToggle.addEventListener("click", () => {
  const isSimple = document.documentElement.getAttribute("data-mode") !== "technical";
  document.documentElement.setAttribute("data-mode", isSimple ? "technical" : "simple");
  modeToggle.setAttribute("aria-pressed", String(!isSimple));
  modeToggle.textContent = isSimple ? t("techMode") : t("simpleMode");
});
langToggle.addEventListener("click", () => {
  applyLang(currentLang === "en" ? "hi" : "en");
  loadBoard();
});

document.getElementById("cb-source-toggle").addEventListener("click", () => shell.classList.add("source-open"));
document.getElementById("cb-open-source-chip").addEventListener("click", () => shell.classList.add("source-open"));
document.getElementById("cb-close-source-btn").addEventListener("click", () => shell.classList.remove("source-open"));
document.getElementById("cb-sidebar-toggle").addEventListener("click", () => shell.classList.add("sidebar-open"));
backdrop.addEventListener("click", () => {
  shell.classList.remove("source-open");
  shell.classList.remove("sidebar-open");
});

document.getElementById("cb-attach-log-btn").addEventListener("click", () => toast(t("attachHint"), "info"));
document.getElementById("cb-mark-unavailable-btn").addEventListener("click", () => {
  unavailModal.hidden = false;
  document.getElementById("cb-unavail-item").focus();
});
document.getElementById("cb-unavail-cancel").addEventListener("click", () => { unavailModal.hidden = true; });
document.getElementById("cb-unavail-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const item_label = document.getElementById("cb-unavail-item").value.trim();
  const reason = document.getElementById("cb-unavail-reason").value.trim() || "Marked unavailable by user.";
  if (!item_label || !caseId) return;
  try {
    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/actions/mark-unavailable`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_label, reason }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    unavailModal.hidden = true;
    document.getElementById("cb-unavail-item").value = "";
    document.getElementById("cb-unavail-reason").value = "";
    toast(t("gapSaved"), "ok");
    await loadBoard();
  } catch (err) {
    toast(err.message, "err");
  }
});

document.getElementById("cb-verify-integrity-btn").addEventListener("click", async () => {
  if (!caseId) return;
  try {
    const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/actions/verify-integrity`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    if (data.checked === 0) toast(t("integrityEmpty"), "info");
    else if (data.all_ok) toast(t("integrityOk"), "ok");
    else toast(t("integrityMismatch"), "err");
  } catch (err) {
    toast(err.message, "err");
  }
});

/* New Case Modal */
const openNewCase = () => { newCaseModal.hidden = false; document.getElementById("cb-new-case-input").focus(); };
document.getElementById("cb-new-case-btn").addEventListener("click", openNewCase);
document.getElementById("cb-empty-new-case-btn").addEventListener("click", openNewCase);
document.getElementById("cb-new-case-cancel").addEventListener("click", () => { newCaseModal.hidden = true; });
document.getElementById("cb-new-case-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = document.getElementById("cb-new-case-input").value.trim();
  if (!title) return;
  try {
    const res = await fetch("/api/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    window.location.href = `/cases/${encodeURIComponent(data.case_id)}/board`;
  } catch (err) {
    toast(err.message, "err");
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    unavailModal.hidden = true;
    newCaseModal.hidden = true;
    shell.classList.remove("source-open");
    shell.classList.remove("sidebar-open");
  }
});

applyLang(currentLang);
loadBoard();
