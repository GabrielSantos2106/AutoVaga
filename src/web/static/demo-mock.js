/**
 * AutoVaga — Motor Sandbox de Live Demo (Portfólio / Vercel)
 * Ativado automaticamente em domínios `.vercel.app` ou via `?demo=1`.
 * Nenhum dado real, e-mail pessoal ou credencial é armazenado aqui.
 */

(function () {
  const STORAGE_KEY = "autovaga_demo_state_v1";

  function nowIso() {
    return new Date().toISOString().slice(0, 19);
  }

  function nowLogTime() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function createInitialState() {
    const t = nowIso();
    const lt = nowLogTime();
    return {
      bot: {
        scheduler_running: true,
        cycle_in_progress: false,
        last_cycle_at: t,
        next_cycle_at: new Date(Date.now() + 15 * 60 * 1000).toISOString().slice(0, 19),
        last_cycle_result: { enviados: 1, sinalizados: 2, ignorados: 5, historico: 14, erros: 0 },
        last_error: null,
        interval_minutes: 15,
        gmail_email: "demo@autovaga.dev",
        flag_label: "AutoVaga/Vagas",
        readiness: {
          is_ready: true,
          has_email: true,
          has_auth: true,
          has_resume: true,
          auth_mode: "app_password_imap_smtp",
          missing_items: [],
          resume_info: {
            exists: true,
            valid_pdf: true,
            filename: "curriculo_demo.pdf",
            size_kb: 94.8,
            updated_at: t,
            path: "assets/curriculo_demo.pdf",
          },
        },
      },
      settings: {
        gmail_email: "demo@autovaga.dev",
        has_app_password: true,
        sender_name: "Candidato Demo — TI & Cibersegurança",
        check_interval_minutes: 15,
        max_results: 20,
        flag_label: "AutoVaga/Vagas",
        keywords_interest:
          "vaga, oportunidade, recrutamento, devsecops, cibersegurança, suporte técnico, cloud, aws, python, desenvolvedor, analista de sistemas, estágio, júnior",
        keywords_negative: "newsletter, unsubscribe, descadastrar, promoção, desconto, marketing, boleto",
        reply_subject_prefix: "Re: ",
        reply_body_text:
          "Olá! Agradeço o contato e o interesse no meu perfil profissional. Encaminho em anexo meu currículo atualizado em PDF para avaliação e fico à disposição para conversarmos.",
      },
      emails: [
        {
          id: 108,
          message_id: "demo-msg-108",
          remetente: "recrutamento@cloudshield.com.br",
          assunto: "Oportunidade Security Operations Jr (DevSecOps) — 100% Remoto",
          status: "ENVIADO",
          enviado_em: t,
          extracted_count: 0,
        },
        {
          id: 107,
          message_id: "demo-msg-107",
          remetente: "Alertas de vaga do LinkedIn <jobalerts-noreply@linkedin.com>",
          assunto: "Analista de Suporte Cloud AWS Jr e mais 4 vagas em Remoto",
          status: "SINALIZADO",
          enviado_em: t,
          extracted_count: 2,
        },
        {
          id: 106,
          message_id: "demo-msg-106",
          remetente: "Gupy Vagas <noreply@gupy.io>",
          assunto: "Novas vagas compatíveis: Analista de Sistemas & Infraestrutura",
          status: "SINALIZADO",
          enviado_em: t,
          extracted_count: 2,
        },
        {
          id: 105,
          message_id: "demo-msg-105",
          remetente: "Indeed <donotreply@jobalert.indeed.com>",
          assunto: "Desenvolvedor Python Backend Jr (Remoto) — Nova oportunidade",
          status: "SINALIZADO",
          enviado_em: t,
          extracted_count: 2,
        },
        {
          id: 104,
          message_id: "demo-msg-104",
          remetente: "talent@fintechbrasil.io",
          assunto: "Processo Seletivo — Analista de Cibersegurança N1 (SIEM/EDR)",
          status: "APLICADO",
          enviado_em: t,
          extracted_count: 0,
        },
        {
          id: 103,
          message_id: "demo-msg-103",
          remetente: "Glassdoor Vagas <noreply@glassdoor.com>",
          assunto: "Assistente de TI / Service Desk — Vaga 100% Remota",
          status: "APLICADO",
          enviado_em: t,
          extracted_count: 0,
        },
        {
          id: 102,
          message_id: "demo-msg-102",
          remetente: "rh@logtechlatam.com",
          assunto: "Contato Direto — Vaga Suporte N2 & Automação Python",
          status: "ENVIADO",
          enviado_em: t,
          extracted_count: 0,
        },
        {
          id: 101,
          message_id: "demo-msg-101",
          remetente: "newsletter@lojaexemplo.com.br",
          assunto: "Oferta imperdível de Black Friday (bloqueado por filtro anti-spam)",
          status: "IGNORADO",
          enviado_em: t,
          extracted_count: 0,
        },
      ],
      jobs: [
        {
          id: 501,
          message_id: "demo-msg-107",
          titulo: "Security Operations Jr — DevSecOps (100% Remoto)",
          url: "https://www.linkedin.com/jobs/search/?keywords=DevSecOps+Junior",
          plataforma: "linkedin",
          vaga_direta: true,
          remetente: "jobalerts-noreply@linkedin.com",
          assunto_email: "Analista de Suporte Cloud AWS Jr e mais 4 vagas em Remoto",
          status_vaga: "PENDENTE",
          extraido_em: t,
        },
        {
          id: 502,
          message_id: "demo-msg-107",
          titulo: "Analista de Suporte Cloud AWS Jr — Operações",
          url: "https://www.linkedin.com/jobs/search/?keywords=Cloud+Support+AWS+Junior",
          plataforma: "linkedin",
          vaga_direta: true,
          remetente: "jobalerts-noreply@linkedin.com",
          assunto_email: "Analista de Suporte Cloud AWS Jr e mais 4 vagas em Remoto",
          status_vaga: "PENDENTE",
          extraido_em: t,
        },
        {
          id: 503,
          message_id: "demo-msg-106",
          titulo: "Analista de Sistemas Júnior — Automação & APIs",
          url: "https://portal.gupy.io/job-search/term=Analista+de+Sistemas+Junior",
          plataforma: "gupy",
          vaga_direta: true,
          remetente: "noreply@gupy.io",
          assunto_email: "Novas vagas compatíveis: Analista de Sistemas & Infraestrutura",
          status_vaga: "PENDENTE",
          extraido_em: t,
        },
        {
          id: 504,
          message_id: "demo-msg-106",
          titulo: "Assistente de TI / Infraestrutura & Redes (Remoto)",
          url: "https://portal.gupy.io/job-search/term=Assistente+de+TI",
          plataforma: "gupy",
          vaga_direta: true,
          remetente: "noreply@gupy.io",
          assunto_email: "Novas vagas compatíveis: Analista de Sistemas & Infraestrutura",
          status_vaga: "PENDENTE",
          extraido_em: t,
        },
        {
          id: 505,
          message_id: "demo-msg-105",
          titulo: "Desenvolvedor Python Backend Jr — FastAPI & SQLite",
          url: "https://br.indeed.com/jobs?q=Desenvolvedor+Python+Junior",
          plataforma: "indeed",
          vaga_direta: true,
          remetente: "donotreply@jobalert.indeed.com",
          assunto_email: "Desenvolvedor Python Backend Jr (Remoto)",
          status_vaga: "PENDENTE",
          extraido_em: t,
        },
        {
          id: 506,
          message_id: "demo-msg-105",
          titulo: "SOC Analyst N1 — Blue Team & Monitoramento SIEM",
          url: "https://www.glassdoor.com.br/Vaga/brasil-soc-analyst-vagas-SRCH_IL.0,6_IN36_KO7,18.htm",
          plataforma: "glassdoor",
          vaga_direta: true,
          remetente: "donotreply@jobalert.indeed.com",
          assunto_email: "Desenvolvedor Python Backend Jr (Remoto)",
          status_vaga: "APLICADO",
          extraido_em: t,
        },
      ],
      logs: [
        `${lt} | INFO     | autovaga.web.api | [DEMO] Painel inicializado em modo Sandbox Interativo (zero credenciais reais).`,
        `${lt} | INFO     | src.database | Schema SQLite (WAL mode) verificado com sucesso.`,
        `${lt} | INFO     | automacao_curriculos | Currículo PDF validado ('%PDF-', 94.8 KB) e credencial isolada no keyring.`,
        `${lt} | INFO     | src.imap_smtp | Busca IMAP concluída via BODY.PEEK[] (preservando estado não lido).`,
        `${lt} | INFO     | src.filter | Oportunidade sinalizada (LinkedIn) -> label 'AutoVaga/Vagas' aplicada.`,
        `${lt} | INFO     | src.imap_smtp | Currículo enviado via SMTP TLS para 'recrutamento@cloudshield.com.br'.`,
        `${lt} | INFO     | automacao_curriculos | Ciclo finalizado | enviados=1 | sinalizados=2 | ignorados=5 | ja_no_historico=14 | erros=0`,
      ],
      cycleCounter: 0,
      nextId: 600,
    };
  }

  function loadState() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch {
      // Fallback para estado inicial
    }
    const fresh = createInitialState();
    saveState(fresh);
    return fresh;
  }

  function saveState(st) {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(st));
    } catch {
      // Ignora restrição de storage
    }
  }

  function countEmails(emails) {
    const counts = { ENVIADO: 0, IGNORADO: 0, SINALIZADO: 0, APLICADO: 0, DESCARTADO: 0, ERRO: 0, TOTAL: 0 };
    for (const e of emails) {
      if (counts[e.status] !== undefined) counts[e.status] += 1;
      counts.TOTAL += 1;
    }
    return counts;
  }

  function countJobs(jobs) {
    const counts = { PENDENTE: 0, APLICADO: 0, DESCARTADO: 0, TOTAL: 0 };
    for (const j of jobs) {
      if (counts[j.status_vaga] !== undefined) counts[j.status_vaga] += 1;
      counts.TOTAL += 1;
    }
    return counts;
  }

  function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function shouldUseDemo() {
    const params = new URLSearchParams(window.location.search);
    if (params.get("demo") === "1") return true;
    if (window.AUTOVAGA_FORCE_DEMO === true) return true;
    const host = window.location.hostname.toLowerCase();
    return host.endsWith(".vercel.app") || host.endsWith(".github.io");
  }

  async function handleRequest(rawUrl, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const parsed = new URL(rawUrl, window.location.origin);
    const path = parsed.pathname;
    const st = loadState();

    // GET /api/status
    if (method === "GET" && path === "/api/status") {
      return {
        bot: st.bot,
        emails_counts: countEmails(st.emails),
        jobs_counts: countJobs(st.jobs),
      };
    }

    // POST /api/bot/start | pause
    if (method === "POST" && path === "/api/bot/start") {
      st.bot.scheduler_running = true;
      st.bot.next_cycle_at = new Date(Date.now() + st.bot.interval_minutes * 60 * 1000).toISOString().slice(0, 19);
      st.logs.push(`${nowLogTime()} | INFO     | autovaga.web.controller | [DEMO] Agendador iniciado (intervalo=${st.bot.interval_minutes} min).`);
      saveState(st);
      return { ok: true, bot: st.bot };
    }

    if (method === "POST" && path === "/api/bot/pause") {
      st.bot.scheduler_running = false;
      st.bot.next_cycle_at = null;
      st.logs.push(`${nowLogTime()} | INFO     | autovaga.web.controller | [DEMO] Agendador pausado pelo usuário.`);
      saveState(st);
      return { ok: true, bot: st.bot };
    }

    // POST /api/bot/run-now
    if (method === "POST" && path === "/api/bot/run-now") {
      await delay(380);
      const body = options.body ? JSON.parse(options.body) : {};
      const dryRun = Boolean(body.dry_run);
      st.cycleCounter += 1;
      const sampleAlerts = [
        {
          remetente: "Alertas de vaga do LinkedIn <jobalerts-noreply@linkedin.com>",
          assunto: `Vaga DevOps / Cloud AWS Júnior (#${st.cycleCounter}) — 100% Remoto`,
          jobTitle: `Engenheiro DevOps & Cloud AWS Júnior (#${st.cycleCounter})`,
          platform: "linkedin",
          url: "https://www.linkedin.com/jobs/search/?keywords=DevOps+AWS+Junior",
        },
        {
          remetente: "Gupy Vagas <noreply@gupy.io>",
          assunto: `Analista de Cibersegurança Júnior — Operações SOC (#${st.cycleCounter})`,
          jobTitle: `Analista de Cibersegurança Jr — Blue Team (#${st.cycleCounter})`,
          platform: "gupy",
          url: "https://portal.gupy.io/job-search/term=Ciberseguranca+Junior",
        },
      ];
      const pick = sampleAlerts[st.cycleCounter % sampleAlerts.length];

      if (!dryRun) {
        const newMsgId = `demo-cycle-${st.nextId++}`;
        st.emails.unshift({
          id: st.nextId++,
          message_id: newMsgId,
          remetente: pick.remetente,
          assunto: pick.assunto,
          status: "SINALIZADO",
          enviado_em: nowIso(),
          extracted_count: 1,
        });
        st.jobs.unshift({
          id: st.nextId++,
          message_id: newMsgId,
          titulo: pick.jobTitle,
          url: pick.url,
          plataforma: pick.platform,
          vaga_direta: true,
          remetente: pick.remetente,
          assunto_email: pick.assunto,
          status_vaga: "PENDENTE",
          extraido_em: nowIso(),
        });
      }

      const summary = { enviados: 0, sinalizados: 1, ignorados: 2, historico: st.emails.length, erros: 0 };
      st.bot.last_cycle_at = nowIso();
      st.bot.last_cycle_result = summary;
      st.logs.push(
        `${nowLogTime()} | INFO     | automacao_curriculos | ${dryRun ? "[DEMO DRY-RUN] " : "[DEMO] "}Ciclo finalizado | enviados=0 | sinalizados=1 | ignorados=2 | erros=0`
      );
      saveState(st);
      return {
        ok: true,
        result: { dry_run: dryRun, executed_at: st.bot.last_cycle_at, summary },
        bot: st.bot,
        emails_counts: countEmails(st.emails),
      };
    }

    // GET /api/emails
    if (method === "GET" && path === "/api/emails") {
      const status = (parsed.searchParams.get("status") || "RELEVANTES").toUpperCase();
      const q = (parsed.searchParams.get("q") || "").trim().toLowerCase();
      const limit = Number(parsed.searchParams.get("limit") || 60);

      let items = [...st.emails];
      if (status === "RELEVANTES") {
        items = items.filter((e) => e.status !== "IGNORADO");
      } else if (status !== "TODOS" && status !== "ALL") {
        items = items.filter((e) => e.status === status);
      }
      if (q) {
        items = items.filter(
          (e) => e.remetente.toLowerCase().includes(q) || (e.assunto || "").toLowerCase().includes(q)
        );
      }
      items = items.slice(0, limit);
      return { total: items.length, items };
    }

    // PATCH /api/emails/{id}/status
    const emailStatusMatch = path.match(/^\/api\/emails\/([^/]+)\/status$/);
    if (method === "PATCH" && emailStatusMatch) {
      const msgId = decodeURIComponent(emailStatusMatch[1]);
      const body = JSON.parse(options.body || "{}");
      const target = st.emails.find((e) => e.message_id === msgId);
      if (!target) throw new Error("Registro de e-mail não encontrado.");
      target.status = String(body.status || "").toUpperCase();
      saveState(st);
      return { ok: true, message_id: msgId, status: target.status };
    }

    // POST /api/emails/{id}/extract or /api/emails/extract-batch
    if (method === "POST" && (path === "/api/emails/extract-batch" || /^\/api\/emails\/[^/]+\/extract$/.test(path))) {
      await delay(350);
      const newJob = {
        id: st.nextId++,
        message_id: "demo-msg-107",
        titulo: `Analista de Infraestrutura Linux & Automação Python (#${st.nextId})`,
        url: "https://www.linkedin.com/jobs/search/?keywords=Linux+Python+Infraestrutura",
        plataforma: "linkedin",
        vaga_direta: true,
        remetente: "jobalerts-noreply@linkedin.com",
        assunto_email: "Alerta de Vagas TI (Extração IMAP BODY.PEEK)",
        status_vaga: "PENDENTE",
        extraido_em: nowIso(),
      };
      st.jobs.unshift(newJob);
      st.logs.push(`${nowLogTime()} | INFO     | src.job_extractor | [DEMO] Extração IMAP BODY.PEEK[] concluída: +1 nova vaga na fila.`);
      saveState(st);
      return {
        ok: true,
        emails_processados: 1,
        novas_vagas_salvas: 1,
        resultados: [{ jobs_count: 1, jobs: [newJob] }],
        erros: [],
      };
    }

    // GET /api/jobs
    if (method === "GET" && path === "/api/jobs") {
      const status = (parsed.searchParams.get("status") || "PENDENTE").toUpperCase();
      const plataforma = (parsed.searchParams.get("plataforma") || "").trim().toLowerCase();
      const q = (parsed.searchParams.get("q") || "").trim().toLowerCase();

      let items = [...st.jobs];
      if (status !== "TODOS" && status !== "ALL") {
        items = items.filter((j) => j.status_vaga === status);
      }
      if (plataforma) {
        items = items.filter((j) => j.plataforma.toLowerCase().includes(plataforma));
      }
      if (q) {
        items = items.filter(
          (j) =>
            j.titulo.toLowerCase().includes(q) ||
            j.plataforma.toLowerCase().includes(q) ||
            (j.assunto_email || "").toLowerCase().includes(q)
        );
      }
      return { total: items.length, counts: countJobs(st.jobs), items };
    }

    // PATCH /api/jobs/{id}/status
    const jobStatusMatch = path.match(/^\/api\/jobs\/(\d+)\/status$/);
    if (method === "PATCH" && jobStatusMatch) {
      const jobId = Number(jobStatusMatch[1]);
      const body = JSON.parse(options.body || "{}");
      const target = st.jobs.find((j) => j.id === jobId);
      if (!target) throw new Error("Vaga não encontrada.");
      target.status_vaga = String(body.status || "").toUpperCase();
      saveState(st);
      return { ok: true, job_id: jobId, status: target.status_vaga };
    }

    // POST /api/apply-direct
    if (method === "POST" && path === "/api/apply-direct") {
      await delay(320);
      const body = JSON.parse(options.body || "{}");
      const dest = String(body.destinatario || "").trim().toLowerCase();
      const subj = String(body.assunto || "").trim();
      const duplicate = st.emails.some(
        (e) => e.remetente.toLowerCase() === dest && (e.assunto || "").toLowerCase() === subj.toLowerCase()
      );
      if (duplicate) {
        throw new Error(`Envio bloqueado por idempotência (Demo): já consta envio para '${dest}' com esse assunto.`);
      }
      st.emails.unshift({
        id: st.nextId++,
        message_id: `demo-manual-${st.nextId++}`,
        remetente: dest,
        assunto: subj,
        status: "ENVIADO",
        enviado_em: nowIso(),
        extracted_count: 0,
      });
      st.logs.push(`${nowLogTime()} | INFO     | src.imap_smtp | [DEMO] Candidatura simulada enviada para '${dest}' com anexo 'curriculo_demo.pdf'.`);
      saveState(st);
      return { ok: true, enviado: true, destinatario: dest, assunto: subj };
    }

    // GET /api/logs
    if (method === "GET" && path === "/api/logs") {
      const level = (parsed.searchParams.get("level") || "").toUpperCase();
      const lines = Number(parsed.searchParams.get("lines") || 100);
      let out = [...st.logs];
      if (level) out = out.filter((ln) => ln.includes(`| ${level}`));
      return { file: "automacao.log (demo)", count: out.length, lines: out.slice(-lines) };
    }

    // GET /api/settings
    if (method === "GET" && path === "/api/settings") {
      return {
        ...st.settings,
        resume: st.bot.readiness.resume_info,
      };
    }

    // PUT /api/settings
    if (method === "PUT" && path === "/api/settings") {
      const body = JSON.parse(options.body || "{}");
      if (body.gmail_email) {
        st.settings.gmail_email = body.gmail_email;
        st.bot.gmail_email = body.gmail_email;
      }
      if (body.sender_name !== undefined) st.settings.sender_name = body.sender_name;
      if (body.check_interval_minutes) {
        st.settings.check_interval_minutes = Number(body.check_interval_minutes);
        st.bot.interval_minutes = Number(body.check_interval_minutes);
      }
      if (body.max_results) st.settings.max_results = Number(body.max_results);
      if (body.flag_label) {
        st.settings.flag_label = body.flag_label;
        st.bot.flag_label = body.flag_label;
      }
      if (body.keywords_interest !== undefined) st.settings.keywords_interest = body.keywords_interest;
      if (body.keywords_negative !== undefined) st.settings.keywords_negative = body.keywords_negative;
      if (body.reply_subject_prefix) st.settings.reply_subject_prefix = body.reply_subject_prefix;
      if (body.reply_body_text !== undefined) st.settings.reply_body_text = body.reply_body_text;
      saveState(st);
      return {
        ok: true,
        password_saved_in_keyring: Boolean(body.gmail_app_password),
        bot: st.bot,
      };
    }

    // POST /api/settings/test-auth
    if (method === "POST" && path === "/api/settings/test-auth") {
      await delay(300);
      return {
        ok: true,
        message: `[Modo Demo] Conexão IMAP simulada com sucesso para '${st.settings.gmail_email}'!`,
      };
    }

    // POST /api/settings/resume
    if (method === "POST" && path === "/api/settings/resume") {
      const file = options.body instanceof FormData ? options.body.get("file") : null;
      if (!file || typeof file.arrayBuffer !== "function") {
        throw new Error("Nenhum arquivo PDF selecionado.");
      }
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        throw new Error("Envie um arquivo com extensão '.pdf'.");
      }
      const head = new Uint8Array(await file.slice(0, 5).arrayBuffer());
      const sig = String.fromCharCode(...head);
      if (sig !== "%PDF-") {
        throw new Error("Arquivo inválido: assinatura binária '%PDF-' não encontrada.");
      }
      st.bot.readiness.resume_info = {
        exists: true,
        valid_pdf: true,
        filename: file.name,
        size_kb: Math.round((file.size / 1024) * 10) / 10,
        updated_at: nowIso(),
        path: `assets/${file.name}`,
      };
      saveState(st);
      return { ok: true, resume: st.bot.readiness.resume_info, bot: st.bot };
    }

    throw new Error(`Endpoint demo não mapeado: ${method} ${path}`);
  }

  window.AutoVagaDemoMock = {
    shouldUseDemo,
    handleRequest,
  };
})();
