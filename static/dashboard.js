/* DeepSeek V4 用量监控 — 仪表盘 */

let dailyChart = null, modelChart = null, currentPage = 1, autoTimer = null;

// ── 配色 ──
const C = {
  bg: '#0a0a0f', panel: '#111118',
  indigo: '#6366f1', amber: '#f59e0b', green: '#10b981',
  cyan: '#06b6d4', red: '#ef4444', grid: '#1e1e2e',
  text: '#e4e4ec', muted: '#8888a0',
};
Chart.defaults.color = C.muted;
Chart.defaults.borderColor = C.grid;
Chart.defaults.font.family = "'JetBrains Mono','Cascadia Code',monospace";
Chart.defaults.font.size = 11;

// ── 初始化 ──
document.addEventListener('DOMContentLoaded', () => {
  updateAll();
  autoTimer = setInterval(updateAll, 30000);
  document.getElementById('autoRefresh').addEventListener('change', (e) => {
    e.target.checked ? (autoTimer = setInterval(updateAll, 30000)) : clearInterval(autoTimer);
  });
  document.getElementById('dateRange').addEventListener('change', updateAll);
});
function getDays() { return document.getElementById('dateRange').value; }

// ── 概览卡片 + Token明细 ──

async function fetchSummary() {
  const res = await fetch('/api/stats/summary');
  const s = await res.json();
  const dot = document.getElementById('statusDot');
  dot.style.background = s.total_requests > 0 ? C.green : C.muted;

  // 四大卡片
  document.getElementById('todayTokens').textContent = (s.today_tokens || 0).toLocaleString();
  document.getElementById('todayRequests').textContent = `${s.today_requests || 0} 次请求`;
  document.getElementById('todayCost').textContent = `$${(s.today_cost || 0).toFixed(4)}`;
  document.getElementById('weekCost').textContent = `本周 $${(s.week_cost || 0).toFixed(4)}`;
  document.getElementById('monthTokens').textContent = (s.month_tokens || 0).toLocaleString();
  document.getElementById('monthCost').textContent = `费用 $${(s.month_cost || 0).toFixed(4)}`;
  document.getElementById('totalRequests').textContent = (s.total_requests || 0).toLocaleString();
  document.getElementById('totalCost').textContent = `累计 $${(s.total_cost || 0).toFixed(4)}`;

  // Token 类型明细
  const totalPrompt = s.total_prompt_tokens || 0;
  const totalComp = s.total_completion_tokens || 0;
  const totalCached = s.total_cached_tokens || 0;
  const totalReasoning = s.total_reasoning_tokens || 0;
  const totalAll = totalPrompt + totalComp;

  document.getElementById('totalPrompt').textContent = totalPrompt.toLocaleString();
  document.getElementById('totalCompletion').textContent = totalComp.toLocaleString();
  document.getElementById('totalCached').textContent = totalCached.toLocaleString();
  document.getElementById('totalReasoning').textContent = totalReasoning.toLocaleString();

  // 缓存命中率
  const cacheRate = totalAll > 0 ? ((totalCached / totalAll) * 100).toFixed(1) : '0.0';
  document.getElementById('cacheRate').textContent = `命中率 ${cacheRate}%`;
}

// ── 每日趋势图 ──

async function fetchDaily() {
  const days = getDays();
  const res = await fetch(`/api/stats/daily?days=${days}`);
  const data = await res.json();
  const ctx = document.getElementById('dailyChart').getContext('2d');
  if (dailyChart) dailyChart.destroy();

  dailyChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: data.map((d) => d.date),
      datasets: [
        {
          label: 'Token 消耗',
          data: data.map((d) => d.tokens || 0),
          backgroundColor: data.map(() => C.indigo + '99'),
          borderColor: data.map(() => C.indigo),
          borderWidth: 1, borderRadius: 2, yAxisID: 'y',
        },
        {
          label: '费用 ($)',
          data: data.map((d) => d.cost || 0),
          type: 'line',
          borderColor: C.amber, backgroundColor: C.amber + '22',
          borderWidth: 1.5, pointRadius: 2, pointBackgroundColor: C.amber,
          tension: 0.2, fill: true, yAxisID: 'y1',
        },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { intersect: false, mode: 'index' },
      plugins: {
        legend: { labels: { color: C.muted, boxWidth: 10, padding: 14, usePointStyle: true } },
        tooltip: { backgroundColor: C.panel, titleColor: C.text, bodyColor: C.muted, borderColor: C.grid, borderWidth: 1 },
      },
      scales: {
        x: { ticks: { color: C.muted, maxTicksLimit: 14 }, grid: { color: C.grid + '44' } },
        y: { type: 'linear', position: 'left', title: { display: true, text: 'Token 数', color: C.indigo }, ticks: { color: C.muted }, grid: { color: C.grid + '44' } },
        y1: { type: 'linear', position: 'right', title: { display: true, text: '费用 ($)', color: C.amber }, ticks: { color: C.muted }, grid: { display: false } },
      },
    },
  });
}

// ── 模型分布 ──

async function fetchByModel() {
  const days = getDays();
  const res = await fetch(`/api/stats/by-model?days=${days}`);
  const data = await res.json();

  // 模型列表
  const listEl = document.getElementById('modelList');
  if (!data.length) {
    listEl.innerHTML = '<div class="empty-state">暂无模型数据</div>';
  } else {
    const colors = [C.green, C.indigo, C.amber, C.cyan];
    const totalTok = data.reduce((s, m) => s + (m.tokens || 0), 0) || 1;
    listEl.innerHTML = data.map((m, i) => {
      const badgeClass = (m.model || '').toLowerCase().includes('pro') ? 'badge-pro' : 'badge-flash';
      const pct = ((m.tokens / totalTok) * 100).toFixed(1);
      return `<div class="model-row">
        <span class="model-badge ${badgeClass}">${esc(m.model)}</span>
        <span>${(m.tokens||0).toLocaleString()} Token</span>
        <span class="model-meta">$${m.cost||0} (${pct}%)</span>
      </div>`;
    }).join('');
  }

  // 环形图
  const ctx = document.getElementById('modelChart').getContext('2d');
  if (modelChart) modelChart.destroy();
  const palette = ['#10b981', '#6366f1', '#f59e0b', '#06b6d4', '#ef4444', '#8b5cf6'];
  modelChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: data.map((d) => d.model),
      datasets: [{ data: data.map((d) => d.tokens), backgroundColor: palette.slice(0, data.length), borderColor: C.panel, borderWidth: 2 }],
    },
    options: {
      responsive: true, maintainAspectRatio: false, cutout: '62%',
      plugins: {
        legend: { position: 'bottom', labels: { color: C.muted, padding: 14, boxWidth: 8, usePointStyle: true } },
        tooltip: {
          backgroundColor: C.panel, titleColor: C.text, bodyColor: C.muted, borderColor: C.grid, borderWidth: 1,
          callbacks: { label: (ctx) => ` ${ctx.label}: ${ctx.raw.toLocaleString()} Token` },
        },
      },
    },
  });
}

// ── 调用明细表 ──

async function fetchHistory(page = 1) {
  currentPage = page;
  const res = await fetch(`/api/stats/history?page=${page}&limit=50`);
  const data = await res.json();
  const tbody = document.getElementById('historyBody');

  if (!data.records || !data.records.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="empty-state">暂无调用记录 — 请将 API 请求指向 http://127.0.0.1:8000/v1</td></tr>`;
    document.getElementById('pagination').innerHTML = '';
    return;
  }

  tbody.innerHTML = data.records.map((r) => {
    const status = r.status_code === 200
      ? `<span class="status-ok">200</span>`
      : `<span class="status-err">${r.status_code || 'ERR'}</span>`;
    const cost = r.total_cost != null ? `$${Number(r.total_cost).toFixed(5)}` : '--';
    const cached = r.cached_tokens > 0 ? `<span class="cache-hit">${r.cached_tokens.toLocaleString()}</span>` : '0';
    return `<tr>
      <td>${(r.created_at || '--').substring(0,16)}</td>
      <td>${esc(r.model)}</td>
      <td>${(r.prompt_tokens || 0).toLocaleString()}</td>
      <td>${(r.completion_tokens || 0).toLocaleString()}</td>
      <td>${cached}</td>
      <td>${(r.reasoning_tokens || 0).toLocaleString()}</td>
      <td style="color:${(r.total_tokens||0)>50000?'#f59e0b':'#e4e4ec'}">${(r.total_tokens || 0).toLocaleString()}</td>
      <td>${r.duration_ms != null ? r.duration_ms + 'ms' : '--'}</td>
      <td>${cost}</td>
      <td>${status}</td>
    </tr>`;
  }).join('');

  const totalPages = Math.ceil(data.total / data.page_size) || 1;
  document.getElementById('pagination').innerHTML = `
    <button ${currentPage <= 1 ? 'disabled' : ''} onclick="fetchHistory(${currentPage - 1})">上一页</button>
    <span>第 ${currentPage}/${totalPages} 页 (共 ${data.total} 条)</span>
    <button ${currentPage >= totalPages ? 'disabled' : ''} onclick="fetchHistory(${currentPage + 1})">下一页</button>
  `;
}

// ── 工具 ──

function esc(s) {
  const d = document.createElement('div');
  d.textContent = (s || '');
  return d.innerHTML;
}

function updateAll() {
  fetchSummary();
  fetchDaily();
  fetchByModel();
  fetchHistory(currentPage);
}
