(() => {
  "use strict";

  const PAGE_SIZE = 40;

  const state = {
    provider: "all",
    signal: "all",
    timeframe: "all",
    q: "",
    unreadOnly: false,
    bookmarkedOnly: false,
    watchlistOnly: false,
    keyword: null,
    sort: "newest",
    offset: 0,
    total: 0,
    items: [],
    providers: {},
    stats: null,
    watchlist: [],
    sources: [],
    briefingText: "",
    pollTimer: null,
  };

  const SIGNALS = [
    { key: "all", label: "All" },
    { key: "security", label: "Security" },
    { key: "breaking", label: "Breaking / EOL" },
    { key: "release", label: "Releases" },
    { key: "ga", label: "GA / Launch" },
  ];

  // ---------- Helpers ----------

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatRelativeTime(isoStr) {
    if (!isoStr) return "never";
    const then = new Date(isoStr).getTime();
    if (Number.isNaN(then)) return isoStr;
    const diffSec = Math.floor((Date.now() - then) / 1000);
    if (diffSec < 0) {
      const aheadMin = Math.max(1, Math.round(Math.abs(diffSec) / 60));
      return `in ${aheadMin}m`;
    }
    if (diffSec < 60) return "just now";
    const min = Math.floor(diffSec / 60);
    if (min < 60) return `${min}m ago`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr}h ago`;
    const day = Math.floor(hr / 24);
    if (day < 30) return `${day}d ago`;
    return new Date(isoStr).toISOString().slice(0, 10);
  }

  async function api(path, options = {}) {
    const opts = {
      headers: { "Content-Type": "application/json" },
      ...options,
    };
    const res = await fetch(path, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) return res.json();
    return res.text();
  }

  function showToast(message) {
    const container = $("toastContainer");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3400);
  }

  // ---------- Theme ----------

  function initTheme() {
    const saved = localStorage.getItem("cloudpulse-theme") || "dark";
    document.documentElement.setAttribute("data-theme", saved);
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("cloudpulse-theme", next);
  }

  // ---------- Data Loading ----------

  async function loadStats() {
    const data = await api("/api/stats");
    state.stats = data;
    state.providers = data.providers || {};
    renderStats();
    renderProviderFilters();
    renderProviderSelect();
    renderSignalFilters();
    scheduleStatusPoll(data.sync?.is_syncing);
  }

  async function loadWatchlist() {
    const data = await api("/api/watchlist");
    state.watchlist = data.keywords || [];
    renderWatchlist();
  }

  async function loadItems(append = false) {
    if (!append) state.offset = 0;
    const params = new URLSearchParams({
      timeframe: state.timeframe,
      sort: state.sort,
      limit: String(PAGE_SIZE),
      offset: String(state.offset),
    });
    if (state.provider !== "all") params.set("provider", state.provider);
    if (state.signal !== "all") params.set("signal", state.signal);
    if (state.q.trim()) params.set("q", state.q.trim());
    if (state.unreadOnly) params.set("unread_only", "true");
    if (state.bookmarkedOnly) params.set("bookmarked_only", "true");
    if (state.watchlistOnly) params.set("watchlist_only", "true");
    if (state.keyword) params.set("keyword", state.keyword);

    const data = await api(`/api/items?${params.toString()}`);
    state.total = data.total;
    if (append) {
      state.items = [...state.items, ...data.items];
    } else {
      state.items = data.items;
    }
    renderActiveFilters();
    renderFeed();
  }

  async function loadSources() {
    const [srcRes, settingsRes] = await Promise.all([
      api("/api/sources"),
      api("/api/settings"),
    ]);
    state.sources = srcRes.sources || [];
    const interval = String(settingsRes.poll_interval_minutes || 30);
    const select = $("pollIntervalSelect");
    if ([...select.options].some((o) => o.value === interval)) {
      select.value = interval;
    }
    renderSourcesTable();
  }

  function scheduleStatusPoll(isSyncing) {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    const delayMs = isSyncing ? 4000 : 45000;
    state.pollTimer = setTimeout(async () => {
      const wasSyncing = state.stats?.sync?.is_syncing;
      try {
        await loadStats();
        if (wasSyncing && !state.stats?.sync?.is_syncing) {
          await loadItems(false);
        }
      } catch (_) {}
    }, delayMs);
  }

  // ---------- Rendering ----------

  function renderStats() {
    const s = state.stats;
    if (!s) return;

    $("statNew24h").textContent = s.new_24h;
    $("statAlerts7d").textContent = s.alerts_7d;
    $("statUnread").textContent = s.unread_count;
    $("statBookmarked").textContent = s.bookmarked_count;
    $("statSources").textContent = `${s.sources.healthy}/${s.sources.enabled}`;

    const errBadge = $("sourceErrorBadge");
    if (s.sources.errored > 0) {
      errBadge.textContent = String(s.sources.errored);
      errBadge.classList.remove("hidden");
    } else {
      errBadge.classList.add("hidden");
    }

    const sync = s.sync || {};
    const dot = $("syncDot");
    const statusText = $("syncStatusText");
    const syncIcon = $("syncIcon");
    const syncBtn = $("syncNowBtn");
    const syncBtnText = $("syncBtnText");

    if (sync.is_syncing) {
      dot.className = "status-dot syncing";
      statusText.textContent = "Syncing feeds...";
      syncIcon.classList.add("spinning");
      syncBtn.disabled = true;
      syncBtnText.textContent = "Syncing...";
    } else {
      dot.className = s.sources.errored > 0 ? "status-dot warn" : "status-dot";
      syncIcon.classList.remove("spinning");
      syncBtn.disabled = false;
      syncBtnText.textContent = "Sync Now";
      const last = sync.last_sync_completed_at
        ? `Synced ${formatRelativeTime(sync.last_sync_completed_at)}`
        : "Pending first sync";
      const next = sync.next_sync_at
        ? ` · Next ${formatRelativeTime(sync.next_sync_at)}`
        : "";
      statusText.textContent = `${last}${next}`;
    }
  }

  function renderProviderSelect() {
    const select = $("sourceProviderSelect");
    if (!select) return;
    const current = select.value || "custom";
    const entries = Object.entries(state.providers);
    if (!entries.length) return;
    select.innerHTML = entries
      .map(
        ([key, info]) =>
          `<option value="${escapeHtml(key)}">${escapeHtml(info.label)}</option>`
      )
      .join("");
    select.value = state.providers[current] ? current : "custom";
  }

  function renderProviderFilters() {
    const container = $("providerFilters");
    const s = state.stats;
    const byProv = s?.by_provider || {};

    const entries = [
      { key: "all", label: "All Ecosystems", color: "#64748b", count: s?.total_items ?? 0 },
      ...Object.entries(state.providers).map(([key, info]) => ({
        key,
        label: info.label,
        color: info.color,
        count: byProv[key]?.total ?? 0,
      })),
    ];

    container.innerHTML = entries
      .map(
        (p) => `
      <button type="button" class="provider-btn ${state.provider === p.key ? "active" : ""}" data-provider="${escapeHtml(p.key)}">
        <span class="provider-left">
          <span class="provider-dot" style="background:${escapeHtml(p.color)}"></span>
          <span>${escapeHtml(p.label)}</span>
        </span>
        <span class="count-pill">${p.count}</span>
      </button>`
      )
      .join("");
  }

  function renderSignalFilters() {
    const container = $("signalFilters");
    const counts = state.stats?.by_signal || {};
    container.innerHTML = SIGNALS.map((sig) => {
      const countHtml =
        sig.key === "all" ? "" : `<span>${counts[sig.key] ?? 0}</span>`;
      return `
        <button type="button" class="signal-filter-btn ${state.signal === sig.key ? "active" : ""}" data-signal="${sig.key}">
          <span>${escapeHtml(sig.label)}</span>
          ${countHtml}
        </button>`;
    }).join("");
  }

  function renderWatchlist() {
    const container = $("watchlistChips");
    $("watchlistOnlyToggle").classList.toggle("active", state.watchlistOnly);

    if (!state.watchlist.length) {
      container.innerHTML = `<span class="muted-sm">No keywords configured.</span>`;
      return;
    }

    container.innerHTML = state.watchlist
      .map(
        (w) => `
      <span class="watch-chip ${state.keyword === w.keyword ? "active" : ""}">
        <button type="button" class="watch-chip-btn" data-kw="${escapeHtml(w.keyword)}">${escapeHtml(w.keyword)}</button>
        <button type="button" class="watch-chip-del" data-del-kw="${w.id}" title="Remove keyword">&times;</button>
      </span>`
      )
      .join("");
  }

  function renderActiveFilters() {
    const bar = $("activeFiltersBar");
    const tags = [];
    if (state.provider !== "all") {
      tags.push({
        label: `Provider: ${state.providers[state.provider]?.label || state.provider}`,
        clear: () => { state.provider = "all"; },
      });
    }
    if (state.signal !== "all") {
      tags.push({
        label: `Signal: ${state.signal}`,
        clear: () => { state.signal = "all"; },
      });
    }
    if (state.timeframe !== "all") {
      tags.push({
        label: `Timeframe: ${state.timeframe}`,
        clear: () => { state.timeframe = "all"; syncToolbarControls(); },
      });
    }
    if (state.unreadOnly) {
      tags.push({
        label: "Unread only",
        clear: () => { state.unreadOnly = false; syncToolbarControls(); },
      });
    }
    if (state.bookmarkedOnly) {
      tags.push({
        label: "Bookmarked",
        clear: () => { state.bookmarkedOnly = false; syncToolbarControls(); },
      });
    }
    if (state.watchlistOnly) {
      tags.push({
        label: "Watchlist matches",
        clear: () => { state.watchlistOnly = false; renderWatchlist(); },
      });
    }
    if (state.keyword) {
      tags.push({
        label: `Keyword: "${state.keyword}"`,
        clear: () => { state.keyword = null; renderWatchlist(); },
      });
    }
    if (state.q.trim()) {
      tags.push({
        label: `Search: "${state.q.trim()}"`,
        clear: () => { state.q = ""; $("searchInput").value = ""; },
      });
    }

    if (!tags.length) {
      bar.classList.add("hidden");
      bar.innerHTML = "";
      return;
    }

    bar.classList.remove("hidden");
    bar.innerHTML = "";
    tags.forEach((tag) => {
      const el = document.createElement("span");
      el.className = "active-filter-tag";
      el.innerHTML = `<span>${escapeHtml(tag.label)}</span><button type="button" aria-label="Remove filter">&times;</button>`;
      el.querySelector("button").addEventListener("click", () => {
        tag.clear();
        renderProviderFilters();
        renderSignalFilters();
        loadItems(false);
      });
      bar.appendChild(el);
    });

    const clearAll = document.createElement("button");
    clearAll.type = "button";
    clearAll.className = "link-btn";
    clearAll.textContent = "Clear all";
    clearAll.addEventListener("click", resetFilters);
    bar.appendChild(clearAll);
  }

  function renderFeed() {
    const list = $("feedList");
    const footer = $("feedFooter");
    const summary = $("resultsSummary");

    summary.textContent =
      state.total === 0
        ? "0 matching updates"
        : `Showing ${state.items.length} of ${state.total} updates`;

    if (!state.items.length) {
      footer.classList.add("hidden");
      const syncing = state.stats?.sync?.is_syncing;
      list.innerHTML = `
        <div class="empty-state">
          <h3>${syncing ? "Fetching latest cloud & infrastructure updates..." : "No updates match your filters"}</h3>
          <p>${syncing ? "Initial feeds are being indexed in the background. Results will appear momentarily." : "Try clearing filters or click Sync Now to check for fresh announcements."}</p>
        </div>`;
      return;
    }

    list.innerHTML = state.items
      .map((item) => {
        const provInfo = state.providers[item.provider] || {
          label: item.provider.toUpperCase(),
          color: "#64748b",
        };
        const signalBadges = (item.signals || [])
          .map(
            (sig) =>
              `<span class="signal-badge signal-${escapeHtml(sig)}">${escapeHtml(sig)}</span>`
          )
          .join("");
        const kwBadges = (item.matched_keywords || [])
          .slice(0, 3)
          .map((kw) => `<span class="kw-badge">#${escapeHtml(kw)}</span>`)
          .join("");

        return `
        <article class="item-card ${item.is_read ? "is-read" : ""}" style="--provider-color:${escapeHtml(provInfo.color)}" data-item-id="${item.id}">
          <div class="item-top">
            <div class="item-badges">
              <span class="provider-badge" style="background:${escapeHtml(provInfo.color)}">${escapeHtml(provInfo.label)}</span>
              <span class="source-label">${escapeHtml(item.source_name)}</span>
              ${signalBadges}
              ${kwBadges}
            </div>
            <time class="item-time" datetime="${escapeHtml(item.published_at)}" title="${escapeHtml(item.published_at)}">
              ${escapeHtml(formatRelativeTime(item.published_at))}
            </time>
          </div>
          <h3 class="item-title">
            <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" data-open-id="${item.id}">
              ${escapeHtml(item.title)}
            </a>
          </h3>
          ${item.summary ? `<p class="item-summary">${escapeHtml(item.summary)}</p>` : ""}
          <div class="item-actions">
            <div class="item-action-group">
              <button type="button" class="action-btn ${item.is_bookmarked ? "bookmarked" : ""}" data-bookmark-id="${item.id}">
                ${item.is_bookmarked ? "★ Saved" : "☆ Save"}
              </button>
              <button type="button" class="action-btn" data-read-id="${item.id}">
                ${item.is_read ? "Mark unread" : "Mark read"}
              </button>
            </div>
            <a class="open-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" data-open-id="${item.id}">
              Read announcement ↗
            </a>
          </div>
        </article>`;
      })
      .join("");

    if (state.items.length < state.total) {
      footer.classList.remove("hidden");
    } else {
      footer.classList.add("hidden");
    }
  }

  function renderSourcesTable() {
    const tbody = $("sourcesTableBody");
    const typeLabels = {
      rss: "RSS/Atom",
      github_release: "GitHub",
      search: "Search",
    };

    tbody.innerHTML = state.sources
      .map((src) => {
        const provInfo = state.providers[src.provider] || {
          label: src.provider,
          color: "#64748b",
        };
        const statusClass =
          src.last_status === "ok"
            ? "status-ok"
            : src.last_status === "error"
            ? "status-error"
            : "status-pending";
        const statusTitle = src.last_error
          ? src.last_error
          : src.last_fetched_at
          ? `Last fetched ${src.last_fetched_at}`
          : "Not yet fetched";

        return `
        <tr data-source-id="${src.id}">
          <td>
            <div style="display:flex;align-items:center;gap:6px;margin-bottom:2px;">
              <span class="provider-dot" style="background:${escapeHtml(provInfo.color)}"></span>
              <strong>${escapeHtml(src.name)}</strong>
            </div>
            <span class="source-url-sub" title="${escapeHtml(src.search_query || src.url)}">
              ${escapeHtml(src.search_query ? `Query: ${src.search_query}` : src.url)}
            </span>
          </td>
          <td>${escapeHtml(typeLabels[src.source_type] || src.source_type)}</td>
          <td>
            <span class="status-tag ${statusClass}" title="${escapeHtml(statusTitle)}">
              ${escapeHtml(src.last_status)}
            </span>
          </td>
          <td>${src.item_count}</td>
          <td>
            <input type="checkbox" data-toggle-source="${src.id}" ${src.enabled ? "checked" : ""} aria-label="Enable ${escapeHtml(src.name)}" />
          </td>
          <td>
            <div style="display:flex;gap:4px;">
              <button type="button" class="btn btn-sm btn-ghost" data-fetch-source="${src.id}" title="Fetch now">Fetch</button>
              <button type="button" class="btn btn-sm btn-danger-ghost" data-delete-source="${src.id}" title="Delete source">Delete</button>
            </div>
          </td>
        </tr>`;
      })
      .join("");
  }

  function syncToolbarControls() {
    document.querySelectorAll("#timeframeGroup button").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tf === state.timeframe);
    });
    $("unreadToggle").classList.toggle("active", state.unreadOnly);
    $("bookmarkedToggle").classList.toggle("active", state.bookmarkedOnly);
    $("sortSelect").value = state.sort;
  }

  function resetFilters() {
    state.provider = "all";
    state.signal = "all";
    state.timeframe = "all";
    state.q = "";
    state.unreadOnly = false;
    state.bookmarkedOnly = false;
    state.watchlistOnly = false;
    state.keyword = null;
    $("searchInput").value = "";
    syncToolbarControls();
    renderProviderFilters();
    renderSignalFilters();
    renderWatchlist();
    loadItems(false);
  }

  // ---------- Modals ----------

  function openModal(id) {
    $(id).classList.remove("hidden");
  }

  function closeModal(id) {
    $(id).classList.add("hidden");
  }

  async function openBriefingModal() {
    openModal("briefingModal");
    $("briefingPreview").textContent = "Generating Markdown briefing...";
    const params = new URLSearchParams({
      timeframe: state.timeframe === "all" ? "7d" : state.timeframe,
    });
    if (state.provider !== "all") params.set("provider", state.provider);
    if (state.signal !== "all") params.set("signal", state.signal);
    if (state.bookmarkedOnly) params.set("bookmarked_only", "true");
    if (state.q.trim()) params.set("q", state.q.trim());

    try {
      const md = await api(`/api/export/briefing?${params.toString()}`);
      state.briefingText = md;
      $("briefingPreview").textContent = md;
    } catch (err) {
      $("briefingPreview").textContent = `Failed to generate briefing: ${err.message}`;
    }
  }

  // ---------- Event Wiring ----------

  function bindEvents() {
    $("themeToggleBtn").addEventListener("click", toggleTheme);

    // Sync Now
    $("syncNowBtn").addEventListener("click", async () => {
      try {
        $("syncNowBtn").disabled = true;
        $("syncBtnText").textContent = "Syncing...";
        $("syncIcon").classList.add("spinning");
        await api("/api/sync", { method: "POST" });
        showToast("Background sync started");
        setTimeout(() => loadStats(), 600);
      } catch (err) {
        showToast(`Sync failed: ${err.message}`);
        loadStats();
      }
    });

    // KPI quick filters
    $("kpi24h").addEventListener("click", () => {
      state.timeframe = state.timeframe === "24h" ? "all" : "24h";
      syncToolbarControls();
      loadItems(false);
    });

    $("kpiAlerts").addEventListener("click", () => {
      state.signal = state.signal === "security" ? "breaking" : state.signal === "breaking" ? "all" : "security";
      state.timeframe = state.signal === "all" ? "all" : "7d";
      syncToolbarControls();
      renderSignalFilters();
      loadItems(false);
    });

    $("kpiUnread").addEventListener("click", () => {
      state.unreadOnly = !state.unreadOnly;
      syncToolbarControls();
      loadItems(false);
    });

    $("kpiBookmarked").addEventListener("click", () => {
      state.bookmarkedOnly = !state.bookmarkedOnly;
      syncToolbarControls();
      loadItems(false);
    });

    $("kpiSources").addEventListener("click", async () => {
      openModal("sourcesModal");
      await loadSources();
    });

    // Provider filter delegation
    $("providerFilters").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-provider]");
      if (!btn) return;
      state.provider = btn.dataset.provider;
      renderProviderFilters();
      loadItems(false);
    });

    // Signal filter delegation
    $("signalFilters").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-signal]");
      if (!btn) return;
      state.signal = btn.dataset.signal;
      renderSignalFilters();
      loadItems(false);
    });

    // Watchlist
    $("watchlistOnlyToggle").addEventListener("click", () => {
      state.watchlistOnly = !state.watchlistOnly;
      if (state.watchlistOnly) state.keyword = null;
      renderWatchlist();
      loadItems(false);
    });

    $("watchlistChips").addEventListener("click", async (e) => {
      const kwBtn = e.target.closest("[data-kw]");
      if (kwBtn) {
        const kw = kwBtn.dataset.kw;
        state.keyword = state.keyword === kw ? null : kw;
        state.watchlistOnly = false;
        renderWatchlist();
        loadItems(false);
        return;
      }
      const delBtn = e.target.closest("[data-del-kw]");
      if (delBtn) {
        const id = Number(delBtn.dataset.delKw);
        try {
          await api(`/api/watchlist/${id}`, { method: "DELETE" });
          await loadWatchlist();
          loadItems(false);
        } catch (err) {
          showToast(err.message);
        }
      }
    });

    $("watchlistForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("watchlistInput");
      const kw = input.value.trim();
      if (kw.length < 2) return;
      try {
        await api("/api/watchlist", {
          method: "POST",
          body: JSON.stringify({ keyword: kw }),
        });
        input.value = "";
        await loadWatchlist();
        loadItems(false);
        showToast(`Added "${kw}" to watchlist`);
      } catch (err) {
        showToast(err.message);
      }
    });

    // Search debounce
    let searchTimer = null;
    $("searchInput").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.q = e.target.value;
        loadItems(false);
      }, 220);
    });

    // Keyboard shortcut "/" to focus search, Escape to close modals
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
        e.preventDefault();
        $("searchInput").focus();
      } else if (e.key === "Escape") {
        closeModal("sourcesModal");
        closeModal("briefingModal");
      }
    });

    // Timeframe segmented buttons
    $("timeframeGroup").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-tf]");
      if (!btn) return;
      state.timeframe = btn.dataset.tf;
      syncToolbarControls();
      loadItems(false);
    });

    $("unreadToggle").addEventListener("click", () => {
      state.unreadOnly = !state.unreadOnly;
      syncToolbarControls();
      loadItems(false);
    });

    $("bookmarkedToggle").addEventListener("click", () => {
      state.bookmarkedOnly = !state.bookmarkedOnly;
      syncToolbarControls();
      loadItems(false);
    });

    $("sortSelect").addEventListener("change", (e) => {
      state.sort = e.target.value;
      loadItems(false);
    });

    $("markVisibleReadBtn").addEventListener("click", async () => {
      const unreadIds = state.items.filter((i) => !i.is_read).map((i) => i.id);
      if (!unreadIds.length) {
        showToast("All visible items are already read");
        return;
      }
      await api("/api/items/mark-read", {
        method: "POST",
        body: JSON.stringify({ item_ids: unreadIds }),
      });
      await Promise.all([loadItems(false), loadStats()]);
      showToast(`Marked ${unreadIds.length} items as read`);
    });

    $("loadMoreBtn").addEventListener("click", () => {
      state.offset += PAGE_SIZE;
      loadItems(true);
    });

    // Feed card interactions
    $("feedList").addEventListener("click", async (e) => {
      const bmBtn = e.target.closest("[data-bookmark-id]");
      if (bmBtn) {
        const id = Number(bmBtn.dataset.bookmarkId);
        const item = state.items.find((i) => i.id === id);
        if (!item) return;
        const updated = await api(`/api/items/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_bookmarked: !item.is_bookmarked }),
        });
        Object.assign(item, updated);
        renderFeed();
        loadStats();
        return;
      }

      const readBtn = e.target.closest("[data-read-id]");
      if (readBtn) {
        const id = Number(readBtn.dataset.readId);
        const item = state.items.find((i) => i.id === id);
        if (!item) return;
        const updated = await api(`/api/items/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_read: !item.is_read }),
        });
        Object.assign(item, updated);
        renderFeed();
        loadStats();
        return;
      }

      const openLink = e.target.closest("[data-open-id]");
      if (openLink) {
        const id = Number(openLink.dataset.openId);
        const item = state.items.find((i) => i.id === id);
        if (item && !item.is_read) {
          api(`/api/items/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ is_read: true }),
          }).then((updated) => {
            Object.assign(item, updated);
            renderFeed();
            loadStats();
          });
        }
      }
    });

    // Modals open/close
    $("sourcesBtn").addEventListener("click", async () => {
      openModal("sourcesModal");
      await loadSources();
    });

    $("briefingBtn").addEventListener("click", openBriefingModal);

    document.querySelectorAll(".close-modal").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });

    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) backdrop.classList.add("hidden");
      });
    });

    // Save poll interval
    $("saveIntervalBtn").addEventListener("click", async () => {
      const minutes = Number($("pollIntervalSelect").value);
      try {
        await api("/api/settings", {
          method: "PATCH",
          body: JSON.stringify({ poll_interval_minutes: minutes }),
        });
        showToast(`Polling interval set to every ${minutes} minutes`);
        loadStats();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Dynamic placeholder when changing source type
    $("sourceTypeSelect").addEventListener("change", (e) => {
      const val = e.target.value;
      const label = $("sourceTargetLabel");
      const input = $("sourceTargetInput");
      if (val === "github_release") {
        label.textContent = "GitHub Repository (owner/repo)";
        input.placeholder = "opentofu/opentofu";
      } else if (val === "search") {
        label.textContent = "Search Query (monitored periodically via Google News RSS)";
        input.placeholder = '"Cloudflare Workers" OR "Terraform state"';
      } else {
        label.textContent = "Feed URL (RSS or Atom)";
        input.placeholder = "https://kubernetes.io/feed.xml";
      }
    });

    // Add new source
    $("addSourceForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = $("addSourceError");
      errBox.classList.add("hidden");
      const btn = $("addSourceSubmitBtn");
      btn.disabled = true;
      btn.textContent = "Adding...";
      try {
        const payload = {
          name: $("sourceNameInput").value.trim(),
          provider: $("sourceProviderSelect").value,
          source_type: $("sourceTypeSelect").value,
          target: $("sourceTargetInput").value.trim(),
          fetch_now: true,
        };
        const res = await api("/api/sources", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        $("sourceNameInput").value = "";
        $("sourceTargetInput").value = "";
        await Promise.all([loadSources(), loadStats(), loadItems(false)]);
        const fetched = res.fetch_result?.new_items ?? 0;
        showToast(`Source added (${fetched} updates fetched)`);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      } finally {
        btn.disabled = false;
        btn.textContent = "Add & Fetch";
      }
    });

    // Sources table actions
    $("sourcesTableBody").addEventListener("change", async (e) => {
      const toggle = e.target.closest("[data-toggle-source]");
      if (!toggle) return;
      const id = Number(toggle.dataset.toggleSource);
      try {
        await api(`/api/sources/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ enabled: toggle.checked }),
        });
        await Promise.all([loadStats(), loadItems(false)]);
      } catch (err) {
        showToast(err.message);
        toggle.checked = !toggle.checked;
      }
    });

    $("sourcesTableBody").addEventListener("click", async (e) => {
      const fetchBtn = e.target.closest("[data-fetch-source]");
      if (fetchBtn) {
        const id = Number(fetchBtn.dataset.fetchSource);
        fetchBtn.disabled = true;
        fetchBtn.textContent = "...";
        try {
          const res = await api(`/api/sources/${id}/fetch`, { method: "POST" });
          await Promise.all([loadSources(), loadStats(), loadItems(false)]);
          showToast(
            res.status === "ok"
              ? `Fetched ${res.name} (${res.new_items} new)`
              : `Error fetching ${res.name}`
          );
        } catch (err) {
          showToast(err.message);
        }
        return;
      }

      const delBtn = e.target.closest("[data-delete-source]");
      if (delBtn) {
        const id = Number(delBtn.dataset.deleteSource);
        if (!confirm("Delete this source and all of its stored updates?")) return;
        try {
          await api(`/api/sources/${id}`, { method: "DELETE" });
          await Promise.all([loadSources(), loadStats(), loadItems(false)]);
          showToast("Source removed");
        } catch (err) {
          showToast(err.message);
        }
      }
    });

    // Briefing Copy / Download
    $("copyBriefingBtn").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(state.briefingText);
        showToast("Briefing copied to clipboard");
      } catch (_) {
        showToast("Clipboard blocked — copy manually from preview");
      }
    });

    $("downloadBriefingBtn").addEventListener("click", () => {
      const blob = new Blob([state.briefingText], { type: "text/markdown" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `cloudpulse-briefing-${new Date().toISOString().slice(0, 10)}.md`;
      a.click();
      URL.revokeObjectURL(url);
    });
  }

  // ---------- Boot ----------

  async function init() {
    initTheme();
    bindEvents();
    await Promise.all([loadStats(), loadWatchlist(), loadItems(false)]);
  }

  init();
})();
