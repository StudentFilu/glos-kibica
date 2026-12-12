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

  let currentUiLang = "pl";

  const I18N = {
    pl: {
      roleStadion: "STADION",
      roleKanapa: "KANAPA",
      connLiveWs: "NA ŻYWO • WS",
      connLiveSse: "NA ŻYWO • SSE",
      connReconnecting: "PONOWNE ŁĄCZENIE…",
      modeDemo: "TRYB DEMO",
      modeLive: "LIVE MATCH",
      channelStadion: "STADION • SYGNAŁ NA BOISKO",
      channelKanapa: "KANAPA • SYGNAŁ DO SZTABU",
      mainTitle: "Powiedz trenerowi i zespołowi",
      step1: "KROK 1 • Komu kibicujesz?",
      step1Tag: "Wybierz drużynę",
      step1TagDone: "Zmień w dowolnej chwili",
      teamPrompt: "Najpierw wskaż drużynę, której kibicujesz, aby odblokować sygnały dla zespołu i wybór zmian.",
      selectedHint: (teamLabel) => `✓ Wybrano: ${teamLabel} — kliknij drugą drużynę powyżej, aby zmienić.`,
      step2Stadion: "KROK 2 • Wyślij 1 z 2 impulsów do zespołu",
      step2Kanapa: "KROK 2 • Twój impuls sprzed ekranu dla drużyny",
      tagStadion: "Trybuny na żywo",
      tagKanapa: "Głos Kanapy",
      subTitle: "Kto schodzi / Kto wchodzi z ławki?",
      subTag: "Zmiana",
      subStepA: "Kto ma zejść z boiska (wyjściowa 11 — opcjonalnie):",
      subStepB: () => "Kto ma wejść z ławki rezerwowych (opcjonalnie):",
      subConfirmOut: (outLbl) => `Do zejścia: ${outLbl} (możesz też wskazać zmiennika)`,
      subConfirmIn: (inLbl) => `Na wejście z ławki: ${inLbl} (możesz też wskazać, kto schodzi)`,
      subConfirm: (outLbl, inLbl) => `Propozycja zmiany: ${outLbl} → ${inLbl}`,
      sectorTitle: "Twój sektor na stadionie",
      placeTitle: "Skąd wysyłasz sygnał?",
      placeDom: "🏠 W domu (Kanapa)",
      placeBar: "🍻 Bar / Strefa Kibica",
      cityTitle: "Miasto",
      tvDelay: "Opóźnienie transmisji TV / streamu",
      tvDelayStep0: "KROK 0 • Opóźnienie transmisji TV / streamu",
      tvGateBadge: "KALIBRACJA TV",
      tvGateTitle: "Kalibracja czasu gry z telewizora",
      tvGateSubtitle: "Dopasuj opóźnienie transmisji TV, aby uniknąć spoilerów wyniku przed wejściem na mecz.",
      tvGateHint: "Aby nie zdradzić aktualnego wyniku ze stadionu, najpierw ustaw opóźnienie swojego ekranu TV lub wpisz czas z transmisji.",
      tvConfirmBtn: "Zatwierdź opóźnienie i przejdź do wyboru drużyny →",
      tvOpenCalibration: "⚙ Zmień opóźnienie TV",
      tvSummaryText: (sec) => `📺 Bufor opóźnienia TV: ${sec} s (bez spoilerów)`,
      tvClockSync: "Dopasuj do zegara na ekranie TV",
      tvClockHint: "Wpisz minutę i sekundę widoczną na Twoim telewizorze — automatycznie wyliczymy opóźnienie względem stadionu.",
      tvSyncBtn: "Dopasuj do TV",
      tvBufferBadge: (sec) => `Bufor: ${sec} s (bez spoilerów)`,
      tvSyncedMsg: (tvStr, sec) => `Dopasowano do TV (${tvStr}) → bufor opóźnienia: ${sec} s`,
      bpmTitleStadion: "Opaska sportowa (opcjonalnie)",
      bpmTitleKanapa: "Symulacja tętna (opcjonalnie)",
      bpmToggleStadion: "Przekaż tętno kibica na telebim",
      bpmToggleKanapa: "Przekaż puls BPM przed ekranem",
      autoSim: "Auto-symulacja żywego pulsu",
      bpmLow: "Spokój",
      bpmMid: "Napięcie",
      bpmHigh: "Ekstaza",
      previewTitle: "Sygnał dla zespołu teraz",
      previewTag: "Strefa Napięcia",
      trybunySay: "Trybuny mówią",
      kanapaSay: "Kanapa mówi",
      voteSent: (signalName) => `Sygnał „${signalName}” dotarł do zespołu i sztabu!`,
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
      step1: "STEG 1 • Vilket lag hejar du på?",
      step1Tag: "Välj lag",
      step1TagDone: "Byt när som helst",
      teamPrompt: "Välj först vilket lag du stöttar för att låsa upp lagsignaler och spelarbyten.",
      selectedHint: (teamLabel) => `✓ Valt lag: ${teamLabel} — tryck ovan för att byta lag när som helst.`,
      step2Stadion: "STEG 2 • Skicka 1 av 2 impulser till laget",
      step2Kanapa: "STEG 2 • Din impuls från soffan till laget",
      tagStadion: "Läktaren live",
      tagKanapa: "Soffans röst",
      subTitle: "Vem går ut / Vem kommer in från bänken?",
      subTag: "Byte",
      subStepA: "Vem bör bytas ut (startelvan — valfritt):",
      subStepB: () => "Vem bör komma in från bänken (valfritt):",
      subConfirmOut: (outLbl) => `Ut: ${outLbl} (valfritt: välj inhoppare)`,
      subConfirmIn: (inLbl) => `In från bänken: ${inLbl} (valfritt: välj vem som går ut)`,
      subConfirm: (outLbl, inLbl) => `Föreslaget byte: ${outLbl} → ${inLbl}`,
      sectorTitle: "Din sektion på arenan",
      placeTitle: "Varifrån skickar du signalen?",
      placeDom: "🏠 Hemma (Soffa)",
      placeBar: "🍻 Bar / Fanzon",
      cityTitle: "Stad",
      tvDelay: "TV- / streamfördröjning",
      tvDelayStep0: "STEG 0 • TV- / streamfördröjning",
      tvGateBadge: "TV-KALIBRERING",
      tvGateTitle: "Kalibrera matchklockan mot din TV",
      tvGateSubtitle: "Ställ in din TV-fördröjning först så att resultatet inte spoilar matchen.",
      tvGateHint: "Ange tiden på din TV-skärm eller välj fördröjning innan du ser aktuell ställning och lagval.",
      tvConfirmBtn: "Bekräfta fördröjning och välj lag →",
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
      step1: "SCHRITT 1 • Welches Team unterstützt du?",
      step1Tag: "Team wählen",
      step1TagDone: "Jederzeit wechseln",
      teamPrompt: "Wähle zuerst dein Team, um Signale fürs Team und Wechsel-Tipps freizuschalten.",
      selectedHint: (teamLabel) => `✓ Gewählt: ${teamLabel} — oben klicken zum Wechseln.`,
      step2Stadion: "SCHRITT 2 • Sende 1 von 2 Impulsen ans Team",
      step2Kanapa: "SCHRITT 2 • Dein Impuls vom Sofa ans Team",
      tagStadion: "Tribüne live",
      tagKanapa: "Couch-Stimme",
      subTitle: "Wer geht raus / Wer kommt von der Bank?",
      subTag: "Wechsel",
      subStepA: "Wer soll vom Platz (Startelf — optional):",
      subStepB: () => "Wer soll von der Bank kommen (optional):",
      subConfirmOut: (outLbl) => `Raus: ${outLbl} (optional: Einwechselspieler wählen)`,
      subConfirmIn: (inLbl) => `Rein von der Bank: ${inLbl} (optional: Auswechselspieler wählen)`,
      subConfirm: (outLbl, inLbl) => `Wechselvorschlag: ${outLbl} → ${inLbl}`,
      sectorTitle: "Dein Sektor im Stadion",
      placeTitle: "Von wo sendest du?",
      placeDom: "🏠 Zuhause (Sofa)",
      placeBar: "🍻 Bar / Fanzone",
      cityTitle: "Stadt",
      tvDelay: "TV- / Stream-Verzögerung",
      tvDelayStep0: "SCHRITT 0 • TV- / Stream-Verzögerung",
      tvGateBadge: "TV-KALIBRIERUNG",
      tvGateTitle: "Spielzeit mit dem Fernseher abgleichen",
      tvGateSubtitle: "Stelle zuerst deine TV-Verzögerung ein, damit keine Tor-Spoiler erscheinen.",
      tvGateHint: "Wähle deine TV-Verzögerung oder gib die TV-Uhr ein, bevor du Spielstand und Teamauswahl siehst.",
      tvConfirmBtn: "Verzögerung bestätigen & Team wählen →",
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
      step1: "PASO 1 • ¿A qué equipo apoyas?",
      step1Tag: "Elige equipo",
      step1TagDone: "Cambiar cuando quieras",
      teamPrompt: "Elige primero a qué equipo apoyas para desbloquear las señales y los cambios.",
      selectedHint: (teamLabel) => `✓ Seleccionado: ${teamLabel} — pulsa arriba para cambiar.`,
      step2Stadion: "PASO 2 • Envía 1 de 2 impulsos al equipo",
      step2Kanapa: "PASO 2 • Tu impulso desde el sofá para el equipo",
      tagStadion: "Grada en vivo",
      tagKanapa: "Voz del Sofá",
      subTitle: "¿Quién sale / Quién entra del banquillo?",
      subTag: "Cambio",
      subStepA: "¿Quién debe salir (once inicial — opcional):",
      subStepB: () => "¿Quién debe entrar del banquillo (opcional):",
      subConfirmOut: (outLbl) => `Sale: ${outLbl} (opcional: elige suplente)`,
      subConfirmIn: (inLbl) => `Entra del banquillo: ${inLbl} (opcional: elige quién sale)`,
      subConfirm: (outLbl, inLbl) => `Cambio propuesto: ${outLbl} → ${inLbl}`,
      sectorTitle: "Tu sector en el estadio",
      placeTitle: "¿Desde dónde envías?",
      placeDom: "🏠 En casa (Sofá)",
      placeBar: "🍻 Bar / Zona Fan",
      cityTitle: "Ciudad",
      tvDelay: "Retraso de TV / stream",
      tvDelayStep0: "PASO 0 • Retraso de TV / stream",
      tvGateBadge: "CALIBRACIÓN TV",
      tvGateTitle: "Sincroniza el reloj con tu televisor",
      tvGateSubtitle: "Ajusta el retraso de tu TV antes de ver el marcador para evitar spoilers.",
      tvGateHint: "Indica el tiempo de tu pantalla o tu retraso antes de mostrar el resultado y la elección de equipo.",
      tvConfirmBtn: "Confirmar retraso y elegir equipo →",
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
      connLiveWs: "LIVE • WS",
      connLiveSse: "LIVE • SSE",
      connReconnecting: "RECONNECTING…",
      modeDemo: "DEMO MODE",
      modeLive: "LIVE MATCH",
      channelStadion: "STADIUM • PITCH SIGNAL",
      channelKanapa: "COUCH • COACH SIGNAL",
      mainTitle: "Tell the coach and the team",
      step1: "STEP 1 • Which team do you support?",
      step1Tag: "Choose team",
      step1TagDone: "Switch anytime",
      teamPrompt: "First choose the team you support to unlock team signals and substitution picks.",
      selectedHint: (teamLabel) => `✓ Selected: ${teamLabel} — tap above to switch anytime.`,
      step2Stadion: "STEP 2 • Send 1 of 2 impulses to the team",
      step2Kanapa: "STEP 2 • Your couch impulse for the team",
      tagStadion: "Stands live",
      tagKanapa: "Couch Voice",
      subTitle: "Who comes off / Who comes on from bench?",
      subTag: "Sub",
      subStepA: "Who should come off (Starting XI — optional):",
      subStepB: () => "Who should come on from bench (optional):",
      subConfirmOut: (outLbl) => `Off: ${outLbl} (optional: also pick bench sub)`,
      subConfirmIn: (inLbl) => `On from bench: ${inLbl} (optional: also pick who comes off)`,
      subConfirm: (outLbl, inLbl) => `Suggested change: ${outLbl} → ${inLbl}`,
      sectorTitle: "Your stadium sector",
      placeTitle: "Where are you watching from?",
      placeDom: "🏠 At home (Couch)",
      placeBar: "🍻 Bar / Fan Zone",
      cityTitle: "City",
      tvDelay: "TV / stream delay",
      tvDelayStep0: "STEP 0 • TV / stream delay",
      tvGateBadge: "TV CALIBRATION",
      tvGateTitle: "Sync match clock with your TV",
      tvGateSubtitle: "Set your TV delay first so live goals do not spoil your broadcast.",
      tvGateHint: "Enter your TV screen clock or pick a delay before seeing the current score and team selection.",
      tvConfirmBtn: "Confirm delay & choose team →",
      tvOpenCalibration: "⚙ Change TV delay",
      tvSummaryText: (sec) => `📺 TV buffer: ${sec} s (spoiler-free)`,
      tvClockSync: "Match your TV screen clock",
      tvClockHint: "Enter the minute and second shown on your TV to calculate your delay automatically.",
      tvSyncBtn: "Sync to TV",
      tvBufferBadge: (sec) => `Buffer: ${sec} s (spoiler-free)`,
      tvSyncedMsg: (tvStr, sec) => `Synced to TV (${tvStr}) → buffer delay: ${sec} s`,
      bpmTitleStadion: "Sports band (optional)",
      bpmTitleKanapa: "Pulse simulation (optional)",
      bpmToggleStadion: "Share fan heart rate to screen",
      bpmToggleKanapa: "Share BPM pulse from couch",
      autoSim: "Auto-simulate live pulse",
      bpmLow: "Calm",
      bpmMid: "Tension",
      bpmHigh: "Peak",
      previewTitle: "Team signal right now",
      previewTag: "Tension Zone",
      trybunySay: "Stands say",
      kanapaSay: "Couch says",
      voteSent: (signalName) => `Signal “${signalName}” delivered to coach and team!`,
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
        subtitle: "Foul just outside the box — what signal should we send to the taker and coaching staff?",
        optATitle: "ALL OUT ATTACK",
        optADesc: "Impulse for the taker: full risk, go forward for goal!",
        optBTitle: "PARK THE BUS",
        optBDesc: "Impulse for the team: zero risk, lock down defense",
      },
      "45": {
        title: "Halftime — dressing room talk",
        subtitle: "At the break: what should the coach and team hear before the second half?",
        optATitle: "ALL OUT ATTACK",
        optADesc: "Signal to staff: high press from minute 46 and attack!",
        optBTitle: "PARK THE BUS",
        optBDesc: "Signal to team: compact defense and protect the lead",
      },
      "84": {
        title: "Final stretch — 6 minutes left!",
        subtitle: "Closing minutes: tell the team whether to push for the win or protect the score.",
        optATitle: "ALL OUT ATTACK",
        optADesc: "Call to the pitch: full attack for all three points!",
        optBTitle: "PARK THE BUS",
        optBDesc: "Signal to team: park the bus, zero risk, protect the result",
      },
      live: {
        title: "Live match — send your signal to the team",
        optATitle: "ALL OUT ATTACK",
        optADesc: "High pressing and full offensive pressure forward",
        optBTitle: "PARK THE BUS",
        optBDesc: "Park the bus, lock down spaces and defend tight",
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
    let selectedSector = "Sektor D (Kocioł)";
    let selectedPlace = "dom";
    let selectedCity = "Warszawa";
    let selectedSupport = null; // null until user picks team in Step 1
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
    let tvClockInputsTouched = false;
    let rtCtrl = null;
    let bpmEnabled = true;
    let currentBpm = channel === "stadion" ? 124 : 92;
    let autoSimulate = false;
    let pulseTimer = null;

    const tvCalibrationCard = document.getElementById("tvCalibrationCard");
    const tvDelaySummaryBar = document.getElementById("tvDelaySummaryBar");
    const tvDelaySummaryText = document.getElementById("tvDelaySummaryText");
    const tvGateTeamsLabel = document.getElementById("tvGateTeamsLabel");
    const tvGateClockLabel = document.getElementById("tvGateClockLabel");
    const btnOpenTvCalibration = document.getElementById("btnOpenTvCalibration");
    const btnConfirmTvDelay = document.getElementById("btnConfirmTvDelay");
    const teamStepCard = document.getElementById("teamStepCard");
    const fanStep2Content = document.getElementById("fanStep2Content");
    const teamSelectedHint = document.getElementById("teamSelectedHint");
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

    const minuteEl = document.getElementById("momentMinute");
    const titleEl = document.getElementById("momentTitle");
    const subEl = document.getElementById("momentSubtitle");
    const optATitle = document.getElementById("optATitle");
    const optADesc = document.getElementById("optADesc");
    const optAPct = document.getElementById("optAPct");
    const optBTitle = document.getElementById("optBTitle");
    const optBDesc = document.getElementById("optBDesc");
    const optBPct = document.getElementById("optBPct");
    const btnA = document.getElementById("btnOptA");
    const btnB = document.getElementById("btnOptB");
    const statusBanner = document.getElementById("voteConfirm");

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

    function updateSupportButtonsUI() {
      if (btnSupportHome) {
        btnSupportHome.classList.toggle("active-home", selectedSupport === "home");
      }
      if (btnSupportAway) {
        btnSupportAway.classList.toggle("active-away", selectedSupport === "away");
      }
      if (channel === "kanapa") {
        if (tvCalibrationCard) tvCalibrationCard.hidden = !tvCalibrationOpen;
        if (tvDelaySummaryBar) tvDelaySummaryBar.hidden = !tvCalibrated || tvCalibrationOpen;
        if (teamStepCard) teamStepCard.hidden = !tvCalibrated;
        if (fanScoreboard) fanScoreboard.hidden = false;
        if (fanStep2Content) fanStep2Content.hidden = !tvCalibrated || !selectedSupport;
      } else {
        if (fanStep2Content) fanStep2Content.hidden = !selectedSupport;
      }
      if (teamSelectedHint) {
        teamSelectedHint.hidden = !tvCalibrated || !selectedSupport;
      }
    }

    function applyFanTranslations(snap, lang) {
      const dict = I18N[lang] || I18N.pl;
      document.documentElement.lang = lang;
      const setText = (id, text) => {
        const node = document.getElementById(id);
        if (node && text !== undefined) node.textContent = text;
      };

      setText(
        "fanRoleBadge",
        channel === "stadion" ? dict.roleStadion : dict.roleKanapa
      );
      setText(
        "fanChannelTag",
        channel === "stadion" ? dict.channelStadion : dict.channelKanapa
      );
      setText("fanMainTitle", dict.mainTitle);
      setText("lblStep1", dict.step1);
      setText("lblStep1Tag", selectedSupport ? dict.step1TagDone : dict.step1Tag);
      setText("lblTeamPrompt", dict.teamPrompt);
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
      setText("lblPlaceTitle", dict.placeTitle);
      setText("btnPlaceDom", dict.placeDom);
      setText("btnPlaceBar", dict.placeBar);
      setText("lblCityTitle", dict.cityTitle);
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

      if (selectedSupport && snap && snap.match_info && teamSelectedHint) {
        const mi = snap.match_info;
        const chosenLabel =
          selectedSupport === "home"
            ? `${mi.home_flag || "⚽"} ${mi.home_team}`
            : `${mi.away_flag || "⚽"} ${mi.away_team}`;
        teamSelectedHint.textContent = dict.selectedHint(chosenLabel);
      }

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
        tile.innerHTML = `<span class="player-num tabular">#${p.number}</span><span class="player-name">${p.name}</span>`;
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
          tile.innerHTML = `<span class="player-num tabular">#${p.number}</span><span class="player-name">${p.name}</span>`;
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

    async function sendSignal(choice) {
      selectedChoice = choice;
      btnA.classList.toggle("selected", choice === "A");
      btnB.classList.toggle("selected", choice === "B");
      const payload = {
        channel,
        choice,
        bpm: bpmEnabled ? currentBpm : null,
        supported_team: selectedSupport || "home",
        sub_player_out: selectedSubOut,
        sub_player_in: selectedSubIn,
        voter_id: voterId,
      };
      if (channel === "stadion") {
        payload.sector = selectedSector;
      } else {
        payload.city = selectedCity;
        payload.place = selectedPlace;
        payload.tv_delay_sec = tvDelaySec;
      }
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
        if (statusBanner) {
          const dict = I18N[currentUiLang] || I18N.pl;
          const signalName =
            currentUiLang === "pl" && viewSnap.moment
              ? (choice === "A" ? viewSnap.moment.option_a.short : viewSnap.moment.option_b.short)
              : (choice === "A" ? optATitle.textContent : optBTitle.textContent);
          statusBanner.textContent = dict.voteSent(signalName);
          statusBanner.classList.add("visible");
        }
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

    btnA.addEventListener("click", () => sendSignal("A"));
    btnB.addEventListener("click", () => sendSignal("B"));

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
        updateSupportButtonsUI();
        if (latestState) {
          renderFanState(latestState);
        }
        if (selectedChoice) sendSignal(selectedChoice);
      });
    });

    function computeTvDelayFromClock(liveSeconds, tvMin, tvSec) {
      const m = Math.max(0, Math.floor(Number(tvMin) || 0));
      const s = Math.max(0, Math.min(59, Math.floor(Number(tvSec) || 0)));
      return Math.max(0, Math.min(180, Math.round(Number(liveSeconds || 0) - (m * 60 + s))));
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
          applyTvDelay(Number(btn.dataset.tvDelay || 0), null, false);
        });
      });

      document.querySelectorAll("[data-tv-delta]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const delta = Number(btn.dataset.tvDelta || 0);
          applyTvDelay(tvDelaySec + delta, null, false);
        });
      });

      if (tvDelaySlider) {
        tvDelaySlider.addEventListener("input", () => {
          tvDelaySec = Math.max(0, Math.min(180, Number(tvDelaySlider.value || 0)));
          updateTvDelayUI();
        });
        tvDelaySlider.addEventListener("change", () => {
          applyTvDelay(Number(tvDelaySlider.value || 0), null, false);
        });
      }

      const markTvInputsTouched = () => {
        tvClockInputsTouched = true;
      };
      if (tvSyncMin) tvSyncMin.addEventListener("input", markTvInputsTouched);
      if (tvSyncSec) tvSyncSec.addEventListener("input", markTvInputsTouched);

      const handleTvClockSync = () => {
        const minVal = Math.max(0, Math.floor(Number(tvSyncMin?.value || 0)));
        const secVal = Math.max(0, Math.min(59, Math.floor(Number(tvSyncSec?.value || 0))));
        const mc = latestState && latestState.match_clock;
        const liveSeconds = Number(mc && mc.live_seconds !== undefined ? mc.live_seconds : (mc ? mc.seconds : 0));
        const computedDelay = computeTvDelayFromClock(liveSeconds, minVal, secVal);
        const tvStr = `${String(minVal).padStart(2, "0")}:${String(secVal).padStart(2, "0")}`;
        const dict = I18N[currentUiLang] || I18N.pl;
        applyTvDelay(computedDelay, dict.tvSyncedMsg(tvStr, computedDelay), true);
      };

      if (btnSyncTvClock) {
        btnSyncTvClock.addEventListener("click", handleTvClockSync);
      }
      if (btnConfirmTvDelay) {
        btnConfirmTvDelay.addEventListener("click", () => {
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
    }

    if (channel === "stadion") {
      document.querySelectorAll("[data-sector]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedSector = btn.dataset.sector;
          document.querySelectorAll("[data-sector]").forEach((b) =>
            b.classList.toggle("active", b === btn)
          );
          if (selectedChoice) sendSignal(selectedChoice);
        });
      });
    } else {
      document.querySelectorAll("[data-place]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedPlace = btn.dataset.place;
          document.querySelectorAll("[data-place]").forEach((b) =>
            b.classList.toggle("active-white", b === btn)
          );
          if (selectedChoice) sendSignal(selectedChoice);
        });
      });
      const citySelect = document.getElementById("citySelect");
      if (citySelect) {
        citySelect.addEventListener("change", () => {
          selectedCity = citySelect.value;
          if (selectedChoice) sendSignal(selectedChoice);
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

    function renderFanState(snap) {
      currentUiLang = resolveTeamLanguage(snap, selectedSupport);
      const dict = I18N[currentUiLang] || I18N.pl;
      const isGateLocked = channel === "kanapa" && !tvCalibrated;
      renderTopbarStatus(snap, currentUiLang, false);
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
          fanScoreboard.textContent = isGateLocked
            ? `${hFlag} ${mi.home_team} vs ${mi.away_team} ${aFlag}`
            : `${hFlag} ${mi.home_team} ${mi.home_score} : ${mi.away_score} ${mi.away_team} ${aFlag}`;
        }
      }
      if (tvGateClockLabel) {
        const clockText = (snap.match_clock && snap.match_clock.formatted) || formatHeroMinute(snap);
        tvGateClockLabel.textContent = `Czas gry (bufor ${tvDelaySec} s): ${clockText}`;
      }

      if (isGateLocked) {
        titleEl.textContent = dict.tvGateTitle;
        subEl.textContent = dict.tvGateSubtitle;
        return;
      }

      const m = snap.moment;
      const modeChanged = currentMatchMode && currentMatchMode !== snap.match_mode;
      const momentChanged = currentMomentId && currentMomentId !== m.id;
      if (modeChanged || momentChanged || snap.total_votes === 0) {
        selectedChoice = null;
        btnA.classList.remove("selected");
        btnB.classList.remove("selected");
        if (statusBanner) statusBanner.classList.remove("visible");
      }
      currentMomentId = m.id;
      currentMatchMode = snap.match_mode;

      minuteEl.textContent = formatHeroMinute(snap);

      const momentKey = snap.match_mode === "LIVE_MATCH" ? "live" : m.id;
      const langMoments = MOMENT_I18N[currentUiLang] || MOMENT_I18N.en;
      const trMoment = currentUiLang === "pl" ? null : (langMoments[momentKey] || langMoments["28"]);

      if (m.customized) {
        titleEl.textContent =
          currentUiLang !== "pl" && m.title_en ? m.title_en : m.title;
        subEl.textContent = m.subtitle;
        optATitle.textContent =
          currentUiLang !== "pl" && m.option_a.title_en ? m.option_a.title_en : m.option_a.title;
        optADesc.textContent = m.option_a.desc;
        optBTitle.textContent =
          currentUiLang !== "pl" && m.option_b.title_en ? m.option_b.title_en : m.option_b.title;
        optBDesc.textContent = m.option_b.desc;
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

      if (channel === "kanapa" && tvCalibrated && snap.match_clock && !tvClockInputsTouched) {
        if (tvSyncMin && document.activeElement !== tvSyncMin) {
          tvSyncMin.value = String(snap.match_clock.minute ?? 0);
        }
        if (tvSyncSec && document.activeElement !== tvSyncSec) {
          tvSyncSec.value = String(snap.match_clock.second ?? 0);
        }
      }

      renderSubstitutionList(snap, currentUiLang);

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
      stadionOptALabel: document.getElementById("stadionOptALabel"),
      stadionOptBLabel: document.getElementById("stadionOptBLabel"),
      stadionBarA: document.getElementById("stadionBarA"),
      stadionBarB: document.getElementById("stadionBarB"),
      stadionSectors: document.getElementById("stadionSectors"),

      kanapaBpm: document.getElementById("kanapaAvgBpm"),
      kanapaPlaceSplit: document.getElementById("kanapaPlaceSplit"),
      kanapaVotes: document.getElementById("kanapaVotes"),
      kanapaOptALabel: document.getElementById("kanapaOptALabel"),
      kanapaOptBLabel: document.getElementById("kanapaOptBLabel"),
      kanapaBarA: document.getElementById("kanapaBarA"),
      kanapaBarB: document.getElementById("kanapaBarB"),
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
    };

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
      renderTopbarStatus(snap);
      const isLiveMode = snap.match_mode === "LIVE_MATCH";
      const mc = snap.match_clock || {};
      const m = snap.moment;

      if (el.btnModeDemo) el.btnModeDemo.classList.toggle("active-demo", !isLiveMode);
      if (el.btnModeLive) el.btnModeLive.classList.toggle("active-live", isLiveMode);
      if (el.modeHintText) {
        el.modeHintText.textContent = isLiveMode
          ? "Prawdziwy mecz: zegar 1s na backendzie, brak sztucznego tłumu, tylko realne sygnały i feed."
          : "Tryb prezentacyjny: symulacja tłumu (+200), skoki do momentów, ręczny czas i wynik.";
      }
      if (el.demoControlsPanel) el.demoControlsPanel.hidden = isLiveMode;
      if (el.liveMatchControlsPanel) el.liveMatchControlsPanel.hidden = !isLiveMode;
      if (el.liveSurgeCounterBox) el.liveSurgeCounterBox.hidden = isLiveMode;

      if (el.liveControlClock) el.liveControlClock.textContent = mc.formatted || "00:00";
      if (el.liveControlStatus) el.liveControlStatus.textContent = mc.status_label || "NA ŻYWO • 1. POŁOWA";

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

      el.minute.textContent = formatHeroMinute(snap);
      el.title.textContent = m.title;
      el.subtitle.textContent = m.subtitle;
      el.totalVotes.textContent = snap.total_votes.toLocaleString("pl-PL");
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
          el.liveFeedSourceBadge.textContent = `Źródło wyniku: ${snap.match_info.source || "live-match"}`;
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

        if (el.supHomeLabel) {
          el.supHomeLabel.textContent = `${h.flag || "⚽"} ${h.team || "Gospodarze"}: ${h.votes || 0} os. (${h.share_pct ?? 0}%, ${h.avg_bpm || 0} BPM)`;
        }
        if (el.supHomeSub) {
          el.supHomeSub.textContent = `Trybuny: ${hS.votes || 0} (${hS.avg_bpm || 0} BPM) • Kanapa: ${hK.votes || 0} (${hK.avg_bpm || 0} BPM)`;
        }
        if (el.supAwayLabel) {
          el.supAwayLabel.textContent = `${a.flag || "⚽"} ${a.team || "Goście"}: ${a.votes || 0} os. (${a.share_pct ?? 0}%, ${a.avg_bpm || 0} BPM)`;
        }
        if (el.supAwaySub) {
          el.supAwaySub.textContent = `Trybuny: ${aS.votes || 0} (${aS.avg_bpm || 0} BPM) • Kanapa: ${aK.votes || 0} (${aK.avg_bpm || 0} BPM)`;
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
        if (el.liveSubTotal) el.liveSubTotal.textContent = `${sub.total || 0} propozycji`;
        const renderSubChips = (container, list, key) => {
          if (!container) return;
          if (!list || !list.length) {
            container.innerHTML = `<span class="breakdown-chip">Brak propozycji</span>`;
            return;
          }
          container.innerHTML = list
            .slice(0, 4)
            .map(
              (item) =>
                `<span class="breakdown-chip tabular">${item[key]}: <strong>${item.votes}</strong></span>`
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
            titleEl.textContent = `${teamBucket.flag || "⚽"} ${teamBucket.team || fallbackTitle} — ${headingSuffix} (${teamBucket.total || 0} wsk.):`;
          }
          if (!listEl) return;
          const items = teamBucket?.overall || [];
          if (!items.length) {
            listEl.innerHTML = `<span class="breakdown-chip">Brak wskazań dla tej drużyny</span>`;
            return;
          }
          listEl.innerHTML = items
            .slice(0, 5)
            .map(
              (item) =>
                `<span class="breakdown-chip tabular">${item.player}: <strong>${item.votes}</strong> (🏟️ ${item.stadion_votes || 0} • 🛋️ ${item.kanapa_votes || 0})</span>`
            )
            .join("");
        };
        renderTeamPickRanking(
          el.liveSubOutHomeTitle,
          el.liveSubOutHomeList,
          sub.out_by_team?.home,
          "Gospodarze",
          "kto ma zejść z boiska"
        );
        renderTeamPickRanking(
          el.liveSubOutAwayTitle,
          el.liveSubOutAwayList,
          sub.out_by_team?.away,
          "Goście",
          "kto ma zejść z boiska"
        );
        renderTeamPickRanking(
          el.liveSubInHomeTitle,
          el.liveSubInHomeList,
          sub.in_by_team?.home,
          "Gospodarze",
          "kto ma wejść z ławki"
        );
        renderTeamPickRanking(
          el.liveSubInAwayTitle,
          el.liveSubInAwayList,
          sub.in_by_team?.away,
          "Goście",
          "kto ma wejść z ławki"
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
      }

      if (el.signalHeadline && snap.signal_summary) {
        el.signalHeadline.textContent = snap.signal_summary.headline;
      }

      document.querySelectorAll("[data-moment]").forEach((btn) => {
        btn.classList.toggle("active-moment", btn.dataset.moment === m.id);
      });

      const optAShort = m.option_a.short || m.option_a.title;
      const optBShort = m.option_b.short || m.option_b.title;

      // Stadion
      const s = snap.stadion;
      el.stadionBpm.innerHTML = `${s.avg_bpm}<small>BPM</small>`;
      el.stadionPeak.textContent = `Szczyt: ${s.peak_bpm} BPM`;
      el.stadionVotes.textContent = `${s.votes.toLocaleString("pl-PL")} sygnałów`;
      el.stadionOptALabel.textContent = `${optAShort}: ${s.pct_a}%`;
      el.stadionOptBLabel.textContent = `${optBShort}: ${s.pct_b}%`;
      el.stadionBarA.style.width = `${s.pct_a}%`;
      el.stadionBarB.style.width = `${s.pct_b}%`;

      if (el.stadionSectors) {
        const topSectors = (snap.breakdowns?.sectors || [])
          .filter((sec) => sec.votes > 0)
          .slice(0, 4);
        el.stadionSectors.innerHTML = topSectors
          .map(
            (sec) =>
              `<span class="breakdown-chip tabular">${sec.name}: <strong>${sec.avg_bpm} BPM</strong></span>`
          )
          .join("");
      }

      // Kanapa
      const k = snap.kanapa;
      const places = snap.breakdowns?.places || {};
      const domBpm = places.dom?.avg_bpm || 0;
      const barBpm = places.bar?.avg_bpm || 0;
      el.kanapaBpm.innerHTML = `${k.avg_bpm}<small>BPM</small>`;
      el.kanapaPlaceSplit.textContent = `Dom: ${domBpm} • Bar: ${barBpm} BPM`;
      el.kanapaVotes.textContent = `${k.votes.toLocaleString("pl-PL")} sygnałów`;
      el.kanapaOptALabel.textContent = `${optAShort}: ${k.pct_a}%`;
      el.kanapaOptBLabel.textContent = `${optBShort}: ${k.pct_b}%`;
      el.kanapaBarA.style.width = `${k.pct_a}%`;
      el.kanapaBarB.style.width = `${k.pct_b}%`;

      if (el.kanapaCities) {
        const topCities = (snap.breakdowns?.cities || []).slice(0, 4);
        el.kanapaCities.innerHTML = topCities
          .map(
            (c) =>
              `<span class="breakdown-chip tabular">${c.name}: ${c.votes} (${c.avg_bpm} BPM)</span>`
          )
          .join("");
      }

      // Sponsor: Strefa Napięcia
      const t = snap.tension;
      el.tensionIndex.textContent = String(t.index);
      el.tensionLevel.textContent = t.level;
      el.tensionFill.style.width = `${t.index}%`;
      const sign = t.bpm_delta >= 0 ? "+" : "";
      el.tensionDelta.textContent = `${sign}${t.bpm_delta} BPM (Trybuny vs Kanapa)`;
      el.tensionDiv.textContent = `${t.vote_divergence} pkt proc. różnicy sygnałów`;

      // AI Commentary
      const ai = snap.ai_commentary || {};
      el.aiText.textContent = ai.text || "Analizuję sygnały z trybun i sprzed ekranów dla zespołu…";
      const sourceText =
        ai.source === "local" || !ai.source
          ? `Tryb lokalny • Gotowy na API (${ai.model || "local"})`
          : `Zewnętrzne API: ${ai.source.toUpperCase()} (${ai.model})`;
      el.aiSourceBadge.textContent = sourceText;

      if (!qrBaseInitialized && snap.network?.suggested_base_url) {
        qrBaseInitialized = true;
        customQrBase = snap.network.suggested_base_url;
        if (el.qrBaseInput) el.qrBaseInput.value = customQrBase;
        updateQrImages(customQrBase);
      }

      drawLiveChart(snap);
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

    async function saveCustomButtonsNow() {
      const payload = {
        title: el.btnCfgQuestion ? el.btnCfgQuestion.value : "",
        title_en: el.btnCfgQuestionEn ? el.btnCfgQuestionEn.value : "",
        option_a_title: el.btnCfgOptA ? el.btnCfgOptA.value : "",
        option_a_en: el.btnCfgOptAEn ? el.btnCfgOptAEn.value : "",
        option_b_title: el.btnCfgOptB ? el.btnCfgOptB.value : "",
        option_b_en: el.btnCfgOptBEn ? el.btnCfgOptBEn.value : "",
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
          el.adminAttitudeStatus.textContent = `✓ Zastosowano przyciski: ${snap.moment.option_a.short} / ${snap.moment.option_b.short}`;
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

    updateQrImages(window.location.origin);
    connectRealtime(renderLiveState);
  }

  /* =========================================================
     PORTAL (/)
     ========================================================= */
  function initPortalPage() {
    connectRealtime((snap) => {
      renderTopbarStatus(snap);
      const elVotes = document.getElementById("portalVotes");
      const elMinute = document.getElementById("portalMinute");
      const elScoreboard = document.getElementById("portalScoreboard");
      if (elVotes) elVotes.textContent = `${snap.total_votes} sygnałów na żywo`;
      if (elMinute) elMinute.textContent = `${formatHeroMinute(snap)} • ${snap.moment.title}`;
      if (elScoreboard && snap.match_info) elScoreboard.textContent = snap.match_info.headline;
    });
  }

  if (PAGE === "stadion") initFanPage("stadion");
  else if (PAGE === "kanapa") initFanPage("kanapa");
  else if (PAGE === "live") initLivePage();
  else initPortalPage();
})();
