(function () {
  "use strict";

  const POLL_MS = 5000;

  const el = {
    statusPill: document.getElementById("statusPill"),
    statusText: document.getElementById("statusText"),
    summonerName: document.getElementById("summonerName"),
    summonerLevel: document.getElementById("summonerLevel"),
    hero: document.getElementById("hero"),
    netLp: document.getElementById("netLp"),
    rankDisplay: document.getElementById("rankDisplay"),
    wins: document.getElementById("wins"),
    losses: document.getElementById("losses"),
    winRate: document.getElementById("winRate"),
    hoursPlayed: document.getElementById("hoursPlayed"),
    logList: document.getElementById("logList"),
    logEmpty: document.getElementById("logEmpty"),
    trackingSince: document.getElementById("trackingSince"),
    offlineToggle: document.getElementById("offlineToggle"),
    statusInput: document.getElementById("statusInput"),
    statusSaveBtn: document.getElementById("statusSaveBtn"),
    presenceFeedback: document.getElementById("presenceFeedback"),
    randomBgBtn: document.getElementById("randomBgBtn"),
    skinFilter: document.getElementById("skinFilter"),
    skinGrid: document.getElementById("skinGrid"),
    skinEmpty: document.getElementById("skinEmpty"),
    backgroundFeedback: document.getElementById("backgroundFeedback"),
  };

  let lastRendered = {};
  let wasConnected = false;
  let currentAvailability = null;
  let skinsLoaded = false;
  let selectedSkinId = null;

  function setText(node, text) {
    if (node.textContent !== text) {
      node.textContent = text;
      return true;
    }
    return false;
  }

  function flash(node) {
    node.classList.remove("flash");
    // Force reflow so the animation can retrigger.
    void node.offsetWidth;
    node.classList.add("flash");
  }

  function formatSignedLp(n) {
    if (n > 0) return "+" + n;
    return String(n);
  }

  function formatHours(totalSeconds) {
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    if (hours === 0 && minutes === 0) return "0m";
    if (hours === 0) return minutes + "m";
    return hours + "h " + minutes + "m";
  }

  function formatDuration(seconds) {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return m + ":" + String(s).padStart(2, "0");
  }

  function formatRelativeTime(isoString) {
    const then = new Date(isoString).getTime();
    const diffMs = Date.now() - then;
    const diffMin = Math.floor(diffMs / 60000);
    if (diffMin < 1) return "just now";
    if (diffMin < 60) return diffMin + "m ago";
    const diffHr = Math.floor(diffMin / 60);
    if (diffHr < 24) return diffHr + "h ago";
    const diffDay = Math.floor(diffHr / 24);
    return diffDay + "d ago";
  }

  function formatTrackingSince(isoString) {
    if (!isoString) return "";
    const d = new Date(isoString);
    const formatted = d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
    return "Tracking since " + formatted;
  }

  function renderConnection(data) {
    if (data.connected) {
      el.statusPill.dataset.state = "connected";
      setText(el.statusText, "Connected");
    } else {
      el.statusPill.dataset.state = "waiting";
      setText(el.statusText, "Waiting for League Client");
    }

    if (data.connected && data.summoner_name) {
      setText(el.summonerName, data.summoner_name);
      setText(el.summonerLevel, data.summoner_level ? "Lv. " + data.summoner_level : "");
    } else {
      setText(el.summonerName, "");
      setText(el.summonerLevel, "");
    }
  }

  function renderHero(data) {
    if (!data.connected) {
      el.hero.dataset.sign = "neutral";
      setText(el.netLp, "\u2014");
      setText(el.rankDisplay, "Waiting for League Client\u2026");
      return;
    }

    if (!data.rank_established) {
      el.hero.dataset.sign = "neutral";
      setText(el.netLp, "\u2014");
      setText(el.rankDisplay, "Unranked \u2014 complete placements to begin tracking");
      return;
    }

    const netLp = data.net_lp;
    const sign = netLp > 0 ? "positive" : netLp < 0 ? "negative" : "neutral";
    el.hero.dataset.sign = sign;

    const text = formatSignedLp(netLp);
    if (lastRendered.net_lp !== undefined && lastRendered.net_lp !== netLp) {
      flash(el.netLp);
    }
    setText(el.netLp, text);
    setText(el.rankDisplay, data.rank_display);
  }

  function renderStats(data) {
    const winsText = data.connected ? String(data.wins) : "\u2014";
    const lossesText = data.connected ? String(data.losses) : "\u2014";
    const winRateText = data.connected && data.win_rate !== null ? data.win_rate + "%" : "\u2014";
    const hoursText = data.connected ? formatHours(data.seconds_played) : "\u2014";

    if (lastRendered.wins !== undefined && lastRendered.wins !== data.wins) flash(el.wins);
    if (lastRendered.losses !== undefined && lastRendered.losses !== data.losses) flash(el.losses);

    setText(el.wins, winsText);
    setText(el.losses, lossesText);
    setText(el.winRate, winRateText);
    setText(el.hoursPlayed, hoursText);
  }

  function renderLog(data) {
    const games = data.recent_games || [];
    if (games.length === 0) {
      el.logEmpty.style.display = "";
      const rows = el.logList.querySelectorAll(".log-row");
      rows.forEach((r) => r.remove());
      return;
    }

    el.logEmpty.style.display = "none";
    el.logList.querySelectorAll(".log-row").forEach((r) => r.remove());

    games.forEach((game) => {
      const row = document.createElement("div");
      row.className = "log-row " + (game.result === "win" ? "win" : "loss");
      row.innerHTML =
        '<span class="log-badge">' + (game.result === "win" ? "WIN" : "LOSS") + "</span>" +
        '<span class="log-delta">' + formatSignedLp(game.lp_delta) + " LP</span>" +
        '<span class="log-rank">' + game.rank_after + "</span>" +
        '<span class="log-duration">' + formatDuration(game.duration_seconds) + "</span>" +
        '<span class="log-time">' + formatRelativeTime(game.timestamp) + "</span>";
      el.logList.appendChild(row);
    });
  }

  function render(data) {
    renderConnection(data);
    renderHero(data);
    renderStats(data);
    renderLog(data);
    setText(el.trackingSince, formatTrackingSince(data.tracking_since));
    lastRendered = data;
  }

  // ---------- presence ----------

  function showFeedback(node, message, kind) {
    node.textContent = message || "";
    node.classList.remove("error", "success");
    if (kind) node.classList.add(kind);
  }

  function renderPresence(data) {
    const connected = data.connected;
    el.offlineToggle.disabled = !connected;
    el.statusInput.disabled = !connected;
    el.statusSaveBtn.disabled = !connected;

    if (!connected) return;

    currentAvailability = data.availability;
    const isOffline = data.availability === "offline";
    el.offlineToggle.setAttribute("aria-checked", String(isOffline));

    // Don't clobber the input while the user is actively typing in it.
    if (document.activeElement !== el.statusInput) {
      el.statusInput.value = data.status_message || "";
    }
  }

  async function fetchPresence() {
    try {
      const res = await fetch("/api/presence", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      renderPresence(data);
    } catch (err) {
      // Silent — the main poll loop already surfaces connection issues.
    }
  }

  async function togglePresence() {
    if (el.offlineToggle.disabled) return;
    const target = currentAvailability === "offline" ? "chat" : "offline";
    el.offlineToggle.disabled = true;
    try {
      const res = await fetch("/api/presence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ availability: target }),
      });
      const data = await res.json();
      if (!res.ok) {
        showFeedback(el.presenceFeedback, data.error || "Couldn't update presence.", "error");
      } else {
        renderPresence(data);
        showFeedback(el.presenceFeedback, target === "offline" ? "Appearing offline." : "Back online.", "success");
      }
    } catch (err) {
      showFeedback(el.presenceFeedback, "Couldn't reach the tracker.", "error");
    } finally {
      el.offlineToggle.disabled = false;
    }
  }

  async function saveStatusMessage() {
    el.statusSaveBtn.disabled = true;
    try {
      const res = await fetch("/api/presence", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status_message: el.statusInput.value }),
      });
      const data = await res.json();
      if (!res.ok) {
        showFeedback(el.presenceFeedback, data.error || "Couldn't save status.", "error");
      } else {
        showFeedback(el.presenceFeedback, "Status saved.", "success");
      }
    } catch (err) {
      showFeedback(el.presenceFeedback, "Couldn't reach the tracker.", "error");
    } finally {
      el.statusSaveBtn.disabled = false;
    }
  }

  el.offlineToggle.addEventListener("click", togglePresence);
  el.statusSaveBtn.addEventListener("click", saveStatusMessage);
  el.statusInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") saveStatusMessage();
  });

  // ---------- profile background ----------

  function renderSkins(data) {
    el.randomBgBtn.disabled = !data.connected;
    el.skinFilter.disabled = !data.connected;

    if (!data.connected) {
      el.skinEmpty.style.display = "";
      setText(el.skinEmpty, "Connect the League client to load your owned skins.");
      return;
    }
    if (data.error) {
      el.skinEmpty.style.display = "";
      setText(el.skinEmpty, data.error);
      return;
    }
    if (!data.skins || data.skins.length === 0) {
      el.skinEmpty.style.display = "";
      setText(el.skinEmpty, "No owned skins found.");
      return;
    }

    el.skinEmpty.style.display = "none";
    el.skinGrid.querySelectorAll(".skin-item").forEach((n) => n.remove());

    data.skins.forEach((skin) => {
      const item = document.createElement("button");
      item.className = "skin-item" + (skin.id === data.current_background_skin_id ? " selected" : "");
      item.dataset.skinId = String(skin.id);
      item.dataset.name = (skin.name || "").toLowerCase();
      item.title = skin.name || "";
      item.innerHTML =
        (skin.tile_url ? '<img src="' + skin.tile_url + '" loading="lazy" alt="">' : "") +
        '<span class="skin-name">' + (skin.name || "") + "</span>";
      el.skinGrid.appendChild(item);
    });

    if (data.current_background_skin_id != null) {
      selectedSkinId = data.current_background_skin_id;
    }
  }

  async function fetchSkins() {
    try {
      const res = await fetch("/api/skins", { cache: "no-store" });
      const data = await res.json();
      renderSkins(data);
      skinsLoaded = Boolean(data.connected && data.skins && data.skins.length);
    } catch (err) {
      // main poll loop surfaces connectivity issues
    }
  }

  async function setBackground(skinId) {
    showFeedback(el.backgroundFeedback, "Setting background\u2026", null);
    try {
      const res = await fetch("/api/background", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skin_id: skinId }),
      });
      const data = await res.json();
      if (!res.ok) {
        showFeedback(el.backgroundFeedback, data.error || "Couldn't set background.", "error");
        return;
      }
      selectedSkinId = skinId;
      el.skinGrid.querySelectorAll(".skin-item").forEach((n) => {
        n.classList.toggle("selected", Number(n.dataset.skinId) === skinId);
      });
      showFeedback(el.backgroundFeedback, "Background updated.", "success");
    } catch (err) {
      showFeedback(el.backgroundFeedback, "Couldn't reach the tracker.", "error");
    }
  }

  el.skinGrid.addEventListener("click", (e) => {
    const item = e.target.closest(".skin-item");
    if (!item) return;
    setBackground(Number(item.dataset.skinId));
  });

  el.skinFilter.addEventListener("input", () => {
    const query = el.skinFilter.value.trim().toLowerCase();
    el.skinGrid.querySelectorAll(".skin-item").forEach((item) => {
      item.classList.toggle("hidden", query.length > 0 && !item.dataset.name.includes(query));
    });
  });

  el.randomBgBtn.addEventListener("click", () => {
    const visible = Array.from(el.skinGrid.querySelectorAll(".skin-item:not(.hidden)"));
    if (visible.length === 0) return;
    const pick = visible[Math.floor(Math.random() * visible.length)];
    setBackground(Number(pick.dataset.skinId));
    pick.scrollIntoView({ block: "center", behavior: "smooth" });
  });

  // ---------- main poll loop ----------

  async function poll() {
    try {
      const res = await fetch("/api/stats", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      render(data);

      await fetchPresence();
      if (data.connected && !wasConnected && !skinsLoaded) {
        fetchSkins();
      }
      wasConnected = data.connected;
    } catch (err) {
      el.statusPill.dataset.state = "waiting";
      setText(el.statusText, "Cannot reach tracker");
    }
  }

  poll();
  setInterval(poll, POLL_MS);
})();
