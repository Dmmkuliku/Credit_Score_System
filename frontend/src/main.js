import './style.css'

const API = '/api'

const state = {
  overview: null,
  metrics: null,
  smes: [],
  selectedId: null,
  detail: null,
  filters: { q: '', risk_band: '', sector: '' },
}

const app = document.querySelector('#app')

function formatNumber(value, digits = 0) {
  return Number(value || 0).toLocaleString('en-TZ', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  })
}

function formatTZS(value) {
  return `TZS ${formatNumber(value, 0)}`
}

async function api(path) {
  const res = await fetch(`${API}${path}`)
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `Request failed (${res.status})`)
  }
  return res.json()
}

function riskPill(band) {
  const key = (band || 'unknown').replace(/\s+/g, '_')
  return `<span class="pill ${key}">${(band || 'unknown').replace('_', ' ')}</span>`
}

function render() {
  const o = state.overview
  const selected = state.detail?.sme
  const txns = state.detail?.recent_transactions || []

  app.innerHTML = `
    <div class="shell">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true"></div>
          <div>
            <h1>VuliScore</h1>
            <p>SME value chain credit risk · Tanzania</p>
          </div>
        </div>
        <div class="top-actions">
          <button class="btn btn-ghost" id="refreshBtn" type="button">Refresh data</button>
          <a class="btn btn-primary" href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">API docs</a>
        </div>
      </header>

      <section class="hero">
        <div class="hero-copy">
          <p class="eyebrow">Ecosystem banking prototype</p>
          <h2>Credit from supply chain behaviour</h2>
          <p class="lede">
            Score Tanzanian SMEs using payment consistency, fulfillment speed,
            turnover, and network activity — not collateral alone.
          </p>
        </div>
        <div class="hero-stats">
          <div class="stat"><span>SMEs scored</span><strong>${formatNumber(o?.total_smes)}</strong></div>
          <div class="stat"><span>Transactions</span><strong>${formatNumber(o?.total_transactions)}</strong></div>
          <div class="stat"><span>Avg credit score</span><strong>${formatNumber(o?.average_credit_score, 0)}</strong></div>
          <div class="stat"><span>High / very high risk</span><strong>${formatNumber(o?.high_risk_smes)}</strong></div>
        </div>
      </section>

      <section class="layout">
        <div class="panel">
          <h3>SME risk register</h3>
          <p class="sub">Filter and inspect borrowers ranked by credit score.</p>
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
                  <th>Risk</th>
                  <th>Region</th>
                </tr>
              </thead>
              <tbody>
                ${state.smes.length ? state.smes.map((s) => `
                  <tr data-id="${s.sme_id}" class="${s.sme_id === state.selectedId ? 'active' : ''}">
                    <td>
                      <strong>${s.business_name}</strong>
                      <small style="display:block;color:var(--ink-soft)">${s.sme_id}</small>
                    </td>
                    <td>${s.sector}</td>
                    <td>${s.credit_score}</td>
                    <td>${riskPill(s.risk_band)}</td>
                    <td>${s.region}</td>
                  </tr>
                `).join('') : `<tr><td colspan="5"><div class="empty">No SMEs match these filters.</div></td></tr>`}
              </tbody>
            </table>
          </div>
        </div>

        <div class="panel">
          <h3>Borrower insight</h3>
          <p class="sub">Behavioural signals driving the score.</p>
          ${selected ? `
            <div class="detail-card">
              <div class="score-ring">
                <strong>${selected.credit_score}</strong>
                <span>${selected.business_name} · ${riskPill(selected.risk_band)}</span>
              </div>
              <div class="meta-grid">
                <div class="meta"><span>Default probability</span><strong>${(selected.default_probability * 100).toFixed(1)}%</strong></div>
                <div class="meta"><span>Account age</span><strong>${selected.account_age_months} months</strong></div>
                <div class="meta"><span>Transactions</span><strong>${selected.n_transactions}</strong></div>
                <div class="meta"><span>Counterparties</span><strong>${selected.unique_counterparties}</strong></div>
                <div class="meta"><span>Total turnover</span><strong>${formatTZS(selected.total_turnover)}</strong></div>
                <div class="meta"><span>Avg payment delay</span><strong>${selected.avg_payment_delay.toFixed(1)} days</strong></div>
              </div>
              <div class="bars">
                ${bar('Compliance', selected.compliance_score)}
                ${bar('Payment consistency', selected.payment_consistency)}
                ${bar('Late payment rate', selected.late_payment_rate, true)}
                ${bar('Txn default rate', selected.txn_default_rate, true)}
              </div>
              <div>
                <h3 style="font-size:1.2rem;margin-bottom:0.55rem">Recent transactions</h3>
                <div class="txn-list">
                  ${txns.map((t) => `
                    <div class="txn">
                      <div>
                        <strong>${t.transaction_id}</strong>
                        <small>${t.order_date ? new Date(t.order_date).toLocaleDateString() : '—'} · ${t.channel}</small>
                      </div>
                      <div style="text-align:right">
                        <strong>${formatTZS(t.invoice_amount_tzs)}</strong>
                        <small>Delay ${t.payment_delay_days}d${t.is_default ? ' · default' : ''}</small>
                      </div>
                    </div>
                  `).join('') || '<div class="empty">No transactions found.</div>'}
                </div>
              </div>
            </div>
          ` : `<div class="empty">Select an SME to inspect score drivers and recent activity.</div>`}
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

  bindEvents()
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

function bindEvents() {
  document.querySelector('#refreshBtn')?.addEventListener('click', () => loadAll())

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

async function loadAll() {
  app.innerHTML = `<div class="shell"><div class="loading">Loading VuliScore workspace…</div></div>`
  try {
    const [overview, metrics] = await Promise.all([
      api('/overview'),
      api('/metrics'),
    ])
    state.overview = overview
    state.metrics = metrics
    await loadSmes()
  } catch (err) {
    app.innerHTML = `
      <div class="shell">
        <div class="error">
          <strong>Could not reach the API.</strong>
          <p>Start the backend with <code>uvicorn app.main:app --reload</code> from <code>backend/</code>, then refresh.</p>
          <p>${err.message}</p>
        </div>
      </div>
    `
  }
}

loadAll()
