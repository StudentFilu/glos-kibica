(function () {
  "use strict";

  const PAGE = document.body.dataset.page || "portal";
  let latestState = null;
  let ws = null;
  let eventSource = null;
  let reconnectTimer = null;

  function getVoterId(channel) {
    const key = `gtvk_voter_${channel}`;
    let id = sessionStorage.getItem(key);
    if (!id) {
      id = `${channel}-${Math.random().toString(36).slice(2, 10)}`;
      sessionStorage.setItem(key, id);
    }
    return id;
  }

  async function apiPost(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Błąd żądania");
    }
    return data;
  }

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatClockMMSS(totalSec) {
    const clean = Math.max(0, Math.floor(Number(totalSec) || 0));
    const m = Math.floor(clean / 60);
    const s = clean % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function renderMatchStatsBarsHTML(matchStats, matchInfo, lang) {
    const ms = matchStats || {};
    const h = ms.home || { possession: 50, shots: 0, shots_on_target: 0, corners: 0, yellow_cards: 0, red_cards: 0 };
    const a = ms.away || { possession: 50, shots: 0, shots_on_target: 0, corners: 0, yellow_cards: 0, red_cards: 0 };
    const labelsMap = {
      pl: { pos: "Posiadanie piłki", shots: "Strzały", sot: "Strzały celne", cor: "Rzuty rożne", yc: "🟨 Żółte kartki", rc: "🟥 Czerwone kartki" },
      sv: { pos: "Bollinnehav", shots: "Skott", sot: "Skott på mål", cor: "Hörnor", yc: "🟨 Gula kort", rc: "🟥 Röda kort" },
      de: { pos: "Ballbesitz", shots: "Schüsse", sot: "Aufs Tor", cor: "Ecken", yc: "🟨 Gelbe Karten", rc: "🟥 Rote Karten" },
      es: { pos: "Posesión", shots: "Tiros", sot: "A puerta", cor: "Córners", yc: "🟨 Amarillas", rc: "🟥 Rojas" },
      en: { pos: "Possession", shots: "Shots", sot: "On target", cor: "Corners", yc: "🟨 Yellow cards", rc: "🟥 Red cards" },
    };
    const L = labelsMap[lang] || labelsMap.pl;
    const rows = [
      { label: L.pos, hv: h.possession ?? 50, av: a.possession ?? 50, suffix: "%" },
      { label: L.shots, hv: h.shots ?? 0, av: a.shots ?? 0, suffix: "" },
      { label: L.sot, hv: h.shots_on_target ?? 0, av: a.shots_on_target ?? 0, suffix: "" },
      { label: L.cor, hv: h.corners ?? 0, av: a.corners ?? 0, suffix: "" },
      { label: L.yc, hv: h.yellow_cards ?? 0, av: a.yellow_cards ?? 0, suffix: "" },
      { label: L.rc, hv: h.red_cards ?? 0, av: a.red_cards ?? 0, suffix: "" },
    ];
    return rows
      .map((r) => {
        const sum = Number(r.hv) + Number(r.av);
        const hPct = sum > 0 ? Math.round((Number(r.hv) / sum) * 100) : 50;
        const aPct = sum > 0 ? 100 - hPct : 50;
        return `
          <div class="fan-stat-row">
            <div class="fan-stat-row-head tabular">
              <strong>${escapeHtml(r.hv)}${r.suffix}</strong>
              <span class="stat-mid-lbl">${escapeHtml(r.label)}</span>
              <strong>${escapeHtml(r.av)}${r.suffix}</strong>
            </div>
            <div class="fan-stat-track">
              <div class="fan-stat-fill-home" style="width:${hPct}%"></div>
              <div class="fan-stat-fill-away" style="width:${aPct}%"></div>
            </div>
          </div>`;
      })
      .join("");
  }

  function buildReplayPitchSVG(km) {
    const rp = (km && km.replay) || { start_x: 50, start_y: 50, mid_x: 72, mid_y: 40, end_x: 92, end_y: 50 };
    const sx = (Number(rp.start_x) || 50) * 3.2;
    const sy = (Number(rp.start_y) || 50) * 1.8;
    const mx = (Number(rp.mid_x) || 72) * 3.2;
    const my = (Number(rp.mid_y) || 40) * 1.8;
    const ex = (Number(rp.end_x) || 92) * 3.2;
    const ey = (Number(rp.end_y) || 50) * 1.8;
    const pathD = `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
    const accent = km.type === "goal" ? "#34d399" : (km.type === "card" ? "#facc15" : (km.type === "red_card" ? "#ef4444" : "#38bdf8"));
    return `
      <svg class="replay-pitch-svg" viewBox="0 0 320 180" role="img" aria-label="Animowana powtórka: ${escapeHtml(km.title)}">
        <defs>
          <linearGradient id="pitchGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#0b3b24" />
            <stop offset="50%" stop-color="#0d4a2d" />
            <stop offset="100%" stop-color="#082e1c" />
          </linearGradient>
        </defs>
        <rect x="0" y="0" width="320" height="180" fill="url(#pitchGrad)" />
        <!-- Pitch markings -->
        <rect x="10" y="10" width="300" height="160" fill="none" stroke="rgba(255,255,255,0.38)" stroke-width="1.5" />
        <line x1="160" y1="10" x2="160" y2="170" stroke="rgba(255,255,255,0.38)" stroke-width="1.5" />
        <circle cx="160" cy="90" r="24" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="1.5" />
        <rect x="10" y="48" width="44" height="84" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="1.5" />
        <rect x="266" y="48" width="44" height="84" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="1.5" />
        <rect x="4" y="72" width="6" height="36" fill="none" stroke="#ffffff" stroke-width="1.6" />
        <rect x="310" y="72" width="6" height="36" fill="none" stroke="#ffffff" stroke-width="1.6" />
        <!-- Action trajectory -->
        <path d="${pathD}" fill="none" stroke="${accent}" stroke-width="3" stroke-dasharray="6 5" opacity="0.9" />
        <circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="4.5" fill="#ffffff" opacity="0.7" />
        <circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="9" fill="none" stroke="${accent}" stroke-width="2.2" class="replay-pulse-ring" />
        <circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="4" fill="${accent}" />
        <!-- Animated ball -->
        <circle r="6.5" fill="#ffffff" stroke="#0f172a" stroke-width="1.8">
          <animateMotion dur="2.2s" repeatCount="indefinite" path="${pathD}" />
        </circle>
        <!-- Overlay badge -->
        <rect x="14" y="14" width="108" height="22" rx="6" fill="rgba(7,10,18,0.75)" />
        <text x="22" y="29" fill="#f8fafc" font-size="11" font-weight="800">${escapeHtml(km.icon || "⚡")} ${escapeHtml(km.minute || "")} • ${escapeHtml(km.peak_bpm || 0)} BPM</text>
      </svg>`;
  }

  const MANUAL_LANG_STORAGE_KEY = "gtvk_ui_lang_override";

  function readSavedManualLang() {
    try {
      const saved = localStorage.getItem(MANUAL_LANG_STORAGE_KEY);
      if (saved === "pl" || saved === "en") return saved;
    } catch (_) {}
    return null;
  }

  let manualUiLang = readSavedManualLang();
  let currentUiLang = manualUiLang || "pl";
  let onLangChangeCallback = null;

  function syncLangSwitcherUI(activeLang) {
    const btnPl = document.getElementById("btnLangPl");
    const btnEn = document.getElementById("btnLangEn");
    const effective = manualUiLang || (activeLang === "pl" ? "pl" : "en");
    if (btnPl) {
      const isPl = effective === "pl";
      btnPl.classList.toggle("active", isPl);
      btnPl.setAttribute("aria-pressed", String(isPl));
    }
    if (btnEn) {
      const isEn = effective !== "pl";
      btnEn.classList.toggle("active", isEn);
      btnEn.setAttribute("aria-pressed", String(isEn));
    }
  }

  function setManualUiLang(nextLang) {
    const clean = nextLang === "en" ? "en" : "pl";
    manualUiLang = clean;
    currentUiLang = clean;
    try {
      localStorage.setItem(MANUAL_LANG_STORAGE_KEY, clean);
    } catch (_) {}
    document.documentElement.lang = clean;
    syncLangSwitcherUI(clean);
    if (typeof onLangChangeCallback === "function") {
      onLangChangeCallback(clean);
    }
  }

  function initLangSwitcher() {
    const btnPl = document.getElementById("btnLangPl");
    const btnEn = document.getElementById("btnLangEn");
    if (btnPl) {
      btnPl.addEventListener("click", () => setManualUiLang("pl"));
    }
    if (btnEn) {
      btnEn.addEventListener("click", () => setManualUiLang("en"));
    }
    document.documentElement.lang = currentUiLang;
    syncLangSwitcherUI(currentUiLang);
  }

  const FAN_EXTRA_I18N = {
    pl: {
      brandStadion: "GŁOS TRYBUN",
      brandKanapa: "GŁOS KANAPY",
      tvHeroClockLabel: "TWÓJ ZEGAR TV",
      tvHeroLiveStadium: (t) => `Stadion: ${t}`,
      tvHeroClockSub: (sec) => `Czas na Twoim TV (opóźnienie ${sec} s • wynik ukryty)`,
      tvHeroClockTyping: (t) => `Wpisywany czas: ${t} — kliknij „Dopasuj” lub „Dalej”`,
      tvGateClockLabel: (sec, t) => `Czas gry (opóźnienie ${sec} s): ${t}`,
      tvMinCaption: "Minuta",
      tvSecCaption: "Sekunda",
      fanHubTitle: "Statystyki i powtórki",
      fanHubLiveBadge: "🏟️ Na żywo",
      fanHubTvBadge: (sec) => `📺 Opóźnienie TV: ${sec} s`,
      tabFanStats: "📊 Statystyki",
      tabFanReplays: "🎬 Powtórki",
      moodStandsLabel: "🏟️ Trybuny • Tętno i nastrój",
      moodCouchLabel: "🛋️ Kanapa • Tętno i nastrój",
      replayPlayBtn: "▶ Powtórka",
      replayCloseBtn: "✕ Zamknij",
      replayAgainBtn: "↻ Jeszcze raz",
      replayEmpty: "Brak powtórek w tym momencie meczu.",
      replayScoreLbl: "Wynik",
      replayPeakLbl: "Szczyt",
      replayZoneLbl: "Strefa",
      userTapCaption: "Twoja energia dopingu:",
      userTapHintStadion: "Tapuj szybko! Twój wybór = 1 głos, każde kliknięcie podkręca doping.",
      userTapHintKanapa: "Tapuj szybko! Twój wybór = 1 głos, każde kliknięcie podkręca doping.",
      supportingPrefix: "Kibicujesz:",
      changeBtn: "Zmień",
      stadionDoneBtn: "Gotowe — wróć do dopingu →",
      reactionsTitle: "Szybkie reakcje emocjonalne",
      reactionsTag: "Zapisuje czas do powtórek",
      reactGoal: "Gol! / Gratulacje",
      reactBoo: "Buczenie / Faul!",
      reactGasp: "O krok od gola!",
      reactCheer: "Jedziemy!",
      reactionSent: (label, clock) => `Zapisano reakcję „${label}” (${clock})!`,
    },
    en: {
      brandStadion: "STANDS VOICE",
      brandKanapa: "COUCH VOICE",
      tvHeroClockLabel: "YOUR TV CLOCK",
      tvHeroLiveStadium: (t) => `Stadium: ${t}`,
      tvHeroClockSub: (sec) => `Your TV clock (${sec} s delay • score hidden)`,
      tvHeroClockTyping: (t) => `Typing TV clock: ${t} — click “Sync” or “Next”`,
      tvGateClockLabel: (sec, t) => `Match clock (${sec} s delay): ${t}`,
      tvMinCaption: "Minute",
      tvSecCaption: "Second",
      fanHubTitle: "Stats & replays",
      fanHubLiveBadge: "🏟️ Live",
      fanHubTvBadge: (sec) => `📺 TV delay: ${sec} s`,
      tabFanStats: "📊 Stats",
      tabFanReplays: "🎬 Replays",
      moodStandsLabel: "🏟️ Stands • Heart rate & mood",
      moodCouchLabel: "🛋️ Couch • Heart rate & mood",
      replayPlayBtn: "▶ Replay",
      replayCloseBtn: "✕ Close",
      replayAgainBtn: "↻ Replay again",
      replayEmpty: "No replays in this match window yet.",
      replayScoreLbl: "Score",
      replayPeakLbl: "Peak",
      replayZoneLbl: "Zone",
      userTapCaption: "Your cheering energy:",
      userTapHintStadion: "Tap fast! Your pick = 1 vote, every tap boosts the roar.",
      userTapHintKanapa: "Tap fast! Your pick = 1 vote, every tap boosts the roar.",
      supportingPrefix: "Supporting:",
      changeBtn: "Change",
      stadionDoneBtn: "Done — back to live action →",
      reactionsTitle: "Quick emotional reactions",
      reactionsTag: "Timestamps replays",
      reactGoal: "Goal! / Congrats",
      reactBoo: "Boo / Foul!",
      reactGasp: "So close!",
      reactCheer: "Let's go!",
      reactionSent: (label, clock) => `Saved “${label}” reaction (${clock})!`,
    },
  };

  function getFanExtra(lang) {
    return lang === "pl" ? FAN_EXTRA_I18N.pl : FAN_EXTRA_I18N.en;
  }

  const PAGE_I18N = {
    pl: {
      portalBrand: "GŁOS TRYBUN vs GŁOS KANAPY",
      mainTitle: "Powiedz trenerowi i zespołowi",
      portalSubtitle: "Daj znać, co widzisz na boisku — bez instalacji aplikacji. Wybierz, skąd dziś kibicujesz:",
      portalCard1Tag: "Na stadionie",
      portalCard1Title: "/stadion — Jesteś na trybunach",
      portalCard1Desc: "Wybierz trybunę, podkręć doping i wskaż zmiany prosto ze stadionu.",
      portalCard1Btn: "Wejdź na trybuny →",
      portalCard2Tag: "Przed ekranem",
      portalCard2Title: "/kanapa — Oglądasz w TV lub pubie",
      portalCard2Desc: "Ustaw czas z TV — gramy bez spoilerów. Kibicuj z domu, pubu lub strefy kibica.",
      portalCard2Btn: "Kibicuj sprzed ekranu →",
      portalCard3Tag: "Panel na żywo",
      portalCard3Title: "/live — Telebim & Sztab",
      portalCard3Desc: "Ekran dla stadionu i sztabu: decyzje kibiców, emocje trybun, sytuacje boiskowe i statystyki meczu.",
      portalCard3Btn: "Otwórz telebim /live →",
      liveScenariosBadge: "⚡ SZYBKIE SYTUACJE BOISKOWE / SCENARIUSZE DECYZJI",
      liveScenariosHint: "Kliknięcie natychmiast zmienia pytanie i opcje na telefonach (przy 2 opcjach 3. przycisk znika; /kanapa zachowuje opóźnienie TV).",
      liveScenFoul: "⚠️ Faul (Nic / Żółta / Czerwona)",
      liveScenVar: "📺 Kontrowersja / VAR",
      liveScenChance: "🎯 Sytuacja podbramkowa",
      liveScenYesNo: "⚖️ Tak / Nie (2 opcje)",
      liveScenDefault: "🧭 Domyślny: Atak / Kontrola / Autobus",
      liveReactionsHead: "🎬 REAKCJE EMOCJONALNE KIBICÓW (TIMESTAMPY DO POWTÓREK)",
      liveReactGoalLbl: "⚽ Gol! / Gratulacje",
      liveReactBooLbl: "👎 Buczenie / Faul!",
      liveReactGaspLbl: "😱 O krok od gola!",
      liveReactCheerLbl: "🔥 Jedziemy!",
      liveBrand: "POWIEDZ TRENEROWI I ZESPOŁOWI • TĘTNO MECZU",
      liveMatchModeLabel: "Tryb meczu",
      liveBtnModeDemo: "🧪 TRYB DEMO",
      liveBtnRefreshAi: "↻ Komentarz AI",
      liveBtnAiConfig: "⚙ API AI",
      liveTeamsBadge: "Drużyny meczu • DEMO & LIVE",
      liveResetOnTeamChange: "Wyzeruj wynik (0:0) i liczniki przy zmianie drużyn",
      liveApplyTeams: "Ustaw drużyny",
      liveButtonsBadge: "Przyciski taktyki i nastawienie (DEMO & LIVE)",
      liveSaveButtons: "✓ Zastosuj przyciski",
      liveResetButtons: "Domyślne",
      liveResetAttitude: "↺ Resetuj nastawienie",
      liveClearSubsOnReset: "Przy resecie wyczyść też typy zmian zawodników",
      liveRostersBadge: "Wyjściowa 11 + Ławka & Zmiana na boisku",
      liveSaveRosters: "Zapisz skład",
      liveRosterStarting: "Wyjściowa 11 (numer. nazwisko, po przecinku)",
      liveRosterBench: "Ławka rezerwowych (numer. nazwisko, po przecinku)",
      livePitchSubLabel: "Zmiana na boisku:",
      liveConfirmPitchSub: "🔁 Zatwierdź zmianę",
      liveDemoToolBadge: "NARZĘDZIE TRYBU DEMO",
      liveDemoJumps: "Skoki do momentów",
      liveDemoM28: "[DEMO] 28' Rzut wolny",
      liveDemoM45: "[DEMO] 45' Przerwa",
      liveDemoM84: "[DEMO] 84' Końcówka",
      liveDemoSurge: "[DEMO] ⚡ +200 kibiców",
      liveDemoReset: "[DEMO] ↺ Reset z tłumem",
      liveDemoManualBadge: "DEMO • Ręczny wynik i czas",
      liveScoreLabel: "Wynik:",
      liveApplyScore: "Ustaw wynik",
      liveClockLabel: "Czas:",
      liveSetTime: "Ustaw czas",
      liveClockBadge: "LIVE MATCH • ZEGAR MECZOWY",
      liveClockStart: "▶ Start / Wznów",
      liveClockPause: "⏸ Pauza",
      liveClockHalftime: "☕ Przerwa",
      liveClockSecondHalf: "▶ 2. połowa",
      liveClockFinish: "🏁 Zakończ mecz",
      liveClearCounters: "↺ Wyzeruj liczniki",
      liveFeedNote: "🚫 Symulacja tłumu zablokowana. Zliczane są wyłącznie realne sygnały z /stadion, /kanapa oraz feed POST /api/match-feed.",
      liveSignalsSent: "Głosy indywidualne",
      liveTapsEnergyLabel: "Tapnięcia (Energia)",
      liveSurgesLabel: "Fale tłumu (DEMO)",
      liveSignalTag: "📣 SYGNAŁ DLA ZESPOŁU",
      liveSupportHead: "🏟️🛋️ Podział wsparcia (kibice gospodarzy vs gości)",
      liveSubHead: "🔁 Propozycje zmian kibiców (Schodzi → Wchodzi z ławki)",
      liveSubStadionPairs: "🏟️ Trybuny — top pary (OUT → IN):",
      liveSubStadionOut: "Najczęściej do zejścia (Trybuny):",
      liveSubStadionIn: "Najczęściej z ławki (Trybuny):",
      liveSubKanapaPairs: "🛋️ Kanapa — top pary (OUT → IN):",
      liveSubKanapaOut: "Najczęściej do zejścia (Kanapa):",
      liveSubKanapaIn: "Najczęściej z ławki (Kanapa):",
      liveStandsSay: "🏟️ Trybuny mówią zespołowi",
      liveStandsBreakdown: "Trybuny / sektory na stadionie:",
      liveCouchSay: "🛋️ Kanapa mówi zespołowi",
      liveCouchPlacesBreakdown: "Miejsca kibicowania (kanapa):",
      liveCitiesBreakdown: "Miasta kibiców (gospodarze i goście):",
      liveChartTitle: "Wykres na żywo: Sygnał taktyczny (%) & średnie BPM",
      liveLegStandsPct: "Trybuny %",
      liveLegCouchPct: "Kanapa %",
      liveLegStandsBpm: "Trybuny BPM",
      liveLegCouchBpm: "Kanapa BPM",
      liveChartBoth: "Razem",
      liveChartVotes: "Tylko % sygnałów",
      liveChartBpm: "Tylko BPM",
      liveTensionTitle: "⚡ STREFA NAPIĘCIA",
      liveSponsorBadge: "MIEJSCE SPONSOROWANE • PARTNER TRANSMISJI",
      liveTensionSub: "Indeks emocji — Trybuny vs Kanapa (0–99)",
      livePulseLbl: "Puls:",
      liveDivLbl: "Rozbieżność:",
      liveAiTitle: "🎙️ Komentarz AI dla sztabu (1 zdanie)",
      liveAiFooter: "Co słyszy dziś drużyna",
      liveQrTitle: "📱 Wyślij sygnał telefonem (Kody QR)",
      liveQrSub: "Bez instalacji",
      liveQrApply: "Aktualizuj QR",
      liveStatsSectionBadge: "📊 STATYSTYKI MECZU I ZAANGAŻOWANIA KIBICÓW",
      liveStatsModeHint: "LIVE_MATCH: ręczna korekta admina • DEMO: automatyczna symulacja",
      liveKpiFans: "Aktywni kibice / sygnały",
      liveKpiSupport: "Wspierane drużyny",
      liveKpiTactical: "Rozkład impulsów taktycznych",
      liveKpiBpm: "Tętno (średnie / szczyt)",
      livePitchStatsHead: "Statystyki boiskowe meczu (na żywo)",
      liveStatsEditorHead: "Szybka korekta statystyk przez admina",
      liveSaveStats: "✓ Zapisz statystyki",
      liveStatCol: "Statystyka",
      liveStatPos: "Posiadanie (%)",
      liveStatShots: "Strzały ogółem",
      liveStatSot: "Strzały celne",
      liveStatCorners: "Rzuty rożne",
      liveStatYc: "🟨 Żółte kartki",
      liveStatRc: "🟥 Czerwone kartki",
      livePeakEmotionsHead: "🔥 Momenty szczytowych emocji (BPM)",
      liveMomentsHead: "🎬 Oś kluczowych momentów i powtórek (widoczna dla kibiców)",
      liveAddMomentHead: "Dodaj kluczowy moment / powtórkę na oś czasu",
      liveAddMomentBtn: "➕ Dodaj moment",
      liveUniqueCardTitle: "👤 Głosy indywidualne (unikalni kibice)",
      liveUniqueCardSub: "1 osoba (fan_id) = 1 głos decyzyjny • podstawa wszystkich procentów %",
      liveTapsCardTitle: "🔥 Tapnięcia / Energia dopingu",
      liveTapsCardSub: "Intensywność reakcji tłumu • filtr anty-botowy maks. 10 tap/s na kibica",
      liveMetricOptions: "Opcje taktyczne (%):",
      liveMetricImpulses: "Impulsy (tapnięcia):",
      liveMetricZones: "Trybuny vs Kanapa:",
      liveMetricTeams: "Drużyny (Gosp. vs Goście):",
    },
    en: {
      portalBrand: "STANDS VOICE vs COUCH VOICE",
      mainTitle: "Tell the coach and the team",
      portalSubtitle: "Tell the pitch what you see — no app install needed. Choose where you're watching from:",
      portalCard1Tag: "At the stadium",
      portalCard1Title: "/stadion — You're in the stands",
      portalCard1Desc: "Pick your stand, boost the roar and call substitutions live from the stadium.",
      portalCard1Btn: "Enter the stands →",
      portalCard2Tag: "At home or pub",
      portalCard2Title: "/kanapa — Watching on TV",
      portalCard2Desc: "Sync your TV clock — spoiler-free. Cheer from home, a pub or a fan zone.",
      portalCard2Btn: "Cheer from the couch →",
      portalCard3Tag: "Live dashboard",
      portalCard3Title: "/live — Jumbotron & Staff",
      portalCard3Desc: "Stadium & staff screen: fan decisions, crowd energy, quick pitch scenarios and live match stats.",
      portalCard3Btn: "Open /live screen →",
      liveScenariosBadge: "⚡ QUICK PITCH SITUATIONS / DECISION SCENARIOS",
      liveScenariosHint: "One click switches the active question & options on phones (3rd button hides on 2 options; /kanapa respects TV delay).",
      liveScenFoul: "⚠️ Foul (Play on / Yellow / Red)",
      liveScenVar: "📺 Box Controversy / VAR",
      liveScenChance: "🎯 Big chance",
      liveScenYesNo: "⚖️ Yes / No (2 options)",
      liveScenDefault: "🧭 Default: Attack / Control / Bus",
      liveReactionsHead: "🎬 FAN EMOTIONAL REACTIONS (TIMESTAMPS FOR REPLAYS)",
      liveReactGoalLbl: "⚽ Goal! / Congrats",
      liveReactBooLbl: "👎 Boo / Foul!",
      liveReactGaspLbl: "😱 So close!",
      liveReactCheerLbl: "🔥 Let's go!",
      liveBrand: "TELL THE COACH & TEAM • MATCH HEARTBEAT",
      liveMatchModeLabel: "Match mode",
      liveBtnModeDemo: "🧪 DEMO MODE",
      liveBtnRefreshAi: "↻ AI Commentary",
      liveBtnAiConfig: "⚙ AI API",
      liveTeamsBadge: "Match teams • DEMO & LIVE",
      liveResetOnTeamChange: "Reset score (0:0) and counters on team change",
      liveApplyTeams: "Set teams",
      liveButtonsBadge: "Tactical buttons & attitude (DEMO & LIVE)",
      liveSaveButtons: "✓ Apply buttons",
      liveResetButtons: "Defaults",
      liveResetAttitude: "↺ Reset attitude",
      liveClearSubsOnReset: "Also clear substitution picks on reset",
      liveRostersBadge: "Starting XI + Bench & Pitch Substitution",
      liveSaveRosters: "Save roster",
      liveRosterStarting: "Starting XI (number. name, comma-separated)",
      liveRosterBench: "Bench (number. name, comma-separated)",
      livePitchSubLabel: "Pitch substitution:",
      liveConfirmPitchSub: "🔁 Confirm sub",
      liveDemoToolBadge: "DEMO MODE TOOLS",
      liveDemoJumps: "Jump to moment",
      liveDemoM28: "[DEMO] 28' Free kick",
      liveDemoM45: "[DEMO] 45' Halftime",
      liveDemoM84: "[DEMO] 84' Final stretch",
      liveDemoSurge: "[DEMO] ⚡ +200 fans",
      liveDemoReset: "[DEMO] ↺ Reset crowd",
      liveDemoManualBadge: "DEMO • Manual score & clock",
      liveScoreLabel: "Score:",
      liveApplyScore: "Set score",
      liveClockLabel: "Clock:",
      liveSetTime: "Set clock",
      liveClockBadge: "LIVE MATCH • MATCH CLOCK",
      liveClockStart: "▶ Start / Resume",
      liveClockPause: "⏸ Pause",
      liveClockHalftime: "☕ Halftime",
      liveClockSecondHalf: "▶ 2nd half",
      liveClockFinish: "🏁 Finish match",
      liveClearCounters: "↺ Clear counters",
      liveFeedNote: "🚫 Crowd simulation locked. Only real signals from /stadion, /kanapa and POST /api/match-feed are counted.",
      liveSignalsSent: "Individual votes",
      liveTapsEnergyLabel: "Taps (Energy)",
      liveSurgesLabel: "Crowd surges (DEMO)",
      liveSignalTag: "📣 TEAM SIGNAL",
      liveSupportHead: "🏟️🛋️ Fan support split (home vs away)",
      liveSubHead: "🔁 Fan substitution picks (Off → Bench In)",
      liveSubStadionPairs: "🏟️ Stands — top pairs (OUT → IN):",
      liveSubStadionOut: "Most picked to come off (Stands):",
      liveSubStadionIn: "Most picked from bench (Stands):",
      liveSubKanapaPairs: "🛋️ Couch — top pairs (OUT → IN):",
      liveSubKanapaOut: "Most picked to come off (Couch):",
      liveSubKanapaIn: "Most picked from bench (Couch):",
      liveStandsSay: "🏟️ Stands tell the team",
      liveStandsBreakdown: "Stadium stands / sectors:",
      liveCouchSay: "🛋️ Couch tells the team",
      liveCouchPlacesBreakdown: "Viewing spots (couch):",
      liveCitiesBreakdown: "Fan cities (home & away):",
      liveChartTitle: "Live chart: Tactical signal (%) & average BPM",
      liveLegStandsPct: "Stands %",
      liveLegCouchPct: "Couch %",
      liveLegStandsBpm: "Stands BPM",
      liveLegCouchBpm: "Couch BPM",
      liveChartBoth: "Both",
      liveChartVotes: "Signals % only",
      liveChartBpm: "BPM only",
      liveTensionTitle: "⚡ TENSION ZONE",
      liveSponsorBadge: "SPONSORED PLACEMENT • BROADCAST PARTNER",
      liveTensionSub: "Emotion index — Stands vs Couch (0–99)",
      livePulseLbl: "Pulse:",
      liveDivLbl: "Divergence:",
      liveAiTitle: "🎙️ AI Commentary for staff (1 sentence)",
      liveAiFooter: "What the team hears today",
      liveQrTitle: "📱 Send signal from phone (QR Codes)",
      liveQrSub: "No install",
      liveQrApply: "Update QR",
      liveStatsSectionBadge: "📊 MATCH & FAN ENGAGEMENT STATISTICS",
      liveStatsModeHint: "LIVE_MATCH: manual admin edits • DEMO: automatic simulation",
      liveKpiFans: "Active fans / signals",
      liveKpiSupport: "Team support",
      liveKpiTactical: "Tactical impulse split",
      liveKpiBpm: "Heart rate (avg / peak)",
      livePitchStatsHead: "Live pitch match statistics",
      liveStatsEditorHead: "Quick admin stat correction",
      liveSaveStats: "✓ Save stats",
      liveStatCol: "Statistic",
      liveStatPos: "Possession (%)",
      liveStatShots: "Total shots",
      liveStatSot: "Shots on target",
      liveStatCorners: "Corners",
      liveStatYc: "🟨 Yellow cards",
      liveStatRc: "🟥 Red cards",
      livePeakEmotionsHead: "🔥 Peak emotion moments (BPM)",
      liveMomentsHead: "🎬 Key moments & replays timeline (visible to fans)",
      liveAddMomentHead: "Add key moment / replay to timeline",
      liveAddMomentBtn: "➕ Add moment",
      liveUniqueCardTitle: "👤 Individual votes (unique fans)",
      liveUniqueCardSub: "1 fan (fan_id) = 1 decision vote • basis for all % shares",
      liveTapsCardTitle: "🔥 Taps / Cheering energy",
      liveTapsCardSub: "Crowd reaction intensity • anti-bot limit max 10 taps/s per fan",
      liveMetricOptions: "Tactical options (%):",
      liveMetricImpulses: "Impulses (taps):",
      liveMetricZones: "Stands vs Couch:",
      liveMetricTeams: "Teams (Home vs Away):",
    },
  };

  function applyStaticDataI18n(lang) {
    const useLang = lang === "pl" ? "pl" : "en";
    const dict = PAGE_I18N[useLang] || PAGE_I18N.pl;
    document.documentElement.lang = useLang;
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const key = node.dataset.i18n;
      if (key && dict[key] !== undefined) {
        node.textContent = dict[key];
      }
    });
  }

  const STAND_I18N = {
    sv: {
      "Trybuna Północna": "Norra läktaren",
      "Trybuna Południowa": "Södra läktaren",
      "Trybuna Wschodnia": "Östra läktaren",
      "Trybuna Zachodnia": "Västra läktaren",
      "Sektor D (Kocioł)": "Sektor D (Klack)",
      "Sektor Gości": "Bortasektion",
      "Sektor Rodzinny": "Familjesektion",
      "Strefa VIP": "VIP-zon",
    },
    de: {
      "Trybuna Północna": "Nordtribüne",
      "Trybuna Południowa": "Südtribüne",
      "Trybuna Wschodnia": "Osttribüne",
      "Trybuna Zachodnia": "Westtribüne",
      "Sektor D (Kocioł)": "Sektor D (Fankurve)",
      "Sektor Gości": "Gästeblock",
      "Sektor Rodzinny": "Familienblock",
      "Strefa VIP": "VIP-Bereich",
    },
    es: {
      "Trybuna Północna": "Grada Norte",
      "Trybuna Południowa": "Grada Sur",
      "Trybuna Wschodnia": "Grada Este",
      "Trybuna Zachodnia": "Grada Oeste",
      "Sektor D (Kocioł)": "Sector D (Fondo)",
      "Sektor Gości": "Sector Visitante",
      "Sektor Rodzinny": "Sector Familiar",
      "Strefa VIP": "Zona VIP",
    },
    en: {
      "Trybuna Północna": "North Stand",
      "Trybuna Południowa": "South Stand",
      "Trybuna Wschodnia": "East Stand",
      "Trybuna Zachodnia": "West Stand",
      "Sektor D (Kocioł)": "Sector D (Ultras)",
      "Sektor Gości": "Away Section",
      "Sektor Rodzinny": "Family Section",
      "Strefa VIP": "VIP Zone",
    },
  };

  function translateStand(standName, lang) {
    if (!standName || lang === "pl") return standName || "";
    const dict = STAND_I18N[lang];
    return (dict && dict[standName]) || standName;
  }

  const I18N = {
    pl: {
      roleStadion: "STADION",
      roleKanapa: "KANAPA",
      connLiveWs: "NA ŻYWO",
      connLiveSse: "NA ŻYWO",
      connReconnecting: "ŁĄCZENIE…",
      modeDemo: "TRYB DEMO",
      modeLive: "MECZ NA ŻYWO",
      channelStadion: "NA STADIONIE • NA ŻYWO",
      channelKanapa: "PRZED EKRANEM • BEZ SPOILERÓW",
      mainTitle: "Daj znać, co widzisz na boisku",
      step1Stadion: "1. Komu kibicujesz?",
      step1Kanapa: "2. Komu kibicujesz?",
      step1TagStadion: "Drużyna i trybuna",
      step1TagKanapa: "Drużyna i miejsce",
      step1TagDone: "Gotowe",
      teamPromptStadion: "Wybierz drużynę i swoją trybunę — od razu przejdziesz do dopingu na żywo.",
      teamPromptKanapa: "Wybierz drużynę, miejsce oglądania i miasto — zaraz przejdziesz do meczu na żywo.",
      needStandHint: (teamLabel) => `✓ ${teamLabel} — wybierz jeszcze swoją trybunę poniżej.`,
      needTeamHint: (standLabel) => `✓ ${standLabel} — wybierz jeszcze drużynę powyżej.`,
      selectedStadionHint: (teamLabel, standLabel) => `✓ ${teamLabel} • ${standLabel}`,
      needPlaceHint: (teamLabel) => `✓ ${teamLabel} — wskaż miejsce oglądania poniżej.`,
      needTeamKanapaHint: (placeLabel) => `✓ ${placeLabel} — wybierz jeszcze drużynę powyżej.`,
      readyKanapaHint: (teamLabel, placeLabel, cityLabel) => `✓ ${teamLabel} • ${placeLabel} / ${cityLabel}`,
      step2Stadion: "Podkręć doping",
      step2Kanapa: "Podkręć doping",
      tagStadion: "Akcja na żywo",
      tagKanapa: "Akcja na żywo",
      subTitle: "Kogo zmieniamy?",
      subTag: "Zmiana",
      subStepA: "Schodzi z boiska:",
      subStepB: () => "Wchodzi z ławki:",
      subConfirmOut: (outLbl) => `Schodzi: ${outLbl}`,
      subConfirmIn: (inLbl) => `Wchodzi: ${inLbl}`,
      subConfirm: (outLbl, inLbl) => `Zmiana: ${outLbl} → ${inLbl}`,
      sectorTitle: "Twoja trybuna / sektor",
      sectorTag: "Wybierz",
      sectorTagDone: "Wybrano",
      placeTitle: "Skąd oglądasz?",
      placeTag: "Wybierz",
      placeTagDone: "Wybrano",
      placeDom: "🏠 Dom",
      placeBar: "🍻 Pub / bar",
      placeStrefa: "🎉 Strefa kibica",
      cityTitle: "Twoje miasto",
      cityGroupGeneral: "🇵🇱 Pozostałe miasta",
      cityCustomOption: "Inne / własne miasto…",
      cityCustomPlaceholder: "Wpisz nazwę swojego miasta…",
      kanapaConfirmSetupBtn: "Gotowe — przejdź do meczu →",
      kanapaOpenProfileBtn: "Zmień",
      kanapaStep2Title: "Wybierz drużynę i miejsce",
      kanapaStep2Subtitle: "Zatwierdź swój wybór, aby wejść w akcję na żywo.",
      tvDelay: "Czas z TV",
      tvDelayStep0: "1. Ustaw czas z TV",
      tvGateBadge: "CZAS TV",
      tvGateTitle: "Ustaw czas z TV — gramy bez spoilerów",
      tvGateSubtitle: "Dopasuj zegar do swojego ekranu, a wynik pokażemy w idealnym momencie.",
      tvGateHint: "Wpisz czas ze swojego ekranu lub ustaw opóźnienie — gramy bez spoilerów.",
      tvConfirmBtn: "Dalej — wybierz drużynę →",
      tvOpenCalibration: "Zmień",
      tvSummaryText: (sec) => `📺 Czas TV: opóźnienie ${sec} s`,
      tvClockSync: "Wpisz czas ze swojego TV",
      tvClockHint: "Wpisz minutę i sekundę z transmisji albo dopasuj strzałkami ▲/▼.",
      tvSyncBtn: "Dopasuj",
      tvBufferBadge: (sec) => `Opóźnienie: ${sec} s`,
      tvSyncedMsg: (tvStr, sec) => `Zsynchronizowano (${tvStr}) → opóźnienie ${sec} s`,
      bpmTitleStadion: "Twoje tętno (opcjonalnie)",
      bpmTitleKanapa: "Twoje tętno (opcjonalnie)",
      bpmToggleStadion: "Pokaż moje tętno na telebimie",
      bpmToggleKanapa: "Pokaż moje tętno na żywo",
      autoSim: "Symuluj żywy puls",
      bpmLow: "Spokój",
      bpmMid: "Napięcie",
      bpmHigh: "Ekstaza",
      previewTitle: "Co mówią kibice teraz",
      previewTag: "Trybuny vs Kanapa",
      trybunySay: "Trybuny",
      kanapaSay: "Kanapa",
      voteSent: (signalName) => `Twój głos „${signalName}” poszedł na żywo!`,
    },
    sv: {
      roleStadion: "ARENA",
      roleKanapa: "SOFFA",
      connLiveWs: "LIVE • WS",
      connLiveSse: "LIVE • SSE",
      connReconnecting: "ÅTERANSLUTER…",
      modeDemo: "DEMO-LÄGE",
      modeLive: "LIVE MATCH",
      channelStadion: "ARENA • SIGNAL TILL PLANEN",
      channelKanapa: "SOFFA • SIGNAL TILL TRÄNAREN",
      mainTitle: "Säg till tränaren och laget",
      step1Stadion: "STEG 1 • Vilket lag hejar du på & vilken läktare?",
      step1Kanapa: "STEG 2 • Vilket lag hejar du på & var tittar du?",
      step1TagStadion: "Lag + läktare",
      step1TagKanapa: "Lag + plats",
      step1TagDone: "Byt när som helst",
      teamPromptStadion: "Välj först ditt lag och din läktare/sektion på arenan för att låsa upp lagsignaler och spelarbyten.",
      teamPromptKanapa: "Välj ditt lag, var du tittar och din stad för att låsa upp signaler, byten och fördröjt resultat.",
      needStandHint: (teamLabel) => `✓ Lag: ${teamLabel} — välj även din läktare/sektion nedan.`,
      needTeamHint: (standLabel) => `✓ Läktare: ${standLabel} — välj även ditt lag ovan.`,
      selectedStadionHint: (teamLabel, standLabel) => `✓ Valt: ${teamLabel} • ${standLabel} — byt när som helst.`,
      needPlaceHint: (teamLabel) => `✓ Lag: ${teamLabel} — välj plats och stad nedan.`,
      needTeamKanapaHint: (placeLabel) => `✓ Plats: ${placeLabel} — välj även ditt lag ovan.`,
      readyKanapaHint: (teamLabel, placeLabel, cityLabel) => `✓ Klart: ${teamLabel} • ${placeLabel} • ${cityLabel} — bekräfta nedan.`,
      step2Stadion: "STEG 2 • Skicka 1 av 2 impulser till laget",
      step2Kanapa: "STEG 3 • Din impuls från soffan till laget",
      tagStadion: "Läktaren live",
      tagKanapa: "Soffans röst",
      subTitle: "Vem går ut / Vem kommer in från bänken?",
      subTag: "Byte",
      subStepA: "Vem bör bytas ut (startelvan — valfritt):",
      subStepB: () => "Vem bör komma in från bänken (valfritt):",
      subConfirmOut: (outLbl) => `Ut: ${outLbl} (valfritt: välj inhoppare)`,
      subConfirmIn: (inLbl) => `In från bänken: ${inLbl} (valfritt: välj vem som går ut)`,
      subConfirm: (outLbl, inLbl) => `Föreslaget byte: ${outLbl} → ${inLbl}`,
      sectorTitle: "Din läktare / sektion på arenan",
      sectorTag: "Krävs",
      sectorTagDone: "Vald",
      placeTitle: "Varifrån tittar du på matchen?",
      placeTag: "Krävs",
      placeTagDone: "Vald",
      placeDom: "🏠 Hemma / soffa",
      placeBar: "🍻 Pub / sportbar",
      placeStrefa: "🎉 Fanzon / vänner",
      cityTitle: "Stad (hemma, borta eller egen)",
      cityGroupGeneral: "Övriga städer",
      cityCustomOption: "Annan / egen stad…",
      cityCustomPlaceholder: "Skriv in din stad…",
      kanapaConfirmSetupBtn: "Fortsätt till signaler, byten & resultat →",
      kanapaOpenProfileBtn: "⚙ Byt lag / plats",
      kanapaStep2Title: "Välj lag, plats och stad",
      kanapaStep2Subtitle: "Bekräfta ditt val för att låsa upp lagsignaler, byten och TV-fördröjt resultat.",
      tvDelay: "TV- / streamfördröjning",
      tvDelayStep0: "STEG 1 • TV- / streamfördröjning",
      tvGateBadge: "TV-KALIBRERING",
      tvGateTitle: "Kalibrera matchklockan mot din TV",
      tvGateSubtitle: "Ställ in din TV-fördröjning först så att resultatet inte spoilar matchen.",
      tvGateHint: "Ange tiden på din TV-skärm eller välj fördröjning innan du ser aktuell ställning och lagval.",
      tvConfirmBtn: "Bekräfta fördröjning och välj lag & plats →",
      tvOpenCalibration: "⚙ Ändra TV-fördröjning",
      tvSummaryText: (sec) => `📺 TV-buffert: ${sec} s (spoilerfri)`,
      tvClockSync: "Synka med TV-klockan",
      tvClockHint: "Ange minut och sekund från din TV så räknar vi ut din fördröjning mot arenan.",
      tvSyncBtn: "Synka TV",
      tvBufferBadge: (sec) => `Buffert: ${sec} s (spoilerfri)`,
      tvSyncedMsg: (tvStr, sec) => `Synkad med TV (${tvStr}) → fördröjning: ${sec} s`,
      bpmTitleStadion: "Sportarmband (valfritt)",
      bpmTitleKanapa: "Pulssimulering (valfritt)",
      bpmToggleStadion: "Skicka puls till storbildsskärm",
      bpmToggleKanapa: "Skicka BPM-puls från soffan",
      autoSim: "Auto-simulera puls",
      bpmLow: "Lugn",
      bpmMid: "Spänning",
      bpmHigh: "Eufori",
      previewTitle: "Lagsignal just nu",
      previewTag: "Spänningszon",
      trybunySay: "Läktaren säger",
      kanapaSay: "Soffan säger",
      voteSent: (signalName) => `Signalen „${signalName}” skickades till tränaren och laget!`,
    },
    de: {
      roleStadion: "STADION",
      roleKanapa: "COUCH",
      connLiveWs: "LIVE • WS",
      connLiveSse: "LIVE • SSE",
      connReconnecting: "VERBINDUNG WIRD WIEDERHERGESTELLT…",
      modeDemo: "DEMO-MODUS",
      modeLive: "LIVE MATCH",
      channelStadion: "STADION • SIGNAL AUFS FELD",
      channelKanapa: "COUCH • SIGNAL AN DEN STAB",
      mainTitle: "Sag es dem Trainer und dem Team",
      step1Stadion: "SCHRITT 1 • Welches Team & welche Tribüne?",
      step1Kanapa: "SCHRITT 2 • Welches Team & von wo schaust du?",
      step1TagStadion: "Team + Tribüne",
      step1TagKanapa: "Team + Ort",
      step1TagDone: "Jederzeit wechseln",
      teamPromptStadion: "Wähle zuerst dein Team und deine Tribüne/Sektor im Stadion, um Signale und Wechsel freizuschalten.",
      teamPromptKanapa: "Wähle Team, Ort und Stadt, um Signale, Wechsel und den TV-verzögerten Spielstand freizuschalten.",
      needStandHint: (teamLabel) => `✓ Team: ${teamLabel} — wähle noch deine Tribüne/Sektor unten.`,
      needTeamHint: (standLabel) => `✓ Tribüne: ${standLabel} — wähle noch dein Team oben.`,
      selectedStadionHint: (teamLabel, standLabel) => `✓ Gewählt: ${teamLabel} • ${standLabel} — jederzeit änderbar.`,
      needPlaceHint: (teamLabel) => `✓ Team: ${teamLabel} — wähle noch deinen Ort und deine Stadt unten.`,
      needTeamKanapaHint: (placeLabel) => `✓ Ort: ${placeLabel} — wähle noch dein Team oben.`,
      readyKanapaHint: (teamLabel, placeLabel, cityLabel) => `✓ Bereit: ${teamLabel} • ${placeLabel} • ${cityLabel} — unten bestätigen.`,
      step2Stadion: "SCHRITT 2 • Sende 1 von 2 Impulsen ans Team",
      step2Kanapa: "SCHRITT 3 • Dein Impuls vom Sofa ans Team",
      tagStadion: "Tribüne live",
      tagKanapa: "Couch-Stimme",
      subTitle: "Wer geht raus / Wer kommt von der Bank?",
      subTag: "Wechsel",
      subStepA: "Wer soll vom Platz (Startelf — optional):",
      subStepB: () => "Wer soll von der Bank kommen (optional):",
      subConfirmOut: (outLbl) => `Raus: ${outLbl} (optional: Einwechselspieler wählen)`,
      subConfirmIn: (inLbl) => `Rein von der Bank: ${inLbl} (optional: Auswechselspieler wählen)`,
      subConfirm: (outLbl, inLbl) => `Wechselvorschlag: ${outLbl} → ${inLbl}`,
      sectorTitle: "Deine Tribüne / Sektor im Stadion",
      sectorTag: "Erforderlich",
      sectorTagDone: "Gewählt",
      placeTitle: "Von wo schaust du das Spiel?",
      placeTag: "Erforderlich",
      placeTagDone: "Gewählt",
      placeDom: "🏠 Zuhause / Sofa",
      placeBar: "🍻 Pub / Sportbar",
      placeStrefa: "🎉 Fanzone / Freunde",
      cityTitle: "Stadt (Heim, Gast oder eigene)",
      cityGroupGeneral: "Weitere Städte",
      cityCustomOption: "Andere / eigene Stadt…",
      cityCustomPlaceholder: "Stadt eingeben…",
      kanapaConfirmSetupBtn: "Weiter zu Signalen, Wechseln & Spielstand →",
      kanapaOpenProfileBtn: "⚙ Team / Ort ändern",
      kanapaStep2Title: "Wähle Team, Ort und Stadt",
      kanapaStep2Subtitle: "Bestätige deine Auswahl, um Signale, Wechsel und den TV-gepufferten Spielstand zu sehen.",
      tvDelay: "TV- / Stream-Verzögerung",
      tvDelayStep0: "SCHRITT 1 • TV- / Stream-Verzögerung",
      tvGateBadge: "TV-KALIBRIERUNG",
      tvGateTitle: "Spielzeit mit dem Fernseher abgleichen",
      tvGateSubtitle: "Stelle zuerst deine TV-Verzögerung ein, damit keine Tor-Spoiler erscheinen.",
      tvGateHint: "Wähle deine TV-Verzögerung oder gib die TV-Uhr ein, bevor du Spielstand und Teamauswahl siehst.",
      tvConfirmBtn: "Verzögerung bestätigen & Team + Ort wählen →",
      tvOpenCalibration: "⚙ TV-Verzögerung ändern",
      tvSummaryText: (sec) => `📺 TV-Puffer: ${sec} s (ohne Spoiler)`,
      tvClockSync: "An TV-Uhr anpassen",
      tvClockHint: "Gib Minute und Sekunde deines TVs ein — die Verzögerung wird automatisch berechnet.",
      tvSyncBtn: "Mit TV abgleichen",
      tvBufferBadge: (sec) => `Puffer: ${sec} s (ohne Spoiler)`,
      tvSyncedMsg: (tvStr, sec) => `Mit TV (${tvStr}) synchronisiert → Puffer: ${sec} s`,
      bpmTitleStadion: "Sportband (optional)",
      bpmTitleKanapa: "Pulssimulation (optional)",
      bpmToggleStadion: "Puls an Stadionleinwand senden",
      bpmToggleKanapa: "BPM-Puls vom Sofa senden",
      autoSim: "Auto-Pulssimulation",
      bpmLow: "Ruhig",
      bpmMid: "Spannung",
      bpmHigh: "Ekstase",
      previewTitle: "Teamsignal aktuell",
      previewTag: "Spannungszone",
      trybunySay: "Tribüne sagt",
      kanapaSay: "Couch sagt",
      voteSent: (signalName) => `Signal „${signalName}” wurde an Trainer und Team gesendet!`,
    },
    es: {
      roleStadion: "ESTADIO",
      roleKanapa: "SOFÁ",
      connLiveWs: "EN VIVO • WS",
      connLiveSse: "EN VIVO • SSE",
      connReconnecting: "RECONECTANDO…",
      modeDemo: "MODO DEMO",
      modeLive: "PARTIDO EN VIVO",
      channelStadion: "ESTADIO • SEÑAL AL CAMPO",
      channelKanapa: "SOFÁ • SEÑAL AL CUERPO TÉCNICO",
      mainTitle: "Díselo al entrenador y al equipo",
      step1Stadion: "PASO 1 • ¿A qué equipo apoyas y en qué grada estás?",
      step1Kanapa: "PASO 2 • ¿A qué equipo apoyas y desde dónde ves?",
      step1TagStadion: "Equipo + grada",
      step1TagKanapa: "Equipo + lugar",
      step1TagDone: "Cambiar cuando quieras",
      teamPromptStadion: "Elige primero tu equipo y tu grada/sector en el estadio para desbloquear señales y cambios.",
      teamPromptKanapa: "Elige tu equipo, lugar y ciudad para desbloquear señales, cambios y el marcador con tu retraso de TV.",
      needStandHint: (teamLabel) => `✓ Equipo: ${teamLabel} — elige también tu grada/sector abajo.`,
      needTeamHint: (standLabel) => `✓ Grada: ${standLabel} — elige también tu equipo arriba.`,
      selectedStadionHint: (teamLabel, standLabel) => `✓ Seleccionado: ${teamLabel} • ${standLabel} — puedes cambiar cuando quieras.`,
      needPlaceHint: (teamLabel) => `✓ Equipo: ${teamLabel} — elige lugar y ciudad abajo.`,
      needTeamKanapaHint: (placeLabel) => `✓ Lugar: ${placeLabel} — elige también tu equipo arriba.`,
      readyKanapaHint: (teamLabel, placeLabel, cityLabel) => `✓ Listo: ${teamLabel} • ${placeLabel} • ${cityLabel} — confirma abajo.`,
      step2Stadion: "PASO 2 • Envía 1 de 2 impulsos al equipo",
      step2Kanapa: "PASO 3 • Tu impulso desde el sofá para el equipo",
      tagStadion: "Grada en vivo",
      tagKanapa: "Voz del Sofá",
      subTitle: "¿Quién sale / Quién entra del banquillo?",
      subTag: "Cambio",
      subStepA: "¿Quién debe salir (once inicial — opcional):",
      subStepB: () => "¿Quién debe entrar del banquillo (opcional):",
      subConfirmOut: (outLbl) => `Sale: ${outLbl} (opcional: elige suplente)`,
      subConfirmIn: (inLbl) => `Entra del banquillo: ${inLbl} (opcional: elige quién sale)`,
      subConfirm: (outLbl, inLbl) => `Cambio propuesto: ${outLbl} → ${inLbl}`,
      sectorTitle: "Tu grada / sector en el estadio",
      sectorTag: "Obligatorio",
      sectorTagDone: "Elegido",
      placeTitle: "¿Desde dónde ves el partido?",
      placeTag: "Obligatorio",
      placeTagDone: "Elegido",
      placeDom: "🏠 Casa / sofá",
      placeBar: "🍻 Pub / sport bar",
      placeStrefa: "🎉 Zona fan / amigos",
      cityTitle: "Ciudad (local, visitante o propia)",
      cityGroupGeneral: "Otras ciudades",
      cityCustomOption: "Otra / ciudad propia…",
      cityCustomPlaceholder: "Escribe tu ciudad…",
      kanapaConfirmSetupBtn: "Ir a señales, cambios y marcador →",
      kanapaOpenProfileBtn: "⚙ Cambiar equipo / lugar",
      kanapaStep2Title: "Elige equipo, lugar y ciudad",
      kanapaStep2Subtitle: "Confirma tu selección para desbloquear señales, cambios y el marcador sincronizado con tu TV.",
      tvDelay: "Retraso de TV / stream",
      tvDelayStep0: "PASO 1 • Retraso de TV / stream",
      tvGateBadge: "CALIBRACIÓN TV",
      tvGateTitle: "Sincroniza el reloj con tu televisor",
      tvGateSubtitle: "Ajusta el retraso de tu TV antes de ver el marcador para evitar spoilers.",
      tvGateHint: "Indica el tiempo de tu pantalla o tu retraso antes de mostrar el resultado y la elección de equipo.",
      tvConfirmBtn: "Confirmar retraso y elegir equipo y lugar →",
      tvOpenCalibration: "⚙ Cambiar retraso TV",
      tvSummaryText: (sec) => `📺 Búfer TV: ${sec} s (sin spoilers)`,
      tvClockSync: "Ajustar al reloj de tu TV",
      tvClockHint: "Introduce el minuto y segundo de tu televisor para calcular tu retraso exacto.",
      tvSyncBtn: "Ajustar a TV",
      tvBufferBadge: (sec) => `Búfer: ${sec} s (sin spoilers)`,
      tvSyncedMsg: (tvStr, sec) => `Sincronizado con TV (${tvStr}) → retraso: ${sec} s`,
      bpmTitleStadion: "Pulsera deportiva (opcional)",
      bpmTitleKanapa: "Simulación de pulso (opcional)",
      bpmToggleStadion: "Enviar pulso al marcador",
      bpmToggleKanapa: "Enviar pulso BPM desde el sofá",
      autoSim: "Auto-simulación de pulso",
      bpmLow: "Calma",
      bpmMid: "Tensión",
      bpmHigh: "Éxtasis",
      previewTitle: "Señal del equipo ahora",
      previewTag: "Zona de Tensión",
      trybunySay: "La grada dice",
      kanapaSay: "El sofá dice",
      voteSent: (signalName) => `¡Señal «${signalName}» enviada al entrenador y al equipo!`,
    },
    en: {
      roleStadion: "STADIUM",
      roleKanapa: "COUCH",
      connLiveWs: "LIVE",
      connLiveSse: "LIVE",
      connReconnecting: "CONNECTING…",
      modeDemo: "DEMO MODE",
      modeLive: "LIVE MATCH",
      channelStadion: "AT THE STADIUM • LIVE",
      channelKanapa: "WATCHING ON TV • SPOILER-FREE",
      mainTitle: "Tell the pitch what you see",
      step1Stadion: "1. Who are you backing?",
      step1Kanapa: "2. Who are you backing?",
      step1TagStadion: "Team & stand",
      step1TagKanapa: "Team & spot",
      step1TagDone: "Ready",
      teamPromptStadion: "Pick your team and stand — you'll jump straight into live reactions.",
      teamPromptKanapa: "Pick your team, viewing spot and city to join the match live.",
      needStandHint: (teamLabel) => `✓ ${teamLabel} — now pick your stand below.`,
      needTeamHint: (standLabel) => `✓ ${standLabel} — now pick your team above.`,
      selectedStadionHint: (teamLabel, standLabel) => `✓ ${teamLabel} • ${standLabel}`,
      needPlaceHint: (teamLabel) => `✓ ${teamLabel} — pick where you're watching below.`,
      needTeamKanapaHint: (placeLabel) => `✓ ${placeLabel} — now pick your team above.`,
      readyKanapaHint: (teamLabel, placeLabel, cityLabel) => `✓ ${teamLabel} • ${placeLabel} / ${cityLabel}`,
      step2Stadion: "Boost the roar",
      step2Kanapa: "Boost the roar",
      tagStadion: "Live action",
      tagKanapa: "Live action",
      subTitle: "Who should come off & on?",
      subTag: "Sub",
      subStepA: "Coming off:",
      subStepB: () => "Coming on from bench:",
      subConfirmOut: (outLbl) => `Off: ${outLbl}`,
      subConfirmIn: (inLbl) => `On: ${inLbl}`,
      subConfirm: (outLbl, inLbl) => `Sub: ${outLbl} → ${inLbl}`,
      sectorTitle: "Your stand / sector",
      sectorTag: "Pick one",
      sectorTagDone: "Selected",
      placeTitle: "Where are you watching?",
      placeTag: "Pick one",
      placeTagDone: "Selected",
      placeDom: "🏠 Home",
      placeBar: "🍻 Pub / bar",
      placeStrefa: "🎉 Fan zone",
      cityTitle: "Your city",
      cityGroupGeneral: "Other cities",
      cityCustomOption: "Other / custom city…",
      cityCustomPlaceholder: "Enter your city…",
      kanapaConfirmSetupBtn: "Done — join the match →",
      kanapaOpenProfileBtn: "Change",
      kanapaStep2Title: "Pick your team & spot",
      kanapaStep2Subtitle: "Confirm to unlock live reactions and your TV-synced score.",
      tvDelay: "TV clock",
      tvDelayStep0: "1. Sync your TV clock",
      tvGateBadge: "TV CLOCK",
      tvGateTitle: "Sync your TV clock — spoiler-free",
      tvGateSubtitle: "Match the clock on your screen so goals never spoil your broadcast.",
      tvGateHint: "Enter your TV clock or pick a delay — we play spoiler-free.",
      tvConfirmBtn: "Next — pick your team →",
      tvOpenCalibration: "Change",
      tvSummaryText: (sec) => `📺 TV clock: ${sec} s delay`,
      tvClockSync: "Enter your TV clock",
      tvClockHint: "Type the minute and second on your TV or tap ▲/▼.",
      tvSyncBtn: "Sync",
      tvBufferBadge: (sec) => `Delay: ${sec} s`,
      tvSyncedMsg: (tvStr, sec) => `Synced (${tvStr}) → ${sec} s delay`,
      bpmTitleStadion: "Your heart rate (optional)",
      bpmTitleKanapa: "Your heart rate (optional)",
      bpmToggleStadion: "Share my heart rate on the screen",
      bpmToggleKanapa: "Share my heart rate live",
      autoSim: "Simulate live pulse",
      bpmLow: "Calm",
      bpmMid: "Tension",
      bpmHigh: "Peak",
      previewTitle: "What fans say now",
      previewTag: "Stands vs Couch",
      trybunySay: "Stands",
      kanapaSay: "Couch",
      voteSent: (signalName) => `Your call “${signalName}” is live!`,
    },
  };

  const MOMENT_I18N = {
    sv: {
      "28": {
        title: "Frispark vid 22 meter",
        subtitle: "Frispark precis utanför straffområdet — vilken signal skickar vi till skytten och staben?",
        optATitle: "FULLT ÖS FRAMÅT",
        optADesc: "Impuls till skytten: full risk, attack och skott!",
        optBTitle: "PARKERA BUSSEN",
        optBDesc: "Impuls till laget: noll risk, säkra bakåt",
      },
      "45": {
        title: "Paus — snack i omklädningsrummet",
        subtitle: "Halvtid. Vad bör tränaren och laget höra inför andra halvlek?",
        optATitle: "FULLT ÖS FRAMÅT",
        optADesc: "Signal till staben: hög press från minut 46 och attack!",
        optBTitle: "PARKERA BUSSEN",
        optBDesc: "Signal till laget: kompakt försvar och kontroll",
      },
      "84": {
        title: "Slutskedet — 6 minuter kvar!",
        subtitle: "Slutminuter. Berätta för laget om vi går för seger eller säkrar resultatet.",
        optATitle: "FULLT ÖS FRAMÅT",
        optADesc: "Uppmaning till planen: full offensiv och jakt på mål!",
        optBTitle: "PARKERA BUSSEN",
        optBDesc: "Signal till laget: stäng ytorna och försvara resultatet",
      },
      live: {
        title: "Matchen live — skicka signal till laget",
        optATitle: "FULLT ÖS FRAMÅT",
        optADesc: "Hög press och offensivt tryck framåt",
        optBTitle: "PARKERA BUSSEN",
        optBDesc: "Kompakt försvar och säkra resultatet",
      },
    },
    de: {
      "28": {
        title: "Freistoß aus 22 Metern",
        subtitle: "Foul kurz vor dem Strafraum — welches Signal senden wir an Schütze und Trainerstab?",
        optATitle: "VOLL NACH VORN",
        optADesc: "Impuls für den Schützen: volles Risiko, Angriff!",
        optBTitle: "BUS PARKEN",
        optBDesc: "Impuls fürs Team: null Risiko, hinten absichern",
      },
      "45": {
        title: "Halbzeit — Kabinenansprache",
        subtitle: "Zur Pause: Was sollen Trainer und Mannschaft vor der 2. Halbzeit hören?",
        optATitle: "VOLL NACH VORN",
        optADesc: "Signal an den Stab: hohes Pressing und Offensive ab Minute 46!",
        optBTitle: "BUS PARKEN",
        optBDesc: "Signal fürs Team: kompakt stehen und Konter verhindern",
      },
      "84": {
        title: "Schlussphase — noch 6 Minuten!",
        subtitle: "84. Minute: Sag dem Team, ob wir auf Sieg gehen oder das Ergebnis halten.",
        optATitle: "VOLL NACH VORN",
        optADesc: "Aufruf ans Feld: volle Offensive bis zum Schlusspfiff!",
        optBTitle: "BUS PARKEN",
        optBDesc: "Signal fürs Team: Bus parken und Ergebnis absichern",
      },
      live: {
        title: "Spiel live — Signal ans Team senden",
        optATitle: "VOLL NACH VORN",
        optADesc: "Hohes Pressing und maximaler Offensivdruck",
        optBTitle: "BUS PARKEN",
        optBDesc: "Kompakte Defensive, null Risiko",
      },
    },
    es: {
      "28": {
        title: "Falta directa a 22 metros",
        subtitle: "Falta al borde del área — ¿qué señal enviamos al lanzador y al cuerpo técnico?",
        optATitle: "TODOS AL ATAQUE",
        optADesc: "Impulso para el lanzador: ¡riesgo total, a por el gol!",
        optBTitle: "PONER EL AUTOBÚS",
        optBDesc: "Impulso para el equipo: cero riesgos, defender atrás",
      },
      "45": {
        title: "Descanso — charla en el vestuario",
        subtitle: "Al descanso: ¿qué debe escuchar el entrenador antes de la segunda parte?",
        optATitle: "TODOS AL ATAQUE",
        optADesc: "Señal al cuerpo técnico: ¡presión alta y ataque desde el 46!",
        optBTitle: "PONER EL AUTOBÚS",
        optBDesc: "Señal al equipo: defensa compacta y cerrar espacios",
      },
      "84": {
        title: "Tramo final — ¡quedan 6 minutos!",
        subtitle: "Minutos finales: dile al equipo si vamos a por la victoria o aseguramos el marcador.",
        optATitle: "TODOS AL ATAQUE",
        optADesc: "Llamada al campo: ¡ofensiva total hasta el final!",
        optBTitle: "PONER EL AUTOBÚS",
        optBDesc: "Señal al equipo: autobús atrás y asegurar el resultado",
      },
      live: {
        title: "Partido en vivo — envía señal al equipo",
        optATitle: "TODOS AL ATAQUE",
        optADesc: "Presión alta y empuje ofensivo total",
        optBTitle: "PONER EL AUTOBÚS",
        optBDesc: "Defensa cerrada y control del resultado",
      },
    },
    en: {
      "28": {
        title: "Free kick at 22 meters",
        subtitle: "Foul just outside the box — how should we play right now?",
        optATitle: "Attack",
        optADesc: "High press and full attack on goal!",
        optBTitle: "Control",
        optBDesc: "Steady possession and midfield control",
        optCTitle: "Bus",
        optCDesc: "Park the bus, zero risk",
      },
      "45": {
        title: "Halftime — dressing room talk",
        subtitle: "At the break: what's the game plan for the second half?",
        optATitle: "Attack",
        optADesc: "High press from minute 46 and attack!",
        optBTitle: "Control",
        optBDesc: "Smart buildup and control the tempo",
        optCTitle: "Bus",
        optCDesc: "Compact defense and protect the score",
      },
      "84": {
        title: "Final stretch — 6 minutes left!",
        subtitle: "Closing minutes: push for the win, control or park the bus?",
        optATitle: "Attack",
        optADesc: "Full attack for the winning goal!",
        optBTitle: "Control",
        optBDesc: "Keep the ball far from our box",
        optCTitle: "Bus",
        optCDesc: "Park the bus until the final whistle",
      },
      live: {
        title: "Live match — tell the pitch what you see",
        optATitle: "Attack",
        optADesc: "High pressing and full offensive pressure",
        optBTitle: "Control",
        optBDesc: "Steady possession and control the tempo",
        optCTitle: "Bus",
        optCDesc: "Park the bus and lock down spaces",
      },
    },
  };

  function translateClockStatus(mc, lang) {
    if (!mc) return "";
    if (lang === "pl") return mc.status_label || "";
    const half = mc.half === 2 ? 2 : 1;
    const maps = {
      en: {
        HALFTIME: "HALFTIME",
        FINISHED: "FULL TIME",
        RUNNING: mc.running ? `LIVE • ${half === 1 ? "1ST" : "2ND"} HALF` : `SIM • ${half === 1 ? "1ST" : "2ND"} HALF`,
        PAUSED: `PAUSED • ${half === 1 ? "1ST" : "2ND"} HALF`,
      },
      sv: {
        HALFTIME: "PAUS",
        FINISHED: "SLUT",
        RUNNING: mc.running ? `LIVE • ${half}:A HALVLEK` : `SIM • ${half}:A HALVLEK`,
        PAUSED: `PAUSAD • ${half}:A HALVLEK`,
      },
      de: {
        HALFTIME: "HALBZEIT",
        FINISHED: "BEENDET",
        RUNNING: mc.running ? `LIVE • ${half}. HALBZEIT` : `SIM • ${half}. HALBZEIT`,
        PAUSED: `PAUSE • ${half}. HALBZEIT`,
      },
      es: {
        HALFTIME: "DESCANSO",
        FINISHED: "FINAL",
        RUNNING: mc.running ? `EN VIVO • ${half}.ª PARTE` : `SIM • ${half}.ª PARTE`,
        PAUSED: `PAUSA • ${half}.ª PARTE`,
      },
    };
    const dict = maps[lang] || maps.en;
    return dict[mc.state] || mc.status_label || "";
  }

  function resolveTeamLanguage(snap, supportSide) {
    if (manualUiLang === "pl" || manualUiLang === "en") {
      return manualUiLang;
    }
    if (!snap || !snap.match_info || !supportSide) {
      return "pl";
    }
    if (supportSide === "home") return snap.match_info.home_lang || "pl";
    if (supportSide === "away") return snap.match_info.away_lang || "en";
    return "pl";
  }

  function setConnBadge(text) {
    const connEl = document.getElementById("connStatus");
    if (connEl) connEl.textContent = text;
  }

  function renderTopbarStatus(snap, lang, hideClockForCalibration) {
    if (!snap) return;
    const useLang = lang || currentUiLang || "pl";
    const dict = I18N[useLang] || I18N.pl;
    const modeEl = document.getElementById("matchModeBadge");
    const clockEl = document.getElementById("matchClockBadge");
    const isLive = snap.match_mode === "LIVE_MATCH";
    const mc = snap.match_clock || {};

    if (modeEl) {
      modeEl.textContent = isLive ? dict.modeLive : dict.modeDemo;
      modeEl.className = isLive ? "mode-pill mode-live" : "mode-pill mode-demo";
    }
    if (clockEl) {
      if (hideClockForCalibration) {
        clockEl.textContent = dict.tvGateBadge;
        clockEl.className = "clock-pill tabular";
        return;
      }
      if (mc.status_label) {
        const statusText = translateClockStatus(mc, useLang);
        clockEl.textContent = mc.formatted ? `${statusText} • ${mc.formatted}` : statusText;
        if (mc.state === "HALFTIME") {
          clockEl.className = "clock-pill tabular clock-halftime";
        } else if (mc.state === "FINISHED") {
          clockEl.className = "clock-pill tabular clock-finished";
        } else if (mc.running) {
          clockEl.className = "clock-pill tabular clock-running";
        } else {
          clockEl.className = "clock-pill tabular";
        }
      }
    }
  }

  function formatHeroMinute(snap) {
    const mc = snap.match_clock;
    if (snap.match_mode === "LIVE_MATCH" && mc && mc.formatted) {
      return mc.formatted;
    }
    if (mc && mc.formatted && snap.moment && snap.moment.minute) {
      const presetMin = `${String(snap.moment.minute).replace("'", "").padStart(2, "0")}:00`;
      if (mc.formatted !== presetMin) {
        return mc.formatted;
      }
    }
    return snap.moment ? snap.moment.minute : "00:00";
  }

  function connectSSE(onState, getDelaySec) {
    if (eventSource) eventSource.close();
    const delaySec = getDelaySec ? Number(getDelaySec() || 0) : 0;
    const qs = delaySec > 0 ? `?delay_sec=${encodeURIComponent(delaySec)}` : "";
    eventSource = new EventSource(`/api/events${qs}`);
    eventSource.addEventListener("state", (ev) => {
      try {
        const snap = JSON.parse(ev.data);
        latestState = snap;
        onState(snap);
      } catch (err) {
        console.error("SSE parse error", err);
      }
    });
    eventSource.onopen = () => {
      const dict = I18N[currentUiLang] || I18N.pl;
      setConnBadge(dict.connLiveSse);
    };
    eventSource.onerror = () => {
      const dict = I18N[currentUiLang] || I18N.pl;
      setConnBadge(dict.connReconnecting);
    };
  }

  function connectRealtime(onState, getDelaySec) {
    const buildQuery = () => {
      const d = getDelaySec ? Number(getDelaySec() || 0) : 0;
      return d > 0 ? `?delay_sec=${encodeURIComponent(d)}` : "";
    };

    fetch(`/api/state${buildQuery()}`)
      .then((r) => r.json())
      .then((snap) => {
        latestState = snap;
        onState(snap);
      })
      .catch(() => {});

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";

    function openWS() {
      if (ws) {
        try {
          ws.close();
        } catch (_) {}
      }
      const wsUrl = `${proto}//${window.location.host}/ws${buildQuery()}`;
      let opened = false;
      try {
        ws = new WebSocket(wsUrl);
      } catch (_) {
        connectSSE(onState, getDelaySec);
        return;
      }

      ws.onopen = () => {
        opened = true;
        const dict = I18N[currentUiLang] || I18N.pl;
        setConnBadge(dict.connLiveWs);
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          const snap = msg.type === "state" ? msg.data : msg;
          if (snap && snap.moment) {
            latestState = snap;
            onState(snap);
          }
        } catch (err) {
          console.error("WS parse error", err);
        }
      };

      ws.onclose = () => {
        if (!opened) {
          connectSSE(onState, getDelaySec);
          return;
        }
        const dict = I18N[currentUiLang] || I18N.pl;
        setConnBadge(dict.connReconnecting);
        if (reconnectTimer) clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(openWS, 1500);
      };

      ws.onerror = () => {
        if (!opened) {
          try {
            ws.close();
          } catch (_) {}
        }
      };
    }

    openWS();

    return {
      setDelay(sec) {
        const cleanSec = Math.max(0, Math.min(600, Number(sec || 0)));
        if (ws && ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: "set_delay", delay_sec: cleanSec }));
          } catch (_) {}
        } else if (eventSource) {
          connectSSE(onState, getDelaySec);
        }
        fetch(`/api/state?delay_sec=${encodeURIComponent(cleanSec)}`)
          .then((r) => r.json())
          .then((snap) => {
            latestState = snap;
            onState(snap);
          })
          .catch(() => {});
      },
    };
  }

  /* =========================================================
     MOBILE FAN VIEWS (/stadion & /kanapa)
     ========================================================= */
  function initFanPage(channel) {
    const voterId = getVoterId(channel);
    let selectedChoice = null;
    let currentMomentId = null;
    let currentMatchMode = null;
    let selectedSector = null; // chosen together with team in Step 1 on /stadion
    let selectedPlace = null; // chosen together with team in Step 2 on /kanapa
    let selectedCity = "";
    let customCityText = "";
    let selectedSupport = null; // null until user picks team
    let selectedSubOut = null;
    let selectedSubIn = null;
    const savedDelayRaw = channel === "kanapa" ? localStorage.getItem("gtvk_kanapa_tv_delay") : null;
    const savedDelayNum = savedDelayRaw !== null ? Number(savedDelayRaw) : NaN;
    let tvDelaySec =
      channel === "kanapa"
        ? (Number.isFinite(savedDelayNum) && savedDelayNum >= 0 ? Math.min(180, Math.round(savedDelayNum)) : 15)
        : 0;
    let tvCalibrated = channel !== "kanapa";
    let tvCalibrationOpen = channel === "kanapa";
    let kanapaSetupConfirmed = channel !== "kanapa";
    let kanapaProfileOpen = false;
    let stadionSetupConfirmed = false;
    let stadionProfileOpen = channel === "stadion";
    let currentScenarioSeq = null;
    let lastStandListKey = "";
    let lastCityListKey = "";
    let tvClockInputsTouched = false;
    let activeFanTab = "stats";
    let activeReplayId = null;
    let replayStepTimer = null;
    let lastMomentsSig = "";
    let rtCtrl = null;
    let bpmEnabled = true;
    let currentBpm = channel === "stadion" ? 124 : 92;
    let autoSimulate = false;
    let pulseTimer = null;
    const TAP_BATCH_MS = 350;
    let userTapCount = 0;
    let pendingTapChoice = null;
    let pendingTapCount = 0;
    let tapBatchTimer = null;
    let tapBumpTimer = null;
    let lastSeenTotalVotes = 0;
    const pendingReactions = {};
    let reactionBatchTimer = null;
    const localReactionBumps = { goal: 0, boo: 0, gasp: 0, cheer: 0 };

    const tvCalibrationCard = document.getElementById("tvCalibrationCard");
    const tvDelaySummaryBar = document.getElementById("tvDelaySummaryBar");
    const tvDelaySummaryText = document.getElementById("tvDelaySummaryText");
    const tvHeroClock = document.getElementById("tvHeroClock");
    const tvHeroLiveStadium = document.getElementById("tvHeroLiveStadium");
    const tvHeroClockSub = document.getElementById("tvHeroClockSub");
    const kanapaProfileSummaryBar = document.getElementById("kanapaProfileSummaryBar");
    const kanapaProfileSummaryText = document.getElementById("kanapaProfileSummaryText");
    const btnOpenKanapaProfile = document.getElementById("btnOpenKanapaProfile");
    const btnConfirmKanapaSetup = document.getElementById("btnConfirmKanapaSetup");
    const stadionProfileSummaryBar = document.getElementById("stadionProfileSummaryBar");
    const stadionProfileSummaryText = document.getElementById("stadionProfileSummaryText");
    const btnOpenStadionProfile = document.getElementById("btnOpenStadionProfile");
    const btnConfirmStadionSetup = document.getElementById("btnConfirmStadionSetup");
    const tvGateTeamsLabel = document.getElementById("tvGateTeamsLabel");
    const tvGateClockLabel = document.getElementById("tvGateClockLabel");
    const btnOpenTvCalibration = document.getElementById("btnOpenTvCalibration");
    const btnConfirmTvDelay = document.getElementById("btnConfirmTvDelay");
    const teamStepCard = document.getElementById("teamStepCard");
    const fanStep2Content = document.getElementById("fanStep2Content");
    const teamSelectedHint = document.getElementById("teamSelectedHint");
    const standPickerGroup = document.getElementById("standPickerGroup");
    const citySelect = document.getElementById("citySelect");
    const customCityInput = document.getElementById("customCityInput");
    const subOutList = document.getElementById("subOutList");
    const subInList = document.getElementById("subInList");
    const subBenchBox = document.getElementById("subBenchBox");
    const lblSubStepA = document.getElementById("lblSubStepA");
    const lblSubStepB = document.getElementById("lblSubStepB");
    const subConfirm = document.getElementById("subConfirm");
    const tvDelayVal = document.getElementById("tvDelayVal");
    const tvDelaySlider = document.getElementById("tvDelaySlider");
    const tvBufferBadge = document.getElementById("tvBufferBadge");
    const tvSyncMin = document.getElementById("tvSyncMin");
    const tvSyncSec = document.getElementById("tvSyncSec");
    const btnSyncTvClock = document.getElementById("btnSyncTvClock");
    const tvSyncStatus = document.getElementById("tvSyncStatus");

    const tabFanStats = document.getElementById("tabFanStats");
    const tabFanReplays = document.getElementById("tabFanReplays");
    const fanStatsPane = document.getElementById("fanStatsPane");
    const fanReplaysPane = document.getElementById("fanReplaysPane");
    const fanHubDelayBadge = document.getElementById("fanHubDelayBadge");
    const fanStatsScoreRow = document.getElementById("fanStatsScoreRow");
    const fanMatchStatsBars = document.getElementById("fanMatchStatsBars");
    const fanStatsMoodRow = document.getElementById("fanStatsMoodRow");
    const fanMomentsTimeline = document.getElementById("fanMomentsTimeline");
    const fanReplayStage = document.getElementById("fanReplayStage");
    const replayStageTitle = document.getElementById("replayStageTitle");
    const replayPitchWrap = document.getElementById("replayPitchWrap");
    const replayStepsBox = document.getElementById("replayStepsBox");
    const replayStageMeta = document.getElementById("replayStageMeta");
    const btnCloseReplay = document.getElementById("btnCloseReplay");
    const btnReplayAgain = document.getElementById("btnReplayAgain");

    const minuteEl = document.getElementById("momentMinute");
    const titleEl = document.getElementById("momentTitle");
    const subEl = document.getElementById("momentSubtitle");
    const optATitle = document.getElementById("optATitle");
    const optADesc = document.getElementById("optADesc");
    const optAPct = document.getElementById("optAPct");
    const optBTitle = document.getElementById("optBTitle");
    const optBDesc = document.getElementById("optBDesc");
    const optBPct = document.getElementById("optBPct");
    const optCTitle = document.getElementById("optCTitle");
    const optCDesc = document.getElementById("optCDesc");
    const optCPct = document.getElementById("optCPct");
    const impulseGrid = document.getElementById("impulseGrid");
    const btnA = document.getElementById("btnOptA");
    const btnB = document.getElementById("btnOptB");
    const btnC = document.getElementById("btnOptC");
    const statusBanner = document.getElementById("voteConfirm");
    const userTapCountEl = document.getElementById("userTapCount");
    const lblUserTapCaption = document.getElementById("lblUserTapCaption");
    const lblUserTapHint = document.getElementById("lblUserTapHint");
    const reactionStatusEl = document.getElementById("reactionStatus");
    const reactCountEls = {
      goal: document.getElementById("reactCountGoal"),
      boo: document.getElementById("reactCountBoo"),
      gasp: document.getElementById("reactCountGasp"),
      cheer: document.getElementById("reactCountCheer"),
    };

    const bpmToggle = document.getElementById("bpmEnabled");
    const bpmSlider = document.getElementById("bpmSlider");
    const bpmReadout = document.getElementById("bpmReadout");
    const heartIcon = document.getElementById("heartIcon");
    const autoSimToggle = document.getElementById("autoSimToggle");
    const bpmControls = document.getElementById("bpmControls");

    const miniSignalHeadline = document.getElementById("miniSignalHeadline");
    const miniStadionBpm = document.getElementById("miniStadionBpm");
    const miniKanapaBpm = document.getElementById("miniKanapaBpm");
    const fanScoreboard = document.getElementById("fanScoreboard");
    const btnSupportHome = document.getElementById("btnSupportHome");
    const btnSupportAway = document.getElementById("btnSupportAway");

    function getResolvedCity() {
      if (channel !== "kanapa") return null;
      if (citySelect && citySelect.value === "__custom__") {
        const custom = (customCityInput ? customCityInput.value.trim() : customCityText.trim());
        return custom || "Inne miasto";
      }
      if (citySelect && citySelect.value) {
        return citySelect.value;
      }
      return selectedCity || "Warszawa";
    }

    function getPlaceDisplayLabel(placeKey, lang) {
      const dict = I18N[lang || currentUiLang] || I18N.pl;
      if (placeKey === "bar") return dict.placeBar;
      if (placeKey === "strefa") return dict.placeStrefa;
      return dict.placeDom;
    }

    function updateStepHints(snap, lang) {
      const dict = I18N[lang || currentUiLang] || I18N.pl;
      const mi = snap && snap.match_info;
      const teamLabel =
        selectedSupport && mi
          ? (selectedSupport === "home"
              ? `${mi.home_flag || "⚽"} ${mi.home_team}`
              : `${mi.away_flag || "⚽"} ${mi.away_team}`)
          : "";

      if (channel === "stadion") {
        const standLabel = selectedSector ? translateStand(selectedSector, lang || currentUiLang) : "";
        if (teamSelectedHint) {
          if (selectedSupport && selectedSector) {
            teamSelectedHint.textContent = dict.selectedStadionHint(teamLabel || selectedSupport, standLabel);
            teamSelectedHint.hidden = false;
          } else if (selectedSupport) {
            teamSelectedHint.textContent = dict.needStandHint(teamLabel || selectedSupport);
            teamSelectedHint.hidden = false;
          } else if (selectedSector) {
            teamSelectedHint.textContent = dict.needTeamHint(standLabel);
            teamSelectedHint.hidden = false;
          } else {
            teamSelectedHint.hidden = true;
          }
        }
        const extra = getFanExtra(lang || currentUiLang);
        if (stadionProfileSummaryText && selectedSupport && selectedSector) {
          stadionProfileSummaryText.textContent = `${extra.supportingPrefix} ${teamLabel || selectedSupport} • ${standLabel}`;
        }
      } else {
        const extra = getFanExtra(lang || currentUiLang);
        const placeLabel = selectedPlace ? getPlaceDisplayLabel(selectedPlace, lang || currentUiLang) : "";
        const placeClean = placeLabel.replace(/^[^\p{L}\p{N}]+/u, "").trim() || placeLabel;
        const cityLabel = getResolvedCity();
        if (teamSelectedHint) {
          if (!tvCalibrated) {
            teamSelectedHint.hidden = true;
          } else if (selectedSupport && selectedPlace) {
            teamSelectedHint.textContent = dict.readyKanapaHint(
              teamLabel || selectedSupport,
              placeClean,
              cityLabel
            );
            teamSelectedHint.hidden = false;
          } else if (selectedSupport) {
            teamSelectedHint.textContent = dict.needPlaceHint(teamLabel || selectedSupport);
            teamSelectedHint.hidden = false;
          } else if (selectedPlace) {
            teamSelectedHint.textContent = dict.needTeamKanapaHint(placeClean);
            teamSelectedHint.hidden = false;
          } else {
            teamSelectedHint.hidden = true;
          }
        }
        if (kanapaProfileSummaryText && selectedSupport && selectedPlace) {
          kanapaProfileSummaryText.textContent = `${extra.supportingPrefix} ${teamLabel || selectedSupport} • ${placeClean} / ${cityLabel}`;
        }
      }
    }

    function updateSupportButtonsUI() {
      if (btnSupportHome) {
        btnSupportHome.classList.toggle("active-home", selectedSupport === "home");
      }
      if (btnSupportAway) {
        btnSupportAway.classList.toggle("active-away", selectedSupport === "away");
      }
      if (channel === "kanapa") {
        const showTeamStep = tvCalibrated && !tvCalibrationOpen && (!kanapaSetupConfirmed || kanapaProfileOpen);
        const showStep3 = tvCalibrated && !tvCalibrationOpen && kanapaSetupConfirmed && !kanapaProfileOpen;
        if (tvCalibrationCard) tvCalibrationCard.hidden = !tvCalibrationOpen;
        if (tvDelaySummaryBar) tvDelaySummaryBar.hidden = !tvCalibrated || tvCalibrationOpen;
        if (kanapaProfileSummaryBar) kanapaProfileSummaryBar.hidden = !showStep3;
        if (teamStepCard) teamStepCard.hidden = !showTeamStep;
        if (fanScoreboard) fanScoreboard.hidden = false;
        if (fanStep2Content) fanStep2Content.hidden = !showStep3;
        if (btnConfirmKanapaSetup) {
          btnConfirmKanapaSetup.disabled = !(selectedSupport && selectedPlace);
        }
      } else {
        const stadionReady = Boolean(selectedSupport && selectedSector);
        if (stadionReady && !stadionSetupConfirmed) {
          stadionSetupConfirmed = true;
          stadionProfileOpen = false;
        }
        const showStadionSetup = !stadionReady || stadionProfileOpen;
        if (teamStepCard) teamStepCard.hidden = !showStadionSetup;
        if (stadionProfileSummaryBar) stadionProfileSummaryBar.hidden = !stadionReady || stadionProfileOpen;
        if (btnConfirmStadionSetup) btnConfirmStadionSetup.hidden = !(stadionReady && stadionProfileOpen);
        if (fanStep2Content) fanStep2Content.hidden = !stadionReady;
      }
      updateStepHints(latestState, currentUiLang);
    }

    function syncStandButtonsActive() {
      if (!standPickerGroup) return;
      standPickerGroup.querySelectorAll("[data-sector]").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.sector === selectedSector);
      });
    }

    function renderStandButtons(snap, lang) {
      if (channel !== "stadion" || !standPickerGroup) return;
      const stands =
        (snap && snap.meta && (snap.meta.match_stands || snap.meta.sectors)) || [
          "Trybuna Północna",
          "Trybuna Południowa",
          "Trybuna Wschodnia",
          "Trybuna Zachodnia",
          "Sektor D (Kocioł)",
          "Sektor Gości",
          "Sektor Rodzinny",
          "Strefa VIP",
        ];
      if (selectedSector && !stands.includes(selectedSector)) {
        selectedSector = null;
      }
      const sig = `${lang}|${stands.join("|")}`;
      if (sig === lastStandListKey) {
        syncStandButtonsActive();
        return;
      }
      lastStandListKey = sig;
      standPickerGroup.innerHTML = "";
      stands.forEach((standName) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "pill-btn";
        btn.dataset.sector = standName;
        btn.dataset.stand = standName;
        btn.textContent = translateStand(standName, lang);
        if (selectedSector === standName) {
          btn.classList.add("active");
        }
        btn.addEventListener("click", () => {
          selectedSector = standName;
          syncStandButtonsActive();
          updateSupportButtonsUI();
          applyFanTranslations(latestState, currentUiLang);
          if (selectedSupport && selectedChoice) {
            sendSignal(selectedChoice);
          }
        });
        standPickerGroup.appendChild(btn);
      });
    }

    function populateKanapaCitySelect(snap, forceTeamDefault) {
      if (channel !== "kanapa" || !citySelect) return;
      const mi = (snap && snap.match_info) || {};
      const mc = (snap && snap.meta && snap.meta.match_cities) || {};
      const homeCities = Array.isArray(mc.home) && mc.home.length ? mc.home : ["Warszawa", "Kraków", "Gdańsk", "Wrocław", "Poznań"];
      const awayCities = Array.isArray(mc.away) && mc.away.length ? mc.away : ["Amsterdam", "Rotterdam", "Haga", "Utrecht"];
      const generalCities = Array.isArray(mc.general) && mc.general.length ? mc.general : ["Warszawa", "Kraków", "Gdańsk", "Wrocław", "Poznań", "Katowice", "Łódź"];
      const dict = I18N[currentUiLang] || I18N.pl;

      const listKey = `${mi.home_team || ""}|${mi.away_team || ""}|${selectedSupport || "none"}|${currentUiLang}`;
      if (!forceTeamDefault && listKey === lastCityListKey) {
        return;
      }
      lastCityListKey = listKey;

      const prevVal = citySelect.value || selectedCity;
      const isCustom = prevVal === "__custom__";

      citySelect.innerHTML = "";
      const seen = new Set();

      const addGroup = (label, list) => {
        const unique = list.filter((c) => c && c !== "Inne miasto" && !seen.has(c));
        if (!unique.length) return;
        const grp = document.createElement("optgroup");
        grp.label = label;
        unique.forEach((cityName) => {
          seen.add(cityName);
          const opt = document.createElement("option");
          opt.value = cityName;
          opt.textContent = cityName;
          grp.appendChild(opt);
        });
        citySelect.appendChild(grp);
      };

      const homeLabel = `${mi.home_flag || "⚽"} ${mi.home_team || "Gospodarze"}`;
      const awayLabel = `${mi.away_flag || "⚽"} ${mi.away_team || "Goście"}`;

      if (selectedSupport === "away") {
        addGroup(awayLabel, awayCities);
        addGroup(dict.cityGroupGeneral, generalCities);
        addGroup(homeLabel, homeCities);
      } else if (selectedSupport === "home") {
        addGroup(homeLabel, homeCities);
        addGroup(dict.cityGroupGeneral, generalCities);
        addGroup(awayLabel, awayCities);
      } else {
        addGroup(homeLabel, homeCities);
        addGroup(awayLabel, awayCities);
        addGroup(dict.cityGroupGeneral, generalCities);
      }

      const customOpt = document.createElement("option");
      customOpt.value = "__custom__";
      customOpt.textContent = dict.cityCustomOption;
      citySelect.appendChild(customOpt);

      const allOptionValues = [...citySelect.options].map((o) => o.value);
      if (isCustom && !forceTeamDefault) {
        citySelect.value = "__custom__";
      } else if (forceTeamDefault) {
        const primary = selectedSupport === "away" ? awayCities[0] : homeCities[0];
        if (isCustom && customCityText.trim()) {
          citySelect.value = "__custom__";
        } else if (primary && allOptionValues.includes(primary)) {
          citySelect.value = primary;
        }
      } else if (prevVal && allOptionValues.includes(prevVal)) {
        citySelect.value = prevVal;
      }

      if (customCityInput) {
        customCityInput.placeholder = dict.cityCustomPlaceholder;
        customCityInput.hidden = citySelect.value !== "__custom__";
      }
      selectedCity = getResolvedCity();
    }

    function applyFanTranslations(snap, lang) {
      const dict = I18N[lang] || I18N.pl;
      const extra = getFanExtra(lang);
      document.documentElement.lang = lang;
      syncLangSwitcherUI(lang);
      const setText = (id, text) => {
        const node = document.getElementById(id);
        if (node && text !== undefined) node.textContent = text;
      };

      setText(
        "brandTitle",
        channel === "stadion" ? extra.brandStadion : extra.brandKanapa
      );
      setText(
        "fanRoleBadge",
        channel === "stadion" ? dict.roleStadion : dict.roleKanapa
      );
      setText(
        "fanChannelTag",
        channel === "stadion" ? dict.channelStadion : dict.channelKanapa
      );
      setText("fanMainTitle", dict.mainTitle);
      setText("lblTvHeroClock", extra.tvHeroClockLabel);
      setText("lblTvMinCaption", extra.tvMinCaption);
      setText("lblTvSecCaption", extra.tvSecCaption);
      setText("lblFanHubTitle", extra.fanHubTitle);
      setText("tabFanStats", extra.tabFanStats);
      setText("tabFanReplays", extra.tabFanReplays);
      setText("btnCloseReplay", extra.replayCloseBtn);
      setText("btnReplayAgain", extra.replayAgainBtn);
      setText("lblStep1", channel === "stadion" ? dict.step1Stadion : dict.step1Kanapa);
      const step1Complete =
        channel === "stadion" ? Boolean(selectedSupport && selectedSector) : Boolean(selectedSupport && selectedPlace);
      setText(
        "lblStep1Tag",
        step1Complete
          ? dict.step1TagDone
          : (channel === "stadion" ? dict.step1TagStadion : dict.step1TagKanapa)
      );
      setText(
        "lblTeamPrompt",
        channel === "stadion" ? dict.teamPromptStadion : dict.teamPromptKanapa
      );
      setText(
        "lblImpulsesTitle",
        channel === "stadion" ? dict.step2Stadion : dict.step2Kanapa
      );
      setText(
        "lblImpulsesTag",
        channel === "stadion" ? dict.tagStadion : dict.tagKanapa
      );
      setText("lblSubTitle", dict.subTitle);
      setText("lblSubTag", dict.subTag);
      setText("lblSubStepA", dict.subStepA);
      if (lblSubStepB) {
        lblSubStepB.textContent = dict.subStepB(
          selectedSubOut ? `#${selectedSubOut.number} ${selectedSubOut.name}` : ""
        );
      }
      setText("lblSectorTitle", dict.sectorTitle);
      setText("lblSectorTag", selectedSector ? dict.sectorTagDone : dict.sectorTag);
      setText("lblPlaceTitle", dict.placeTitle);
      setText("lblPlaceTag", selectedPlace ? dict.placeTagDone : dict.placeTag);
      setText("btnPlaceDom", dict.placeDom);
      setText("btnPlaceBar", dict.placeBar);
      setText("btnPlaceStrefa", dict.placeStrefa);
      setText("lblCityTitle", dict.cityTitle);
      setText("btnConfirmKanapaSetup", dict.kanapaConfirmSetupBtn);
      setText("btnOpenKanapaProfile", dict.kanapaOpenProfileBtn);
      setText("btnOpenStadionProfile", extra.changeBtn);
      setText("btnConfirmStadionSetup", extra.stadionDoneBtn);
      if (customCityInput) {
        customCityInput.placeholder = dict.cityCustomPlaceholder;
      }
      setText("lblTvDelay", channel === "kanapa" ? dict.tvDelayStep0 : dict.tvDelay);
      setText("lblTvGateHint", dict.tvGateHint);
      setText("btnConfirmTvDelay", dict.tvConfirmBtn);
      setText("btnOpenTvCalibration", dict.tvOpenCalibration);
      setText("lblTvClockSync", dict.tvClockSync);
      setText("lblTvClockHint", dict.tvClockHint);
      setText("btnSyncTvClock", dict.tvSyncBtn);
      if (tvBufferBadge) tvBufferBadge.textContent = dict.tvBufferBadge(tvDelaySec);
      if (tvDelaySummaryText) tvDelaySummaryText.textContent = dict.tvSummaryText(tvDelaySec);
      setText(
        "lblBpmTitle",
        channel === "stadion" ? dict.bpmTitleStadion : dict.bpmTitleKanapa
      );
      setText(
        "lblBpmToggle",
        channel === "stadion" ? dict.bpmToggleStadion : dict.bpmToggleKanapa
      );
      setText("lblAutoSim", dict.autoSim);
      setText("bpmPresetLow", `${dict.bpmLow} ${channel === "stadion" ? 78 : 72}`);
      setText("bpmPresetMid", `${dict.bpmMid} ${channel === "stadion" ? 118 : 104}`);
      setText("bpmPresetHigh", `${dict.bpmHigh} ${channel === "stadion" ? 154 : 136}`);
      setText("lblPreviewTitle", dict.previewTitle);
      setText("lblPreviewTag", dict.previewTag);
      setText("lblTrybunySay", dict.trybunySay);
      setText("lblKanapaSay", dict.kanapaSay);
      if (lblUserTapCaption) lblUserTapCaption.textContent = extra.userTapCaption;
      if (lblUserTapHint) {
        lblUserTapHint.textContent =
          channel === "stadion" ? extra.userTapHintStadion : extra.userTapHintKanapa;
      }
      setText("lblReactionsTitle", extra.reactionsTitle);
      setText("lblReactionsTag", extra.reactionsTag);
      setText("lblReactGoal", extra.reactGoal);
      setText("lblReactBoo", extra.reactBoo);
      setText("lblReactGasp", extra.reactGasp);
      setText("lblReactCheer", extra.reactCheer);

      updateStepHints(snap, lang);

      if (ws && ws.readyState === WebSocket.OPEN) {
        setConnBadge(dict.connLiveWs);
      } else if (eventSource && eventSource.readyState === EventSource.OPEN) {
        setConnBadge(dict.connLiveSse);
      }
    }

    async function sendSubstitutionSelection(lang) {
      const dict = I18N[lang || currentUiLang] || I18N.pl;
      if (!selectedSubOut && !selectedSubIn) {
        if (subConfirm) subConfirm.classList.remove("visible");
        return;
      }
      try {
        const nextSnap = await apiPost("/api/substitution", {
          channel,
          player_out: selectedSubOut,
          player_in: selectedSubIn,
          supported_team: selectedSupport,
          voter_id: voterId,
        });
        if (channel !== "kanapa" || tvDelaySec <= 0) {
          latestState = nextSnap;
        }
        if (subConfirm) {
          const outLbl = selectedSubOut ? `#${selectedSubOut.number} ${selectedSubOut.name}` : "";
          const inLbl = selectedSubIn ? `#${selectedSubIn.number} ${selectedSubIn.name}` : "";
          if (selectedSubOut && selectedSubIn) {
            subConfirm.textContent = dict.subConfirm(outLbl, inLbl);
          } else if (selectedSubOut) {
            subConfirm.textContent = dict.subConfirmOut(outLbl);
          } else {
            subConfirm.textContent = dict.subConfirmIn(inLbl);
          }
          subConfirm.classList.add("visible");
        }
      } catch (err) {
        console.error(err);
      }
    }

    function renderSubstitutionList(snap, lang) {
      if (!subOutList || !snap || !snap.rosters || !selectedSupport) return;
      const dict = I18N[lang] || I18N.pl;
      const squad = snap.rosters[selectedSupport] || { starting: [], bench: [] };
      const starting = squad.starting || [];
      const bench = squad.bench || [];

      if (
        selectedSubOut &&
        !starting.some((p) => p.number === selectedSubOut.number && p.name === selectedSubOut.name)
      ) {
        selectedSubOut = null;
      }
      if (
        selectedSubIn &&
        !bench.some((p) => p.number === selectedSubIn.number && p.name === selectedSubIn.name)
      ) {
        selectedSubIn = null;
      }

      const activeClass = channel === "stadion" ? "active" : "active-white";
      subOutList.innerHTML = "";
      starting.forEach((p) => {
        const tile = document.createElement("button");
        tile.type = "button";
        tile.className = "player-tile";
        const isSelected = Boolean(
          selectedSubOut && selectedSubOut.number === p.number && selectedSubOut.name === p.name
        );
        if (isSelected) {
          tile.classList.add(activeClass);
        }
        tile.innerHTML = `<span class="player-num tabular">#${escapeHtml(p.number)}</span><span class="player-name">${escapeHtml(p.name)}</span>`;
        tile.addEventListener("click", () => {
          selectedSubOut = isSelected ? null : p;
          renderSubstitutionList(latestState || snap, currentUiLang);
          sendSubstitutionSelection(currentUiLang);
        });
        subOutList.appendChild(tile);
      });

      if (subBenchBox) {
        subBenchBox.hidden = false;
      }
      if (lblSubStepB) {
        lblSubStepB.textContent = dict.subStepB(
          selectedSubOut ? `#${selectedSubOut.number} ${selectedSubOut.name}` : ""
        );
      }
      if (subInList) {
        subInList.innerHTML = "";
        bench.forEach((p) => {
          const tile = document.createElement("button");
          tile.type = "button";
          tile.className = "player-tile";
          const isSelected = Boolean(
            selectedSubIn && selectedSubIn.number === p.number && selectedSubIn.name === p.name
          );
          if (isSelected) {
            tile.classList.add(activeClass);
          }
          tile.innerHTML = `<span class="player-num tabular">#${escapeHtml(p.number)}</span><span class="player-name">${escapeHtml(p.name)}</span>`;
          tile.addEventListener("click", () => {
            selectedSubIn = isSelected ? null : p;
            renderSubstitutionList(latestState || snap, currentUiLang);
            sendSubstitutionSelection(currentUiLang);
          });
          subInList.appendChild(tile);
        });
      }
    }

    function updateHeartVisual() {
      if (!bpmReadout || !heartIcon) return;
      if (!bpmEnabled) {
        bpmReadout.textContent = "—";
        heartIcon.style.animationPlayState = "paused";
        if (bpmControls) bpmControls.style.opacity = "0.45";
        return;
      }
      bpmReadout.textContent = String(currentBpm);
      heartIcon.style.animationPlayState = "running";
      const beatSec = Math.max(0.32, Math.min(1.15, 60 / currentBpm));
      heartIcon.style.setProperty("--beat-duration", `${beatSec.toFixed(2)}s`);
      if (bpmControls) bpmControls.style.opacity = "1";
    }

    function buildFanSignalPayload(choice, tapsCount) {
      const payload = {
        channel,
        choice,
        signal: choice,
        taps: tapsCount,
        bpm: bpmEnabled ? currentBpm : null,
        supported_team: selectedSupport || "home",
        sub_player_out: selectedSubOut,
        sub_player_in: selectedSubIn,
        voter_id: voterId,
        fan_id: voterId,
      };
      if (channel === "stadion") {
        payload.sector = selectedSector;
        payload.stand = selectedSector;
        payload.zone = selectedSector;
        payload.fan_zone = selectedSector;
      } else {
        selectedCity = getResolvedCity();
        payload.city = selectedCity;
        payload.place = selectedPlace || "dom";
        payload.tv_delay_sec = tvDelaySec;
      }
      return payload;
    }

    function updateUserTapCounterUI(bump) {
      if (!userTapCountEl) return;
      userTapCountEl.textContent = userTapCount.toLocaleString(currentUiLang === "pl" ? "pl-PL" : "en-US");
      if (bump) {
        userTapCountEl.classList.add("tap-bump");
        if (tapBumpTimer) clearTimeout(tapBumpTimer);
        tapBumpTimer = setTimeout(() => {
          userTapCountEl.classList.remove("tap-bump");
        }, 160);
      }
    }

    function spawnTapSpark(choice, btnEl, ev) {
      const icons = choice === "A"
        ? ["🔥", "⚡", "⚽", "💥", "❤️", "📣"]
        : choice === "C"
          ? ["🟥", "⚡", "🔥", "⚖️", "💥", "📣"]
          : ["🟨", "🛡️", "⚡", "💙", "📣", "✨"];
      const rect = btnEl ? btnEl.getBoundingClientRect() : { left: window.innerWidth / 2, top: window.innerHeight / 2, width: 120, height: 60 };
      const hasCoords = ev && typeof ev.clientX === "number" && (ev.clientX > 0 || ev.clientY > 0);
      const baseX = hasCoords ? ev.clientX : rect.left + rect.width * (0.3 + Math.random() * 0.4);
      const baseY = hasCoords ? ev.clientY : rect.top + rect.height * 0.45;

      const count = 2;
      for (let i = 0; i < count; i += 1) {
        const spark = document.createElement("span");
        spark.className = "tap-spark";
        spark.setAttribute("aria-hidden", "true");
        if (i === 0) {
          spark.textContent = icons[Math.floor(Math.random() * icons.length)];
        } else {
          spark.innerHTML = `<span class="tap-spark-plus">+1</span>`;
        }
        const dx = Math.round((Math.random() - 0.5) * 44);
        const dx2 = Math.round(dx + (Math.random() - 0.5) * 40);
        const rot = Math.round((Math.random() - 0.5) * 28);
        const rot2 = Math.round((Math.random() - 0.5) * 40);
        spark.style.left = `${Math.round(baseX + (i === 1 ? 18 : 0))}px`;
        spark.style.top = `${Math.round(baseY - 6)}px`;
        spark.style.setProperty("--spark-dx", `${dx}px`);
        spark.style.setProperty("--spark-dx2", `${dx2}px`);
        spark.style.setProperty("--spark-rot", `${rot}deg`);
        spark.style.setProperty("--spark-rot2", `${rot2}deg`);
        document.body.appendChild(spark);
        setTimeout(() => {
          spark.remove();
        }, 900);
      }
    }

    function showVoteConfirmBanner(choice) {
      if (!statusBanner) return;
      const dict = I18N[currentUiLang] || I18N.pl;
      let signalName = "";
      if (currentUiLang === "pl" && latestState && latestState.moment) {
        if (choice === "A") signalName = latestState.moment.option_a.short;
        else if (choice === "C" && latestState.moment.option_c) signalName = latestState.moment.option_c.short;
        else signalName = latestState.moment.option_b.short;
      } else {
        if (choice === "A") signalName = optATitle.textContent;
        else if (choice === "C" && optCTitle) signalName = optCTitle.textContent;
        else signalName = optBTitle.textContent;
      }
      statusBanner.textContent = dict.voteSent(signalName);
      statusBanner.classList.add("visible");
    }

    async function flushTapBatch() {
      if (tapBatchTimer) {
        clearTimeout(tapBatchTimer);
        tapBatchTimer = null;
      }
      if (!pendingTapChoice || pendingTapCount <= 0) return;

      const batchChoice = pendingTapChoice;
      const batchTaps = pendingTapCount;
      pendingTapCount = 0;

      const batchPayload = buildFanSignalPayload(batchChoice, batchTaps);
      const wsPacket = {
        type: "tap_batch",
        ...batchPayload,
      };

      if (ws && ws.readyState === WebSocket.OPEN) {
        try {
          ws.send(JSON.stringify(wsPacket));
          return;
        } catch (_) {
          // Fall back to HTTP POST /api/tap-batch below
        }
      }

      try {
        const snap = await apiPost("/api/tap-batch", batchPayload);
        let viewSnap = snap;
        if (channel === "kanapa" && tvDelaySec > 0) {
          try {
            viewSnap = await fetch(`/api/state?delay_sec=${encodeURIComponent(tvDelaySec)}`).then((r) => r.json());
          } catch (_) {
            viewSnap = latestState || snap;
          }
        }
        latestState = viewSnap;
        renderFanState(viewSnap);
      } catch (err) {
        console.error(err);
      }
    }

    function handleImpulseTap(choice, btnEl, ev) {
      selectedChoice = choice;
      btnA.classList.toggle("selected", choice === "A");
      btnB.classList.toggle("selected", choice === "B");
      if (btnC) btnC.classList.toggle("selected", choice === "C");

      if (btnEl) {
        btnEl.classList.remove("tap-pop");
        void btnEl.offsetWidth;
        btnEl.classList.add("tap-pop");
      }

      userTapCount += 1;
      updateUserTapCounterUI(true);
      spawnTapSpark(choice, btnEl, ev);
      showVoteConfirmBanner(choice);

      if (pendingTapCount > 0 && pendingTapChoice && pendingTapChoice !== choice) {
        flushTapBatch();
      }
      pendingTapChoice = choice;
      pendingTapCount += 1;
      if (!tapBatchTimer) {
        tapBatchTimer = setTimeout(flushTapBatch, TAP_BATCH_MS);
      }
    }

    async function sendSignal(choice, tapsCount = 0) {
      selectedChoice = choice;
      btnA.classList.toggle("selected", choice === "A");
      btnB.classList.toggle("selected", choice === "B");
      if (btnC) btnC.classList.toggle("selected", choice === "C");
      const payload = buildFanSignalPayload(choice, tapsCount);
      try {
        const snap = await apiPost("/api/vote", payload);
        let viewSnap = snap;
        if (channel === "kanapa" && tvDelaySec > 0) {
          try {
            viewSnap = await fetch(`/api/state?delay_sec=${encodeURIComponent(tvDelaySec)}`).then((r) => r.json());
          } catch (_) {
            viewSnap = latestState || snap;
          }
        }
        latestState = viewSnap;
        renderFanState(viewSnap);
        showVoteConfirmBanner(choice);
      } catch (err) {
        console.error(err);
      }
    }

    async function sendPulseIfActive() {
      if (!selectedChoice || !bpmEnabled) return;
      try {
        await apiPost("/api/pulse", { voter_id: voterId, bpm: currentBpm });
      } catch (_) {
        // Moment may have switched; re-submit impulse on next tap
      }
    }

    btnA.addEventListener("click", (ev) => handleImpulseTap("A", btnA, ev));
    btnB.addEventListener("click", (ev) => handleImpulseTap("B", btnB, ev));
    if (btnC) {
      btnC.addEventListener("click", (ev) => handleImpulseTap("C", btnC, ev));
    }

    function spawnReactionSpark(reactionId, btnEl, ev) {
      const iconMap = {
        goal: ["⚽", "🎉", "🥅", "🙌"],
        boo: ["👎", "⚠️", "🟨", "🗣️"],
        gasp: ["😱", "😮", "⚡", "💥"],
        cheer: ["🔥", "📣", "❤️", "⚡"],
      };
      const icons = iconMap[reactionId] || ["🔥", "⚡"];
      const rect = btnEl ? btnEl.getBoundingClientRect() : { left: window.innerWidth / 2, top: window.innerHeight / 2, width: 100, height: 48 };
      const hasCoords = ev && typeof ev.clientX === "number" && (ev.clientX > 0 || ev.clientY > 0);
      const baseX = hasCoords ? ev.clientX : rect.left + rect.width * 0.5;
      const baseY = hasCoords ? ev.clientY : rect.top + rect.height * 0.4;
      const spark = document.createElement("span");
      spark.className = "tap-spark";
      spark.setAttribute("aria-hidden", "true");
      spark.textContent = icons[Math.floor(Math.random() * icons.length)];
      spark.style.left = `${Math.round(baseX)}px`;
      spark.style.top = `${Math.round(baseY - 6)}px`;
      spark.style.setProperty("--spark-dx", `${Math.round((Math.random() - 0.5) * 40)}px`);
      spark.style.setProperty("--spark-dx2", `${Math.round((Math.random() - 0.5) * 60)}px`);
      spark.style.setProperty("--spark-rot", `${Math.round((Math.random() - 0.5) * 24)}deg`);
      spark.style.setProperty("--spark-rot2", `${Math.round((Math.random() - 0.5) * 36)}deg`);
      document.body.appendChild(spark);
      setTimeout(() => spark.remove(), 900);
    }

    async function flushReactionBatch() {
      if (reactionBatchTimer) {
        clearTimeout(reactionBatchTimer);
        reactionBatchTimer = null;
      }
      const entries = Object.entries(pendingReactions).filter(([, cnt]) => cnt > 0);
      if (!entries.length) return;
      entries.forEach(([rid]) => {
        pendingReactions[rid] = 0;
      });

      for (const [rid, taps] of entries) {
        const payload = {
          channel,
          reaction: rid,
          taps,
          fan_id: voterId,
          voter_id: voterId,
          supported_team: selectedSupport || "home",
          tv_delay_sec: channel === "kanapa" ? tvDelaySec : 0,
        };
        if (ws && ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: "reaction_batch", ...payload }));
            continue;
          } catch (_) {
            // fallback to HTTP
          }
        }
        try {
          const snap = await apiPost("/api/reaction", payload);
          if (channel !== "kanapa" || tvDelaySec <= 0) {
            latestState = snap;
            renderFanState(snap);
          }
        } catch (err) {
          console.error(err);
        }
      }
    }

    function handleEmotionReaction(rid, btnEl, ev) {
      if (btnEl) {
        btnEl.classList.remove("tap-pop");
        void btnEl.offsetWidth;
        btnEl.classList.add("tap-pop");
      }
      spawnReactionSpark(rid, btnEl, ev);
      localReactionBumps[rid] = (localReactionBumps[rid] || 0) + 1;
      const countEl = reactCountEls[rid];
      if (countEl) {
        const cur = Number(String(countEl.textContent || "0").replace(/\D/g, "")) || 0;
        countEl.textContent = String(cur + 1);
      }
      if (reactionStatusEl) {
        const extra = getFanExtra(currentUiLang);
        const labelMap = {
          goal: extra.reactGoal,
          boo: extra.reactBoo,
          gasp: extra.reactGasp,
          cheer: extra.reactCheer,
        };
        const clk = latestState?.match_clock?.formatted || "00:00";
        reactionStatusEl.textContent = extra.reactionSent(labelMap[rid] || rid, clk);
        reactionStatusEl.classList.add("visible");
      }

      pendingReactions[rid] = (pendingReactions[rid] || 0) + 1;
      if (!reactionBatchTimer) {
        reactionBatchTimer = setTimeout(flushReactionBatch, TAP_BATCH_MS);
      }
    }

    document.querySelectorAll("[data-reaction]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        const rid = btn.dataset.reaction;
        if (rid) handleEmotionReaction(rid, btn, ev);
      });
    });

    window.addEventListener("pagehide", () => {
      if (pendingTapCount > 0) flushTapBatch();
      flushReactionBatch();
    });

    document.querySelectorAll("[data-support]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const prevSupport = selectedSupport;
        selectedSupport = btn.dataset.support === "away" ? "away" : "home";
        if (prevSupport !== selectedSupport) {
          selectedSubOut = null;
          selectedSubIn = null;
          if (subConfirm) subConfirm.classList.remove("visible");
        }
        currentUiLang = resolveTeamLanguage(latestState, selectedSupport);
        if (channel === "kanapa") {
          populateKanapaCitySelect(latestState, prevSupport !== selectedSupport);
        }
        updateSupportButtonsUI();
        if (latestState) {
          renderFanState(latestState);
        }
        if (channel === "stadion" && selectedSector && selectedChoice) {
          sendSignal(selectedChoice);
        }
      });
    });

    function getLiveStadiumSeconds(snap) {
      const mc = (snap || latestState) && (snap || latestState).match_clock;
      if (!mc) return 28 * 60;
      return Number(mc.live_seconds !== undefined ? mc.live_seconds : (mc.seconds || 0));
    }

    function isEditingTvClockFields() {
      return (
        tvClockInputsTouched ||
        (tvSyncMin && document.activeElement === tvSyncMin) ||
        (tvSyncSec && document.activeElement === tvSyncSec)
      );
    }

    function computeTvDelayFromClock(liveSeconds, tvMin, tvSec) {
      const m = Math.max(0, Math.floor(Number(tvMin) || 0));
      const s = Math.max(0, Math.min(59, Math.floor(Number(tvSec) || 0)));
      return Math.max(0, Math.min(180, Math.round(Number(liveSeconds || 0) - (m * 60 + s))));
    }

    function updateTvClockPreview(snap, forceWriteInputs) {
      if (channel !== "kanapa") return;
      const extra = getFanExtra(currentUiLang);
      const liveSec = getLiveStadiumSeconds(snap);
      const syncedSec = Math.max(0, Math.round(liveSec - tvDelaySec));
      const syncedStr = formatClockMMSS(syncedSec);
      const liveStr = formatClockMMSS(liveSec);

      if (tvHeroLiveStadium) {
        tvHeroLiveStadium.textContent = extra.tvHeroLiveStadium(liveStr);
      }
      if (tvGateClockLabel) {
        tvGateClockLabel.textContent = extra.tvGateClockLabel(tvDelaySec, syncedStr);
      }

      if (isEditingTvClockFields() && !forceWriteInputs) {
        const typedMin = Math.max(0, Math.floor(Number(tvSyncMin?.value || 0)));
        const typedSec = Math.max(0, Math.min(59, Math.floor(Number(tvSyncSec?.value || 0))));
        const typedStr = `${String(typedMin).padStart(2, "0")}:${String(typedSec).padStart(2, "0")}`;
        if (tvHeroClock) tvHeroClock.textContent = typedStr;
        if (tvHeroClockSub) {
          tvHeroClockSub.textContent = extra.tvHeroClockTyping(typedStr);
        }
        return;
      }

      if (tvHeroClock) tvHeroClock.textContent = syncedStr;
      if (tvHeroClockSub) {
        tvHeroClockSub.textContent = extra.tvHeroClockSub(tvDelaySec);
      }

      const mm = Math.floor(syncedSec / 60);
      const ss = syncedSec % 60;
      if (tvSyncMin && (forceWriteInputs || document.activeElement !== tvSyncMin)) {
        tvSyncMin.value = String(mm);
      }
      if (tvSyncSec && (forceWriteInputs || document.activeElement !== tvSyncSec)) {
        tvSyncSec.value = String(ss).padStart(2, "0");
      }
    }

    function updateTvDelayUI() {
      const dict = I18N[currentUiLang] || I18N.pl;
      if (tvDelayVal) tvDelayVal.textContent = `${tvDelaySec} s`;
      if (tvBufferBadge) tvBufferBadge.textContent = dict.tvBufferBadge(tvDelaySec);
      if (tvDelaySummaryText) tvDelaySummaryText.textContent = dict.tvSummaryText(tvDelaySec);
      if (tvDelaySlider) {
        const maxRange = Math.max(120, tvDelaySec);
        tvDelaySlider.max = String(maxRange);
        tvDelaySlider.value = String(tvDelaySec);
      }
      document.querySelectorAll("[data-tv-delay]").forEach((b) =>
        b.classList.toggle("active-white", Number(b.dataset.tvDelay || 0) === tvDelaySec)
      );
      updateTvClockPreview(latestState, !isEditingTvClockFields());
    }

    function applyTvDelay(nextSec, syncMessage, markCalibrated) {
      tvDelaySec = Math.max(0, Math.min(180, Math.round(Number(nextSec) || 0)));
      localStorage.setItem("gtvk_kanapa_tv_delay", String(tvDelaySec));
      tvClockInputsTouched = false;
      if (markCalibrated) {
        tvCalibrated = true;
        tvCalibrationOpen = false;
      }
      updateTvDelayUI();
      updateTvClockPreview(latestState, true);
      updateSupportButtonsUI();
      if (tvSyncStatus) {
        if (syncMessage) {
          tvSyncStatus.textContent = syncMessage;
          tvSyncStatus.classList.add("visible");
        } else {
          tvSyncStatus.classList.remove("visible");
        }
      }
      if (rtCtrl) {
        rtCtrl.setDelay(tvDelaySec);
      } else if (latestState) {
        renderFanState(latestState);
      }
    }

    if (channel === "kanapa") {
      updateTvDelayUI();

      document.querySelectorAll("[data-tv-delay]").forEach((btn) => {
        btn.addEventListener("click", () => {
          tvClockInputsTouched = false;
          applyTvDelay(Number(btn.dataset.tvDelay || 0), null, false);
        });
      });

      document.querySelectorAll("[data-tv-delta]").forEach((btn) => {
        btn.addEventListener("click", () => {
          tvClockInputsTouched = false;
          const delta = Number(btn.dataset.tvDelta || 0);
          applyTvDelay(tvDelaySec + delta, null, false);
        });
      });

      document.querySelectorAll("[data-tv-field-step]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const [field, rawStep] = String(btn.dataset.tvFieldStep || "").split(":");
          const step = Number(rawStep || 0);
          const liveSec = getLiveStadiumSeconds(latestState);
          const curMin =
            tvSyncMin && tvSyncMin.value !== ""
              ? Math.max(0, Math.floor(Number(tvSyncMin.value) || 0))
              : Math.floor(Math.max(0, liveSec - tvDelaySec) / 60);
          const curSec =
            tvSyncSec && tvSyncSec.value !== ""
              ? Math.max(0, Math.min(59, Math.floor(Number(tvSyncSec.value) || 0)))
              : Math.max(0, liveSec - tvDelaySec) % 60;
          let total = curMin * 60 + curSec + (field === "min" ? step * 60 : step);
          total = Math.max(0, Math.min(180 * 60 + 59, total));
          const nextMin = Math.floor(total / 60);
          const nextSec = total % 60;
          tvClockInputsTouched = false;
          if (tvSyncMin) tvSyncMin.value = String(nextMin);
          if (tvSyncSec) tvSyncSec.value = String(nextSec).padStart(2, "0");
          const computedDelay = computeTvDelayFromClock(liveSec, nextMin, nextSec);
          applyTvDelay(computedDelay, null, false);
        });
      });

      if (tvDelaySlider) {
        tvDelaySlider.addEventListener("input", () => {
          tvClockInputsTouched = false;
          tvDelaySec = Math.max(0, Math.min(180, Number(tvDelaySlider.value || 0)));
          updateTvDelayUI();
        });
        tvDelaySlider.addEventListener("change", () => {
          tvClockInputsTouched = false;
          applyTvDelay(Number(tvDelaySlider.value || 0), null, false);
        });
      }

      const markTvInputsTouched = () => {
        tvClockInputsTouched = true;
        updateTvClockPreview(latestState, false);
      };
      if (tvSyncMin) {
        tvSyncMin.addEventListener("focus", markTvInputsTouched);
        tvSyncMin.addEventListener("input", markTvInputsTouched);
      }
      if (tvSyncSec) {
        tvSyncSec.addEventListener("focus", markTvInputsTouched);
        tvSyncSec.addEventListener("input", markTvInputsTouched);
      }

      const handleTvClockSync = () => {
        const minVal = Math.max(0, Math.floor(Number(tvSyncMin?.value || 0)));
        const secVal = Math.max(0, Math.min(59, Math.floor(Number(tvSyncSec?.value || 0))));
        const liveSeconds = getLiveStadiumSeconds(latestState);
        const computedDelay = computeTvDelayFromClock(liveSeconds, minVal, secVal);
        const tvStr = `${String(minVal).padStart(2, "0")}:${String(secVal).padStart(2, "0")}`;
        const dict = I18N[currentUiLang] || I18N.pl;
        if (tvSyncMin) tvSyncMin.blur();
        if (tvSyncSec) tvSyncSec.blur();
        applyTvDelay(computedDelay, dict.tvSyncedMsg(tvStr, computedDelay), true);
      };

      if (btnSyncTvClock) {
        btnSyncTvClock.addEventListener("click", handleTvClockSync);
      }
      if (btnConfirmTvDelay) {
        btnConfirmTvDelay.addEventListener("click", () => {
          if (tvClockInputsTouched && tvSyncMin && tvSyncMin.value !== "") {
            handleTvClockSync();
            return;
          }
          if (tvSyncMin) tvSyncMin.blur();
          if (tvSyncSec) tvSyncSec.blur();
          applyTvDelay(tvDelaySec, null, true);
        });
      }
      if (btnOpenTvCalibration) {
        btnOpenTvCalibration.addEventListener("click", () => {
          tvCalibrationOpen = true;
          updateSupportButtonsUI();
          if (tvCalibrationCard) {
            tvCalibrationCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
      }
      [tvSyncMin, tvSyncSec].forEach((inp) => {
        if (!inp) return;
        inp.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            handleTvClockSync();
          }
        });
      });

      document.querySelectorAll("[data-place]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedPlace = btn.dataset.place;
          document.querySelectorAll("[data-place]").forEach((b) =>
            b.classList.toggle("active-white", b === btn)
          );
          updateSupportButtonsUI();
          applyFanTranslations(latestState, currentUiLang);
        });
      });

      if (citySelect) {
        citySelect.addEventListener("change", () => {
          const isCustom = citySelect.value === "__custom__";
          if (customCityInput) {
            customCityInput.hidden = !isCustom;
            if (isCustom) customCityInput.focus();
          }
          selectedCity = getResolvedCity();
          updateStepHints(latestState, currentUiLang);
        });
      }

      if (customCityInput) {
        customCityInput.addEventListener("input", () => {
          customCityText = customCityInput.value;
          selectedCity = getResolvedCity();
          updateStepHints(latestState, currentUiLang);
        });
      }

      if (btnConfirmKanapaSetup) {
        btnConfirmKanapaSetup.addEventListener("click", () => {
          if (!selectedSupport || !selectedPlace) return;
          selectedCity = getResolvedCity();
          kanapaSetupConfirmed = true;
          kanapaProfileOpen = false;
          updateSupportButtonsUI();
          if (latestState) {
            renderFanState(latestState);
          }
          if (selectedChoice) {
            sendSignal(selectedChoice);
          }
        });
      }

      if (btnOpenKanapaProfile) {
        btnOpenKanapaProfile.addEventListener("click", () => {
          kanapaProfileOpen = true;
          updateSupportButtonsUI();
          if (teamStepCard) {
            teamStepCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
      }
    } else {
      // Attach initial static stand button handlers before first WS/state frame arrives
      if (standPickerGroup) {
        standPickerGroup.querySelectorAll("[data-sector]").forEach((btn) => {
          btn.addEventListener("click", () => {
            selectedSector = btn.dataset.sector || btn.dataset.stand;
            syncStandButtonsActive();
            updateSupportButtonsUI();
            applyFanTranslations(latestState, currentUiLang);
            if (selectedSupport && selectedChoice) {
              sendSignal(selectedChoice);
            }
          });
        });
      }
      if (btnOpenStadionProfile) {
        btnOpenStadionProfile.addEventListener("click", () => {
          stadionProfileOpen = true;
          updateSupportButtonsUI();
          if (teamStepCard) {
            teamStepCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
      }
      if (btnConfirmStadionSetup) {
        btnConfirmStadionSetup.addEventListener("click", () => {
          if (!selectedSupport || !selectedSector) return;
          stadionSetupConfirmed = true;
          stadionProfileOpen = false;
          updateSupportButtonsUI();
        });
      }
    }

    if (bpmToggle) {
      bpmToggle.addEventListener("change", () => {
        bpmEnabled = bpmToggle.checked;
        updateHeartVisual();
        if (selectedChoice) sendSignal(selectedChoice);
      });
    }

    if (bpmSlider) {
      bpmSlider.value = String(currentBpm);
      bpmSlider.addEventListener("input", () => {
        currentBpm = Number(bpmSlider.value);
        updateHeartVisual();
      });
      bpmSlider.addEventListener("change", () => {
        sendPulseIfActive();
      });
    }

    document.querySelectorAll("[data-bpm-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentBpm = Number(btn.dataset.bpmPreset);
        if (bpmSlider) bpmSlider.value = String(currentBpm);
        if (bpmToggle && !bpmEnabled) {
          bpmEnabled = true;
          bpmToggle.checked = true;
        }
        updateHeartVisual();
        sendPulseIfActive();
      });
    });

    if (autoSimToggle) {
      autoSimToggle.addEventListener("change", () => {
        autoSimulate = autoSimToggle.checked;
        if (pulseTimer) {
          clearInterval(pulseTimer);
          pulseTimer = null;
        }
        if (autoSimulate) {
          pulseTimer = setInterval(() => {
            if (!bpmEnabled) return;
            const delta = Math.round((Math.random() - 0.46) * 6);
            currentBpm = Math.max(62, Math.min(180, currentBpm + delta));
            if (bpmSlider) bpmSlider.value = String(currentBpm);
            updateHeartVisual();
            sendPulseIfActive();
          }, 2600);
        }
      });
    }

    function closeReplayStage() {
      activeReplayId = null;
      if (replayStepTimer) {
        clearInterval(replayStepTimer);
        replayStepTimer = null;
      }
      if (fanReplayStage) fanReplayStage.hidden = true;
    }

    function openReplayStage(km) {
      if (!km || !fanReplayStage) return;
      const extra = getFanExtra(currentUiLang);
      activeReplayId = km.id;
      fanReplayStage.hidden = false;
      if (replayStageTitle) {
        replayStageTitle.textContent = `${km.icon || "⚡"} ${km.minute || ""} • ${km.title || "Replay"}`;
      }
      if (replayPitchWrap) {
        replayPitchWrap.innerHTML = buildReplayPitchSVG(km);
      }
      if (replayStageMeta) {
        const zoneTxt = km.replay?.zone ? `${extra.replayZoneLbl}: ${km.replay.zone}` : "";
        replayStageMeta.textContent = `${km.team_flag || ""} ${km.team_name || ""} • ${extra.replayScoreLbl}: ${km.score || "—"} • ${extra.replayPeakLbl}: ${km.peak_bpm || 0} BPM ${zoneTxt ? "• " + zoneTxt : ""}`;
      }
      const steps = (km.replay && Array.isArray(km.replay.steps) && km.replay.steps.length)
        ? km.replay.steps
        : [km.description || km.title || "Kluczowy moment meczu"];
      if (replayStepsBox) {
        replayStepsBox.innerHTML = steps
          .map(
            (st, i) =>
              `<div class="replay-step-line${i === 0 ? " active-step" : ""}" data-replay-step="${i}">${i + 1}. ${escapeHtml(st)}</div>`
          )
          .join("");
      }
      if (replayStepTimer) clearInterval(replayStepTimer);
      let stepIdx = 0;
      replayStepTimer = setInterval(() => {
        if (!replayStepsBox || fanReplayStage.hidden) return;
        stepIdx = (stepIdx + 1) % steps.length;
        replayStepsBox.querySelectorAll("[data-replay-step]").forEach((node) => {
          node.classList.toggle("active-step", Number(node.dataset.replayStep) === stepIdx);
        });
      }, 1450);
    }

    if (btnCloseReplay) {
      btnCloseReplay.addEventListener("click", closeReplayStage);
    }
    if (btnReplayAgain) {
      btnReplayAgain.addEventListener("click", () => {
        if (!activeReplayId || !latestState) return;
        const found = (latestState.key_moments || []).find((m) => m.id === activeReplayId);
        if (found) openReplayStage(found);
      });
    }

    function setFanHubTab(tabName) {
      activeFanTab = tabName === "replays" ? "replays" : "stats";
      const activeCls = channel === "stadion" ? "active" : "active-white";
      if (tabFanStats) {
        tabFanStats.classList.toggle(activeCls, activeFanTab === "stats");
        tabFanStats.setAttribute("aria-selected", String(activeFanTab === "stats"));
      }
      if (tabFanReplays) {
        tabFanReplays.classList.toggle(activeCls, activeFanTab === "replays");
        tabFanReplays.setAttribute("aria-selected", String(activeFanTab === "replays"));
      }
      if (fanStatsPane) fanStatsPane.hidden = activeFanTab !== "stats";
      if (fanReplaysPane) fanReplaysPane.hidden = activeFanTab !== "replays";
    }

    if (tabFanStats) tabFanStats.addEventListener("click", () => setFanHubTab("stats"));
    if (tabFanReplays) tabFanReplays.addEventListener("click", () => setFanHubTab("replays"));

    function renderFanMatchHub(snap, lang) {
      if (!snap) return;
      const extra = getFanExtra(lang);
      if (fanHubDelayBadge) {
        fanHubDelayBadge.textContent =
          channel === "kanapa"
            ? extra.fanHubTvBadge(tvDelaySec)
            : extra.fanHubLiveBadge;
      }
      if (fanStatsScoreRow && snap.match_info) {
        const mi = snap.match_info;
        fanStatsScoreRow.textContent = `${mi.home_flag || "⚽"} ${mi.home_team} ${mi.home_score} : ${mi.away_score} ${mi.away_team} ${mi.away_flag || "⚽"}`;
      }
      if (fanMatchStatsBars) {
        fanMatchStatsBars.innerHTML = renderMatchStatsBarsHTML(snap.match_stats, snap.match_info, lang);
      }
      if (fanStatsMoodRow) {
        const s = snap.stadion || { avg_bpm: 0, pct_a: 0, pct_b: 0 };
        const k = snap.kanapa || { avg_bpm: 0, pct_a: 0, pct_b: 0 };
        const optA = (optATitle && optATitle.textContent) || (snap.moment && snap.moment.option_a && snap.moment.option_a.short) || "A";
        const optB = (optBTitle && optBTitle.textContent) || (snap.moment && snap.moment.option_b && snap.moment.option_b.short) || "B";
        fanStatsMoodRow.innerHTML = `
          <div class="mini-stat">
            <div class="mini-stat-label" style="color:#ff8596;">${escapeHtml(extra.moodStandsLabel)}</div>
            <div class="mini-stat-val tabular" style="font-size:0.95rem;">${s.avg_bpm} BPM</div>
            <div class="admin-kpi-sub tabular">${escapeHtml(optA)}: ${s.pct_a}% • ${escapeHtml(optB)}: ${s.pct_b}%</div>
          </div>
          <div class="mini-stat">
            <div class="mini-stat-label">${escapeHtml(extra.moodCouchLabel)}</div>
            <div class="mini-stat-val tabular" style="font-size:0.95rem;">${k.avg_bpm} BPM</div>
            <div class="admin-kpi-sub tabular">${escapeHtml(optA)}: ${k.pct_a}% • ${escapeHtml(optB)}: ${k.pct_b}%</div>
          </div>`;
      }
      if (fanMomentsTimeline) {
        const moments = Array.isArray(snap.key_moments) ? snap.key_moments : [];
        if (activeReplayId && !moments.some((km) => km.id === activeReplayId)) {
          closeReplayStage();
        }
        const sig = `${lang}|` + moments.map((km) => `${km.id}:${km.score}:${km.peak_bpm}`).join("|");
        if (sig !== lastMomentsSig) {
          lastMomentsSig = sig;
          if (!moments.length) {
            fanMomentsTimeline.innerHTML = `<div class="moment-item"><div class="moment-item-desc">${escapeHtml(extra.replayEmpty)}</div></div>`;
          } else {
            const ordered = [...moments].reverse();
            fanMomentsTimeline.innerHTML = "";
            ordered.forEach((km) => {
              const row = document.createElement("div");
              row.className = `moment-item moment-${km.type || "tactical"}`;
              const kmTitle = lang !== "pl" && km.title_en ? km.title_en : (km.title || "");
              const kmDesc = lang !== "pl" && km.description_en ? km.description_en : (km.description || "");
              const spikeTag = km.source === "reaction_spike"
                ? `<span class="moment-spike-badge tabular">🔥 ${lang !== "pl" ? "CROWD SPIKE" : "SKOK REAKCJI"} • ${escapeHtml(km.clock || km.minute || "")}</span>`
                : "";
              row.innerHTML = `
                <div class="moment-item-left">
                  <span class="moment-item-min tabular">${escapeHtml(km.icon || "⚡")} ${escapeHtml(km.minute || "")}</span>
                  <div>
                    <div class="moment-item-title">${escapeHtml(km.team_flag || "")} ${escapeHtml(kmTitle)}${spikeTag}</div>
                    <div class="moment-item-desc">${escapeHtml(kmDesc)}</div>
                    <div class="moment-item-meta tabular">${escapeHtml(extra.replayScoreLbl)}: ${escapeHtml(km.score || "—")} • ${escapeHtml(extra.replayPeakLbl)}: ${escapeHtml(km.peak_bpm || 0)} BPM</div>
                  </div>
                </div>
                <button type="button" class="btn ${channel === "stadion" ? "btn-red" : "btn-white"} replay-play-btn">${escapeHtml(extra.replayPlayBtn)}</button>`;
              const playBtn = row.querySelector(".replay-play-btn");
              if (playBtn) {
                playBtn.addEventListener("click", () => openReplayStage(km));
              }
              fanMomentsTimeline.appendChild(row);
            });
          }
        }
      }
    }

    function renderFanState(snap) {
      currentUiLang = resolveTeamLanguage(snap, selectedSupport);
      const dict = I18N[currentUiLang] || I18N.pl;
      const isTvGateLocked = channel === "kanapa" && !tvCalibrated;
      const isKanapaTeamStepLocked = channel === "kanapa" && tvCalibrated && !kanapaSetupConfirmed;
      const isScoreHidden = isTvGateLocked || isKanapaTeamStepLocked;

      renderTopbarStatus(snap, currentUiLang, false);
      if (channel === "stadion") {
        renderStandButtons(snap, currentUiLang);
      } else {
        populateKanapaCitySelect(snap, false);
        updateTvClockPreview(snap, false);
      }
      applyFanTranslations(snap, currentUiLang);
      updateSupportButtonsUI();

      minuteEl.textContent = formatHeroMinute(snap);

      if (snap.match_info) {
        const mi = snap.match_info;
        const hFlag = mi.home_flag || "⚽";
        const aFlag = mi.away_flag || "⚽";
        if (btnSupportHome) btnSupportHome.textContent = `${hFlag} ${mi.home_team}`;
        if (btnSupportAway) btnSupportAway.textContent = `${aFlag} ${mi.away_team}`;
        if (tvGateTeamsLabel) tvGateTeamsLabel.textContent = `${hFlag} ${mi.home_team} vs ${aFlag} ${mi.away_team}`;
        if (fanScoreboard) {
          fanScoreboard.hidden = false;
          fanScoreboard.textContent = isScoreHidden
            ? `${hFlag} ${mi.home_team} vs ${mi.away_team} ${aFlag}`
            : `${hFlag} ${mi.home_team} ${mi.home_score} : ${mi.away_score} ${mi.away_team} ${aFlag}`;
        }
      }

      if (isTvGateLocked) {
        titleEl.textContent = dict.tvGateTitle;
        subEl.textContent = dict.tvGateSubtitle;
        return;
      }

      if (isKanapaTeamStepLocked) {
        titleEl.textContent = dict.kanapaStep2Title;
        subEl.textContent = dict.kanapaStep2Subtitle;
        return;
      }

      const m = snap.moment;
      const modeChanged = currentMatchMode && currentMatchMode !== snap.match_mode;
      const momentChanged = currentMomentId && currentMomentId !== m.id;
      const scenarioSeq = m.scenario_seq ?? snap.scenario_seq ?? 0;
      const scenarioChanged = currentScenarioSeq !== null && currentScenarioSeq !== scenarioSeq;
      const countersReset = snap.total_votes === 0 && lastSeenTotalVotes > 0;
      if (modeChanged || momentChanged || scenarioChanged || countersReset) {
        selectedChoice = null;
        userTapCount = 0;
        pendingTapCount = 0;
        pendingTapChoice = null;
        updateUserTapCounterUI(false);
        btnA.classList.remove("selected");
        btnB.classList.remove("selected");
        if (btnC) btnC.classList.remove("selected");
        if (statusBanner) statusBanner.classList.remove("visible");
      }
      lastSeenTotalVotes = snap.total_votes || 0;
      currentMomentId = m.id;
      currentMatchMode = snap.match_mode;
      currentScenarioSeq = scenarioSeq;

      minuteEl.textContent = formatHeroMinute(snap);

      const momentKey = snap.match_mode === "LIVE_MATCH" ? "live" : m.id;
      const langMoments = MOMENT_I18N[currentUiLang] || MOMENT_I18N.en;
      const trMoment = currentUiLang === "pl" ? null : (langMoments[momentKey] || langMoments["28"]);
      const isNonPl = currentUiLang !== "pl";

      if (m.customized) {
        titleEl.textContent = isNonPl && m.title_en ? m.title_en : m.title;
        subEl.textContent = isNonPl && m.subtitle_en ? m.subtitle_en : m.subtitle;
        optATitle.textContent = isNonPl && m.option_a.title_en ? m.option_a.title_en : m.option_a.title;
        optADesc.textContent = isNonPl && m.option_a.desc_en ? m.option_a.desc_en : m.option_a.desc;
        optBTitle.textContent = isNonPl && m.option_b.title_en ? m.option_b.title_en : m.option_b.title;
        optBDesc.textContent = isNonPl && m.option_b.desc_en ? m.option_b.desc_en : m.option_b.desc;
      } else if (trMoment) {
        titleEl.textContent = trMoment.title;
        subEl.textContent = trMoment.subtitle || `${snap.match_info?.matchup || ""} (${snap.match_info?.score || ""})`;
        optATitle.textContent = trMoment.optATitle;
        optADesc.textContent = trMoment.optADesc;
        optBTitle.textContent = trMoment.optBTitle;
        optBDesc.textContent = trMoment.optBDesc;
      } else {
        titleEl.textContent = m.title;
        subEl.textContent = m.subtitle;
        optATitle.textContent = m.option_a.title;
        optADesc.textContent = m.option_a.desc;
        optBTitle.textContent = m.option_b.title;
        optBDesc.textContent = m.option_b.desc;
      }

      const own = channel === "stadion" ? snap.stadion : snap.kanapa;
      optAPct.textContent = `${own.pct_a}%`;
      optBPct.textContent = `${own.pct_b}%`;
      const hasOptC = Boolean(m.option_c) && (!Array.isArray(m.options) || m.options.length >= 3);
      if (impulseGrid) {
        impulseGrid.classList.toggle("cols-3", hasOptC);
        impulseGrid.classList.toggle("cols-2", !hasOptC);
      }
      if (btnC) {
        if (hasOptC) {
          btnC.hidden = false;
          btnC.style.display = "";
          if (optCTitle) {
            if (m.customized) {
              optCTitle.textContent = isNonPl && m.option_c.title_en ? m.option_c.title_en : m.option_c.title;
            } else if (trMoment && trMoment.optCTitle) {
              optCTitle.textContent = trMoment.optCTitle;
            } else {
              optCTitle.textContent = isNonPl && m.option_c.title_en ? m.option_c.title_en : m.option_c.title;
            }
          }
          if (optCDesc) {
            if (m.customized) {
              optCDesc.textContent = isNonPl && m.option_c.desc_en ? m.option_c.desc_en : (m.option_c.desc || "");
            } else if (trMoment && trMoment.optCDesc) {
              optCDesc.textContent = trMoment.optCDesc;
            } else {
              optCDesc.textContent = isNonPl && m.option_c.desc_en ? m.option_c.desc_en : (m.option_c.desc || "");
            }
          }
          if (optCPct) {
            optCPct.textContent = `${own.pct_c ?? 0}%`;
          }
        } else {
          btnC.hidden = true;
          btnC.style.display = "none";
          btnC.classList.remove("selected");
        }
      }

      const rxTotals = snap.reaction_stats && snap.reaction_stats.totals;
      if (rxTotals) {
        ["goal", "boo", "gasp", "cheer"].forEach((rid) => {
          const elCnt = reactCountEls[rid];
          if (elCnt && rxTotals[rid]) {
            const srvTotal = Number(rxTotals[rid].total || 0);
            const locPending = Number(pendingReactions[rid] || 0);
            elCnt.textContent = String(srvTotal + locPending);
          }
        });
      }

      renderSubstitutionList(snap, currentUiLang);
      renderFanMatchHub(snap, currentUiLang);

      const sig = snap.signal_summary;
      if (miniSignalHeadline && sig) {
        miniSignalHeadline.textContent = sig.headline;
      }
      if (miniStadionBpm && sig) {
        miniStadionBpm.textContent = `${sig.stadion_label} (${sig.stadion_pct}%, ${sig.stadion_bpm} BPM)`;
      }
      if (miniKanapaBpm && sig) {
        miniKanapaBpm.textContent = `${sig.kanapa_label} (${sig.kanapa_pct}%, ${sig.kanapa_bpm} BPM)`;
      }
    }

    onLangChangeCallback = () => {
      lastMomentsSig = "";
      lastStandListKey = "";
      lastCityListKey = "";
      if (latestState) {
        renderFanState(latestState);
        if (activeReplayId) {
          const found = (latestState.key_moments || []).find((m) => m.id === activeReplayId);
          if (found) openReplayStage(found);
        }
      } else {
        applyFanTranslations(null, currentUiLang);
        updateSupportButtonsUI();
      }
    };

    applyFanTranslations(null, currentUiLang);
    updateSupportButtonsUI();
    updateHeartVisual();
    rtCtrl = connectRealtime(renderFanState, channel === "kanapa" ? () => tvDelaySec : null);
  }

  /* =========================================================
     BROADCAST JUMBOTRON (/live)
     ========================================================= */
  function initLivePage() {
    let chartMode = "both"; // "both" | "votes" | "bpm"
    let qrBaseInitialized = false;
    let customQrBase = "";
    let adminTeamsInitialized = false;
    let buttonsFormDirty = false;

    const el = {
      minute: document.getElementById("liveMinute"),
      title: document.getElementById("liveMomentTitle"),
      subtitle: document.getElementById("liveMomentSub"),
      totalVotes: document.getElementById("liveTotalVotes"),
      totalTaps: document.getElementById("liveTotalTaps"),
      surgeCount: document.getElementById("liveSurgeCount"),
      signalHeadline: document.getElementById("liveSignalHeadline"),
      homeTeam: document.getElementById("liveHomeTeam"),
      awayTeam: document.getElementById("liveAwayTeam"),
      homeFlag: document.getElementById("liveHomeFlag"),
      awayFlag: document.getElementById("liveAwayFlag"),
      scoreText: document.getElementById("liveScoreText"),

      // === PANEL ADMINA (DRUŻYNY W DEMO & LIVE + WYNIK DEMO) ===
      adminHomeSelect: document.getElementById("adminHomeTeam"),
      adminAwaySelect: document.getElementById("adminAwayTeam"),
      adminHomeCustom: document.getElementById("adminHomeCustom"),
      adminAwayCustom: document.getElementById("adminAwayCustom"),
      chkResetOnTeamChange: document.getElementById("chkResetOnTeamChange"),
      btnApplyTeams: document.getElementById("btnApplyTeams"),
      adminHomeScore: document.getElementById("adminHomeScore"),
      adminAwayScore: document.getElementById("adminAwayScore"),
      adminApplyMatchBtn: document.getElementById("btnAdminApplyMatch"),

      // Podział wsparcia
      supHomeLabel: document.getElementById("supHomeLabel"),
      supHomeSub: document.getElementById("supHomeSub"),
      supAwayLabel: document.getElementById("supAwayLabel"),
      supAwaySub: document.getElementById("supAwaySub"),
      supBarHome: document.getElementById("supBarHome"),
      supBarAway: document.getElementById("supBarAway"),

      // Zmiany zawodników + edycja przycisków i składów
      liveSubTotal: document.getElementById("liveSubTotal"),
      liveSubStadion: document.getElementById("liveSubStadion"),
      liveSubKanapa: document.getElementById("liveSubKanapa"),
      liveSubOutStadion: document.getElementById("liveSubOutStadion"),
      liveSubInStadion: document.getElementById("liveSubInStadion"),
      liveSubOutKanapa: document.getElementById("liveSubOutKanapa"),
      liveSubInKanapa: document.getElementById("liveSubInKanapa"),
      liveSubOutHomeTitle: document.getElementById("liveSubOutHomeTitle"),
      liveSubOutHomeList: document.getElementById("liveSubOutHomeList"),
      liveSubOutAwayTitle: document.getElementById("liveSubOutAwayTitle"),
      liveSubOutAwayList: document.getElementById("liveSubOutAwayList"),
      liveSubInHomeTitle: document.getElementById("liveSubInHomeTitle"),
      liveSubInHomeList: document.getElementById("liveSubInHomeList"),
      liveSubInAwayTitle: document.getElementById("liveSubInAwayTitle"),
      liveSubInAwayList: document.getElementById("liveSubInAwayList"),
      btnCfgQuestion: document.getElementById("btnCfgQuestion"),
      btnCfgQuestionEn: document.getElementById("btnCfgQuestionEn"),
      btnCfgOptA: document.getElementById("btnCfgOptA"),
      btnCfgOptAEn: document.getElementById("btnCfgOptAEn"),
      btnCfgOptB: document.getElementById("btnCfgOptB"),
      btnCfgOptBEn: document.getElementById("btnCfgOptBEn"),
      btnCfgOptC: document.getElementById("btnCfgOptC"),
      btnCfgOptCEn: document.getElementById("btnCfgOptCEn"),
      adminActiveScenarioBadge: document.getElementById("adminActiveScenarioBadge"),
      btnSaveButtons: document.getElementById("btnSaveButtons"),
      btnResetButtons: document.getElementById("btnResetButtons"),
      btnResetAttitude: document.getElementById("btnResetAttitude"),
      chkResetAttitudeClearSubs: document.getElementById("chkResetAttitudeClearSubs"),
      adminAttitudeStatus: document.getElementById("adminAttitudeStatus"),
      rosterEditSide: document.getElementById("rosterEditSide"),
      lblRosterStarting: document.getElementById("lblRosterStarting"),
      lblRosterBench: document.getElementById("lblRosterBench"),
      rosterStartingInput: document.getElementById("rosterStartingInput"),
      rosterBenchInput: document.getElementById("rosterBenchInput"),
      btnSaveRosters: document.getElementById("btnSaveRosters"),
      subConfirmOut: document.getElementById("subConfirmOut"),
      subConfirmIn: document.getElementById("subConfirmIn"),
      btnConfirmPitchSub: document.getElementById("btnConfirmPitchSub"),

      stadionBpm: document.getElementById("stadionAvgBpm"),
      stadionPeak: document.getElementById("stadionPeakBpm"),
      stadionVotes: document.getElementById("stadionVotes"),
      stadionTaps: document.getElementById("stadionTaps"),
      stadionOptALabel: document.getElementById("stadionOptALabel"),
      stadionOptBLabel: document.getElementById("stadionOptBLabel"),
      stadionOptCLabel: document.getElementById("stadionOptCLabel"),
      stadionBarA: document.getElementById("stadionBarA"),
      stadionBarB: document.getElementById("stadionBarB"),
      stadionBarC: document.getElementById("stadionBarC"),
      stadionSectors: document.getElementById("stadionSectors"),

      kanapaBpm: document.getElementById("kanapaAvgBpm"),
      kanapaPlaceSplit: document.getElementById("kanapaPlaceSplit"),
      kanapaPlaces: document.getElementById("kanapaPlaces"),
      kanapaVotes: document.getElementById("kanapaVotes"),
      kanapaTaps: document.getElementById("kanapaTaps"),
      kanapaOptALabel: document.getElementById("kanapaOptALabel"),
      kanapaOptBLabel: document.getElementById("kanapaOptBLabel"),
      kanapaOptCLabel: document.getElementById("kanapaOptCLabel"),
      kanapaBarA: document.getElementById("kanapaBarA"),
      kanapaBarB: document.getElementById("kanapaBarB"),
      kanapaBarC: document.getElementById("kanapaBarC"),
      kanapaCities: document.getElementById("kanapaCities"),

      tensionIndex: document.getElementById("tensionIndex"),
      tensionLevel: document.getElementById("tensionLevel"),
      tensionFill: document.getElementById("tensionFill"),
      tensionDelta: document.getElementById("tensionDelta"),
      tensionDiv: document.getElementById("tensionDiv"),

      aiText: document.getElementById("aiCommentaryText"),
      aiSourceBadge: document.getElementById("aiSourceBadge"),

      qrStadionImg: document.getElementById("qrStadionImg"),
      qrKanapaImg: document.getElementById("qrKanapaImg"),
      qrStadionUrl: document.getElementById("qrStadionUrl"),
      qrKanapaUrl: document.getElementById("qrKanapaUrl"),
      qrBaseInput: document.getElementById("qrBaseInput"),
      qrApplyBtn: document.getElementById("qrApplyBtn"),

      chartCanvas: document.getElementById("liveChart"),
      surgeBtn: document.getElementById("btnSurge200"),
      resetBtn: document.getElementById("btnResetMoment"),
      refreshAiBtn: document.getElementById("btnRefreshAi"),

      btnModeDemo: document.getElementById("btnModeDemo"),
      btnModeLive: document.getElementById("btnModeLive"),
      modeHintText: document.getElementById("modeHintText"),
      demoControlsPanel: document.getElementById("demoControlsPanel"),
      liveMatchControlsPanel: document.getElementById("liveMatchControlsPanel"),
      liveSurgeCounterBox: document.getElementById("liveSurgeCounterBox"),

      demoClockMin: document.getElementById("demoClockMin"),
      demoClockSec: document.getElementById("demoClockSec"),
      demoClockState: document.getElementById("demoClockState"),
      btnDemoSetTime: document.getElementById("btnDemoSetTime"),

      liveControlClock: document.getElementById("liveControlClock"),
      liveControlStatus: document.getElementById("liveControlStatus"),
      btnClockStart: document.getElementById("btnClockStart"),
      btnClockPause: document.getElementById("btnClockPause"),
      btnClockHalftime: document.getElementById("btnClockHalftime"),
      btnClockSecondHalf: document.getElementById("btnClockSecondHalf"),
      btnClockFinish: document.getElementById("btnClockFinish"),
      btnLiveClearCounters: document.getElementById("btnLiveClearCounters"),
      liveFeedSourceBadge: document.getElementById("liveFeedSourceBadge"),

      liveSetupModal: document.getElementById("liveSetupModal"),
      liveSetupHomeTeam: document.getElementById("liveSetupHomeTeam"),
      liveSetupAwayTeam: document.getElementById("liveSetupAwayTeam"),
      optResetCounters: document.getElementById("optResetCounters"),
      optResetScore: document.getElementById("optResetScore"),
      optInitialMin: document.getElementById("optInitialMin"),
      optInitialSec: document.getElementById("optInitialSec"),
      optInitialState: document.getElementById("optInitialState"),
      btnCancelLiveSetup: document.getElementById("btnCancelLiveSetup"),
      btnConfirmLiveSetup: document.getElementById("btnConfirmLiveSetup"),

      aiModal: document.getElementById("aiConfigModal"),
      openAiModalBtn: document.getElementById("btnOpenAiConfig"),
      closeAiModalBtn: document.getElementById("btnCloseAiConfig"),
      saveAiConfigBtn: document.getElementById("btnSaveAiConfig"),

      // Rozbudowane statystyki admina i kluczowe momenty
      adminStatsStatus: document.getElementById("adminStatsStatus"),
      statTotalFans: document.getElementById("statTotalFans"),
      statChannelSplit: document.getElementById("statChannelSplit"),
      statTeamSupport: document.getElementById("statTeamSupport"),
      statTeamSupportPct: document.getElementById("statTeamSupportPct"),
      statTacticalSplit: document.getElementById("statTacticalSplit"),
      statTacticalNames: document.getElementById("statTacticalNames"),
      statAvgPeakBpm: document.getElementById("statAvgPeakBpm"),
      statTopLocations: document.getElementById("statTopLocations"),
      statUniqueTotal: document.getElementById("statUniqueTotal"),
      statUniqueSplit: document.getElementById("statUniqueSplit"),
      statUniqueChannels: document.getElementById("statUniqueChannels"),
      statUniqueTeams: document.getElementById("statUniqueTeams"),
      statTapTotal: document.getElementById("statTapTotal"),
      statTapRate: document.getElementById("statTapRate"),
      statTapSplit: document.getElementById("statTapSplit"),
      statTapChannels: document.getElementById("statTapChannels"),
      statTapTeams: document.getElementById("statTapTeams"),
      statReactionsMeta: document.getElementById("statReactionsMeta"),
      statReactGoal: document.getElementById("statReactGoal"),
      statReactGoalSplit: document.getElementById("statReactGoalSplit"),
      statReactBoo: document.getElementById("statReactBoo"),
      statReactBooSplit: document.getElementById("statReactBooSplit"),
      statReactGasp: document.getElementById("statReactGasp"),
      statReactGaspSplit: document.getElementById("statReactGaspSplit"),
      statReactCheer: document.getElementById("statReactCheer"),
      statReactCheerSplit: document.getElementById("statReactCheerSplit"),
      liveMatchStatsBadge: document.getElementById("liveMatchStatsBadge"),
      liveMatchStatsBars: document.getElementById("liveMatchStatsBars"),
      lblStatHomeTeam: document.getElementById("lblStatHomeTeam"),
      lblStatAwayTeam: document.getElementById("lblStatAwayTeam"),
      statHomePossession: document.getElementById("statHomePossession"),
      statAwayPossession: document.getElementById("statAwayPossession"),
      statHomeShots: document.getElementById("statHomeShots"),
      statAwayShots: document.getElementById("statAwayShots"),
      statHomeShotsOnTarget: document.getElementById("statHomeShotsOnTarget"),
      statAwayShotsOnTarget: document.getElementById("statAwayShotsOnTarget"),
      statHomeCorners: document.getElementById("statHomeCorners"),
      statAwayCorners: document.getElementById("statAwayCorners"),
      statHomeYellow: document.getElementById("statHomeYellow"),
      statAwayYellow: document.getElementById("statAwayYellow"),
      statHomeRed: document.getElementById("statHomeRed"),
      statAwayRed: document.getElementById("statAwayRed"),
      btnSaveMatchStats: document.getElementById("btnSaveMatchStats"),
      livePeakEmotions: document.getElementById("livePeakEmotions"),
      livePeakEmotionsCount: document.getElementById("livePeakEmotionsCount"),
      liveKeyMomentsList: document.getElementById("liveKeyMomentsList"),
      liveKeyMomentsCount: document.getElementById("liveKeyMomentsCount"),
      kmType: document.getElementById("kmType"),
      kmTeam: document.getElementById("kmTeam"),
      kmTitle: document.getElementById("kmTitle"),
      kmDesc: document.getElementById("kmDesc"),
      btnAddKeyMoment: document.getElementById("btnAddKeyMoment"),
    };
    let statsFormDirty = false;

    function updateQrImages(baseUrl) {
      const cleanBase = (baseUrl || window.location.origin).replace(/\/+$/, "");
      const stadionUrl = `${cleanBase}/stadion`;
      const kanapaUrl = `${cleanBase}/kanapa`;
      if (el.qrStadionImg) {
        el.qrStadionImg.src = `/api/qr?url=${encodeURIComponent(stadionUrl)}`;
      }
      if (el.qrKanapaImg) {
        el.qrKanapaImg.src = `/api/qr?url=${encodeURIComponent(kanapaUrl)}`;
      }
      if (el.qrStadionUrl) el.qrStadionUrl.textContent = stadionUrl;
      if (el.qrKanapaUrl) el.qrKanapaUrl.textContent = kanapaUrl;
    }

    function drawLiveChart(snap) {
      const canvas = el.chartCanvas;
      if (!canvas) return;
      const rect = canvas.parentElement.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const w = Math.max(320, Math.floor(rect.width));
      const h = Math.max(180, Math.floor(rect.height));
      if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
        canvas.width = w * dpr;
        canvas.height = h * dpr;
      }

      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const points = snap.timeline || [];
      if (points.length === 0) return;

      const pad = { top: 20, right: 44, bottom: 28, left: 42 };
      const plotW = w - pad.left - pad.right;
      const plotH = h - pad.top - pad.bottom;

      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;
      ctx.font = "600 11px Inter, system-ui, sans-serif";
      for (let i = 0; i <= 4; i++) {
        const y = pad.top + (plotH * i) / 4;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(w - pad.right, y);
        ctx.stroke();

        if (chartMode !== "bpm") {
          const pctLabel = `${100 - i * 25}%`;
          ctx.fillStyle = "rgba(226,232,240,0.6)";
          ctx.textAlign = "right";
          ctx.fillText(pctLabel, pad.left - 7, y + 4);
        }
        if (chartMode !== "votes") {
          const bpmLabel = `${170 - i * 25}`;
          ctx.fillStyle = "rgba(239,35,60,0.8)";
          ctx.textAlign = "left";
          ctx.fillText(bpmLabel, w - pad.right + 7, y + 4);
        }
      }

      const xFor = (idx) => {
        if (points.length === 1) return pad.left + plotW / 2;
        return pad.left + (idx / (points.length - 1)) * plotW;
      };
      const yPct = (pct) => pad.top + (1 - Math.max(0, Math.min(100, pct)) / 100) * plotH;
      const yBpm = (bpm) => {
        const clamped = Math.max(70, Math.min(170, bpm || 70));
        return pad.top + (1 - (clamped - 70) / 100) * plotH;
      };

      function plotSeries(getVal, yFn, color, dashed, lineWidth) {
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth;
        if (dashed) ctx.setLineDash([6, 5]);
        ctx.beginPath();
        points.forEach((pt, idx) => {
          const x = xFor(idx);
          const y = yFn(getVal(pt));
          if (idx === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();

        const last = points[points.length - 1];
        const lx = xFor(points.length - 1);
        const ly = yFn(getVal(last));
        ctx.fillStyle = color;
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.arc(lx, ly, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      if (chartMode === "both" || chartMode === "votes") {
        plotSeries((p) => p.stadion_pct_a, yPct, "#ef233c", false, 2.8);
        plotSeries((p) => p.kanapa_pct_a, yPct, "#f8fafc", false, 2.4);
      }

      if (chartMode === "both" || chartMode === "bpm") {
        plotSeries((p) => p.stadion_bpm, yBpm, "#fb7185", true, 2.2);
        plotSeries((p) => p.kanapa_bpm, yBpm, "#94a3b8", true, 2.0);
      }

      ctx.fillStyle = "rgba(148,163,184,0.85)";
      ctx.textAlign = "center";
      const labelIndices =
        points.length <= 3
          ? points.map((_, i) => i)
          : [0, Math.floor(points.length / 2), points.length - 1];
      labelIndices.forEach((idx) => {
        ctx.fillText(points[idx].label || "", xFor(idx), h - 8);
      });
    }

    function syncAdminTeamOptions(teams, matchInfo, teamFlags) {
      if (!el.adminHomeSelect || !el.adminAwaySelect || !Array.isArray(teams)) return;
      const flags = teamFlags || {};
      if (!adminTeamsInitialized) {
        adminTeamsInitialized = true;
        const buildOptions = (sel, includeCustom) => {
          const teamOpts = teams
            .map((team) => `<option value="${team}">${flags[team] || "⚽"} ${team}</option>`)
            .join("");
          const customOpt = includeCustom
            ? `<option value="__custom__">✏️ Własna nazwa…</option>`
            : "";
          sel.innerHTML = teamOpts + customOpt;
        };
        buildOptions(el.adminHomeSelect, true);
        buildOptions(el.adminAwaySelect, true);
        if (el.liveSetupHomeTeam) buildOptions(el.liveSetupHomeTeam, false);
        if (el.liveSetupAwayTeam) buildOptions(el.liveSetupAwayTeam, false);
      }

      if (matchInfo) {
        const applyTeamField = (sel, customInput, value) => {
          if (!sel) return;
          if (teams.includes(value)) {
            sel.value = value;
            if (customInput) customInput.hidden = true;
          } else {
            sel.value = "__custom__";
            if (customInput) {
              customInput.hidden = false;
              if (document.activeElement !== customInput) customInput.value = value;
            }
          }
        };

        if (document.activeElement !== el.adminHomeSelect && document.activeElement !== el.adminHomeCustom) {
          applyTeamField(el.adminHomeSelect, el.adminHomeCustom, matchInfo.home_team);
        }
        if (document.activeElement !== el.adminAwaySelect && document.activeElement !== el.adminAwayCustom) {
          applyTeamField(el.adminAwaySelect, el.adminAwayCustom, matchInfo.away_team);
        }

        const ensureModalOption = (sel, val) => {
          if (!sel) return;
          if (![...sel.options].some((o) => o.value === val)) {
            const opt = document.createElement("option");
            opt.value = val;
            opt.textContent = `${flags[val] || "⚽"} ${val}`;
            sel.appendChild(opt);
          }
          sel.value = val;
        };
        if (el.liveSetupModal && !el.liveSetupModal.classList.contains("open")) {
          ensureModalOption(el.liveSetupHomeTeam, matchInfo.home_team);
          ensureModalOption(el.liveSetupAwayTeam, matchInfo.away_team);
        }

        if (el.adminHomeScore && document.activeElement !== el.adminHomeScore) {
          el.adminHomeScore.value = String(matchInfo.home_score);
        }
        if (el.adminAwayScore && document.activeElement !== el.adminAwayScore) {
          el.adminAwayScore.value = String(matchInfo.away_score);
        }
      }
    }

    function renderLiveState(snap) {
      const lang = manualUiLang || currentUiLang || "pl";
      const isEn = lang !== "pl";
      const dict = I18N[lang] || I18N.pl;
      applyStaticDataI18n(lang);
      syncLangSwitcherUI(lang);
      renderTopbarStatus(snap, lang);
      if (ws && ws.readyState === WebSocket.OPEN) {
        setConnBadge(dict.connLiveWs);
      } else if (eventSource && eventSource.readyState === EventSource.OPEN) {
        setConnBadge(dict.connLiveSse);
      }

      const isLiveMode = snap.match_mode === "LIVE_MATCH";
      const mc = snap.match_clock || {};
      const m = snap.moment;

      if (el.btnModeDemo) el.btnModeDemo.classList.toggle("active-demo", !isLiveMode);
      if (el.btnModeLive) el.btnModeLive.classList.toggle("active-live", isLiveMode);
      if (el.modeHintText) {
        el.modeHintText.textContent = isLiveMode
          ? (isEn
              ? "Real match: 1s backend clock, no crowd simulation, only real fan signals & match feed."
              : "Prawdziwy mecz: zegar 1s na backendzie, brak sztucznego tłumu, tylko realne sygnały i feed.")
          : (isEn
              ? "Presentation mode: crowd simulator (+200), moment jumps, manual clock and score."
              : "Tryb prezentacyjny: symulacja tłumu (+200), skoki do momentów, ręczny czas i wynik.");
      }
      if (el.demoControlsPanel) el.demoControlsPanel.hidden = isLiveMode;
      if (el.liveMatchControlsPanel) el.liveMatchControlsPanel.hidden = !isLiveMode;
      if (el.liveSurgeCounterBox) el.liveSurgeCounterBox.hidden = isLiveMode;

      if (el.liveControlClock) el.liveControlClock.textContent = mc.formatted || "00:00";
      if (el.liveControlStatus) {
        el.liveControlStatus.textContent = translateClockStatus(mc, lang) || mc.status_label || (isEn ? "LIVE • 1ST HALF" : "NA ŻYWO • 1. POŁOWA");
      }

      if (el.btnClockStart) el.btnClockStart.disabled = mc.state === "RUNNING" || mc.state === "FINISHED";
      if (el.btnClockPause) el.btnClockPause.disabled = mc.state !== "RUNNING";
      if (el.btnClockHalftime) el.btnClockHalftime.disabled = mc.state === "HALFTIME" || mc.state === "FINISHED";
      if (el.btnClockSecondHalf) el.btnClockSecondHalf.disabled = (mc.half === 2 && mc.state === "RUNNING") || mc.state === "FINISHED";
      if (el.btnClockFinish) el.btnClockFinish.disabled = mc.state === "FINISHED";

      if (el.demoClockMin && document.activeElement !== el.demoClockMin && mc.minute !== undefined) {
        el.demoClockMin.value = String(mc.minute);
      }
      if (el.demoClockSec && document.activeElement !== el.demoClockSec && mc.second !== undefined) {
        el.demoClockSec.value = String(mc.second);
      }
      if (el.demoClockState && document.activeElement !== el.demoClockState && mc.state) {
        const combo = `${mc.state === "RUNNING" ? "PAUSED" : mc.state}|${mc.half || 1}`;
        if ([...el.demoClockState.options].some((o) => o.value === combo)) {
          el.demoClockState.value = combo;
        }
      }

      const momentKey = snap.match_mode === "LIVE_MATCH" ? "live" : m.id;
      const trEn = isEn ? (MOMENT_I18N.en[momentKey] || MOMENT_I18N.en["28"]) : null;

      el.minute.textContent = formatHeroMinute(snap);
      if (m.customized) {
        el.title.textContent = isEn && m.title_en ? m.title_en : m.title;
        el.subtitle.textContent = m.subtitle;
      } else if (trEn) {
        el.title.textContent = trEn.title;
        el.subtitle.textContent = trEn.subtitle || `${snap.match_info?.matchup || ""} (${snap.match_info?.score || ""})`;
      } else {
        el.title.textContent = m.title;
        el.subtitle.textContent = m.subtitle;
      }
      const numLocale = isEn ? "en-US" : "pl-PL";
      const tapStats = snap.tap_stats || {
        total_taps: 0,
        taps_a: 0,
        taps_b: 0,
        taps_per_sec: 0,
        taps_per_min: 0,
        stadion: { total_taps: 0, taps_a: 0, taps_b: 0 },
        kanapa: { total_taps: 0, taps_a: 0, taps_b: 0 },
        by_team: { home: { total_taps: 0 }, away: { total_taps: 0 } },
      };
      el.totalVotes.textContent = (snap.unique_votes ?? snap.total_votes ?? 0).toLocaleString(numLocale);
      if (el.totalTaps) {
        el.totalTaps.textContent = (tapStats.total_taps || 0).toLocaleString(numLocale);
      }
      el.surgeCount.textContent = String(snap.surge_count || 0);

      if (snap.match_info) {
        if (el.homeTeam) el.homeTeam.textContent = snap.match_info.home_team;
        if (el.awayTeam) el.awayTeam.textContent = snap.match_info.away_team;
        if (el.homeFlag) el.homeFlag.textContent = snap.match_info.home_flag || "⚽";
        if (el.awayFlag) el.awayFlag.textContent = snap.match_info.away_flag || "⚽";
        if (el.scoreText) {
          el.scoreText.textContent = `${snap.match_info.home_score} : ${snap.match_info.away_score}`;
        }
        if (el.liveFeedSourceBadge) {
          el.liveFeedSourceBadge.textContent = isEn
            ? `Score source: ${snap.match_info.source || "live-match"}`
            : `Źródło wyniku: ${snap.match_info.source || "live-match"}`;
        }
        document.querySelectorAll("[data-preset-home]").forEach((btn) => {
          const isMatch =
            btn.dataset.presetHome === snap.match_info.home_team &&
            btn.dataset.presetAway === snap.match_info.away_team;
          btn.classList.toggle("active", isMatch);
        });
      }
      syncAdminTeamOptions(snap.meta?.teams, snap.match_info, snap.meta?.team_flags);

      if (snap.support_stats) {
        const supAll = snap.support_stats.overall || {};
        const supStad = snap.support_stats.stadion || {};
        const supKan = snap.support_stats.kanapa || {};
        const h = supAll.home || {};
        const a = supAll.away || {};
        const hS = supStad.home || {};
        const hK = supKan.home || {};
        const aS = supStad.away || {};
        const aK = supKan.away || {};

        const fanUnit = isEn ? "fans" : "os.";
        const standsTxt = isEn ? "Stands" : "Trybuny";
        const couchTxt = isEn ? "Couch" : "Kanapa";
        if (el.supHomeLabel) {
          el.supHomeLabel.textContent = `${h.flag || "⚽"} ${h.team || (isEn ? "Home" : "Gospodarze")}: ${h.votes || 0} ${fanUnit} (${h.share_pct ?? 0}%, ${h.avg_bpm || 0} BPM)`;
        }
        if (el.supHomeSub) {
          el.supHomeSub.textContent = `${standsTxt}: ${hS.votes || 0} (${hS.avg_bpm || 0} BPM) • ${couchTxt}: ${hK.votes || 0} (${hK.avg_bpm || 0} BPM)`;
        }
        if (el.supAwayLabel) {
          el.supAwayLabel.textContent = `${a.flag || "⚽"} ${a.team || (isEn ? "Away" : "Goście")}: ${a.votes || 0} ${fanUnit} (${a.share_pct ?? 0}%, ${a.avg_bpm || 0} BPM)`;
        }
        if (el.supAwaySub) {
          el.supAwaySub.textContent = `${standsTxt}: ${aS.votes || 0} (${aS.avg_bpm || 0} BPM) • ${couchTxt}: ${aK.votes || 0} (${aK.avg_bpm || 0} BPM)`;
        }
        const totalSup = (h.votes || 0) + (a.votes || 0);
        if (el.supBarHome && el.supBarAway) {
          if (totalSup === 0) {
            el.supBarHome.style.width = "0%";
            el.supBarAway.style.width = "0%";
          } else {
            const pH = ((h.votes || 0) / totalSup) * 100;
            const pA = Math.max(0, 100 - pH);
            el.supBarHome.style.width = `${pH.toFixed(1)}%`;
            el.supBarAway.style.width = `${pA.toFixed(1)}%`;
          }
        }
      }

      if (snap.substitution_stats) {
        const sub = snap.substitution_stats;
        if (el.liveSubTotal) {
          el.liveSubTotal.textContent = isEn ? `${sub.total || 0} picks` : `${sub.total || 0} propozycji`;
        }
        const renderSubChips = (container, list, key) => {
          if (!container) return;
          if (!list || !list.length) {
            container.innerHTML = `<span class="breakdown-chip">${isEn ? "No picks yet" : "Brak propozycji"}</span>`;
            return;
          }
          container.innerHTML = list
            .slice(0, 4)
            .map(
              (item) =>
                `<span class="breakdown-chip tabular">${escapeHtml(item[key])}: <strong>${item.votes}</strong></span>`
            )
            .join("");
        };
        renderSubChips(el.liveSubStadion, sub.pairs?.stadion, "pair_label");
        renderSubChips(el.liveSubKanapa, sub.pairs?.kanapa, "pair_label");
        renderSubChips(el.liveSubOutStadion, sub.out?.stadion, "player");
        renderSubChips(el.liveSubInStadion, sub.in?.stadion, "player");
        renderSubChips(el.liveSubOutKanapa, sub.out?.kanapa, "player");
        renderSubChips(el.liveSubInKanapa, sub.in?.kanapa, "player");

        const renderTeamPickRanking = (titleEl, listEl, teamBucket, fallbackTitle, headingSuffix) => {
          if (titleEl && teamBucket) {
            titleEl.textContent = `${teamBucket.flag || "⚽"} ${teamBucket.team || fallbackTitle} — ${headingSuffix} (${teamBucket.total || 0} ${isEn ? "picks" : "wsk."}):`;
          }
          if (!listEl) return;
          const items = teamBucket?.overall || [];
          if (!items.length) {
            listEl.innerHTML = `<span class="breakdown-chip">${isEn ? "No picks for this team" : "Brak wskazań dla tej drużyny"}</span>`;
            return;
          }
          listEl.innerHTML = items
            .slice(0, 5)
            .map(
              (item) =>
                `<span class="breakdown-chip tabular">${escapeHtml(item.player)}: <strong>${item.votes}</strong> (🏟️ ${item.stadion_votes || 0} • 🛋️ ${item.kanapa_votes || 0})</span>`
            )
            .join("");
        };
        renderTeamPickRanking(
          el.liveSubOutHomeTitle,
          el.liveSubOutHomeList,
          sub.out_by_team?.home,
          isEn ? "Home" : "Gospodarze",
          isEn ? "who should come off" : "kto ma zejść z boiska"
        );
        renderTeamPickRanking(
          el.liveSubOutAwayTitle,
          el.liveSubOutAwayList,
          sub.out_by_team?.away,
          isEn ? "Away" : "Goście",
          isEn ? "who should come off" : "kto ma zejść z boiska"
        );
        renderTeamPickRanking(
          el.liveSubInHomeTitle,
          el.liveSubInHomeList,
          sub.in_by_team?.home,
          isEn ? "Home" : "Gospodarze",
          isEn ? "who should come on from bench" : "kto ma wejść z ławki"
        );
        renderTeamPickRanking(
          el.liveSubInAwayTitle,
          el.liveSubInAwayList,
          sub.in_by_team?.away,
          isEn ? "Away" : "Goście",
          isEn ? "who should come on from bench" : "kto ma wejść z ławki"
        );
      }

      if (snap.rosters) {
        const side = el.rosterEditSide ? el.rosterEditSide.value : "home";
        const squad = snap.rosters[side] || { starting: [], bench: [] };
        const starting = squad.starting || [];
        const bench = squad.bench || [];

        if (el.rosterEditSide && snap.match_info) {
          el.rosterEditSide.options[0].textContent = `${snap.match_info.home_flag || "⚽"} ${snap.match_info.home_team}`;
          el.rosterEditSide.options[1].textContent = `${snap.match_info.away_flag || "⚽"} ${snap.match_info.away_team}`;
        }
        const fmtList = (arr) => arr.map((p) => `${p.number}. ${p.name}`).join(", ");
        if (el.rosterStartingInput && document.activeElement !== el.rosterStartingInput) {
          el.rosterStartingInput.value = fmtList(starting);
        }
        if (el.rosterBenchInput && document.activeElement !== el.rosterBenchInput) {
          el.rosterBenchInput.value = fmtList(bench);
        }
        if (el.subConfirmOut && document.activeElement !== el.subConfirmOut) {
          const prev = el.subConfirmOut.value;
          el.subConfirmOut.innerHTML = starting
            .map((p) => `<option value="${p.number}">${p.number}. ${p.name}</option>`)
            .join("");
          if ([...el.subConfirmOut.options].some((o) => o.value === prev)) {
            el.subConfirmOut.value = prev;
          }
        }
        if (el.subConfirmIn && document.activeElement !== el.subConfirmIn) {
          const prev = el.subConfirmIn.value;
          el.subConfirmIn.innerHTML = bench
            .map((p) => `<option value="${p.number}">${p.number}. ${p.name}</option>`)
            .join("");
          if ([...el.subConfirmIn.options].some((o) => o.value === prev)) {
            el.subConfirmIn.value = prev;
          }
        }
      }

      if (snap.custom_buttons && !buttonsFormDirty) {
        const cb = snap.custom_buttons;
        if (el.btnCfgQuestion && document.activeElement !== el.btnCfgQuestion) {
          el.btnCfgQuestion.value = cb.title || "";
        }
        if (el.btnCfgQuestionEn && document.activeElement !== el.btnCfgQuestionEn) {
          el.btnCfgQuestionEn.value = cb.title_en || "";
        }
        if (el.btnCfgOptA && document.activeElement !== el.btnCfgOptA) {
          el.btnCfgOptA.value = cb.option_a_title || "";
        }
        if (el.btnCfgOptAEn && document.activeElement !== el.btnCfgOptAEn) {
          el.btnCfgOptAEn.value = cb.option_a_en || "";
        }
        if (el.btnCfgOptB && document.activeElement !== el.btnCfgOptB) {
          el.btnCfgOptB.value = cb.option_b_title || "";
        }
        if (el.btnCfgOptBEn && document.activeElement !== el.btnCfgOptBEn) {
          el.btnCfgOptBEn.value = cb.option_b_en || "";
        }
        if (el.btnCfgOptC && document.activeElement !== el.btnCfgOptC) {
          el.btnCfgOptC.value = cb.option_c_title || "";
        }
        if (el.btnCfgOptCEn && document.activeElement !== el.btnCfgOptCEn) {
          el.btnCfgOptCEn.value = cb.option_c_en || "";
        }
      }

      const activeScenId = snap.active_scenario_id || m.scenario_id || "default";
      document.querySelectorAll("[data-scenario]").forEach((btn) => {
        btn.classList.toggle("active-scenario", btn.dataset.scenario === activeScenId);
      });
      if (el.adminActiveScenarioBadge) {
        const scenNames = {
          default: isEn ? "🧭 Attack / Control / Bus (3 options)" : "🧭 Atak / Kontrola / Autobus (3 opcje)",
          foul: isEn ? "⚠️ Foul (3 options)" : "⚠️ Faul (3 opcje)",
          var: isEn ? "📺 VAR / Box (3 options)" : "📺 Kontrowersja / VAR (3 opcje)",
          chance: isEn ? "🎯 Big chance (3 options)" : "🎯 Sytuacja podbramkowa (3 opcje)",
          tactics: isEn ? "🧭 Attack / Control / Bus (3 options)" : "🧭 Atak / Kontrola / Autobus (3 opcje)",
          yesno: isEn ? "⚖️ Yes / No (2 options)" : "⚖️ Tak / Nie (2 opcje)",
          custom: isEn ? "✏️ Custom" : "✏️ Własny",
        };
        el.adminActiveScenarioBadge.textContent = scenNames[activeScenId] || activeScenId;
      }

      if (el.signalHeadline && snap.signal_summary) {
        el.signalHeadline.textContent = snap.signal_summary.headline;
      }

      document.querySelectorAll("[data-moment]").forEach((btn) => {
        btn.classList.toggle("active-moment", btn.dataset.moment === m.id);
      });

      const optAShort = m.customized
        ? (isEn && m.option_a.title_en ? m.option_a.title_en : (m.option_a.short || m.option_a.title))
        : (trEn ? trEn.optATitle : (m.option_a.short || m.option_a.title));
      const optBShort = m.customized
        ? (isEn && m.option_b.title_en ? m.option_b.title_en : (m.option_b.short || m.option_b.title))
        : (trEn ? trEn.optBTitle : (m.option_b.short || m.option_b.title));
      const hasOptC = Boolean(m.option_c);
      const optCShort = hasOptC
        ? (isEn && m.option_c.title_en ? m.option_c.title_en : (m.option_c.short || m.option_c.title))
        : "";

      // Stadion
      const s = snap.stadion;
      el.stadionBpm.innerHTML = `${s.avg_bpm}<small>BPM</small>`;
      el.stadionPeak.textContent = isEn ? `Peak: ${s.peak_bpm} BPM` : `Szczyt: ${s.peak_bpm} BPM`;
      el.stadionVotes.textContent = isEn
        ? `${s.votes.toLocaleString("en-US")} votes`
        : `${s.votes.toLocaleString("pl-PL")} głosów`;
      if (el.stadionTaps) {
        el.stadionTaps.textContent = isEn
          ? `🔥 ${(s.tap_count ?? tapStats.stadion?.total_taps ?? 0).toLocaleString("en-US")} taps`
          : `🔥 ${(s.tap_count ?? tapStats.stadion?.total_taps ?? 0).toLocaleString("pl-PL")} tap.`;
      }
      el.stadionOptALabel.textContent = `${optAShort}: ${s.pct_a}%`;
      el.stadionOptBLabel.textContent = `${optBShort}: ${s.pct_b}%`;
      el.stadionBarA.style.width = `${s.pct_a}%`;
      el.stadionBarB.style.width = `${s.pct_b}%`;
      if (el.stadionOptCLabel && el.stadionBarC) {
        el.stadionOptCLabel.hidden = !hasOptC;
        el.stadionBarC.hidden = !hasOptC;
        if (hasOptC) {
          el.stadionOptCLabel.textContent = `${optCShort}: ${s.pct_c ?? 0}%`;
          el.stadionBarC.style.width = `${s.pct_c ?? 0}%`;
        }
      }

      if (el.stadionSectors) {
        const allStands = snap.breakdowns?.stands || snap.breakdowns?.sectors || [];
        const topSectors = allStands
          .filter((sec) => sec.votes > 0)
          .slice(0, 6);
        if (!topSectors.length) {
          el.stadionSectors.innerHTML = `<span class="breakdown-chip">${isEn ? "No stand signals yet" : "Brak sygnałów z trybun"}</span>`;
        } else {
          el.stadionSectors.innerHTML = topSectors
            .map(
              (sec) =>
                `<span class="breakdown-chip tabular">${escapeHtml(translateStand(sec.name, lang))}: ${sec.votes} ${isEn ? "fans" : "os."} (<strong>${sec.avg_bpm} BPM</strong>)</span>`
            )
            .join("");
        }
      }

      // Kanapa
      const k = snap.kanapa;
      const places = snap.breakdowns?.places || {};
      const domBpm = places.dom?.avg_bpm || 0;
      const barBpm = places.bar?.avg_bpm || 0;
      const strefaBpm = places.strefa?.avg_bpm || 0;
      el.kanapaBpm.innerHTML = `${k.avg_bpm}<small>BPM</small>`;
      el.kanapaPlaceSplit.textContent = isEn
        ? `Home: ${domBpm} • Pub: ${barBpm} • Fan zone: ${strefaBpm} BPM`
        : `Dom: ${domBpm} • Pub: ${barBpm} • Strefa: ${strefaBpm} BPM`;
      el.kanapaVotes.textContent = isEn
        ? `${k.votes.toLocaleString("en-US")} votes`
        : `${k.votes.toLocaleString("pl-PL")} głosów`;
      if (el.kanapaTaps) {
        el.kanapaTaps.textContent = isEn
          ? `🔥 ${(k.tap_count ?? tapStats.kanapa?.total_taps ?? 0).toLocaleString("en-US")} taps`
          : `🔥 ${(k.tap_count ?? tapStats.kanapa?.total_taps ?? 0).toLocaleString("pl-PL")} tap.`;
      }
      el.kanapaOptALabel.textContent = `${optAShort}: ${k.pct_a}%`;
      el.kanapaOptBLabel.textContent = `${optBShort}: ${k.pct_b}%`;
      el.kanapaBarA.style.width = `${k.pct_a}%`;
      el.kanapaBarB.style.width = `${k.pct_b}%`;
      if (el.kanapaOptCLabel && el.kanapaBarC) {
        el.kanapaOptCLabel.hidden = !hasOptC;
        el.kanapaBarC.hidden = !hasOptC;
        if (hasOptC) {
          el.kanapaOptCLabel.textContent = `${optCShort}: ${k.pct_c ?? 0}%`;
          el.kanapaBarC.style.width = `${k.pct_c ?? 0}%`;
        }
      }

      if (el.kanapaPlaces) {
        el.kanapaPlaces.innerHTML = [
          { key: "dom", icon: "🏠", label: isEn ? "Home / couch" : "Dom / kanapa" },
          { key: "bar", icon: "🍻", label: isEn ? "Pub / sport bar" : "Pub / sport bar" },
          { key: "strefa", icon: "🎉", label: isEn ? "Fan zone" : "Strefa kibica" },
        ]
          .map((p) => {
            const st = places[p.key] || { votes: 0, avg_bpm: 0 };
            return `<span class="breakdown-chip tabular">${p.icon} ${p.label}: <strong>${st.votes || 0}</strong> (${st.avg_bpm || 0} BPM)</span>`;
          })
          .join("");
      }

      if (el.kanapaCities) {
        const topCities = (snap.breakdowns?.cities || []).slice(0, 6);
        if (!topCities.length) {
          el.kanapaCities.innerHTML = `<span class="breakdown-chip">${isEn ? "No city signals yet" : "Brak sygnałów z miast"}</span>`;
        } else {
          el.kanapaCities.innerHTML = topCities
            .map(
              (c) =>
                `<span class="breakdown-chip tabular">${escapeHtml(c.name)}: ${c.votes} (${c.avg_bpm} BPM)</span>`
            )
            .join("");
        }
      }

      // Sponsor: Strefa Napięcia
      const t = snap.tension;
      el.tensionIndex.textContent = String(t.index);
      el.tensionLevel.textContent = t.level;
      el.tensionFill.style.width = `${t.index}%`;
      const sign = t.bpm_delta >= 0 ? "+" : "";
      el.tensionDelta.textContent = isEn
        ? `${sign}${t.bpm_delta} BPM (Stands vs Couch)`
        : `${sign}${t.bpm_delta} BPM (Trybuny vs Kanapa)`;
      el.tensionDiv.textContent = isEn
        ? `${t.vote_divergence} pp signal divergence`
        : `${t.vote_divergence} pkt proc. różnicy sygnałów`;

      // AI Commentary
      const ai = snap.ai_commentary || {};
      el.aiText.textContent = ai.text || (isEn ? "Analyzing stands and couch signals for the team…" : "Analizuję sygnały z trybun i sprzed ekranów dla zespołu…");
      const sourceText =
        ai.source === "local" || !ai.source
          ? (isEn ? `Local mode • API ready (${ai.model || "local"})` : `Tryb lokalny • Gotowy na API (${ai.model || "local"})`)
          : (isEn ? `External API: ${ai.source.toUpperCase()} (${ai.model})` : `Zewnętrzne API: ${ai.source.toUpperCase()} (${ai.model})`);
      el.aiSourceBadge.textContent = sourceText;

      if (!qrBaseInitialized && snap.network?.suggested_base_url) {
        qrBaseInitialized = true;
        customQrBase = snap.network.suggested_base_url;
        if (el.qrBaseInput) el.qrBaseInput.value = customQrBase;
        updateQrImages(customQrBase);
      }

      // Extended Admin Match & Fan Engagement Statistics
      const eng = snap.engagement_stats || {};
      const supAll = snap.support_stats?.overall || {};
      if (el.statTotalFans) {
        el.statTotalFans.textContent = (eng.active_fans ?? snap.total_votes ?? 0).toLocaleString(isEn ? "en-US" : "pl-PL");
      }
      if (el.statChannelSplit) {
        el.statChannelSplit.textContent = isEn
          ? `Stands: ${s.votes} • Couch: ${k.votes}`
          : `Trybuny: ${s.votes} • Kanapa: ${k.votes}`;
      }
      if (el.statTeamSupport) {
        const hTeam = snap.match_info?.home_team || (isEn ? "Home" : "Gospodarze");
        const aTeam = snap.match_info?.away_team || (isEn ? "Away" : "Goście");
        el.statTeamSupport.textContent = `${supAll.home?.votes || 0} vs ${supAll.away?.votes || 0}`;
        if (el.statTeamSupportPct) {
          el.statTeamSupportPct.textContent = `${hTeam}: ${supAll.home?.share_pct ?? 0}% • ${aTeam}: ${supAll.away?.share_pct ?? 0}%`;
        }
      }
      if (el.statTacticalSplit) {
        el.statTacticalSplit.textContent = hasOptC
          ? `${eng.overall_pct_a ?? 0}% / ${eng.overall_pct_b ?? 0}% / ${eng.overall_pct_c ?? 0}%`
          : `${eng.overall_pct_a ?? 0}% / ${eng.overall_pct_b ?? 0}%`;
      }
      if (el.statTacticalNames) {
        el.statTacticalNames.textContent = hasOptC
          ? `${optAShort} • ${optBShort} • ${optCShort}`
          : `${optAShort} vs ${optBShort}`;
      }
      if (el.statAvgPeakBpm) {
        el.statAvgPeakBpm.textContent = `${eng.avg_bpm_overall ?? 0} / ${eng.peak_bpm_overall ?? 0} BPM`;
      }
      // Separated Dimensions: Unique Individual Votes vs Tap Energy
      const hFlag = snap.match_info?.home_flag || "⚽";
      const aFlag = snap.match_info?.away_flag || "⚽";
      const hTeamLbl = snap.match_info?.home_team || (isEn ? "Home" : "Gospodarze");
      const aTeamLbl = snap.match_info?.away_team || (isEn ? "Away" : "Goście");
      const uniqTotal = eng.unique_votes ?? snap.unique_votes ?? snap.total_votes ?? 0;
      const uniqA = eng.unique_count_a ?? ((s.count_a || 0) + (k.count_a || 0));
      const uniqB = eng.unique_count_b ?? ((s.count_b || 0) + (k.count_b || 0));
      const uniqC = eng.unique_count_c ?? ((s.count_c || 0) + (k.count_c || 0));
      const uniqPctA = eng.overall_pct_a ?? 0;
      const uniqPctB = eng.overall_pct_b ?? 0;
      const uniqPctC = eng.overall_pct_c ?? 0;

      if (el.statUniqueTotal) {
        el.statUniqueTotal.textContent = uniqTotal.toLocaleString(numLocale);
      }
      if (el.statUniqueSplit) {
        el.statUniqueSplit.textContent = hasOptC
          ? `${optAShort}: ${uniqA.toLocaleString(numLocale)} (${uniqPctA}%) • ${optBShort}: ${uniqB.toLocaleString(numLocale)} (${uniqPctB}%) • ${optCShort}: ${uniqC.toLocaleString(numLocale)} (${uniqPctC}%)`
          : `${optAShort}: ${uniqA.toLocaleString(numLocale)} (${uniqPctA}%) • ${optBShort}: ${uniqB.toLocaleString(numLocale)} (${uniqPctB}%)`;
      }
      if (el.statUniqueChannels) {
        el.statUniqueChannels.textContent = isEn
          ? `🏟️ Stands: ${(s.votes || 0).toLocaleString(numLocale)} • 🛋️ Couch: ${(k.votes || 0).toLocaleString(numLocale)}`
          : `🏟️ Trybuny: ${(s.votes || 0).toLocaleString(numLocale)} • 🛋️ Kanapa: ${(k.votes || 0).toLocaleString(numLocale)}`;
      }
      if (el.statUniqueTeams) {
        el.statUniqueTeams.textContent = `${hFlag} ${hTeamLbl}: ${(supAll.home?.votes || 0).toLocaleString(numLocale)} • ${aFlag} ${aTeamLbl}: ${(supAll.away?.votes || 0).toLocaleString(numLocale)}`;
      }

      if (el.statTapTotal) {
        el.statTapTotal.textContent = (tapStats.total_taps || 0).toLocaleString(numLocale);
      }
      if (el.statTapRate) {
        const tps = Number(tapStats.taps_per_sec || 0).toFixed(1);
        const tpm = Number(tapStats.taps_per_min || 0).toLocaleString(numLocale);
        el.statTapRate.textContent = `${tps}/s • ${tpm}/min`;
      }
      if (el.statTapSplit) {
        el.statTapSplit.textContent = hasOptC
          ? `${optAShort}: ${(tapStats.taps_a || 0).toLocaleString(numLocale)} • ${optBShort}: ${(tapStats.taps_b || 0).toLocaleString(numLocale)} • ${optCShort}: ${(tapStats.taps_c || 0).toLocaleString(numLocale)}`
          : `${optAShort}: ${(tapStats.taps_a || 0).toLocaleString(numLocale)} • ${optBShort}: ${(tapStats.taps_b || 0).toLocaleString(numLocale)}`;
      }
      if (el.statTapChannels) {
        const stadTaps = tapStats.stadion?.total_taps || 0;
        const kanTaps = tapStats.kanapa?.total_taps || 0;
        el.statTapChannels.textContent = isEn
          ? `🏟️ Stands: ${stadTaps.toLocaleString(numLocale)} • 🛋️ Couch: ${kanTaps.toLocaleString(numLocale)}`
          : `🏟️ Trybuny: ${stadTaps.toLocaleString(numLocale)} • 🛋️ Kanapa: ${kanTaps.toLocaleString(numLocale)}`;
      }
      if (el.statTapTeams) {
        const hTaps = tapStats.by_team?.home?.total_taps || 0;
        const aTaps = tapStats.by_team?.away?.total_taps || 0;
        el.statTapTeams.textContent = `${hFlag} ${hTeamLbl}: ${hTaps.toLocaleString(numLocale)} • ${aFlag} ${aTeamLbl}: ${aTaps.toLocaleString(numLocale)}`;
      }
      const rx = snap.reaction_stats;
      if (rx) {
        if (el.statReactionsMeta) {
          const totalRx = Number(rx.total_reactions || 0).toLocaleString(numLocale);
          const candCount = (rx.replay_candidates || []).length;
          el.statReactionsMeta.textContent = isEn
            ? `${totalRx} reactions • ${candCount} replay candidates`
            : `${totalRx} reakcji • ${candCount} kandydatów do powtórek`;
        }
        const rxMap = [
          ["goal", el.statReactGoal, el.statReactGoalSplit],
          ["boo", el.statReactBoo, el.statReactBooSplit],
          ["gasp", el.statReactGasp, el.statReactGaspSplit],
          ["cheer", el.statReactCheer, el.statReactCheerSplit],
        ];
        rxMap.forEach(([rid, valEl, splitEl]) => {
          const item = (rx.totals && rx.totals[rid]) || { total: 0, stadion: 0, kanapa: 0 };
          if (valEl) valEl.textContent = Number(item.total || 0).toLocaleString(numLocale);
          if (splitEl) {
            splitEl.textContent = `🏟️ ${Number(item.stadion || 0).toLocaleString(numLocale)} • 🛋️ ${Number(item.kanapa || 0).toLocaleString(numLocale)}`;
          }
        });
      }
      if (el.statTopLocations) {
        const topS = eng.top_stand ? `${translateStand(eng.top_stand.name, lang)} (${eng.top_stand.votes})` : "—";
        const topC = eng.top_city ? `${eng.top_city.name} (${eng.top_city.votes})` : "—";
        el.statTopLocations.textContent = isEn
          ? `Stand: ${topS} • City: ${topC}`
          : `Trybuna: ${topS} • Miasto: ${topC}`;
      }
      if (el.liveMatchStatsBadge) {
        el.liveMatchStatsBadge.textContent = isLiveMode
          ? (isEn ? "LIVE MATCH (admin edits)" : "LIVE MATCH (korekta admina)")
          : (isEn ? "DEMO (auto-simulated)" : "DEMO (auto-symulacja)");
      }
      if (el.liveMatchStatsBars && snap.match_stats) {
        el.liveMatchStatsBars.innerHTML = renderMatchStatsBarsHTML(snap.match_stats, snap.match_info, lang);
      }
      if (snap.match_info) {
        if (el.lblStatHomeTeam) {
          el.lblStatHomeTeam.textContent = `${snap.match_info.home_flag || "⚽"} ${snap.match_info.home_team}`;
        }
        if (el.lblStatAwayTeam) {
          el.lblStatAwayTeam.textContent = `${snap.match_info.away_flag || "⚽"} ${snap.match_info.away_team}`;
        }
        if (el.kmTeam && el.kmTeam.options.length >= 2) {
          el.kmTeam.options[0].textContent = `${snap.match_info.home_flag || "⚽"} ${snap.match_info.home_team}`;
          el.kmTeam.options[1].textContent = `${snap.match_info.away_flag || "⚽"} ${snap.match_info.away_team}`;
        }
      }
      if (snap.match_stats && !statsFormDirty) {
        const msH = snap.match_stats.home || {};
        const msA = snap.match_stats.away || {};
        const syncStatField = (node, val) => {
          if (node && document.activeElement !== node && val !== undefined) {
            node.value = String(val);
          }
        };
        syncStatField(el.statHomePossession, msH.possession);
        syncStatField(el.statAwayPossession, msA.possession);
        syncStatField(el.statHomeShots, msH.shots);
        syncStatField(el.statAwayShots, msA.shots);
        syncStatField(el.statHomeShotsOnTarget, msH.shots_on_target);
        syncStatField(el.statAwayShotsOnTarget, msA.shots_on_target);
        syncStatField(el.statHomeCorners, msH.corners);
        syncStatField(el.statAwayCorners, msA.corners);
        syncStatField(el.statHomeYellow, msH.yellow_cards);
        syncStatField(el.statAwayYellow, msA.yellow_cards);
        syncStatField(el.statHomeRed, msH.red_cards);
        syncStatField(el.statAwayRed, msA.red_cards);
      }

      if (el.livePeakEmotions) {
        const peaks = snap.peak_emotions || eng.peak_emotions || [];
        if (el.livePeakEmotionsCount) {
          el.livePeakEmotionsCount.textContent = isEn ? `${peaks.length} peaks` : `${peaks.length} szczytów`;
        }
        if (!peaks.length) {
          el.livePeakEmotions.innerHTML = `<span class="breakdown-chip">${isEn ? "No emotion peaks yet" : "Brak szczytów emocji"}</span>`;
        } else {
          el.livePeakEmotions.innerHTML = peaks
            .slice(0, 5)
            .map(
              (pe) =>
                `<span class="breakdown-chip tabular">🔥 ${escapeHtml(pe.minute)} — <strong>${pe.peak_bpm} BPM</strong> (${escapeHtml(pe.label)})</span>`
            )
            .join("");
        }
      }

      if (el.liveKeyMomentsList) {
        const kms = snap.key_moments || [];
        if (el.liveKeyMomentsCount) {
          el.liveKeyMomentsCount.textContent = isEn ? `${kms.length} moments` : `${kms.length} momentów`;
        }
        if (!kms.length) {
          el.liveKeyMomentsList.innerHTML = `<div class="moment-item"><div class="moment-item-desc">${isEn ? "No key moments recorded yet." : "Brak dodanych kluczowych momentów."}</div></div>`;
        } else {
          el.liveKeyMomentsList.innerHTML = [...kms]
            .reverse()
            .slice(0, 8)
            .map((km) => {
              const kmTitle = isEn && km.title_en ? km.title_en : (km.title || "");
              const kmDesc = isEn && km.description_en ? km.description_en : (km.description || "");
              const spikeTag =
                km.source === "reaction_spike"
                  ? `<span class="moment-spike-badge tabular">🔥 ${isEn ? "CROWD SPIKE" : "SKOK REAKCJI"} • ${escapeHtml(km.clock || km.minute || "")}</span>`
                  : "";
              return `
                <div class="moment-item moment-${km.type || "tactical"}">
                  <div class="moment-item-left">
                    <span class="moment-item-min tabular">${escapeHtml(km.icon || "⚡")} ${escapeHtml(km.minute || "")}</span>
                    <div>
                      <div class="moment-item-title">${escapeHtml(km.team_flag || "")} ${escapeHtml(kmTitle)}${spikeTag}</div>
                      <div class="moment-item-desc">${escapeHtml(kmDesc)}</div>
                    </div>
                  </div>
                  <span class="breakdown-chip tabular">${escapeHtml(km.peak_bpm || 0)} BPM</span>
                </div>`;
            })
            .join("");
        }
      }

      drawLiveChart(snap);
    }

    const statInputs = [
      el.statHomePossession,
      el.statAwayPossession,
      el.statHomeShots,
      el.statAwayShots,
      el.statHomeShotsOnTarget,
      el.statAwayShotsOnTarget,
      el.statHomeCorners,
      el.statAwayCorners,
      el.statHomeYellow,
      el.statAwayYellow,
      el.statHomeRed,
      el.statAwayRed,
    ];
    statInputs.forEach((inp) => {
      if (!inp) return;
      inp.addEventListener("input", () => {
        statsFormDirty = true;
        if (inp === el.statHomePossession && el.statAwayPossession) {
          const v = Math.max(0, Math.min(100, Number(inp.value || 0)));
          el.statAwayPossession.value = String(100 - v);
        } else if (inp === el.statAwayPossession && el.statHomePossession) {
          const v = Math.max(0, Math.min(100, Number(inp.value || 0)));
          el.statHomePossession.value = String(100 - v);
        }
      });
    });

    if (el.btnSaveMatchStats) {
      el.btnSaveMatchStats.addEventListener("click", async () => {
        el.btnSaveMatchStats.disabled = true;
        try {
          const snap = await apiPost("/api/match/stats", {
            home: {
              possession: Number(el.statHomePossession?.value ?? 50),
              shots: Number(el.statHomeShots?.value ?? 0),
              shots_on_target: Number(el.statHomeShotsOnTarget?.value ?? 0),
              corners: Number(el.statHomeCorners?.value ?? 0),
              yellow_cards: Number(el.statHomeYellow?.value ?? 0),
              red_cards: Number(el.statHomeRed?.value ?? 0),
            },
            away: {
              possession: Number(el.statAwayPossession?.value ?? 50),
              shots: Number(el.statAwayShots?.value ?? 0),
              shots_on_target: Number(el.statAwayShotsOnTarget?.value ?? 0),
              corners: Number(el.statAwayCorners?.value ?? 0),
              yellow_cards: Number(el.statAwayYellow?.value ?? 0),
              red_cards: Number(el.statAwayRed?.value ?? 0),
            },
          });
          statsFormDirty = false;
          latestState = snap;
          renderLiveState(snap);
          if (el.adminStatsStatus) {
            el.adminStatsStatus.textContent = "✓ Zapisano statystyki meczu";
          }
        } catch (err) {
          console.error(err);
        } finally {
          el.btnSaveMatchStats.disabled = false;
        }
      });
    }

    if (el.btnAddKeyMoment) {
      el.btnAddKeyMoment.addEventListener("click", async () => {
        const title = el.kmTitle ? el.kmTitle.value.trim() : "";
        if (!title) {
          if (el.kmTitle) el.kmTitle.focus();
          return;
        }
        el.btnAddKeyMoment.disabled = true;
        try {
          const snap = await apiPost("/api/match/moments", {
            type: el.kmType ? el.kmType.value : "tactical",
            team: el.kmTeam ? el.kmTeam.value : "home",
            title,
            description: el.kmDesc ? el.kmDesc.value.trim() : "",
          });
          if (el.kmTitle) el.kmTitle.value = "";
          if (el.kmDesc) el.kmDesc.value = "";
          latestState = snap;
          renderLiveState(snap);
          if (el.adminStatsStatus) {
            el.adminStatsStatus.textContent = `✓ Dodano moment na oś powtórek (${snap.key_moments?.length || 0})`;
          }
        } catch (err) {
          console.error(err);
        } finally {
          el.btnAddKeyMoment.disabled = false;
        }
      });
    }

    document.querySelectorAll("[data-moment]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const snap = await apiPost("/api/demo/moment", { moment_id: btn.dataset.moment });
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        }
      });
    });

    if (el.surgeBtn) {
      el.surgeBtn.addEventListener("click", async () => {
        el.surgeBtn.disabled = true;
        const orig = el.surgeBtn.textContent;
        el.surgeBtn.textContent = "Napływ tłumu…";
        try {
          const snap = await apiPost("/api/demo/surge", { count: 200 });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        } finally {
          el.surgeBtn.disabled = false;
          el.surgeBtn.textContent = orig;
        }
      });
    }

    if (el.resetBtn) {
      el.resetBtn.addEventListener("click", async () => {
        try {
          const snap = await apiPost("/api/demo/reset", { reseed: true });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        }
      });
    }

    if (el.btnModeDemo) {
      el.btnModeDemo.addEventListener("click", async () => {
        if (latestState && latestState.match_mode === "DEMO") return;
        try {
          const snap = await apiPost("/api/match/mode", {
            mode: "DEMO",
            clock_state: "PAUSED",
          });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        }
      });
    }

    if (el.btnModeLive && el.liveSetupModal) {
      el.btnModeLive.addEventListener("click", () => {
        if (latestState && latestState.match_mode === "LIVE_MATCH") return;
        el.liveSetupModal.classList.add("open");
      });
    }

    document.querySelectorAll("[data-live-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const [m, s] = btn.dataset.livePreset.split(":");
        if (el.optInitialMin) el.optInitialMin.value = m;
        if (el.optInitialSec) el.optInitialSec.value = s;
      });
    });

    if (el.btnCancelLiveSetup && el.liveSetupModal) {
      el.btnCancelLiveSetup.addEventListener("click", () => {
        el.liveSetupModal.classList.remove("open");
      });
    }

    if (el.btnConfirmLiveSetup && el.liveSetupModal) {
      el.btnConfirmLiveSetup.addEventListener("click", async () => {
        const mins = Math.max(0, Number(el.optInitialMin ? el.optInitialMin.value : 0) || 0);
        const secs = Math.max(0, Math.min(59, Number(el.optInitialSec ? el.optInitialSec.value : 0) || 0));
        const resetCounters = el.optResetCounters ? el.optResetCounters.checked : true;
        const resetScore = el.optResetScore ? el.optResetScore.checked : true;
        const clockState = el.optInitialState ? el.optInitialState.value : "RUNNING";
        const modalHome = el.liveSetupHomeTeam ? el.liveSetupHomeTeam.value : "";
        const modalAway = el.liveSetupAwayTeam ? el.liveSetupAwayTeam.value : "";
        if (modalHome && modalAway && modalHome === modalAway) {
          alert("Wybierz dwie różne drużyny (gospodarze i goście).");
          return;
        }
        el.btnConfirmLiveSetup.disabled = true;
        try {
          const payload = {
            mode: "LIVE_MATCH",
            reset_counters: resetCounters,
            reset_score: resetScore,
            initial_seconds: mins * 60 + secs,
            clock_state: clockState,
          };
          if (modalHome && modalAway) {
            payload.home_team = modalHome;
            payload.away_team = modalAway;
          }
          const snap = await apiPost("/api/match/mode", payload);
          latestState = snap;
          renderLiveState(snap);
          el.liveSetupModal.classList.remove("open");
        } catch (err) {
          console.error(err);
        } finally {
          el.btnConfirmLiveSetup.disabled = false;
        }
      });
    }

    if (el.btnDemoSetTime) {
      el.btnDemoSetTime.addEventListener("click", async () => {
        const mins = Math.max(0, Number(el.demoClockMin ? el.demoClockMin.value : 0) || 0);
        const secs = Math.max(0, Math.min(59, Number(el.demoClockSec ? el.demoClockSec.value : 0) || 0));
        const combo = el.demoClockState ? el.demoClockState.value : "PAUSED|1";
        const [cState, cHalf] = combo.split("|");
        try {
          const snap = await apiPost("/api/match/clock", {
            seconds: mins * 60 + secs,
            clock_state: cState,
            half: Number(cHalf || 1),
          });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        }
      });
    }

    async function sendClockAction(action) {
      try {
        const snap = await apiPost("/api/match/clock", { action });
        latestState = snap;
        renderLiveState(snap);
      } catch (err) {
        console.error(err);
      }
    }

    if (el.btnClockStart) el.btnClockStart.addEventListener("click", () => sendClockAction("start"));
    if (el.btnClockPause) el.btnClockPause.addEventListener("click", () => sendClockAction("pause"));
    if (el.btnClockHalftime) el.btnClockHalftime.addEventListener("click", () => sendClockAction("halftime"));
    if (el.btnClockSecondHalf) el.btnClockSecondHalf.addEventListener("click", () => sendClockAction("second_half"));
    if (el.btnClockFinish) el.btnClockFinish.addEventListener("click", () => sendClockAction("finish"));

    if (el.btnLiveClearCounters) {
      el.btnLiveClearCounters.addEventListener("click", async () => {
        try {
          const snap = await apiPost("/api/demo/reset", { reseed: false });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        }
      });
    }

    if (el.refreshAiBtn) {
      el.refreshAiBtn.addEventListener("click", async () => {
        el.refreshAiBtn.disabled = true;
        try {
          const snap = await apiPost("/api/ai/commentary", {});
          renderLiveState(snap);
        } finally {
          el.refreshAiBtn.disabled = false;
        }
      });
    }

    document.querySelectorAll("[data-chart-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        chartMode = btn.dataset.chartMode;
        document.querySelectorAll("[data-chart-mode]").forEach((b) =>
          b.classList.toggle("active", b === btn)
        );
        if (latestState) drawLiveChart(latestState);
      });
    });

    if (el.qrApplyBtn && el.qrBaseInput) {
      el.qrApplyBtn.addEventListener("click", () => {
        customQrBase = el.qrBaseInput.value.trim() || window.location.origin;
        updateQrImages(customQrBase);
      });
    }

    function resolveSelectedTeams() {
      const homeSel = el.adminHomeSelect ? el.adminHomeSelect.value : "";
      const awaySel = el.adminAwaySelect ? el.adminAwaySelect.value : "";
      const homeTeam =
        homeSel === "__custom__"
          ? (el.adminHomeCustom ? el.adminHomeCustom.value.trim() : "")
          : homeSel;
      const awayTeam =
        awaySel === "__custom__"
          ? (el.adminAwayCustom ? el.adminAwayCustom.value.trim() : "")
          : awaySel;
      return { homeTeam, awayTeam };
    }

    async function applyMatchTeams(homeTeam, awayTeam) {
      if (!homeTeam || !awayTeam) {
        alert("Podaj nazwy obu drużyn.");
        return;
      }
      if (homeTeam === awayTeam) {
        alert("Wybierz dwie różne drużyny (gospodarze i goście).");
        return;
      }
      const resetAll = el.chkResetOnTeamChange ? el.chkResetOnTeamChange.checked : false;
      if (el.btnApplyTeams) el.btnApplyTeams.disabled = true;
      try {
        const snap = await apiPost("/api/match/teams", {
          home_team: homeTeam,
          away_team: awayTeam,
          reset_score: resetAll,
          reset_counters: resetAll,
        });
        latestState = snap;
        renderLiveState(snap);
      } catch (err) {
        console.error(err);
      } finally {
        if (el.btnApplyTeams) el.btnApplyTeams.disabled = false;
      }
    }

    if (el.adminHomeSelect) {
      el.adminHomeSelect.addEventListener("change", () => {
        if (el.adminHomeCustom) {
          el.adminHomeCustom.hidden = el.adminHomeSelect.value !== "__custom__";
          if (!el.adminHomeCustom.hidden) el.adminHomeCustom.focus();
        }
      });
    }

    if (el.adminAwaySelect) {
      el.adminAwaySelect.addEventListener("change", () => {
        if (el.adminAwayCustom) {
          el.adminAwayCustom.hidden = el.adminAwaySelect.value !== "__custom__";
          if (!el.adminAwayCustom.hidden) el.adminAwayCustom.focus();
        }
      });
    }

    document.querySelectorAll("[data-preset-home]").forEach((btn) => {
      btn.addEventListener("click", () => {
        applyMatchTeams(btn.dataset.presetHome, btn.dataset.presetAway);
      });
    });

    if (el.btnApplyTeams) {
      el.btnApplyTeams.addEventListener("click", () => {
        const { homeTeam, awayTeam } = resolveSelectedTeams();
        applyMatchTeams(homeTeam, awayTeam);
      });
    }

    document.querySelectorAll("[data-scenario]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const scenarioId = btn.dataset.scenario;
        if (!scenarioId) return;
        btn.disabled = true;
        try {
          const snap = await apiPost("/api/match/scenario", {
            scenario_id: scenarioId,
            reset_votes: true,
          });
          buttonsFormDirty = false;
          latestState = snap;
          renderLiveState(snap);
          if (el.adminAttitudeStatus) {
            const opts = (snap.moment?.options || []).map((o) => o.short).join(" / ");
            el.adminAttitudeStatus.textContent = `✓ Aktywny scenariusz: ${opts}`;
          }
        } catch (err) {
          console.error(err);
        } finally {
          btn.disabled = false;
        }
      });
    });

    async function saveCustomButtonsNow() {
      const payload = {
        title: el.btnCfgQuestion ? el.btnCfgQuestion.value : "",
        title_en: el.btnCfgQuestionEn ? el.btnCfgQuestionEn.value : "",
        option_a_title: el.btnCfgOptA ? el.btnCfgOptA.value : "",
        option_a_en: el.btnCfgOptAEn ? el.btnCfgOptAEn.value : "",
        option_b_title: el.btnCfgOptB ? el.btnCfgOptB.value : "",
        option_b_en: el.btnCfgOptBEn ? el.btnCfgOptBEn.value : "",
        option_c_title: el.btnCfgOptC ? el.btnCfgOptC.value : "",
        option_c_en: el.btnCfgOptCEn ? el.btnCfgOptCEn.value : "",
      };
      if (el.btnSaveButtons) el.btnSaveButtons.disabled = true;
      try {
        if (ws && ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: "set_buttons", ...payload }));
          } catch (_) {}
        }
        const snap = await apiPost("/api/match/buttons", payload);
        buttonsFormDirty = false;
        latestState = snap;
        renderLiveState(snap);
        if (el.adminAttitudeStatus) {
          const opts = (snap.moment?.options || []).map((o) => o.short).join(" / ");
          el.adminAttitudeStatus.textContent = `✓ Zastosowano przyciski: ${opts}`;
        }
      } catch (err) {
        console.error(err);
      } finally {
        if (el.btnSaveButtons) el.btnSaveButtons.disabled = false;
      }
    }

    [
      el.btnCfgQuestion,
      el.btnCfgQuestionEn,
      el.btnCfgOptA,
      el.btnCfgOptAEn,
      el.btnCfgOptB,
      el.btnCfgOptBEn,
      el.btnCfgOptC,
      el.btnCfgOptCEn,
    ].forEach((inp) => {
      if (!inp) return;
      inp.addEventListener("input", () => {
        buttonsFormDirty = true;
      });
      inp.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          saveCustomButtonsNow();
        }
      });
    });

    if (el.btnSaveButtons) {
      el.btnSaveButtons.addEventListener("click", saveCustomButtonsNow);
    }

    if (el.btnResetButtons) {
      el.btnResetButtons.addEventListener("click", async () => {
        el.btnResetButtons.disabled = true;
        try {
          const snap = await apiPost("/api/match/buttons", { reset: true });
          buttonsFormDirty = false;
          latestState = snap;
          renderLiveState(snap);
          if (el.adminAttitudeStatus) {
            el.adminAttitudeStatus.textContent = `✓ Przywrócono domyślne: ${snap.moment.option_a.short} / ${snap.moment.option_b.short}`;
          }
        } catch (err) {
          console.error(err);
        } finally {
          el.btnResetButtons.disabled = false;
        }
      });
    }

    if (el.btnResetAttitude) {
      el.btnResetAttitude.addEventListener("click", async () => {
        el.btnResetAttitude.disabled = true;
        try {
          const clearSubs = el.chkResetAttitudeClearSubs ? el.chkResetAttitudeClearSubs.checked : false;
          const snap = await apiPost("/api/match/attitude/reset", {
            clear_substitutions: clearSubs,
          });
          latestState = snap;
          renderLiveState(snap);
          if (el.adminAttitudeStatus) {
            el.adminAttitudeStatus.textContent = `✓ Zresetowano nastawienie (${snap.total_votes} sygnałów)`;
          }
        } catch (err) {
          console.error(err);
        } finally {
          el.btnResetAttitude.disabled = false;
        }
      });
    }

    if (el.rosterEditSide) {
      el.rosterEditSide.addEventListener("change", () => {
        if (latestState) renderLiveState(latestState);
      });
    }

    if (el.btnSaveRosters) {
      el.btnSaveRosters.addEventListener("click", async () => {
        const side = el.rosterEditSide ? el.rosterEditSide.value : "home";
        const startingVal = el.rosterStartingInput ? el.rosterStartingInput.value : "";
        const benchVal = el.rosterBenchInput ? el.rosterBenchInput.value : "";
        const payload =
          side === "away"
            ? { away_starting: startingVal, away_bench: benchVal }
            : { home_starting: startingVal, home_bench: benchVal };
        el.btnSaveRosters.disabled = true;
        try {
          const snap = await apiPost("/api/match/rosters", payload);
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          alert(err.message || "Nie udało się zapisać składu");
        } finally {
          el.btnSaveRosters.disabled = false;
        }
      });
    }

    if (el.btnConfirmPitchSub) {
      el.btnConfirmPitchSub.addEventListener("click", async () => {
        const side = el.rosterEditSide ? el.rosterEditSide.value : "home";
        const outVal = el.subConfirmOut ? el.subConfirmOut.value : "";
        const inVal = el.subConfirmIn ? el.subConfirmIn.value : "";
        if (!outVal || !inVal) return;
        el.btnConfirmPitchSub.disabled = true;
        try {
          const snap = await apiPost("/api/match/substitution/confirm", {
            side,
            player_out: outVal,
            player_in: inVal,
          });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          alert(err.message || "Nie udało się zatwierdzić zmiany");
        } finally {
          el.btnConfirmPitchSub.disabled = false;
        }
      });
    }

    // === SEKCJA TESTOWA / PANEL ADMINA (DEMO): WYNIK RĘCZNY ===
    if (el.adminApplyMatchBtn) {
      el.adminApplyMatchBtn.addEventListener("click", async () => {
        const { homeTeam, awayTeam } = resolveSelectedTeams();
        const homeScore = Number(el.adminHomeScore ? el.adminHomeScore.value : 0);
        const awayScore = Number(el.adminAwayScore ? el.adminAwayScore.value : 0);
        if (!homeTeam || !awayTeam || homeTeam === awayTeam) {
          alert("Wybierz dwie różne drużyny (gospodarze i goście).");
          return;
        }
        el.adminApplyMatchBtn.disabled = true;
        try {
          // Format identyczny z zewnętrznym źródłem danych meczowych
          const snap = await apiPost("/api/admin/match", {
            home_team: homeTeam,
            away_team: awayTeam,
            home_score: homeScore,
            away_score: awayScore,
          });
          latestState = snap;
          renderLiveState(snap);
        } catch (err) {
          console.error(err);
        } finally {
          el.adminApplyMatchBtn.disabled = false;
        }
      });
    }

    if (el.openAiModalBtn && el.aiModal) {
      el.openAiModalBtn.addEventListener("click", () => el.aiModal.classList.add("open"));
    }
    if (el.closeAiModalBtn && el.aiModal) {
      el.closeAiModalBtn.addEventListener("click", () => el.aiModal.classList.remove("open"));
    }
    if (el.saveAiConfigBtn && el.aiModal) {
      el.saveAiConfigBtn.addEventListener("click", async () => {
        const provider = document.getElementById("aiProvider").value;
        const apiKey = document.getElementById("aiApiKey").value;
        const model = document.getElementById("aiModel").value;
        const baseUrl = document.getElementById("aiBaseUrl").value;
        try {
          const snap = await apiPost("/api/ai/config", {
            provider,
            api_key: apiKey,
            model,
            base_url: baseUrl,
          });
          renderLiveState(snap);
          el.aiModal.classList.remove("open");
        } catch (err) {
          console.error(err);
        }
      });
    }

    window.addEventListener("resize", () => {
      if (latestState) drawLiveChart(latestState);
    });

    onLangChangeCallback = () => {
      applyStaticDataI18n(currentUiLang);
      if (latestState) renderLiveState(latestState);
    };
    applyStaticDataI18n(currentUiLang);
    updateQrImages(window.location.origin);
    connectRealtime(renderLiveState);
  }

  /* =========================================================
     PORTAL (/)
     ========================================================= */
  function initPortalPage() {
    function renderPortalState(snap) {
      const lang = manualUiLang || currentUiLang || "pl";
      const isEn = lang !== "pl";
      const dict = I18N[lang] || I18N.pl;
      applyStaticDataI18n(lang);
      syncLangSwitcherUI(lang);
      if (!snap) return;
      renderTopbarStatus(snap, lang);
      if (ws && ws.readyState === WebSocket.OPEN) {
        setConnBadge(dict.connLiveWs);
      } else if (eventSource && eventSource.readyState === EventSource.OPEN) {
        setConnBadge(dict.connLiveSse);
      }
      const elVotes = document.getElementById("portalVotes");
      const elMinute = document.getElementById("portalMinute");
      const elScoreboard = document.getElementById("portalScoreboard");
      if (elVotes) {
        elVotes.textContent = isEn
          ? `${snap.total_votes} live signals`
          : `${snap.total_votes} sygnałów na żywo`;
      }
      if (elMinute && snap.moment) {
        const m = snap.moment;
        const mKey = snap.match_mode === "LIVE_MATCH" ? "live" : m.id;
        const trEn = isEn ? (MOMENT_I18N.en[mKey] || MOMENT_I18N.en["28"]) : null;
        const mTitle = m.customized
          ? (isEn && m.title_en ? m.title_en : m.title)
          : (trEn ? trEn.title : m.title);
        elMinute.textContent = `${formatHeroMinute(snap)} • ${mTitle}`;
      }
      if (elScoreboard && snap.match_info) elScoreboard.textContent = snap.match_info.headline;
    }

    onLangChangeCallback = () => {
      renderPortalState(latestState);
    };
    applyStaticDataI18n(currentUiLang);
    connectRealtime(renderPortalState);
  }

  initLangSwitcher();
  if (PAGE === "stadion") initFanPage("stadion");
  else if (PAGE === "kanapa") initFanPage("kanapa");
  else if (PAGE === "live") initLivePage();
  else initPortalPage();
})();
