import './style.css'

const API = '/api'
const IDLE_MS = 30_000
const TOKEN_KEY = 'vuliscore_token'
const USER_KEY = 'vuliscore_user'

const state = {
  view: 'auth', // auth | sme | lender
  mode: 'login', // login | register
  role: 'sme',
  token: localStorage.getItem(TOKEN_KEY),
  user: safeParse(localStorage.getItem(USER_KEY)),
  error: '',
  notice: '',
  loading: false,
  // SME
  smeDash: null,
  uploadResult: null,
  // Lender
  overview: null,
  metrics: null,
  smes: [],
  selectedId: null,
  detail: null,
  filters: { q: '', risk_band: '', sector: '' },
}

const app = document.querySelector('#app')
let idleTimer = null
let heartbeatTimer = null

function safeParse(value) {
  try {
    return value ? JSON.parse(value) : null
  } catch {
    return null
  }
}

function formatNumber(value, digits = 0) {
  return Number(value || 0).toLocaleString('en-TZ', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  })
}

function formatTZS(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  return `TZS ${formatNumber(value, 0)}`
}

function riskPill(band) {
  const key = (band || 'pending').replace(/\s+/g, '_')
  return `<span class="pill ${key}">${(band || 'pending').replace('_', ' ')}</span>`
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) }
  if (state.token) headers.Authorization = `Bearer ${state.token}`
  if (options.json) {
    headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(`${API}${path}`, {
    ...options,
    headers,
    body: options.json ? JSON.stringify(options.json) : options.body,
  })
  if (res.status === 401) {
    const detail = await res.json().catch(() => ({}))
    clearSession(detail.detail || 'Session expired. Please sign in again.')
    throw new Error(detail.detail || 'Unauthorized')
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const data = await res.json()
      message = data.detail || message
      if (Array.isArray(message)) {
        message = message.map((m) => m.msg || JSON.stringify(m)).join('; ')
      }
    } catch {
      const text = await res.text()
      if (text) message = text
    }
    throw new Error(message)
  }
  const type = res.headers.get('content-type') || ''
  if (type.includes('application/json')) return res.json()
  return res
}

function persistSession(token, user) {
  state.token = token
  state.user = user
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

function clearSession(notice = '') {
  state.token = null
  state.user = null
  state.view = 'auth'
  state.smeDash = null
  state.overview = null
  state.detail = null
  state.smes = []
  state.uploadResult = null
  state.notice = notice
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  stopIdleWatch()
  render()
}

function stopIdleWatch() {
  if (idleTimer) clearTimeout(idleTimer)
  if (heartbeatTimer) clearInterval(heartbeatTimer)
  idleTimer = null
  heartbeatTimer = null
  ;['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll', 'click'].forEach((evt) => {
    window.removeEventListener(evt, onActivity)
  })
}

function onActivity() {
  if (!state.token) return
  resetIdleTimer()
}

function resetIdleTimer() {
  if (idleTimer) clearTimeout(idleTimer)
  idleTimer = setTimeout(async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } catch {
      // ignore network errors on auto-logout
    }
    clearSession('Signed out after 30 seconds of inactivity.')
  }, IDLE_MS)
}

function startIdleWatch() {
  stopIdleWatch()
  ;['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll', 'click'].forEach((evt) => {
    window.addEventListener(evt, onActivity, { passive: true })
  })
  resetIdleTimer()
  heartbeatTimer = setInterval(() => {
    if (!state.token) return
    api('/auth/heartbeat', { method: 'POST' }).catch(() => {})
  }, 10_000)
}

async function logout() {
  try {
    await api('/auth/logout', { method: 'POST' })
  } catch {
    // still clear local session
  }
  clearSession('You have been signed out.')
}

function bar(label, value, invert = false) {
  const pct = Math.max(0, Math.min(100, Number(value || 0) * 100))
  return `
    <div class="bar-row">
      <span>${label}</span>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%;${invert ? 'background:linear-gradient(90deg,var(--clay),var(--gold))' : ''}"></div></div>
      <span>${pct.toFixed(0)}%</span>
    </div>
  `
}

function monthChart(months) {
  if (!months?.length) return '<div class="empty">No monthly history yet.</div>'
  const max = Math.max(...months.map((m) => m.total_turnover_tzs || 0), 1)
  return `
    <div class="month-chart">
      ${months.map((m) => {
        const height = Math.max(8, Math.round((m.total_turnover_tzs / max) * 120))
        return `
          <div class="month-col" title="${m.month}: ${formatTZS(m.total_turnover_tzs)}">
            <div class="month-bar" style="height:${height}px"></div>
            <span>${m.month.slice(2)}</span>
            <small>${m.transaction_count} txn</small>
          </div>
        `
      }).join('')}
    </div>
  `
}

function renderAuth() {
  const isRegister = state.mode === 'register'
  const isSme = state.role === 'sme'
  return `
    <div class="auth-shell">
      <section class="auth-hero">
        <div class="brand auth-brand">
          <div class="brand-mark" aria-hidden="true"></div>
          <div>
            <h1>VuliScore</h1>
            <p>SME value chain credit · Tanzania</p>
          </div>
        </div>
        <h2>${isRegister ? 'Create your workspace' : 'Sign in to continue'}</h2>
        <p class="lede">
          SMEs upload supply-chain activity and unlock credit scores after five transactions.
          Lenders review monthly behaviour and predicted financing capacity.
        </p>
        <ul class="auth-points">
          <li>Role-based dashboards for SMEs and lenders</li>
          <li>Credit score + loan prediction after 5+ transactions</li>
          <li>CSV e-statements and transaction uploads</li>
          <li>Auto logout after 30 seconds of inactivity</li>
        </ul>
      </section>

      <section class="auth-panel">
        <div class="role-switch" role="tablist" aria-label="Account type">
          <button type="button" class="role-btn ${isSme ? 'active' : ''}" data-role="sme">SME</button>
          <button type="button" class="role-btn ${!isSme ? 'active' : ''}" data-role="lender">Lender</button>
        </div>
        <div class="mode-switch">
          <button type="button" class="linkish ${!isRegister ? 'active' : ''}" data-mode="login">Login</button>
          <button type="button" class="linkish ${isRegister ? 'active' : ''}" data-mode="register">Register</button>
        </div>

        ${state.notice ? `<div class="banner info">${state.notice}</div>` : ''}
        ${state.error ? `<div class="banner error">${state.error}</div>` : ''}

        <form id="authForm" class="auth-form">
          ${isRegister ? `
            <label>Full name
              <input name="full_name" required placeholder="${isSme ? 'Owner / manager name' : 'Analyst name'}" />
            </label>
          ` : ''}
          <label>Email
            <input name="email" type="email" required placeholder="${isSme ? 'sme@demo.tz' : 'lender@demo.tz'}" />
          </label>
          <label>Password
            <input name="password" type="password" required minlength="6" placeholder="demo1234" />
          </label>
          ${isRegister && isSme ? `
            <label>Business name
              <input name="business_name" required placeholder="Sunrise Agro Traders" />
            </label>
            <div class="form-row">
              <label>Sector
                <select name="sector">
                  ${['Agriculture', 'Trade', 'Manufacturing', 'Transport', 'Services'].map((s) => `<option>${s}</option>`).join('')}
                </select>
              </label>
              <label>Region
                <select name="region">
                  ${['Dar es Salaam', 'Arusha', 'Mwanza', 'Dodoma', 'Mbeya'].map((s) => `<option>${s}</option>`).join('')}
                </select>
              </label>
            </div>
            <label>Enterprise size
              <select name="enterprise_size">
                ${['Micro', 'Small', 'Medium'].map((s) => `<option>${s}</option>`).join('')}
              </select>
            </label>
          ` : ''}
          ${isRegister && !isSme ? `
            <label>Institution name
              <input name="institution_name" required placeholder="Vuli Capital Partners" />
            </label>
          ` : ''}
          <button class="btn btn-primary btn-block" type="submit" ${state.loading ? 'disabled' : ''}>
            ${state.loading ? 'Please wait…' : (isRegister ? `Register as ${state.role.toUpperCase()}` : `Login as ${state.role.toUpperCase()}`)}
          </button>
        </form>

        <div class="demo-box">
          <strong>Demo accounts</strong>
          <p>SME: <code>sme@demo.tz</code> · Lender: <code>lender@demo.tz</code> · Password: <code>demo1234</code></p>
        </div>
      </section>
    </div>
  `
}

function renderSmeDashboard() {
  const data = state.smeDash
  const sme = data?.sme
  const eligibility = sme?.eligibility || {}
  const months = data?.monthly_history || []
  const txns = data?.recent_transactions || []

  return `
    <div class="shell">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true"></div>
          <div>
            <h1>VuliScore</h1>
            <p>SME portal · ${state.user?.full_name || ''}</p>
          </div>
        </div>
        <div class="top-actions">
          <span class="idle-chip" title="Auto logout after 30s idle">Idle logout: 30s</span>
          <button class="btn btn-ghost" id="logoutBtn" type="button">Logout</button>
        </div>
      </header>

      <section class="hero sme-hero">
        <div class="hero-copy">
          <p class="eyebrow">${sme?.business_name || 'Your business'}</p>
          <h2>Your credit workspace</h2>
          <p class="lede">
            Upload supply-chain transactions, track monthly activity, and unlock a credit score
            once you reach five recorded transactions.
          </p>
        </div>
        <div class="hero-stats">
          <div class="stat"><span>Transactions</span><strong>${formatNumber(sme?.n_transactions)}</strong></div>
          <div class="stat"><span>Total turnover</span><strong>${formatTZS(sme?.total_turnover)}</strong></div>
          <div class="stat"><span>Credit score</span><strong>${eligibility.score_ready ? formatNumber(eligibility.credit_score) : 'Locked'}</strong></div>
          <div class="stat"><span>Predicted financing</span><strong>${eligibility.score_ready ? formatTZS(eligibility.predicted_loan_amount_tzs) : '—'}</strong></div>
        </div>
      </section>

      <section class="layout three">
        <div class="panel">
          <h3>Credit readiness</h3>
          <p class="sub">Scores appear after at least 5 transactions.</p>
          ${eligibility.score_ready ? `
            <div class="detail-card">
              <div class="score-ring">
                <strong>${eligibility.credit_score}</strong>
                <span>${riskPill(eligibility.risk_band)} · ${(eligibility.default_probability * 100).toFixed(1)}% default prob.</span>
              </div>
              <div class="loan-callout">
                <span>Predicted amount you may qualify for</span>
                <strong>${formatTZS(eligibility.predicted_loan_amount_tzs)}</strong>
              </div>
              <div class="bars">
                ${bar('Compliance', sme.compliance_score)}
                ${bar('Payment consistency', sme.payment_consistency)}
                ${bar('Late payment rate', sme.late_payment_rate, true)}
              </div>
            </div>
          ` : `
            <div class="empty">
              ${eligibility.message || 'Keep recording transactions to unlock your score.'}
              <div class="progress-track"><div class="progress-fill" style="width:${Math.min(100, (sme?.n_transactions || 0) / 5 * 100)}%"></div></div>
              <small>${sme?.n_transactions || 0} / 5 transactions</small>
            </div>
          `}
        </div>

        <div class="panel">
          <h3>Upload transactions (CSV)</h3>
          <p class="sub">
            Columns accepted: date/order_date, amount/invoice_amount_tzs, optional delay & channel.
            <a href="/sample_transactions.csv" download>Download sample CSV</a>
          </p>
          <form id="uploadForm" class="upload-form">
            <input id="csvFile" type="file" accept=".csv,text/csv" required />
            <button class="btn btn-primary" type="submit">Upload & score</button>
          </form>
          ${state.uploadResult ? `
            <div class="banner info">
              Imported ${state.uploadResult.created} rows
              ${state.uploadResult.skipped_duplicates ? ` · skipped ${state.uploadResult.skipped_duplicates} duplicates` : ''}.
              ${state.uploadResult.score_ready
                ? ` Score ${state.uploadResult.credit_score} · predicted ${formatTZS(state.uploadResult.predicted_loan_amount_tzs)}.`
                : ' Keep uploading until you reach 5 transactions.'}
            </div>
          ` : ''}
          <div class="action-row">
            <a class="btn btn-ghost" id="statementBtn" href="#">Download e-statement (CSV)</a>
          </div>
        </div>

        <div class="panel">
          <h3>Monthly history</h3>
          <p class="sub">Historical turnover visible to you and reviewing lenders.</p>
          ${monthChart(months)}
          <div class="table-wrap compact">
            <table>
              <thead>
                <tr>
                  <th>Month</th>
                  <th>Txns</th>
                  <th>Turnover</th>
                  <th>Avg delay</th>
                </tr>
              </thead>
              <tbody>
                ${months.length ? months.map((m) => `
                  <tr class="static">
                    <td>${m.month}</td>
                    <td>${m.transaction_count}</td>
                    <td>${formatTZS(m.total_turnover_tzs)}</td>
                    <td>${m.avg_payment_delay}d</td>
                  </tr>
                `).join('') : `<tr class="static"><td colspan="4"><div class="empty">No history yet.</div></td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="panel metrics">
        <h3>Recent transactions</h3>
        <p class="sub">Latest supply-chain activity on your account.</p>
        <div class="txn-list tall">
          ${txns.length ? txns.map((t) => `
            <div class="txn">
              <div>
                <strong>${t.transaction_id}</strong>
                <small>${t.order_date ? new Date(t.order_date).toLocaleDateString() : '—'} · ${t.channel || '—'}</small>
              </div>
              <div style="text-align:right">
                <strong>${formatTZS(t.invoice_amount_tzs)}</strong>
                <small>Delay ${t.payment_delay_days || 0}d${t.is_default ? ' · default' : ''}</small>
              </div>
            </div>
          `).join('') : '<div class="empty">No transactions yet. Upload a CSV to get started.</div>'}
        </div>
      </section>
    </div>
  `
}

function renderLenderDashboard() {
  const o = state.overview
  const selected = state.detail?.sme
  const txns = state.detail?.recent_transactions || []
  const months = state.detail?.monthly_history || []

  return `
    <div class="shell">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true"></div>
          <div>
            <h1>VuliScore</h1>
            <p>Lender portal · ${state.user?.institution_name || state.user?.full_name || ''}</p>
          </div>
        </div>
        <div class="top-actions">
          <span class="idle-chip">Idle logout: 30s</span>
          <button class="btn btn-ghost" id="refreshBtn" type="button">Refresh</button>
          <button class="btn btn-ghost" id="logoutBtn" type="button">Logout</button>
        </div>
      </header>

      <section class="hero">
        <div class="hero-copy">
          <p class="eyebrow">Portfolio intelligence</p>
          <h2>Score SMEs from real trade behaviour</h2>
          <p class="lede">
            Review monthly histories, credit scores (after 5+ transactions), and predicted
            financing capacity before extending working capital.
          </p>
        </div>
        <div class="hero-stats">
          <div class="stat"><span>SMEs</span><strong>${formatNumber(o?.total_smes)}</strong></div>
          <div class="stat"><span>Scored SMEs</span><strong>${formatNumber(o?.scored_smes)}</strong></div>
          <div class="stat"><span>Avg credit score</span><strong>${formatNumber(o?.average_credit_score, 0)}</strong></div>
          <div class="stat"><span>High / very high risk</span><strong>${formatNumber(o?.high_risk_smes)}</strong></div>
        </div>
      </section>

      <section class="layout">
        <div class="panel">
          <h3>SME risk register</h3>
          <p class="sub">Filter borrowers. Scores appear once an SME has 5+ transactions.</p>
          <div class="toolbar">
            <input id="searchInput" type="search" placeholder="Search SME id or name" value="${state.filters.q}" />
            <select id="riskFilter">
              <option value="">All risk bands</option>
              ${['low', 'moderate', 'high', 'very_high'].map((b) => `
                <option value="${b}" ${state.filters.risk_band === b ? 'selected' : ''}>${b.replace('_', ' ')}</option>
              `).join('')}
            </select>
            <select id="sectorFilter">
              <option value="">All sectors</option>
              ${(o?.sector_scores || []).map((s) => `
                <option value="${s.sector}" ${state.filters.sector === s.sector ? 'selected' : ''}>${s.sector}</option>
              `).join('')}
            </select>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SME</th>
                  <th>Sector</th>
                  <th>Score</th>
                  <th>Predicted loan</th>
                  <th>Risk</th>
                </tr>
              </thead>
              <tbody>
                ${state.smes.length ? state.smes.map((s) => `
                  <tr data-id="${s.sme_id}" class="${s.sme_id === state.selectedId ? 'active' : ''}">
                    <td>
                      <strong>${s.business_name}</strong>
                      <small style="display:block;color:var(--ink-soft)">${s.sme_id} · ${s.n_transactions || 0} txns</small>
                    </td>
                    <td>${s.sector}</td>
                    <td>${s.credit_score ?? '—'}</td>
                    <td>${s.predicted_loan_amount_tzs != null ? formatTZS(s.predicted_loan_amount_tzs) : '—'}</td>
                    <td>${riskPill(s.risk_band)}</td>
                  </tr>
                `).join('') : `<tr><td colspan="5"><div class="empty">No SMEs match these filters.</div></td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <h3>Borrower insight</h3>
          <p class="sub">Monthly history, score drivers, and financing capacity.</p>
          ${selected ? `
            <div class="detail-card">
              <div class="score-ring">
                <strong>${selected.credit_score ?? '—'}</strong>
                <span>${selected.business_name} · ${riskPill(selected.risk_band)}</span>
              </div>
              ${selected.eligibility?.score_ready ? `
                <div class="loan-callout">
                  <span>Predicted financing capacity</span>
                  <strong>${formatTZS(selected.predicted_loan_amount_tzs)}</strong>
                </div>
              ` : `<div class="banner info">${selected.eligibility?.message || 'Score locked until 5 transactions.'}</div>`}
              <div class="meta-grid">
                <div class="meta"><span>Transactions</span><strong>${selected.n_transactions}</strong></div>
                <div class="meta"><span>Counterparties</span><strong>${selected.unique_counterparties}</strong></div>
                <div class="meta"><span>Total turnover</span><strong>${formatTZS(selected.total_turnover)}</strong></div>
                <div class="meta"><span>Avg payment delay</span><strong>${Number(selected.avg_payment_delay || 0).toFixed(1)} days</strong></div>
              </div>
              <div class="bars">
                ${bar('Compliance', selected.compliance_score)}
                ${bar('Payment consistency', selected.payment_consistency)}
                ${bar('Late payment rate', selected.late_payment_rate, true)}
                ${bar('Txn default rate', selected.txn_default_rate, true)}
              </div>
              <div class="action-row">
                <a class="btn btn-ghost" id="lenderStatementBtn" href="#">Download e-statement (CSV)</a>
              </div>
              <div>
                <h3 style="font-size:1.2rem;margin-bottom:0.55rem">Monthly history</h3>
                ${monthChart(months)}
              </div>
              <div>
                <h3 style="font-size:1.2rem;margin-bottom:0.55rem">Recent transactions</h3>
                <div class="txn-list">
                  ${txns.map((t) => `
                    <div class="txn">
                      <div>
                        <strong>${t.transaction_id}</strong>
                        <small>${t.order_date ? new Date(t.order_date).toLocaleDateString() : '—'} · ${t.channel || '—'}</small>
                      </div>
                      <div style="text-align:right">
                        <strong>${formatTZS(t.invoice_amount_tzs)}</strong>
                        <small>Delay ${t.payment_delay_days || 0}d${t.is_default ? ' · default' : ''}</small>
                      </div>
                    </div>
                  `).join('') || '<div class="empty">No transactions found.</div>'}
                </div>
              </div>
            </div>
          ` : `<div class="empty">Select an SME to inspect score drivers and monthly activity.</div>`}
        </div>
      </section>

      <section class="panel metrics">
        <h3>Model validation</h3>
        <p class="sub">
          Logistic Regression baseline vs Random Forest ensemble
          ${state.metrics?.best_model ? `· production model: <strong>${state.metrics.best_model.replaceAll('_', ' ')}</strong>` : ''}
        </p>
        <div class="metrics-grid">
          ${renderModelCards()}
        </div>
      </section>
    </div>
  `
}

function renderModelCards() {
  const models = state.metrics?.models
  if (!models) return '<div class="empty">Train models to populate validation metrics.</div>'
  return Object.entries(models).map(([name, payload]) => {
    const m = payload.test_metrics
    const winner = name === state.metrics.best_model
    return `
      <div class="model-card ${winner ? 'winner' : ''}">
        <h4>${name.replaceAll('_', ' ')}${winner ? ' · selected' : ''}</h4>
        <ul>
          <li>Accuracy: ${m.accuracy.toFixed(3)}</li>
          <li>Precision: ${m.precision.toFixed(3)}</li>
          <li>Recall: ${m.recall.toFixed(3)}</li>
          <li>F1: ${m.f1.toFixed(3)}</li>
          <li>ROC-AUC: ${m.roc_auc.toFixed(3)}</li>
        </ul>
      </div>
    `
  }).join('')
}

function render() {
  if (!state.token || !state.user) {
    app.innerHTML = renderAuth()
    bindAuthEvents()
    return
  }
  if (state.view === 'sme') {
    app.innerHTML = renderSmeDashboard()
    bindSmeEvents()
    return
  }
  app.innerHTML = renderLenderDashboard()
  bindLenderEvents()
}

function bindAuthEvents() {
  document.querySelectorAll('[data-role]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.role = btn.dataset.role
      state.error = ''
      render()
    })
  })
  document.querySelectorAll('[data-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.mode = btn.dataset.mode
      state.error = ''
      render()
    })
  })
  document.querySelector('#authForm')?.addEventListener('submit', async (e) => {
    e.preventDefault()
    const form = new FormData(e.target)
    const payload = Object.fromEntries(form.entries())
    payload.role = state.role
    state.loading = true
    state.error = ''
    state.notice = ''
    render()
    try {
      const path = state.mode === 'register' ? '/auth/register' : '/auth/login'
      const data = await api(path, { method: 'POST', json: payload })
      persistSession(data.token, data.user)
      state.view = data.user.role === 'lender' ? 'lender' : 'sme'
      startIdleWatch()
      await bootAuthenticated()
    } catch (err) {
      state.error = err.message
      state.loading = false
      render()
    }
  })
}

function bindSmeEvents() {
  document.querySelector('#logoutBtn')?.addEventListener('click', logout)
  document.querySelector('#uploadForm')?.addEventListener('submit', async (e) => {
    e.preventDefault()
    const file = document.querySelector('#csvFile')?.files?.[0]
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    try {
      state.uploadResult = await api('/sme/upload-transactions', { method: 'POST', body })
      state.smeDash = await api('/sme/dashboard')
      render()
    } catch (err) {
      state.error = err.message
      alert(err.message)
    }
  })
  document.querySelector('#statementBtn')?.addEventListener('click', async (e) => {
    e.preventDefault()
    const smeId = state.smeDash?.sme?.sme_id
    if (!smeId) return
    await downloadStatement(smeId)
  })
}

function bindLenderEvents() {
  document.querySelector('#logoutBtn')?.addEventListener('click', logout)
  document.querySelector('#refreshBtn')?.addEventListener('click', () => bootAuthenticated())

  const searchInput = document.querySelector('#searchInput')
  const riskFilter = document.querySelector('#riskFilter')
  const sectorFilter = document.querySelector('#sectorFilter')
  let timer
  searchInput?.addEventListener('input', (e) => {
    clearTimeout(timer)
    timer = setTimeout(() => {
      state.filters.q = e.target.value.trim()
      loadSmes()
    }, 250)
  })
  riskFilter?.addEventListener('change', (e) => {
    state.filters.risk_band = e.target.value
    loadSmes()
  })
  sectorFilter?.addEventListener('change', (e) => {
    state.filters.sector = e.target.value
    loadSmes()
  })
  document.querySelectorAll('tr[data-id]').forEach((row) => {
    row.addEventListener('click', () => selectSme(row.dataset.id))
  })
  document.querySelector('#lenderStatementBtn')?.addEventListener('click', async (e) => {
    e.preventDefault()
    if (!state.selectedId) return
    await downloadStatement(state.selectedId)
  })
}

async function downloadStatement(smeId) {
  try {
    const res = await api(`/smes/${smeId}/statement.csv`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `estatement_${smeId}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (err) {
    alert(err.message)
  }
}

async function loadSmes() {
  const params = new URLSearchParams()
  if (state.filters.q) params.set('q', state.filters.q)
  if (state.filters.risk_band) params.set('risk_band', state.filters.risk_band)
  if (state.filters.sector) params.set('sector', state.filters.sector)
  params.set('limit', '40')
  const data = await api(`/smes?${params}`)
  state.smes = data.items
  if (!state.selectedId && state.smes[0]) {
    await selectSme(state.smes[0].sme_id, false)
  }
  render()
}

async function selectSme(id, shouldRender = true) {
  state.selectedId = id
  state.detail = await api(`/smes/${id}`)
  if (shouldRender) render()
}

async function bootAuthenticated() {
  state.loading = true
  state.error = ''
  app.innerHTML = `<div class="shell"><div class="loading">Loading VuliScore workspace…</div></div>`
  try {
    if (state.user.role === 'sme') {
      state.view = 'sme'
      state.smeDash = await api('/sme/dashboard')
    } else {
      state.view = 'lender'
      const [overview, metrics] = await Promise.all([
        api('/overview'),
        api('/metrics'),
      ])
      state.overview = overview
      state.metrics = metrics
      await loadSmes()
      return
    }
    state.loading = false
    render()
  } catch (err) {
    if (String(err.message || '').toLowerCase().includes('unauthorized') || !state.token) {
      return
    }
    app.innerHTML = `
      <div class="shell">
        <div class="error">
          <strong>Could not load dashboard.</strong>
          <p>${err.message}</p>
          <button class="btn btn-primary" id="logoutBtn" type="button">Back to login</button>
        </div>
      </div>
    `
    document.querySelector('#logoutBtn')?.addEventListener('click', logout)
  }
}

async function boot() {
  if (state.token && state.user) {
    startIdleWatch()
    try {
      const me = await api('/auth/me')
      state.user = me.user
      localStorage.setItem(USER_KEY, JSON.stringify(me.user))
      await bootAuthenticated()
      return
    } catch {
      clearSession('Session expired. Please sign in again.')
      return
    }
  }
  render()
}

boot()
