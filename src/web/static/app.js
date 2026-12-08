/**
 * AutoVaga Dashboard — Cliente Frontend (Vanilla JS, Zero Dependências)
 * Segurança: escapeHtml obrigatório em dados externos, validação de URL http(s)
 * e cabeçalho anti-CSRF `X-AutoVaga-Client: web` em todas as mutações.
 */

const state = {
  activeTab: "overview",
  bot: null,
  settingsLoaded: false,
  autoRefreshTimer: null,
  isDemo: Boolean(window.AutoVagaDemoMock && window.AutoVagaDemoMock.shouldUseDemo()),
};

// ---------------------------------------------------------------------------
// Utilitários de Segurança e Formatação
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

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  const normalized = isoStr.includes("T") ? isoStr : isoStr.replace(" ", "T");
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString("pt-BR", {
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
  const colors = {
    success: "border-emerald-500/35 bg-zinc-950/90 text-emerald-200 backdrop-blur-md",
    error: "border-rose-500/35 bg-zinc-950/90 text-rose-200 backdrop-blur-md",
    info: "border-teal-500/35 bg-zinc-950/90 text-zinc-100 backdrop-blur-md",
  };
  const el = document.createElement("div");
  el.className = `pointer-events-auto rounded-xl border px-4 py-3 text-xs sm:text-sm shadow-xl transition-opacity duration-200 ${colors[type] || colors.info}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 220);
  }, 4200);
}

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
    const msg = typeof data === "object" && data?.detail ? data.detail : `Erro HTTP ${resp.status}`;
    throw new Error(msg);
  }
  return data;
}

// ---------------------------------------------------------------------------
// Navegação entre Abas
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
// Carregamento de Status & Visão Geral
// ---------------------------------------------------------------------------

async function loadStatus() {
  try {
    const data = await apiRequest("/api/status");
    const bot = data.bot;
    const ec = data.emails_counts || {};
    const jc = data.jobs_counts || {};
    state.bot = bot;

    // Header pill
    const pill = document.getElementById("engine-status-pill");
    const dot = document.getElementById("engine-dot");
    const statusTxt = document.getElementById("engine-status-text");
    const toggleBtn = document.getElementById("btn-toggle-bot");

    if (bot.cycle_in_progress) {
      pill.className = "av-badge badge-platform";
      dot.className = "pulse-dot running";
      statusTxt.textContent = "Verificando e-mails...";
    } else if (bot.scheduler_running) {
      pill.className = "av-badge badge-enviado";
      dot.className = "pulse-dot running";
      statusTxt.textContent = "Agendador Ativo";
      toggleBtn.className = "av-btn av-btn-danger";
      toggleBtn.textContent = "Pausar Bot";
    } else {
      pill.className = "av-badge badge-pendente";
      dot.className = "pulse-dot paused";
      statusTxt.textContent = bot.readiness?.is_ready ? "Pausado" : "Configuração Pendente";
      toggleBtn.className = "av-btn av-btn-success";
      toggleBtn.textContent = "Iniciar Bot";
    }

    const emailLabel = bot.gmail_email || "Conta Gmail não configurada";
    document.getElementById("header-account-info").textContent =
      `${emailLabel} • Ciclo a cada ${bot.interval_minutes} min`;

    // Onboarding banner
    const banner = document.getElementById("onboarding-banner");
    if (bot.readiness && !bot.readiness.is_ready) {
      banner.classList.remove("hidden");
      document.getElementById("onboarding-missing-text").textContent =
        `Falta configurar: ${(bot.readiness.missing_items || []).join(" • ")}.`;
    } else {
      banner.classList.add("hidden");
    }

    // KPIs
    document.getElementById("kpi-total").textContent = ec.TOTAL ?? 0;
    document.getElementById("kpi-enviado").textContent = ec.ENVIADO ?? 0;
    document.getElementById("kpi-sinalizado").textContent = ec.SINALIZADO ?? 0;
    document.getElementById("kpi-jobs-pending").textContent = jc.PENDENTE ?? 0;
    document.getElementById("kpi-aplicado").textContent = (ec.APLICADO ?? 0) + (jc.APLICADO ?? 0);
    document.getElementById("kpi-erro").textContent = ec.ERRO ?? 0;

    // Tab badges
    document.getElementById("tab-badge-jobs").textContent = jc.PENDENTE ?? 0;
    document.getElementById("tab-badge-emails").textContent = ec.SINALIZADO ?? 0;

    // Engine info card
    document.getElementById("info-interval").textContent = `${bot.interval_minutes} min`;
    document.getElementById("info-last-cycle").textContent = formatDateTime(bot.last_cycle_at);
    document.getElementById("info-next-cycle").textContent = bot.scheduler_running
      ? formatDateTime(bot.next_cycle_at)
      : "Pausado";
    const resInfo = bot.readiness?.resume_info;
    const resumeText = resInfo?.exists && resInfo?.valid_pdf
      ? `${resInfo.filename} (${resInfo.size_kb} KB)`
      : "Não enviado";
    document.getElementById("info-resume").textContent = resumeText;
    document.getElementById("info-label").textContent = bot.flag_label || "AutoVaga/Vagas";
    document.getElementById("apply-resume-hint").textContent = `Anexo: ${resumeText}`;
  } catch (err) {
    console.error("Erro ao carregar status:", err);
  }
}

async function loadOverviewRecent() {
  const container = document.getElementById("overview-recent-list");
  try {
    const data = await apiRequest("/api/emails?status=RELEVANTES&limit=6");
    if (!data.items || data.items.length === 0) {
      container.innerHTML = `<p class="text-xs text-slate-400">Nenhuma atividade relevante registrada ainda.</p>`;
      return;
    }
    container.innerHTML = data.items
      .map(
        (item) => `
      <div class="flex items-start justify-between gap-3 rounded-xl border border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.04] px-3.5 py-2.5 transition-colors">
        <div class="min-w-0">
          <p class="text-xs sm:text-sm font-medium text-zinc-100 truncate">${escapeHtml(item.assunto)}</p>
          <p class="text-xs text-zinc-400 truncate mt-0.5">${escapeHtml(item.remetente)}</p>
        </div>
        <div class="flex flex-col items-end gap-1 shrink-0">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(item.status)}</span>
          <span class="text-[11px] font-mono-num text-zinc-500">${escapeHtml(formatDateTime(item.enviado_em))}</span>
        </div>
      </div>`
      )
      .join("");
  } catch (err) {
    container.innerHTML = `<p class="text-xs text-rose-400">Erro: ${escapeHtml(err.message)}</p>`;
  }
}

// ---------------------------------------------------------------------------
// Vagas Extraídas (Fila Direta)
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
      listEl.innerHTML = `
        <div class="av-card p-6 text-center text-sm text-slate-400 md:col-span-2 space-y-2">
          <p>Nenhuma vaga encontrada com os filtros atuais.</p>
          <p class="text-xs text-slate-500">Clique em <strong>"Extrair Novos Links via IMAP"</strong> para puxar links diretos dos seus alertas sinalizados.</p>
        </div>`;
      return;
    }

    listEl.innerHTML = data.items
      .map((job) => {
        const href = safeExternalUrl(job.url);
        const openBtn = href
          ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" class="av-btn av-btn-primary text-xs py-1.5 px-3">Abrir Vaga</a>`
          : "";
        return `
        <article class="av-card av-card-interactive p-4 flex flex-col justify-between gap-3">
          <div class="space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="av-badge badge-platform uppercase">${escapeHtml(job.plataforma)}</span>
              <span class="av-badge ${statusBadgeClass(job.status_vaga)}">${escapeHtml(job.status_vaga)}</span>
            </div>
            <h3 class="text-sm font-semibold text-zinc-100 leading-snug">${escapeHtml(job.titulo)}</h3>
            <p class="text-xs text-zinc-400 truncate" title="${escapeHtml(job.assunto_email || "")}">
              Origem: ${escapeHtml(job.assunto_email || job.remetente || "Alerta de vaga")}
            </p>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-white/[0.07]">
            <span class="text-[11px] font-mono-num text-zinc-500">${escapeHtml(formatDateTime(job.extraido_em))}</span>
            <div class="flex items-center gap-1.5">
              ${openBtn}
              ${
                job.status_vaga !== "APLICADO"
                  ? `<button class="av-btn av-btn-success text-xs py-1.5 px-2.5" data-job-action="APLICADO" data-job-id="${job.id}">Aplicado</button>`
                  : ""
              }
              ${
                job.status_vaga !== "DESCARTADO"
                  ? `<button class="av-btn av-btn-secondary text-xs py-1.5 px-2.5" data-job-action="DESCARTADO" data-job-id="${job.id}">Descartar</button>`
                  : ""
              }
            </div>
          </div>
        </article>`;
      })
      .join("");
  } catch (err) {
    listEl.innerHTML = `<div class="av-card p-5 text-sm text-rose-400 md:col-span-2">${escapeHtml(err.message)}</div>`;
  }
}

async function updateJobStatus(jobId, status) {
  try {
    await apiRequest(`/api/jobs/${jobId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    showToast(`Vaga marcada como ${status}.`, "success");
    loadJobs();
    loadStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Histórico de E-mails (`envios`)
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
      tbody.innerHTML = `<tr><td colspan="4" class="py-8 px-4 text-center text-slate-400">Nenhum e-mail encontrado nesse filtro.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.items
      .map(
        (item) => `
      <tr class="hover:bg-white/[0.03] transition-colors">
        <td class="py-3 px-4 align-top whitespace-nowrap">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(item.status)}</span>
          ${
            item.extracted_count > 0
              ? `<div class="text-[11px] font-mono-num text-teal-300 mt-1">${item.extracted_count} link(s)</div>`
              : ""
          }
        </td>
        <td class="py-3 px-4 align-top max-w-md">
          <div class="font-medium text-zinc-100 break-words">${escapeHtml(item.assunto)}</div>
          <div class="text-xs text-zinc-400 break-all mt-0.5">${escapeHtml(item.remetente)}</div>
        </td>
        <td class="py-3 px-4 align-top whitespace-nowrap text-xs font-mono-num text-zinc-400">
          ${escapeHtml(formatDateTime(item.enviado_em))}
        </td>
        <td class="py-3 px-4 align-top text-right whitespace-nowrap space-x-1">
          ${
            item.status === "SINALIZADO"
              ? `<button class="av-btn av-btn-primary text-xs py-1 px-2.5" data-email-extract="${escapeHtml(item.message_id)}">Extrair Vagas</button>`
              : ""
          }
          ${
            item.status !== "APLICADO"
              ? `<button class="av-btn av-btn-success text-xs py-1 px-2.5" data-email-status="APLICADO" data-email-id="${escapeHtml(item.message_id)}">Aplicado</button>`
              : ""
          }
          ${
            item.status !== "DESCARTADO"
              ? `<button class="av-btn av-btn-secondary text-xs py-1 px-2.5" data-email-status="DESCARTADO" data-email-id="${escapeHtml(item.message_id)}">Descartar</button>`
              : ""
          }
        </td>
      </tr>`
      )
      .join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="4" class="py-6 px-4 text-center text-rose-400">${escapeHtml(err.message)}</td></tr>`;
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
      `Extração concluída: ${totalFound} link(s) encontrado(s), ${res.novas_vagas_salvas} novo(s) na fila.`,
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
    showToast("Conectando via IMAP (BODY.PEEK) para extrair vagas sinalizadas...", "info");
    const res = await apiRequest("/api/emails/extract-batch", {
      method: "POST",
      body: JSON.stringify({ limit: 8 }),
    });
    showToast(
      `Lote finalizado: ${res.emails_processados} e-mail(s) lido(s), ${res.novas_vagas_salvas} nova(s) vaga(s) salva(s).`,
      "success"
    );
    loadStatus();
    if (state.activeTab === "jobs") loadJobs();
    if (state.activeTab === "emails") loadEmails();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    if (btnEl) btnEl.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Logs ao Vivo
// ---------------------------------------------------------------------------

async function loadLogs(isPreview = false) {
  const level = isPreview ? "" : document.getElementById("logs-level-filter").value;
  const linesCount = isPreview ? 18 : 140;
  const params = new URLSearchParams({ lines: String(linesCount) });
  if (level) params.set("level", level);

  try {
    const data = await apiRequest(`/api/logs?${params.toString()}`);
    const text = data.lines && data.lines.length > 0 ? data.lines.join("\n") : "Nenhum log gravado ainda.";
    if (isPreview) {
      document.getElementById("overview-logs-preview").textContent = text;
    } else {
      const term = document.getElementById("logs-terminal");
      term.textContent = text;
      term.scrollTop = term.scrollHeight;
    }
  } catch (err) {
    const target = document.getElementById(isPreview ? "overview-logs-preview" : "logs-terminal");
    if (target) target.textContent = `Erro ao ler logs: ${err.message}`;
  }
}

// ---------------------------------------------------------------------------
// Configurações & Upload PDF
// ---------------------------------------------------------------------------

async function loadSettings() {
  try {
    const cfg = await apiRequest("/api/settings");
    document.getElementById("set-email").value = cfg.gmail_email || "";
    document.getElementById("set-password").value = "";
    document.getElementById("set-pwd-status").textContent = cfg.has_app_password
      ? "Salva com segurança no Cofre do SO"
      : "Não configurada";
    document.getElementById("set-pwd-status").className = cfg.has_app_password
      ? "text-[11px] text-emerald-400"
      : "text-[11px] text-amber-400";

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
    showToast(`Erro ao carregar configurações: ${err.message}`, "error");
  }
}

function renderResumeMeta(resume) {
  const badge = document.getElementById("settings-resume-badge");
  const meta = document.getElementById("settings-resume-meta");
  if (resume && resume.exists && resume.valid_pdf) {
    badge.className = "av-badge badge-enviado";
    badge.textContent = "PDF Válido Pronto";
    meta.textContent = `${resume.filename} • ${resume.size_kb} KB • Atualizado em ${formatDateTime(resume.updated_at)}`;
  } else {
    badge.className = "av-badge badge-pendente";
    badge.textContent = "Currículo Ausente";
    meta.textContent = "Nenhum PDF válido encontrado em assets/. Envie seu currículo aqui.";
  }
}

async function uploadResumeFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showToast("Selecione apenas arquivos no formato .PDF.", "error");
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
    showToast("Currículo PDF salvo e validado com sucesso!", "success");
    loadStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Bind de Eventos
// ---------------------------------------------------------------------------

function bindEvents() {
  // Tabs
  document.querySelectorAll(".av-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-goto-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.gotoTab));
  });
  document.getElementById("btn-go-onboarding").addEventListener("click", () => switchTab("settings"));

  // Bot controls
  document.getElementById("btn-toggle-bot").addEventListener("click", async () => {
    const isRunning = Boolean(state.bot?.scheduler_running);
    try {
      await apiRequest(isRunning ? "/api/bot/pause" : "/api/bot/start", { method: "POST" });
      showToast(isRunning ? "Agendador pausado." : "Agendador iniciado!", "success");
      loadStatus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  const triggerCycle = async (dryRun, btn) => {
    btn.disabled = true;
    try {
      showToast(dryRun ? "Executando simulação (Dry-Run)..." : "Verificando caixa de entrada...", "info");
      const res = await apiRequest("/api/bot/run-now", {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun }),
      });
      const s = res.result?.summary || {};
      showToast(
        `${dryRun ? "[Dry-Run] " : ""}Ciclo concluído: enviados=${s.enviados ?? 0}, sinalizados=${s.sinalizados ?? 0}, erros=${s.erros ?? 0}.`,
        "success"
      );
      loadStatus();
      if (state.activeTab === "overview") {
        loadOverviewRecent();
        loadLogs(true);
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

  // Jobs filters & actions
  document.getElementById("jobs-status-filter").addEventListener("change", loadJobs);
  document.getElementById("jobs-platform-filter").addEventListener("change", loadJobs);
  document.getElementById("jobs-search").addEventListener("input", () => {
    clearTimeout(window._jobsSearchT);
    window._jobsSearchT = setTimeout(loadJobs, 220);
  });
  document.getElementById("jobs-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-job-action]");
    if (!btn) return;
    updateJobStatus(btn.dataset.jobId, btn.dataset.jobAction);
  });

  // Emails filters & actions
  document.getElementById("emails-status-filter").addEventListener("change", loadEmails);
  document.getElementById("btn-emails-refresh").addEventListener("click", loadEmails);
  document.getElementById("emails-search").addEventListener("input", () => {
    clearTimeout(window._emailsSearchT);
    window._emailsSearchT = setTimeout(loadEmails, 220);
  });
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
        showToast(`Status atualizado para ${statusBtn.dataset.emailStatus}.`, "success");
        loadEmails();
        loadStatus();
      } catch (err) {
        showToast(err.message, "error");
      }
    }
  });

  // Direct Apply form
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
      showToast(`Currículo enviado para ${res.destinatario}!`, "success");
      e.target.reset();
      loadStatus();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  // Logs
  document.getElementById("logs-level-filter").addEventListener("change", () => loadLogs(false));
  document.getElementById("btn-logs-refresh").addEventListener("click", () => loadLogs(false));

  // Resume Upload (Click + Drag & Drop)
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

  // Settings form & Test Auth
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
      showToast(res.message || "Conexão validada!", "success");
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
        res.password_saved_in_keyring
          ? "Configurações salvas e Senha de App gravada no cofre do sistema!"
          : "Configurações salvas com sucesso!",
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

// ---------------------------------------------------------------------------
// Inicialização e Auto-Refresh
// ---------------------------------------------------------------------------

function initDotSpotlight() {
  if (!window.matchMedia || !window.matchMedia("(pointer: fine)").matches) return;
  let rafId = null;
  let lastX = -500;
  let lastY = -500;

  window.addEventListener(
    "pointermove",
    (e) => {
      lastX = e.clientX;
      lastY = e.clientY;
      if (!document.body.classList.contains("has-pointer")) {
        document.body.classList.add("has-pointer");
      }
      if (rafId !== null) return;
      rafId = requestAnimationFrame(() => {
        document.documentElement.style.setProperty("--spot-x", `${lastX}px`);
        document.documentElement.style.setProperty("--spot-y", `${lastY}px`);
        rafId = null;
      });
    },
    { passive: true }
  );

  document.addEventListener("mouseleave", () => {
    document.body.classList.remove("has-pointer");
  });
}

document.addEventListener("DOMContentLoaded", () => {
  if (state.isDemo) {
    const bar = document.getElementById("demo-showcase-bar");
    if (bar) bar.classList.remove("hidden");
  }
  initDotSpotlight();
  bindEvents();
  switchTab("overview");

  state.autoRefreshTimer = setInterval(() => {
    loadStatus();
    if (state.activeTab === "overview") {
      loadOverviewRecent();
      loadLogs(true);
    } else if (state.activeTab === "logs" && document.getElementById("logs-autorefresh")?.checked) {
      loadLogs(false);
    }
  }, 8000);
});
