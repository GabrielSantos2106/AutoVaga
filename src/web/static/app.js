/**
 * AutoVaga Dashboard — Cliente Frontend (Vanilla JS, Zero Dependências)
 * Otimizado para 60 FPS: DOM diffing leve (sem rewrites redundantes),
 * polling pausado em abas ocultas (`visibilitychange`), i18n PT/EN instantâneo
 * e segurança (escapeHtml, validação de URL http(s) e anti-CSRF `X-AutoVaga-Client: web`).
 */

const POLL_INTERVAL_MS = 15000;
const LANG_STORAGE_KEY = "autovaga_lang";

const I18N = {
  pt: {
    "page.title": "AutoVaga — Console Operacional",
    "demo.desc":
      "Demonstração interativa com dados simulados — clique em <strong>Rodar Ciclo</strong>, <strong>Extrair Vagas</strong> ou navegue pelas abas.",
    "demo.github": "GitHub · Rodar Localmente ↗",
    "status.loading": "Carregando...",
    "status.checking": "Verificando...",
    "status.active": "Ativo",
    "status.paused": "Pausado",
    "status.setup": "Configurar",
    "btn.runCycle": "Rodar Ciclo",
    "btn.runCycleTitle": "Verificar caixa de entrada imediatamente",
    "btn.extractJobs": "Extrair Vagas",
    "btn.extractJobsTitle": "Extrair links diretos dos alertas sinalizados",
    "btn.startBot": "Iniciar Bot",
    "btn.pauseBot": "Pausar Bot",
    "tab.overview": "Visão Geral",
    "tab.jobs": "Vagas Extraídas",
    "tab.emails": "Histórico de E-mails",
    "tab.apply": "Candidatura Direta",
    "tab.logs": "Logs ao Vivo",
    "tab.settings": "Configurações",
    "onboarding.title": "Configuração inicial pendente neste computador",
    "onboarding.desc": "Complete as credenciais e o envio do currículo PDF para ativar o envio automático.",
    "onboarding.missing": "Falta configurar: {items}.",
    "onboarding.cta": "Configurar Agora",
    "kpi.processed": "E-mails Processados",
    "kpi.sent": "Currículos Enviados",
    "kpi.applied": "Aplicações Feitas",
    "kpi.flagged": "Alertas Sinalizados",
    "kpi.flaggedHint": "Aguardando triagem",
    "kpi.pendingJobs": "Vagas Pendentes",
    "kpi.pendingJobsHint": "Links prontos na fila",
    "kpi.errors": "Erros de Ciclo",
    "kpi.errorsHint": "Falhas registradas",
    "kpi.dryRun": "Simulação Segura",
    "kpi.dryRunHint": "Teste filtros sem disparar e-mail nem gravar no banco.",
    "telemetry.title": "Telemetria do Motor",
    "telemetry.interval": "Intervalo automático",
    "telemetry.lastCheck": "Última verificação",
    "telemetry.nextCheck": "Próxima verificação",
    "telemetry.resume": "Currículo PDF",
    "telemetry.label": "Label no Gmail",
    "telemetry.notUploaded": "Não enviado",
    "recent.title": "Atividade Recente (Relevantes)",
    "recent.viewHistory": "Ver histórico →",
    "recent.empty": "Nenhuma atividade relevante registrada ainda.",
    "recent.rowTitle": "Clique para ver no Histórico de E-mails",
    "logs.recentTitle": "Logs Recentes",
    "logs.openTerminal": "Abrir terminal →",
    "logs.loading": "Carregando logs...",
    "logs.empty": "Nenhum log gravado ainda.",
    "logs.readError": "Erro ao ler logs: {msg}",
    "logs.allLevels": "Todos os níveis",
    "logs.autoRefresh": "Auto-atualizar (15s)",
    "logs.refreshBtn": "Atualizar Logs",
    "jobs.searchPlaceholder": "Buscar por cargo, empresa ou assunto...",
    "jobs.filterPending": "Pendentes",
    "jobs.filterApplied": "Aplicadas",
    "jobs.filterDiscarded": "Descartadas",
    "jobs.filterAll": "Todas",
    "jobs.allPlatforms": "Todas plataformas",
    "jobs.extractBtn": "Extrair Novos Links via IMAP",
    "jobs.loading": "Carregando vagas extraídas...",
    "jobs.emptyTitle": "Nenhuma vaga encontrada com os filtros atuais.",
    "jobs.emptyHint":
      "Clique em <strong>\"Extrair Novos Links via IMAP\"</strong> para puxar links diretos dos alertas sinalizados.",
    "jobs.origin": "Origem",
    "jobs.defaultOrigin": "Alerta de vaga",
    "jobs.openBtn": "Abrir Vaga ↗",
    "jobs.appliedBtn": "Aplicado",
    "jobs.discardBtn": "Descartar",
    "emails.searchPlaceholder": "Filtrar remetente ou assunto...",
    "emails.filterRelevant": "Relevantes (sem ignorados)",
    "emails.filterFlagged": "Sinalizados (Alertas)",
    "emails.filterSent": "Currículos Enviados",
    "emails.filterApplied": "Aplicados",
    "emails.filterDiscarded": "Descartados",
    "emails.filterError": "Erros",
    "emails.filterIgnored": "Ignorados",
    "emails.filterAll": "Todos",
    "emails.refreshBtn": "Atualizar Lista",
    "emails.colStatus": "Status",
    "emails.colSubject": "Assunto & Remetente",
    "emails.colDate": "Data",
    "emails.colActions": "Ações",
    "emails.loading": "Carregando histórico...",
    "emails.empty": "Nenhum e-mail encontrado nesse filtro.",
    "emails.linksCount": "{count} link(s)",
    "apply.title": "Enviar Currículo Direto por E-mail",
    "apply.subtitle":
      "Dispara seu currículo em PDF via Gmail SMTP autenticado e grava automaticamente no histórico SQLite (com trava anti-duplicidade).",
    "apply.toLabel": "E-mail do Recrutador / RH *",
    "apply.toPlaceholder": "rh@empresa.com.br",
    "apply.subjectLabel": "Assunto *",
    "apply.subjectPlaceholder": "Candidatura — Analista / Suporte de TI",
    "apply.bodyLabel": "Mensagem (opcional — vazio usa o texto padrão)",
    "apply.bodyPlaceholder": "Olá! Encaminho em anexo meu currículo atualizado...",
    "apply.attachment": "Anexo: {resume}",
    "apply.submitBtn": "Enviar Currículo com PDF",
    "settings.resumeTitle": "Currículo em PDF",
    "settings.resumeDesc":
      "Arquivo anexado automaticamente nas respostas e envios diretos (fica salvo apenas neste computador).",
    "settings.dropzoneTitle": "Clique aqui ou arraste seu arquivo .PDF",
    "settings.dropzoneMeta": "Tamanho máximo: 15 MB · Validação binária %PDF-",
    "settings.resumeValid": "PDF Válido Pronto",
    "settings.resumeMissing": "Currículo Ausente",
    "settings.resumeUpdated": "{filename} • {size} KB • Atualizado em {date}",
    "settings.resumeEmptyMeta": "Nenhum PDF válido encontrado em assets/. Envie seu currículo aqui.",
    "settings.accountTitle": "Conta Gmail & Preferências do Bot",
    "settings.accountDesc":
      "A Senha de App é criptografada no <strong>Cofre do Sistema Operacional (keyring)</strong> e nunca é gravada no <code>.env</code>.",
    "settings.testAuthBtn": "Testar Conexão Gmail",
    "settings.emailLabel": "E-mail Gmail",
    "settings.emailPlaceholder": "seuemail@gmail.com",
    "settings.passwordLabel": "Senha de App (16 letras)",
    "settings.passwordPlaceholder": "Deixe vazio para manter a senha atual no cofre",
    "settings.pwdSaved": "Salva com segurança no Cofre do SO",
    "settings.pwdMissing": "Não configurada",
    "settings.senderNameLabel": "Nome de Exibição (Remetente)",
    "settings.senderNamePlaceholder": "Seu Nome Completo",
    "settings.intervalLabel": "Intervalo (min)",
    "settings.maxResultsLabel": "Máx. e-mails/ciclo",
    "settings.flagLabel": "Label Gmail (Vagas Manuais)",
    "settings.prefixLabel": "Prefixo de Resposta",
    "settings.kwPosLabel": "Palavras-chave Positivas (separadas por vírgula)",
    "settings.kwNegLabel": "Palavras-chave Negativas / Bloqueio (separadas por vírgula)",
    "settings.replyBodyLabel": "Texto Padrão da Resposta Automática",
    "settings.saveBtn": "Salvar Configurações",
    "common.loadingRecords": "Carregando registros...",
    "common.errorPrefix": "Erro: {msg}",
    "toast.jobStatus": "Vaga marcada como {status}.",
    "toast.emailStatus": "Status atualizado para {status}.",
    "toast.extractDone": "Extração concluída: {found} link(s) encontrado(s), {saved} novo(s) na fila.",
    "toast.extractBatchStart": "Conectando via IMAP (BODY.PEEK) para extrair vagas sinalizadas...",
    "toast.extractBatchDone": "Lote finalizado: {emails} e-mail(s) lido(s), {saved} nova(s) vaga(s) salva(s).",
    "toast.settingsLoadErr": "Erro ao carregar configurações: {msg}",
    "toast.pdfOnly": "Selecione apenas arquivos no formato .PDF.",
    "toast.pdfSaved": "Currículo PDF salvo e validado com sucesso!",
    "toast.botPaused": "Agendador pausado.",
    "toast.botStarted": "Agendador iniciado!",
    "toast.dryRunStart": "Executando simulação (Dry-Run)...",
    "toast.cycleStart": "Verificando caixa de entrada...",
    "toast.cycleDone": "{prefix}Ciclo concluído: enviados={sent}, sinalizados={flagged}, erros={errors}.",
    "toast.directSent": "Currículo enviado para {to}!",
    "toast.authOk": "Conexão validada!",
    "toast.settingsSavedPwd": "Configurações salvas e Senha de App gravada no cofre do sistema!",
    "toast.settingsSaved": "Configurações salvas com sucesso!",
    "badge.PENDENTE": "PENDENTE",
    "badge.APLICADO": "APLICADO",
    "badge.DESCARTADO": "DESCARTADO",
    "badge.SINALIZADO": "SINALIZADO",
    "badge.ENVIADO": "ENVIADO",
    "badge.IGNORADO": "IGNORADO",
    "badge.ERRO": "ERRO",
    "footer.prefix": "Criado por",
  },
  en: {
    "page.title": "AutoVaga — Operational Console",
    "demo.desc":
      "Interactive demo with simulated data — click <strong>Run Cycle</strong>, <strong>Extract Jobs</strong>, or browse the tabs.",
    "demo.github": "GitHub · Run Locally ↗",
    "status.loading": "Loading...",
    "status.checking": "Checking...",
    "status.active": "Active",
    "status.paused": "Paused",
    "status.setup": "Setup",
    "btn.runCycle": "Run Cycle",
    "btn.runCycleTitle": "Check inbox immediately",
    "btn.extractJobs": "Extract Jobs",
    "btn.extractJobsTitle": "Extract direct job links from flagged alerts",
    "btn.startBot": "Start Bot",
    "btn.pauseBot": "Pause Bot",
    "tab.overview": "Overview",
    "tab.jobs": "Extracted Jobs",
    "tab.emails": "Email History",
    "tab.apply": "Direct Apply",
    "tab.logs": "Live Logs",
    "tab.settings": "Settings",
    "onboarding.title": "Initial setup pending on this computer",
    "onboarding.desc": "Complete your credentials and PDF resume upload to enable automated sending.",
    "onboarding.missing": "Missing setup: {items}.",
    "onboarding.cta": "Configure Now",
    "kpi.processed": "Processed Emails",
    "kpi.sent": "Resumes Sent",
    "kpi.applied": "Applications Done",
    "kpi.flagged": "Flagged Alerts",
    "kpi.flaggedHint": "Awaiting triage",
    "kpi.pendingJobs": "Pending Jobs",
    "kpi.pendingJobsHint": "Direct links queued",
    "kpi.errors": "Cycle Errors",
    "kpi.errorsHint": "Recorded failures",
    "kpi.dryRun": "Safe Simulation",
    "kpi.dryRunHint": "Test filters without sending emails or writing to DB.",
    "telemetry.title": "Engine Telemetry",
    "telemetry.interval": "Auto interval",
    "telemetry.lastCheck": "Last check",
    "telemetry.nextCheck": "Next check",
    "telemetry.resume": "Resume PDF",
    "telemetry.label": "Gmail Label",
    "telemetry.notUploaded": "Not uploaded",
    "recent.title": "Recent Activity (Relevant)",
    "recent.viewHistory": "View history →",
    "recent.empty": "No relevant activity recorded yet.",
    "recent.rowTitle": "Click to view in Email History",
    "logs.recentTitle": "Recent Logs",
    "logs.openTerminal": "Open terminal →",
    "logs.loading": "Loading logs...",
    "logs.empty": "No logs recorded yet.",
    "logs.readError": "Failed to read logs: {msg}",
    "logs.allLevels": "All levels",
    "logs.autoRefresh": "Auto-refresh (15s)",
    "logs.refreshBtn": "Refresh Logs",
    "jobs.searchPlaceholder": "Search by role, company, or subject...",
    "jobs.filterPending": "Pending",
    "jobs.filterApplied": "Applied",
    "jobs.filterDiscarded": "Discarded",
    "jobs.filterAll": "All",
    "jobs.allPlatforms": "All platforms",
    "jobs.extractBtn": "Extract New Links via IMAP",
    "jobs.loading": "Loading extracted jobs...",
    "jobs.emptyTitle": "No jobs found matching the current filters.",
    "jobs.emptyHint":
      "Click <strong>\"Extract New Links via IMAP\"</strong> to pull direct links from flagged alerts.",
    "jobs.origin": "Source",
    "jobs.defaultOrigin": "Job alert",
    "jobs.openBtn": "Open Job ↗",
    "jobs.appliedBtn": "Applied",
    "jobs.discardBtn": "Discard",
    "emails.searchPlaceholder": "Filter sender or subject...",
    "emails.filterRelevant": "Relevant (no ignored)",
    "emails.filterFlagged": "Flagged (Alerts)",
    "emails.filterSent": "Resumes Sent",
    "emails.filterApplied": "Applied",
    "emails.filterDiscarded": "Discarded",
    "emails.filterError": "Errors",
    "emails.filterIgnored": "Ignored",
    "emails.filterAll": "All",
    "emails.refreshBtn": "Refresh List",
    "emails.colStatus": "Status",
    "emails.colSubject": "Subject & Sender",
    "emails.colDate": "Date",
    "emails.colActions": "Actions",
    "emails.loading": "Loading history...",
    "emails.empty": "No emails found for this filter.",
    "emails.linksCount": "{count} link(s)",
    "apply.title": "Send Resume Directly by Email",
    "apply.subtitle":
      "Sends your PDF resume via authenticated Gmail SMTP and logs it automatically in SQLite (with idempotency lock).",
    "apply.toLabel": "Recruiter / HR Email *",
    "apply.toPlaceholder": "hr@company.com",
    "apply.subjectLabel": "Subject *",
    "apply.subjectPlaceholder": "Application — IT Support / Software Engineer",
    "apply.bodyLabel": "Message (optional — leave empty for default template)",
    "apply.bodyPlaceholder": "Hello! Please find my updated resume attached...",
    "apply.attachment": "Attachment: {resume}",
    "apply.submitBtn": "Send Resume with PDF",
    "settings.resumeTitle": "Resume PDF",
    "settings.resumeDesc":
      "File attached automatically to replies and direct sends (stored locally on this machine only).",
    "settings.dropzoneTitle": "Click here or drag your .PDF file",
    "settings.dropzoneMeta": "Max size: 15 MB · Binary %PDF- validation",
    "settings.resumeValid": "Valid PDF Ready",
    "settings.resumeMissing": "Resume Missing",
    "settings.resumeUpdated": "{filename} • {size} KB • Updated at {date}",
    "settings.resumeEmptyMeta": "No valid PDF found in assets/. Upload your resume here.",
    "settings.accountTitle": "Gmail Account & Bot Preferences",
    "settings.accountDesc":
      "The App Password is encrypted in the <strong>OS Credential Vault (keyring)</strong> and is never written to <code>.env</code>.",
    "settings.testAuthBtn": "Test Gmail Connection",
    "settings.emailLabel": "Gmail Address",
    "settings.emailPlaceholder": "youremail@gmail.com",
    "settings.passwordLabel": "App Password (16 letters)",
    "settings.passwordPlaceholder": "Leave empty to keep the current password in vault",
    "settings.pwdSaved": "Safely stored in OS Keyring",
    "settings.pwdMissing": "Not configured",
    "settings.senderNameLabel": "Display Name (Sender)",
    "settings.senderNamePlaceholder": "Your Full Name",
    "settings.intervalLabel": "Interval (min)",
    "settings.maxResultsLabel": "Max emails/cycle",
    "settings.flagLabel": "Gmail Label (Manual Jobs)",
    "settings.prefixLabel": "Reply Prefix",
    "settings.kwPosLabel": "Positive Keywords (comma-separated)",
    "settings.kwNegLabel": "Negative / Block Keywords (comma-separated)",
    "settings.replyBodyLabel": "Default Auto-Reply Template",
    "settings.saveBtn": "Save Settings",
    "common.loadingRecords": "Loading records...",
    "common.errorPrefix": "Error: {msg}",
    "toast.jobStatus": "Job marked as {status}.",
    "toast.emailStatus": "Status updated to {status}.",
    "toast.extractDone": "Extraction complete: {found} link(s) found, {saved} new added to queue.",
    "toast.extractBatchStart": "Connecting via IMAP (BODY.PEEK) to extract flagged jobs...",
    "toast.extractBatchDone": "Batch complete: {emails} email(s) scanned, {saved} new job(s) saved.",
    "toast.settingsLoadErr": "Failed to load settings: {msg}",
    "toast.pdfOnly": "Please select a .PDF file only.",
    "toast.pdfSaved": "Resume PDF saved and validated successfully!",
    "toast.botPaused": "Scheduler paused.",
    "toast.botStarted": "Scheduler started!",
    "toast.dryRunStart": "Running simulation (Dry-Run)...",
    "toast.cycleStart": "Checking inbox...",
    "toast.cycleDone": "{prefix}Cycle complete: sent={sent}, flagged={flagged}, errors={errors}.",
    "toast.directSent": "Resume sent to {to}!",
    "toast.authOk": "Connection validated!",
    "toast.settingsSavedPwd": "Settings saved and App Password stored in OS vault!",
    "toast.settingsSaved": "Settings saved successfully!",
    "badge.PENDENTE": "PENDING",
    "badge.APLICADO": "APPLIED",
    "badge.DESCARTADO": "DISCARDED",
    "badge.SINALIZADO": "FLAGGED",
    "badge.ENVIADO": "SENT",
    "badge.IGNORADO": "IGNORED",
    "badge.ERRO": "ERROR",
    "footer.prefix": "Created by",
  },
};

function getStoredLang() {
  try {
    return localStorage.getItem(LANG_STORAGE_KEY) === "en" ? "en" : "pt";
  } catch {
    return "pt";
  }
}

const state = {
  lang: getStoredLang(),
  activeTab: "overview",
  bot: null,
  settingsLoaded: false,
  autoRefreshTimer: null,
  isDemo: Boolean(window.AutoVagaDemoMock && window.AutoVagaDemoMock.shouldUseDemo()),
};

function t(key, vars = {}) {
  const dict = I18N[state.lang] || I18N.pt;
  let str = dict[key] ?? I18N.pt[key] ?? key;
  for (const [k, v] of Object.entries(vars)) {
    str = str.replaceAll(`{${k}}`, String(v ?? ""));
  }
  return str;
}

function translateStatus(status) {
  const code = String(status || "").toUpperCase();
  return t(`badge.${code}`) !== `badge.${code}` ? t(`badge.${code}`) : code;
}

function applyLanguage(lang, rerender = false) {
  state.lang = lang === "en" ? "en" : "pt";
  try {
    localStorage.setItem(LANG_STORAGE_KEY, state.lang);
  } catch {
    // Ignore storage restriction
  }

  document.documentElement.lang = state.lang === "en" ? "en" : "pt-BR";
  document.title = t("page.title");

  const ptOpt = document.getElementById("lang-opt-pt");
  const enOpt = document.getElementById("lang-opt-en");
  if (ptOpt && enOpt) {
    ptOpt.classList.toggle("av-lang-active", state.lang === "pt");
    enOpt.classList.toggle("av-lang-active", state.lang === "en");
  }

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key) setTextIfChanged(el, t(key));
  });
  document.querySelectorAll("[data-i18n-html]").forEach((el) => {
    const key = el.getAttribute("data-i18n-html");
    if (key) el.innerHTML = t(key);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    const key = el.getAttribute("data-i18n-placeholder");
    if (key) el.setAttribute("placeholder", t(key));
  });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => {
    const key = el.getAttribute("data-i18n-title");
    if (key) el.setAttribute("title", t(key));
  });

  if (rerender) {
    ["overview-recent-list", "jobs-list", "emails-table-body"].forEach((id) => {
      const node = document.getElementById(id);
      if (node) node._lastHtml = null;
    });
    loadStatus();
    if (state.activeTab === "overview") {
      loadOverviewRecent();
      loadLogs(true);
    } else if (state.activeTab === "jobs") {
      loadJobs();
    } else if (state.activeTab === "emails") {
      loadEmails();
    } else if (state.activeTab === "logs") {
      loadLogs(false);
    } else if (state.activeTab === "settings") {
      loadSettings();
    }
  }
}

// ---------------------------------------------------------------------------
// 1. Utilitários de Segurança, Formatação e DOM Diffing
// ---------------------------------------------------------------------------

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function safeExternalUrl(rawUrl) {
  try {
    const parsed = new URL(String(rawUrl || "").trim());
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch {
    return null;
  }
  return null;
}

function debounce(fn, waitMs = 220) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), waitMs);
  };
}

function setHtmlIfChanged(el, nextHtml) {
  if (!el || el._lastHtml === nextHtml) return false;
  el._lastHtml = nextHtml;
  el.innerHTML = nextHtml;
  return true;
}

function setTextIfChanged(el, nextText) {
  const normalized = String(nextText ?? "");
  if (!el || el.textContent === normalized) return false;
  el.textContent = normalized;
  return true;
}

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  const normalized = isoStr.includes("T") ? isoStr : isoStr.replace(" ", "T");
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString(state.lang === "en" ? "en-US" : "pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function statusBadgeClass(status) {
  const s = String(status || "").toLowerCase();
  if (s === "sinalizado") return "badge-sinalizado";
  if (s === "pendente") return "badge-pendente";
  if (s === "enviado") return "badge-enviado";
  if (s === "aplicado") return "badge-aplicado";
  if (s === "erro") return "badge-erro";
  return "badge-descartado";
}

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `av-toast av-toast--${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 220);
  }, 4000);
}

// ---------------------------------------------------------------------------
// 2. Cliente HTTP / Dual-Mode (API Real Local ou Demo Sandbox)
// ---------------------------------------------------------------------------

async function apiRequest(url, options = {}) {
  if (state.isDemo && window.AutoVagaDemoMock) {
    return window.AutoVagaDemoMock.handleRequest(url, options);
  }

  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    headers["X-AutoVaga-Client"] = "web";
  }
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const resp = await fetch(url, { ...options, method, headers });
  const contentType = resp.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
  if (!resp.ok) {
    const msg = typeof data === "object" && data?.detail ? data.detail : `HTTP ${resp.status}`;
    throw new Error(msg);
  }
  return data;
}

// ---------------------------------------------------------------------------
// 3. Navegação entre Abas
// ---------------------------------------------------------------------------

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".av-tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  ["overview", "jobs", "emails", "apply", "logs", "settings"].forEach((name) => {
    const sec = document.getElementById(`tab-${name}`);
    if (sec) sec.classList.toggle("hidden", name !== tabName);
  });

  if (tabName === "overview") {
    loadStatus();
    loadOverviewRecent();
    loadLogs(true);
  } else if (tabName === "jobs") {
    loadJobs();
  } else if (tabName === "emails") {
    loadEmails();
  } else if (tabName === "logs") {
    loadLogs(false);
  } else if (tabName === "settings") {
    loadSettings();
  } else if (tabName === "apply") {
    loadStatus();
  }
}

// ---------------------------------------------------------------------------
// 4. Status & Visão Geral
// ---------------------------------------------------------------------------

async function loadStatus() {
  try {
    const data = await apiRequest("/api/status");
    const bot = data.bot;
    const ec = data.emails_counts || {};
    const jc = data.jobs_counts || {};
    state.bot = bot;

    const pill = document.getElementById("engine-status-pill");
    const dot = document.getElementById("engine-dot");
    const statusTxt = document.getElementById("engine-status-text");
    const toggleBtn = document.getElementById("btn-toggle-bot");

    if (bot.cycle_in_progress) {
      pill.className = "av-status-inline busy";
      dot.className = "av-status-dot";
      setTextIfChanged(statusTxt, t("status.checking"));
    } else if (bot.scheduler_running) {
      pill.className = "av-status-inline running";
      dot.className = "av-status-dot";
      setTextIfChanged(statusTxt, t("status.active"));
      toggleBtn.className = "av-btn av-btn-danger";
      setTextIfChanged(toggleBtn, t("btn.pauseBot"));
    } else {
      pill.className = "av-status-inline paused";
      dot.className = "av-status-dot";
      setTextIfChanged(statusTxt, bot.readiness?.is_ready ? t("status.paused") : t("status.setup"));
      toggleBtn.className = "av-btn av-btn-success";
      setTextIfChanged(toggleBtn, t("btn.startBot"));
    }

    const emailLabel = bot.gmail_email || "";
    setTextIfChanged(document.getElementById("header-account-info"), emailLabel);

    const banner = document.getElementById("onboarding-banner");
    if (bot.readiness && !bot.readiness.is_ready) {
      banner.classList.remove("hidden");
      setTextIfChanged(
        document.getElementById("onboarding-missing-text"),
        t("onboarding.missing", { items: (bot.readiness.missing_items || []).join(" • ") })
      );
    } else {
      banner.classList.add("hidden");
    }

    setTextIfChanged(document.getElementById("kpi-total"), ec.TOTAL ?? 0);
    setTextIfChanged(document.getElementById("kpi-enviado"), ec.ENVIADO ?? 0);
    setTextIfChanged(document.getElementById("kpi-sinalizado"), ec.SINALIZADO ?? 0);
    setTextIfChanged(document.getElementById("kpi-jobs-pending"), jc.PENDENTE ?? 0);
    setTextIfChanged(document.getElementById("kpi-aplicado"), (ec.APLICADO ?? 0) + (jc.APLICADO ?? 0));
    setTextIfChanged(document.getElementById("kpi-erro"), ec.ERRO ?? 0);

    setTextIfChanged(document.getElementById("tab-badge-jobs"), jc.PENDENTE ?? 0);
    setTextIfChanged(document.getElementById("tab-badge-emails"), ec.SINALIZADO ?? 0);

    setTextIfChanged(document.getElementById("info-interval"), `${bot.interval_minutes} min`);
    setTextIfChanged(document.getElementById("info-last-cycle"), formatDateTime(bot.last_cycle_at));
    setTextIfChanged(
      document.getElementById("info-next-cycle"),
      bot.scheduler_running ? formatDateTime(bot.next_cycle_at) : t("status.paused")
    );

    const resInfo = bot.readiness?.resume_info;
    const resumeText = resInfo?.exists && resInfo?.valid_pdf
      ? `${resInfo.filename} (${resInfo.size_kb} KB)`
      : t("telemetry.notUploaded");
    setTextIfChanged(document.getElementById("info-resume"), resumeText);
    setTextIfChanged(document.getElementById("info-label"), bot.flag_label || "AutoVaga/Vagas");
    setTextIfChanged(
      document.getElementById("apply-resume-hint"),
      t("apply.attachment", { resume: resumeText })
    );
  } catch (err) {
    console.error("Erro ao carregar status:", err);
  }
}

async function loadOverviewRecent() {
  const container = document.getElementById("overview-recent-list");
  try {
    const data = await apiRequest("/api/emails?status=RELEVANTES&limit=6");
    if (!data.items || data.items.length === 0) {
      setHtmlIfChanged(container, `<p class="av-dim" style="font-size: 0.78rem;">${escapeHtml(t("recent.empty"))}</p>`);
      return;
    }
    const html = data.items
      .map(
        (item) => `
      <div class="av-recent-row" data-recent-goto="emails" title="${escapeHtml(t("recent.rowTitle"))}">
        <div class="av-recent-main">
          <p class="av-recent-title av-truncate">${escapeHtml(item.assunto)}</p>
          <p class="av-recent-sub av-truncate">${escapeHtml(item.remetente)}</p>
        </div>
        <div class="av-recent-meta">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(translateStatus(item.status))}</span>
          <span class="av-time-sm">${escapeHtml(formatDateTime(item.enviado_em))}</span>
        </div>
      </div>`
      )
      .join("");
    setHtmlIfChanged(container, html);
  } catch (err) {
    setHtmlIfChanged(
      container,
      `<p class="text-rose" style="font-size: 0.78rem;">${escapeHtml(t("common.errorPrefix", { msg: err.message }))}</p>`
    );
  }
}

// ---------------------------------------------------------------------------
// 5. Vagas Extraídas (Fila Direta)
// ---------------------------------------------------------------------------

async function loadJobs() {
  const listEl = document.getElementById("jobs-list");
  const status = document.getElementById("jobs-status-filter").value;
  const platform = document.getElementById("jobs-platform-filter").value;
  const q = document.getElementById("jobs-search").value.trim();

  const params = new URLSearchParams({ status, limit: "120" });
  if (platform) params.set("plataforma", platform);
  if (q) params.set("q", q);

  try {
    const data = await apiRequest(`/api/jobs?${params.toString()}`);
    if (!data.items || data.items.length === 0) {
      setHtmlIfChanged(
        listEl,
        `<div class="av-card av-empty-box">
          <p>${escapeHtml(t("jobs.emptyTitle"))}</p>
          <p class="av-dim" style="font-size: 0.75rem; margin-top: 0.4rem;">${t("jobs.emptyHint")}</p>
        </div>`
      );
      return;
    }

    const html = data.items
      .map((job) => {
        const href = safeExternalUrl(job.url);
        const safeHref = href ? escapeHtml(href) : "";
        const titleHtml = href
          ? `<a href="${safeHref}" target="_blank" rel="noopener noreferrer">${escapeHtml(job.titulo)}</a>`
          : escapeHtml(job.titulo);
        const openBtn = href
          ? `<a href="${safeHref}" target="_blank" rel="noopener noreferrer" class="av-btn av-btn-primary av-btn-sm">${escapeHtml(t("jobs.openBtn"))}</a>`
          : "";
        return `
        <article class="av-card av-card-pad-sm av-card-interactive av-job-card">
          <div>
            <div class="av-row-between">
              <span class="av-badge badge-platform" style="text-transform: uppercase;">${escapeHtml(job.plataforma)}</span>
              <span class="av-badge ${statusBadgeClass(job.status_vaga)}">${escapeHtml(translateStatus(job.status_vaga))}</span>
            </div>
            <h3 class="av-job-title">${titleHtml}</h3>
            <p class="av-job-origin av-truncate" title="${escapeHtml(job.assunto_email || "")}">
              ${escapeHtml(t("jobs.origin"))}: ${escapeHtml(job.assunto_email || job.remetente || t("jobs.defaultOrigin"))}
            </p>
          </div>
          <div class="av-job-footer">
            <span class="av-time-sm">${escapeHtml(formatDateTime(job.extraido_em))}</span>
            <div class="av-row">
              ${openBtn}
              ${
                job.status_vaga !== "APLICADO"
                  ? `<button class="av-btn av-btn-success av-btn-sm" data-job-action="APLICADO" data-job-id="${job.id}">${escapeHtml(t("jobs.appliedBtn"))}</button>`
                  : ""
              }
              ${
                job.status_vaga !== "DESCARTADO"
                  ? `<button class="av-btn av-btn-secondary av-btn-sm" data-job-action="DESCARTADO" data-job-id="${job.id}">${escapeHtml(t("jobs.discardBtn"))}</button>`
                  : ""
              }
            </div>
          </div>
        </article>`;
      })
      .join("");
    setHtmlIfChanged(listEl, html);
  } catch (err) {
    setHtmlIfChanged(listEl, `<div class="av-card av-empty-box text-rose">${escapeHtml(err.message)}</div>`);
  }
}

async function updateJobStatus(jobId, status) {
  try {
    await apiRequest(`/api/jobs/${jobId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    showToast(t("toast.jobStatus", { status: translateStatus(status) }), "success");
    loadJobs();
    loadStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// 6. Histórico de E-mails (`envios`)
// ---------------------------------------------------------------------------

async function loadEmails() {
  const tbody = document.getElementById("emails-table-body");
  const status = document.getElementById("emails-status-filter").value;
  const q = document.getElementById("emails-search").value.trim();

  const params = new URLSearchParams({ status, limit: "80" });
  if (q) params.set("q", q);

  try {
    const data = await apiRequest(`/api/emails?${params.toString()}`);
    if (!data.items || data.items.length === 0) {
      setHtmlIfChanged(tbody, `<tr><td colspan="4" class="av-empty-box">${escapeHtml(t("emails.empty"))}</td></tr>`);
      return;
    }

    const html = data.items
      .map(
        (item) => `
      <tr>
        <td style="white-space: nowrap;">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(translateStatus(item.status))}</span>
          ${
            item.extracted_count > 0
              ? `<div class="av-links-count">${escapeHtml(t("emails.linksCount", { count: item.extracted_count }))}</div>`
              : ""
          }
        </td>
        <td>
          <div class="av-email-subj">${escapeHtml(item.assunto)}</div>
          <div class="av-email-from">${escapeHtml(item.remetente)}</div>
        </td>
        <td class="av-time-sm" style="white-space: nowrap;">${escapeHtml(formatDateTime(item.enviado_em))}</td>
        <td class="av-td-right">
          <div class="av-td-actions">
            ${
              item.status === "SINALIZADO"
                ? `<button class="av-btn av-btn-primary av-btn-sm" data-email-extract="${escapeHtml(item.message_id)}">${escapeHtml(t("btn.extractJobs"))}</button>`
                : ""
            }
            ${
              item.status !== "APLICADO"
                ? `<button class="av-btn av-btn-success av-btn-sm" data-email-status="APLICADO" data-email-id="${escapeHtml(item.message_id)}">${escapeHtml(t("jobs.appliedBtn"))}</button>`
                : ""
            }
            ${
              item.status !== "DESCARTADO"
                ? `<button class="av-btn av-btn-secondary av-btn-sm" data-email-status="DESCARTADO" data-email-id="${escapeHtml(item.message_id)}">${escapeHtml(t("jobs.discardBtn"))}</button>`
                : ""
            }
          </div>
        </td>
      </tr>`
      )
      .join("");
    setHtmlIfChanged(tbody, html);
  } catch (err) {
    setHtmlIfChanged(tbody, `<tr><td colspan="4" class="av-empty-box text-rose">${escapeHtml(err.message)}</td></tr>`);
  }
}

async function extractEmailLinks(messageId, btnEl) {
  if (btnEl) btnEl.disabled = true;
  try {
    const res = await apiRequest(`/api/emails/${encodeURIComponent(messageId)}/extract`, {
      method: "POST",
    });
    const totalFound = (res.resultados || []).reduce((acc, r) => acc + (r.jobs_count || 0), 0);
    showToast(
      t("toast.extractDone", { found: totalFound, saved: res.novas_vagas_salvas }),
      "success"
    );
    loadEmails();
    loadStatus();
    if (totalFound > 0) switchTab("jobs");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (btnEl) btnEl.disabled = false;
  }
}

async function extractBatchLinks(btnEl) {
  if (btnEl) btnEl.disabled = true;
  try {
    showToast(t("toast.extractBatchStart"), "info");
    const res = await apiRequest("/api/emails/extract-batch", {
      method: "POST",
      body: JSON.stringify({ limit: 8 }),
    });
    showToast(
      t("toast.extractBatchDone", { emails: res.emails_processados, saved: res.novas_vagas_salvas }),
      "success"
    );
    loadStatus();
    if (res.novas_vagas_salvas > 0 && state.activeTab !== "jobs") {
      switchTab("jobs");
    } else if (state.activeTab === "jobs") {
      loadJobs();
    } else if (state.activeTab === "emails") {
      loadEmails();
    }
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (btnEl) btnEl.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// 7. Logs ao Vivo
// ---------------------------------------------------------------------------

async function loadLogs(isPreview = false) {
  const level = isPreview ? "" : document.getElementById("logs-level-filter").value;
  const linesCount = isPreview ? 18 : 140;
  const params = new URLSearchParams({ lines: String(linesCount) });
  if (level) params.set("level", level);

  try {
    const data = await apiRequest(`/api/logs?${params.toString()}`);
    const text = data.lines && data.lines.length > 0 ? data.lines.join("\n") : t("logs.empty");
    if (isPreview) {
      setTextIfChanged(document.getElementById("overview-logs-preview"), text);
    } else {
      const term = document.getElementById("logs-terminal");
      if (setTextIfChanged(term, text)) {
        term.scrollTop = term.scrollHeight;
      }
    }
  } catch (err) {
    const target = document.getElementById(isPreview ? "overview-logs-preview" : "logs-terminal");
    setTextIfChanged(target, t("logs.readError", { msg: err.message }));
  }
}

// ---------------------------------------------------------------------------
// 8. Configurações & Upload PDF
// ---------------------------------------------------------------------------

async function loadSettings() {
  try {
    const cfg = await apiRequest("/api/settings");
    document.getElementById("set-email").value = cfg.gmail_email || "";
    document.getElementById("set-password").value = "";

    const pwdStatus = document.getElementById("set-pwd-status");
    setTextIfChanged(pwdStatus, cfg.has_app_password ? t("settings.pwdSaved") : t("settings.pwdMissing"));
    pwdStatus.className = cfg.has_app_password ? "av-time-sm text-emerald" : "av-time-sm text-amber";

    document.getElementById("set-sender-name").value = cfg.sender_name || "";
    document.getElementById("set-interval").value = cfg.check_interval_minutes || 15;
    document.getElementById("set-max-results").value = cfg.max_results || 20;
    document.getElementById("set-flag-label").value = cfg.flag_label || "AutoVaga/Vagas";
    document.getElementById("set-prefix").value = cfg.reply_subject_prefix || "Re: ";
    document.getElementById("set-kw-pos").value = cfg.keywords_interest || "";
    document.getElementById("set-kw-neg").value = cfg.keywords_negative || "";
    document.getElementById("set-reply-body").value = cfg.reply_body_text || "";

    renderResumeMeta(cfg.resume);
    state.settingsLoaded = true;
  } catch (err) {
    showToast(t("toast.settingsLoadErr", { msg: err.message }), "error");
  }
}

function renderResumeMeta(resume) {
  const badge = document.getElementById("settings-resume-badge");
  const meta = document.getElementById("settings-resume-meta");
  if (resume && resume.exists && resume.valid_pdf) {
    badge.className = "av-badge badge-enviado";
    setTextIfChanged(badge, t("settings.resumeValid"));
    setTextIfChanged(
      meta,
      t("settings.resumeUpdated", {
        filename: resume.filename,
        size: resume.size_kb,
        date: formatDateTime(resume.updated_at),
      })
    );
  } else {
    badge.className = "av-badge badge-pendente";
    setTextIfChanged(badge, t("settings.resumeMissing"));
    setTextIfChanged(meta, t("settings.resumeEmptyMeta"));
  }
}

async function uploadResumeFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showToast(t("toast.pdfOnly"), "error");
    return;
  }
  const formData = new FormData();
  formData.append("file", file);
  try {
    const res = await apiRequest("/api/settings/resume", {
      method: "POST",
      body: formData,
    });
    renderResumeMeta(res.resume);
    showToast(t("toast.pdfSaved"), "success");
    loadStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// 9. Eventos & Ciclo de Vida
// ---------------------------------------------------------------------------

function bindEvents() {
  document.getElementById("btn-lang-toggle")?.addEventListener("click", () => {
    applyLanguage(state.lang === "pt" ? "en" : "pt", true);
  });

  document.querySelectorAll(".av-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-goto-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.gotoTab));
  });
  document.getElementById("overview-recent-list").addEventListener("click", (e) => {
    if (e.target.closest("[data-recent-goto]")) switchTab("emails");
  });
  document.getElementById("btn-go-onboarding").addEventListener("click", () => switchTab("settings"));

  document.getElementById("btn-toggle-bot").addEventListener("click", async () => {
    const isRunning = Boolean(state.bot?.scheduler_running);
    try {
      await apiRequest(isRunning ? "/api/bot/pause" : "/api/bot/start", { method: "POST" });
      showToast(isRunning ? t("toast.botPaused") : t("toast.botStarted"), "success");
      loadStatus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  const triggerCycle = async (dryRun, btn) => {
    btn.disabled = true;
    try {
      showToast(dryRun ? t("toast.dryRunStart") : t("toast.cycleStart"), "info");
      const res = await apiRequest("/api/bot/run-now", {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun }),
      });
      const s = res.result?.summary || {};
      showToast(
        t("toast.cycleDone", {
          prefix: dryRun ? "[Dry-Run] " : "",
          sent: s.enviados ?? 0,
          flagged: s.sinalizados ?? 0,
          errors: s.erros ?? 0,
        }),
        "success"
      );
      loadStatus();
      if (state.activeTab === "overview") {
        loadOverviewRecent();
        loadLogs(true);
      } else if (state.activeTab === "jobs") {
        loadJobs();
      } else if (state.activeTab === "emails") {
        loadEmails();
      } else if (state.activeTab === "logs") {
        loadLogs(false);
      }
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  };

  document.getElementById("btn-run-now").addEventListener("click", (e) => triggerCycle(false, e.currentTarget));
  document.getElementById("btn-run-dry").addEventListener("click", (e) => triggerCycle(true, e.currentTarget));
  document.getElementById("btn-extract-batch").addEventListener("click", (e) => extractBatchLinks(e.currentTarget));
  document.getElementById("btn-jobs-extract-now").addEventListener("click", (e) => extractBatchLinks(e.currentTarget));

  document.getElementById("jobs-status-filter").addEventListener("change", loadJobs);
  document.getElementById("jobs-platform-filter").addEventListener("change", loadJobs);
  document.getElementById("jobs-search").addEventListener("input", debounce(loadJobs, 220));
  document.getElementById("jobs-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-job-action]");
    if (!btn) return;
    updateJobStatus(btn.dataset.jobId, btn.dataset.jobAction);
  });

  document.getElementById("emails-status-filter").addEventListener("change", loadEmails);
  document.getElementById("btn-emails-refresh").addEventListener("click", loadEmails);
  document.getElementById("emails-search").addEventListener("input", debounce(loadEmails, 220));
  document.getElementById("emails-table-body").addEventListener("click", async (e) => {
    const extractBtn = e.target.closest("[data-email-extract]");
    if (extractBtn) {
      extractEmailLinks(extractBtn.dataset.emailExtract, extractBtn);
      return;
    }
    const statusBtn = e.target.closest("[data-email-status]");
    if (statusBtn) {
      try {
        await apiRequest(`/api/emails/${encodeURIComponent(statusBtn.dataset.emailId)}/status`, {
          method: "PATCH",
          body: JSON.stringify({ status: statusBtn.dataset.emailStatus }),
        });
        showToast(t("toast.emailStatus", { status: translateStatus(statusBtn.dataset.emailStatus) }), "success");
        loadEmails();
        loadStatus();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  document.getElementById("direct-apply-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("btn-send-direct");
    btn.disabled = true;
    try {
      const payload = {
        destinatario: document.getElementById("apply-to").value.trim(),
        assunto: document.getElementById("apply-subject").value.trim(),
        mensagem: document.getElementById("apply-body").value.trim() || null,
      };
      const res = await apiRequest("/api/apply-direct", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(t("toast.directSent", { to: res.destinatario }), "success");
      e.target.reset();
      loadStatus();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("logs-level-filter").addEventListener("change", () => loadLogs(false));
  document.getElementById("btn-logs-refresh").addEventListener("click", () => loadLogs(false));

  const dropzone = document.getElementById("resume-dropzone");
  const fileInput = document.getElementById("resume-file-input");
  dropzone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", (e) => {
    if (e.target.files?.[0]) uploadResumeFile(e.target.files[0]);
    e.target.value = "";
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer?.files?.[0]) uploadResumeFile(e.dataTransfer.files[0]);
  });

  document.getElementById("btn-test-auth").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const payload = {
        gmail_email: document.getElementById("set-email").value.trim() || null,
        gmail_app_password: document.getElementById("set-password").value.trim() || null,
      };
      const res = await apiRequest("/api/settings/test-auth", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(res.message || t("toast.authOk"), "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("btn-save-settings");
    btn.disabled = true;
    try {
      const pwdVal = document.getElementById("set-password").value.trim();
      const payload = {
        gmail_email: document.getElementById("set-email").value.trim(),
        gmail_app_password: pwdVal || null,
        verify_password_on_save: true,
        sender_name: document.getElementById("set-sender-name").value.trim(),
        check_interval_minutes: Number(document.getElementById("set-interval").value) || 15,
        max_results: Number(document.getElementById("set-max-results").value) || 20,
        flag_label: document.getElementById("set-flag-label").value.trim(),
        reply_subject_prefix: document.getElementById("set-prefix").value.trim(),
        keywords_interest: document.getElementById("set-kw-pos").value.trim(),
        keywords_negative: document.getElementById("set-kw-neg").value.trim(),
        reply_body_text: document.getElementById("set-reply-body").value,
      };
      const res = await apiRequest("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      document.getElementById("set-password").value = "";
      showToast(
        res.password_saved_in_keyring ? t("toast.settingsSavedPwd") : t("toast.settingsSaved"),
        "success"
      );
      loadSettings();
      loadStatus();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

function refreshActiveView() {
  if (document.hidden) return;
  loadStatus();
  if (state.activeTab === "overview") {
    loadOverviewRecent();
    loadLogs(true);
  } else if (state.activeTab === "logs" && document.getElementById("logs-autorefresh")?.checked) {
    loadLogs(false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  if (state.isDemo) {
    const bar = document.getElementById("demo-showcase-bar");
    if (bar) bar.classList.remove("hidden");
  }
  applyLanguage(state.lang, false);
  bindEvents();
  switchTab("overview");

  state.autoRefreshTimer = setInterval(refreshActiveView, POLL_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshActiveView();
  });
});
