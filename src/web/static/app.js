/**
 * AutoVaga Dashboard — Cliente Frontend (Vanilla JS, Zero Dependências)
 * Otimizado para 60 FPS: DOM diffing leve (sem rewrites redundantes),
 * polling pausado em abas ocultas (`visibilitychange`) e zero listeners de mouse globais.
 * Segurança: escapeHtml obrigatório, validação de URL http(s) e anti-CSRF `X-AutoVaga-Client: web`.
 */

const POLL_INTERVAL_MS = 15000;

const state = {
  activeTab: "overview",
  bot: null,
  settingsLoaded: false,
  autoRefreshTimer: null,
  isDemo: Boolean(window.AutoVagaDemoMock && window.AutoVagaDemoMock.shouldUseDemo()),
};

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
    const msg = typeof data === "object" && data?.detail ? data.detail : `Erro HTTP ${resp.status}`;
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
      setTextIfChanged(statusTxt, "Verificando...");
    } else if (bot.scheduler_running) {
      pill.className = "av-status-inline running";
      dot.className = "av-status-dot";
      setTextIfChanged(statusTxt, "Ativo");
      toggleBtn.className = "av-btn av-btn-danger";
      setTextIfChanged(toggleBtn, "Pausar Bot");
    } else {
      pill.className = "av-status-inline paused";
      dot.className = "av-status-dot";
      setTextIfChanged(statusTxt, bot.readiness?.is_ready ? "Pausado" : "Configurar");
      toggleBtn.className = "av-btn av-btn-success";
      setTextIfChanged(toggleBtn, "Iniciar Bot");
    }

    const emailLabel = bot.gmail_email || "";
    setTextIfChanged(
      document.getElementById("header-account-info"),
      emailLabel
    );

    const banner = document.getElementById("onboarding-banner");
    if (bot.readiness && !bot.readiness.is_ready) {
      banner.classList.remove("hidden");
      setTextIfChanged(
        document.getElementById("onboarding-missing-text"),
        `Falta configurar: ${(bot.readiness.missing_items || []).join(" • ")}.`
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
      bot.scheduler_running ? formatDateTime(bot.next_cycle_at) : "Pausado"
    );

    const resInfo = bot.readiness?.resume_info;
    const resumeText = resInfo?.exists && resInfo?.valid_pdf
      ? `${resInfo.filename} (${resInfo.size_kb} KB)`
      : "Não enviado";
    setTextIfChanged(document.getElementById("info-resume"), resumeText);
    setTextIfChanged(document.getElementById("info-label"), bot.flag_label || "AutoVaga/Vagas");
    setTextIfChanged(document.getElementById("apply-resume-hint"), `Anexo: ${resumeText}`);
  } catch (err) {
    console.error("Erro ao carregar status:", err);
  }
}

async function loadOverviewRecent() {
  const container = document.getElementById("overview-recent-list");
  try {
    const data = await apiRequest("/api/emails?status=RELEVANTES&limit=6");
    if (!data.items || data.items.length === 0) {
      setHtmlIfChanged(container, `<p class="av-dim" style="font-size: 0.78rem;">Nenhuma atividade relevante registrada ainda.</p>`);
      return;
    }
    const html = data.items
      .map(
        (item) => `
      <div class="av-recent-row" data-recent-goto="emails" title="Clique para ver no Histórico de E-mails">
        <div class="av-recent-main">
          <p class="av-recent-title av-truncate">${escapeHtml(item.assunto)}</p>
          <p class="av-recent-sub av-truncate">${escapeHtml(item.remetente)}</p>
        </div>
        <div class="av-recent-meta">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(item.status)}</span>
          <span class="av-time-sm">${escapeHtml(formatDateTime(item.enviado_em))}</span>
        </div>
      </div>`
      )
      .join("");
    setHtmlIfChanged(container, html);
  } catch (err) {
    setHtmlIfChanged(container, `<p class="text-rose" style="font-size: 0.78rem;">Erro: ${escapeHtml(err.message)}</p>`);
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
          <p>Nenhuma vaga encontrada com os filtros atuais.</p>
          <p class="av-dim" style="font-size: 0.75rem; margin-top: 0.4rem;">Clique em <strong>"Extrair Novos Links via IMAP"</strong> para puxar links diretos dos alertas sinalizados.</p>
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
          ? `<a href="${safeHref}" target="_blank" rel="noopener noreferrer" class="av-btn av-btn-primary av-btn-sm">Abrir Vaga ↗</a>`
          : "";
        return `
        <article class="av-card av-card-pad-sm av-card-interactive av-job-card">
          <div>
            <div class="av-row-between">
              <span class="av-badge badge-platform" style="text-transform: uppercase;">${escapeHtml(job.plataforma)}</span>
              <span class="av-badge ${statusBadgeClass(job.status_vaga)}">${escapeHtml(job.status_vaga)}</span>
            </div>
            <h3 class="av-job-title">${titleHtml}</h3>
            <p class="av-job-origin av-truncate" title="${escapeHtml(job.assunto_email || "")}">
              Origem: ${escapeHtml(job.assunto_email || job.remetente || "Alerta de vaga")}
            </p>
          </div>
          <div class="av-job-footer">
            <span class="av-time-sm">${escapeHtml(formatDateTime(job.extraido_em))}</span>
            <div class="av-row">
              ${openBtn}
              ${
                job.status_vaga !== "APLICADO"
                  ? `<button class="av-btn av-btn-success av-btn-sm" data-job-action="APLICADO" data-job-id="${job.id}">Aplicado</button>`
                  : ""
              }
              ${
                job.status_vaga !== "DESCARTADO"
                  ? `<button class="av-btn av-btn-secondary av-btn-sm" data-job-action="DESCARTADO" data-job-id="${job.id}">Descartar</button>`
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
    showToast(`Vaga marcada como ${status}.`, "success");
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
      setHtmlIfChanged(tbody, `<tr><td colspan="4" class="av-empty-box">Nenhum e-mail encontrado nesse filtro.</td></tr>`);
      return;
    }

    const html = data.items
      .map(
        (item) => `
      <tr>
        <td style="white-space: nowrap;">
          <span class="av-badge ${statusBadgeClass(item.status)}">${escapeHtml(item.status)}</span>
          ${item.extracted_count > 0 ? `<div class="av-links-count">${item.extracted_count} link(s)</div>` : ""}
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
                ? `<button class="av-btn av-btn-primary av-btn-sm" data-email-extract="${escapeHtml(item.message_id)}">Extrair Vagas</button>`
                : ""
            }
            ${
              item.status !== "APLICADO"
                ? `<button class="av-btn av-btn-success av-btn-sm" data-email-status="APLICADO" data-email-id="${escapeHtml(item.message_id)}">Aplicado</button>`
                : ""
            }
            ${
              item.status !== "DESCARTADO"
                ? `<button class="av-btn av-btn-secondary av-btn-sm" data-email-status="DESCARTADO" data-email-id="${escapeHtml(item.message_id)}">Descartar</button>`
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
    const text = data.lines && data.lines.length > 0 ? data.lines.join("\n") : "Nenhum log gravado ainda.";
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
    setTextIfChanged(target, `Erro ao ler logs: ${err.message}`);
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
    setTextIfChanged(pwdStatus, cfg.has_app_password ? "Salva com segurança no Cofre do SO" : "Não configurada");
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
    showToast(`Erro ao carregar configurações: ${err.message}`, "error");
  }
}

function renderResumeMeta(resume) {
  const badge = document.getElementById("settings-resume-badge");
  const meta = document.getElementById("settings-resume-meta");
  if (resume && resume.exists && resume.valid_pdf) {
    badge.className = "av-badge badge-enviado";
    setTextIfChanged(badge, "PDF Válido Pronto");
    setTextIfChanged(meta, `${resume.filename} • ${resume.size_kb} KB • Atualizado em ${formatDateTime(resume.updated_at)}`);
  } else {
    badge.className = "av-badge badge-pendente";
    setTextIfChanged(badge, "Currículo Ausente");
    setTextIfChanged(meta, "Nenhum PDF válido encontrado em assets/. Envie seu currículo aqui.");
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
// 9. Eventos & Ciclo de Vida
// ---------------------------------------------------------------------------

function bindEvents() {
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
        showToast(`Status atualizado para ${statusBtn.dataset.emailStatus}.`, "success");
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
      showToast(`Currículo enviado para ${res.destinatario}!`, "success");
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
  bindEvents();
  switchTab("overview");

  state.autoRefreshTimer = setInterval(refreshActiveView, POLL_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshActiveView();
  });
});
