"""In-memory real-time state engine for 'Głos Trybun vs Głos Kanapy + Tętno Meczu'."""

from __future__ import annotations

from collections import deque
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import queue
import random
import threading
import time
from typing import Any, Callable
import uuid


SECTORS: tuple[str, ...] = (
    "Sektor D (Kocioł)",
    "Trybuna Wschodnia",
    "Trybuna Zachodnia",
    "Sektor Rodzinny",
    "Strefa VIP",
)

CITIES: tuple[str, ...] = (
    "Warszawa",
    "Kraków",
    "Gdańsk",
    "Wrocław",
    "Poznań",
    "Katowice",
    "Łódź",
    "Inne miasto",
)

COUCH_PLACES: dict[str, str] = {
    "dom": "W domu przed ekranem",
    "bar": "Strefa Kibica / Bar",
}

TEAMS: tuple[str, ...] = (
    "Polska",
    "Szwecja",
    "Holandia",
    "Niemcy",
    "Francja",
    "Hiszpania",
    "Anglia",
    "Włochy",
    "Portugalia",
    "Dania",
    "Chorwacja",
    "Legia Warszawa",
    "Lech Poznań",
    "Raków Częstochowa",
    "Jagiellonia Białystok",
    "Wisła Kraków",
    "Śląsk Wrocław",
)

TEAM_FLAGS: dict[str, str] = {
    "Polska": "🇵🇱",
    "Szwecja": "🇸🇪",
    "Holandia": "🇳🇱",
    "Niemcy": "🇩🇪",
    "Francja": "🇫🇷",
    "Hiszpania": "🇪🇸",
    "Anglia": "🏴󠁧󠁢󠁥󠁮󠁧󠁿",
    "Włochy": "🇮🇹",
    "Portugalia": "🇵🇹",
    "Dania": "🇩🇰",
    "Chorwacja": "🇭🇷",
    "Brazylia": "🇧🇷",
    "Argentyna": "🇦🇷",
    "Belgia": "🇧🇪",
    "Ukraina": "🇺🇦",
    "Czechy": "🇨🇿",
    "Austria": "🇦🇹",
    "Szwajcaria": "🇨🇭",
    "Legia Warszawa": "⚽",
    "Lech Poznań": "⚽",
    "Raków Częstochowa": "⚽",
    "Jagiellonia Białystok": "⚽",
    "Wisła Kraków": "⚽",
    "Śląsk Wrocław": "⚽",
}

MATCHUP_PRESETS: tuple[tuple[str, str], ...] = (
    ("Polska", "Szwecja"),
    ("Polska", "Niemcy"),
    ("Polska", "Hiszpania"),
    ("Polska", "Holandia"),
    ("Legia Warszawa", "Lech Poznań"),
)


def get_team_flag(team_name: str) -> str:
    clean = team_name.strip()
    if clean in TEAM_FLAGS:
        return TEAM_FLAGS[clean]
    low = clean.lower()
    for name, flag in TEAM_FLAGS.items():
        if name.lower() == low:
            return flag
    return "⚽"


TEAM_LANGUAGES: dict[str, str] = {
    "Polska": "pl",
    "Szwecja": "sv",
    "Niemcy": "de",
    "Hiszpania": "es",
    "Legia Warszawa": "pl",
    "Lech Poznań": "pl",
    "Raków Częstochowa": "pl",
    "Jagiellonia Białystok": "pl",
    "Wisła Kraków": "pl",
    "Śląsk Wrocław": "pl",
}


def get_team_language(team_name: str) -> str:
    clean = team_name.strip()
    if clean in TEAM_LANGUAGES:
        return TEAM_LANGUAGES[clean]
    low = clean.lower()
    for name, lang in TEAM_LANGUAGES.items():
        if name.lower() == low:
            return lang
    return "en"


TEAM_SQUADS: dict[str, dict[str, tuple[tuple[int, str], ...]]] = {
    "Polska": {
        "starting": (
            (1, "Wojciech Szczęsny"), (2, "Matty Cash"), (5, "Jan Bednarek"), (14, "Jakub Kiwior"),
            (21, "Nicola Zalewski"), (8, "Jakub Moder"), (10, "Piotr Zieliński"), (20, "Sebastian Szymański"),
            (19, "Przemysław Frankowski"), (9, "Robert Lewandowski"), (16, "Karol Świderski"),
        ),
        "bench": (
            (12, "Łukasz Skorupski"), (3, "Paweł Dawidowicz"), (6, "Jakub Piotrowski"),
            (11, "Kamil Grosicki"), (15, "Tymoteusz Puchacz"), (23, "Krzysztof Piątek"),
        ),
    },
    "Szwecja": {
        "starting": (
            (1, "Robin Olsen"), (2, "Emil Holm"), (3, "Victor Lindelöf"), (4, "Isak Hien"),
            (6, "Ludwig Augustinsson"), (16, "Jesper Karlström"), (18, "Yasin Ayari"), (21, "Dejan Kulusevski"),
            (10, "Emil Forsberg"), (17, "Viktor Gyökeres"), (9, "Alexander Isak"),
        ),
        "bench": (
            (12, "Viktor Johansson"), (5, "Gabriel Gudmundsson"), (8, "Hugo Larsson"),
            (14, "Lucas Bergvall"), (11, "Anthony Elanga"), (22, "Sebastian Nanasi"),
        ),
    },
    "Holandia": {
        "starting": (
            (1, "Bart Verbruggen"), (22, "Denzel Dumfries"), (4, "Virgil van Dijk"), (6, "Stefan de Vrij"),
            (5, "Nathan Aké"), (14, "Tijjani Reijnders"), (21, "Frenkie de Jong"), (7, "Xavi Simons"),
            (11, "Cody Gakpo"), (10, "Memphis Depay"), (18, "Donyell Malen"),
        ),
        "bench": (
            (13, "Mark Flekken"), (2, "Lutsharel Geertruida"), (15, "Micky van de Ven"),
            (8, "Georginio Wijnaldum"), (12, "Jeremie Frimpong"), (9, "Wout Weghorst"),
        ),
    },
    "Niemcy": {
        "starting": (
            (1, "Manuel Neuer"), (6, "Joshua Kimmich"), (2, "Antonio Rüdiger"), (4, "Jonathan Tah"),
            (18, "Maximilian Mittelstädt"), (8, "Robert Andrich"), (21, "İlkay Gündoğan"), (10, "Jamal Musiala"),
            (17, "Florian Wirtz"), (7, "Kai Havertz"), (19, "Leroy Sané"),
        ),
        "bench": (
            (12, "Marc-André ter Stegen"), (3, "Waldemar Anton"), (5, "Pascal Groß"),
            (13, "Thomas Müller"), (14, "Maximilian Beier"), (9, "Niclas Füllkrug"),
        ),
    },
    "Hiszpania": {
        "starting": (
            (23, "Unai Simón"), (2, "Dani Carvajal"), (3, "Robin Le Normand"), (14, "Aymeric Laporte"),
            (24, "Marc Cucurella"), (16, "Rodri"), (8, "Fabián Ruiz"), (20, "Pedri"),
            (19, "Lamine Yamal"), (17, "Nico Williams"), (7, "Álvaro Morata"),
        ),
        "bench": (
            (1, "David Raya"), (4, "Nacho Fernández"), (10, "Dani Olmo"),
            (6, "Mikel Merino"), (11, "Ferran Torres"), (9, "Joselu"),
        ),
    },
    "Francja": {
        "starting": (
            (16, "Mike Maignan"), (5, "Jules Koundé"), (4, "Dayot Upamecano"), (17, "William Saliba"),
            (22, "Theo Hernández"), (8, "Aurélien Tchouaméni"), (13, "N'Golo Kanté"), (7, "Antoine Griezmann"),
            (11, "Ousmane Dembélé"), (10, "Kylian Mbappé"), (15, "Marcus Thuram"),
        ),
        "bench": (
            (1, "Brice Samba"), (2, "Benjamin Pavard"), (6, "Eduardo Camavinga"),
            (14, "Adrien Rabiot"), (20, "Kingsley Coman"), (9, "Olivier Giroud"),
        ),
    },
    "Anglia": {
        "starting": (
            (1, "Jordan Pickford"), (2, "Kyle Walker"), (5, "John Stones"), (6, "Marc Guéhi"),
            (3, "Luke Shaw"), (4, "Declan Rice"), (26, "Kobbie Mainoo"), (10, "Jude Bellingham"),
            (7, "Bukayo Saka"), (11, "Phil Foden"), (9, "Harry Kane"),
        ),
        "bench": (
            (13, "Aaron Ramsdale"), (12, "Kieran Trippier"), (8, "Trent Alexander-Arnold"),
            (24, "Cole Palmer"), (18, "Anthony Gordon"), (19, "Ollie Watkins"),
        ),
    },
    "Włochy": {
        "starting": (
            (1, "Gianluigi Donnarumma"), (2, "Giovanni Di Lorenzo"), (23, "Alessandro Bastoni"), (5, "Riccardo Calafiori"),
            (3, "Federico Dimarco"), (8, "Jorginho"), (18, "Nicolò Barella"), (7, "Davide Frattesi"),
            (14, "Federico Chiesa"), (10, "Lorenzo Pellegrini"), (9, "Mateo Retegui"),
        ),
        "bench": (
            (12, "Guglielmo Vicario"), (4, "Alessandro Buongiorno"), (16, "Bryan Cristante"),
            (20, "Mattia Zaccagni"), (11, "Giacomo Raspadori"), (19, "Gianluca Scamacca"),
        ),
    },
    "Portugalia": {
        "starting": (
            (22, "Diogo Costa"), (20, "João Cancelo"), (4, "Rúben Dias"), (3, "Pepe"),
            (19, "Nuno Mendes"), (6, "João Palhinha"), (23, "Vitinha"), (8, "Bruno Fernandes"),
            (10, "Bernardo Silva"), (17, "Rafael Leão"), (7, "Cristiano Ronaldo"),
        ),
        "bench": (
            (1, "Rui Patrício"), (5, "Diogo Dalot"), (15, "João Neves"),
            (11, "João Félix"), (21, "Diogo Jota"), (9, "Gonçalo Ramos"),
        ),
    },
    "Dania": {
        "starting": (
            (1, "Kasper Schmeichel"), (6, "Andreas Christensen"), (2, "Joachim Andersen"), (3, "Jannik Vestergaard"),
            (5, "Joakim Mæhle"), (21, "Morten Hjulmand"), (23, "Pierre-Emile Højbjerg"), (10, "Christian Eriksen"),
            (11, "Andreas Skov Olsen"), (19, "Jonas Wind"), (9, "Rasmus Højlund"),
        ),
        "bench": (
            (16, "Mads Hermansen"), (4, "Simon Kjær"), (7, "Mathias Jensen"),
            (14, "Mikkel Damsgaard"), (20, "Yussuf Poulsen"), (12, "Kasper Dolberg"),
        ),
    },
    "Chorwacja": {
        "starting": (
            (1, "Dominik Livaković"), (2, "Josip Stanišić"), (6, "Josip Šutalo"), (4, "Joško Gvardiol"),
            (19, "Borna Sosa"), (11, "Marcelo Brozović"), (8, "Mateo Kovačić"), (10, "Luka Modrić"),
            (7, "Lovro Majer"), (9, "Andrej Kramarić"), (16, "Ante Budimir"),
        ),
        "bench": (
            (12, "Nediljko Labrović"), (3, "Marin Pongračić"), (15, "Mario Pašalić"),
            (25, "Luka Sučić"), (14, "Ivan Perišić"), (17, "Bruno Petković"),
        ),
    },
    "Legia Warszawa": {
        "starting": (
            (1, "Kacper Tobiasz"), (13, "Paweł Wszołek"), (3, "Steve Kapuadi"), (24, "Jan Ziółkowski"),
            (19, "Rúben Vinagre"), (22, "Juergen Elitim"), (8, "Rafał Augustyniak"), (67, "Bartosz Kapustka"),
            (82, "Luquinhas"), (25, "Ryoya Morishita"), (28, "Marc Gual"),
        ),
        "bench": (
            (27, "Gabriel Kobylak"), (12, "Radovan Pankov"), (5, "Claude Gonçalves"),
            (11, "Kacper Chodyna"), (7, "Tomáš Pekhart"), (9, "Blaž Kramer"),
        ),
    },
    "Lech Poznań": {
        "starting": (
            (41, "Bartosz Mrozek"), (2, "Joel Pereira"), (16, "Antonio Milić"), (3, "Alex Douglas"),
            (15, "Michał Gurgul"), (22, "Radosław Murawski"), (43, "Antoni Kozubal"), (7, "Afonso Sousa"),
            (8, "Ali Gholizadeh"), (11, "Daniel Håkans"), (9, "Mikael Ishak"),
        ),
        "bench": (
            (35, "Filip Bednarek"), (18, "Bartosz Salamon"), (24, "Filip Jagiełło"),
            (10, "Patrik Wålemark"), (21, "Dino Hotić"), (19, "Bryan Fiabema"),
        ),
    },
    "Raków Częstochowa": {
        "starting": (
            (1, "Kacper Trelowski"), (7, "Fran Tudor"), (24, "Zoran Arsenić"), (4, "Stratos Svarnas"),
            (20, "Jean Carlos"), (5, "Gustav Berggren"), (30, "Vladyslav Kochergin"), (10, "Ivi López"),
            (84, "Adriano Amorim"), (17, "Mateusz Mak"), (18, "Jonatan Brunes"),
        ),
        "bench": (
            (12, "Dušan Kuciak"), (25, "Bogdan Racovițan"), (6, "Oskar Repka"),
            (11, "John Yeboah"), (9, "Patryk Makuch"), (21, "Dawid Drachal"),
        ),
    },
    "Jagiellonia Białystok": {
        "starting": (
            (50, "Sławomir Abramowicz"), (16, "Michal Sáček"), (17, "Adrián Diéguez"), (72, "Mateusz Skrzypczak"),
            (3, "João Moutinho"), (6, "Taras Romanczuk"), (14, "Jarosław Kubicki"), (11, "Jesús Imaz"),
            (21, "Darko Churlinov"), (99, "Kristoffer Hansen"), (10, "Afimico Pululu"),
        ),
        "bench": (
            (1, "Maksymilian Stryjek"), (4, "Jetmir Haliti"), (8, "Nené"),
            (20, "Miki Villar"), (7, "Dominik Marczuk"), (9, "Lamine Diaby-Fadiga"),
        ),
    },
    "Wisła Kraków": {
        "starting": (
            (28, "Patryk Letkiewicz"), (25, "Bartosz Jaroch"), (6, "Alan Uryga"), (97, "Wiktor Biedrzycki"),
            (4, "Rafał Mikulec"), (8, "Marc Carbó"), (12, "James Igbekeme"), (10, "Frederico Duarte"),
            (77, "Ángel Baena"), (41, "Kacper Duda"), (9, "Ángel Rodado"),
        ),
        "bench": (
            (1, "Kamil Broda"), (5, "Joseph Colley"), (19, "Olivier Sukiennicki"),
            (13, "Tamás Kiss"), (22, "Piotr Starzyński"), (99, "Łukasz Zwoliński"),
        ),
    },
    "Śląsk Wrocław": {
        "starting": (
            (12, "Rafał Leszczyński"), (78, "Tommaso Guercio"), (5, "Aleks Petkov"), (87, "Simeon Petrov"),
            (2, "Łukasz Bejger"), (16, "Peter Pokorný"), (17, "Petr Schwarz"), (7, "Piotr Samiec-Talar"),
            (29, "Jakub Jezierski"), (10, "Mateusz Żukowski"), (9, "Jakub Świerczok"),
        ),
        "bench": (
            (1, "Tomasz Loska"), (4, "Łukasz Gerstenstein"), (22, "Marcin Cebula"),
            (14, "Mateusz Bartolewski"), (11, "Sebastian Musiolik"), (24, "Patryk Klimala"),
        ),
    },
}


def parse_player_entry(raw: Any, fallback_number: int = 99) -> dict[str, Any]:
    """Parse either {'number': 9, 'name': 'Robert Lewandowski'} or '9. Robert Lewandowski'."""
    if isinstance(raw, dict):
        name = str(raw.get("name", "")).strip()
        if not name:
            raise ValueError("Wymagane nazwisko zawodnika")
        try:
            num = int(raw.get("number", fallback_number))
        except (TypeError, ValueError):
            num = fallback_number
        return {"number": max(1, min(99, num)), "name": name}

    text = str(raw or "").strip()
    if not text:
        raise ValueError("Pusty wpis zawodnika")
    cleaned = text.lstrip("#").strip()
    num = fallback_number
    name = text
    for sep in (".", ")", "-", " "):
        if sep in cleaned:
            head, tail = cleaned.split(sep, 1)
            if head.strip().isdigit() and tail.strip():
                num = int(head.strip())
                name = tail.strip()
                break
    return {"number": max(1, min(99, num)), "name": name}


def get_default_squad(team_name: str) -> dict[str, Any]:
    clean = team_name.strip()
    matched = None
    if clean in TEAM_SQUADS:
        matched = TEAM_SQUADS[clean]
    else:
        low = clean.lower()
        for tname, squad in TEAM_SQUADS.items():
            if tname.lower() == low:
                matched = squad
                break

    if matched is not None:
        return {
            "starting": [{"number": n, "name": p} for n, p in matched["starting"]],
            "bench": [{"number": n, "name": p} for n, p in matched["bench"]],
            "completed_substitutions": [],
        }

    short = clean[:14] or "Drużyna"
    return {
        "starting": [{"number": i, "name": f"{short} #{i}"} for i in range(1, 12)],
        "bench": [{"number": i, "name": f"{short} #{i}"} for i in range(12, 18)],
        "completed_substitutions": [],
    }


@dataclass(frozen=True)
class MomentConfig:
    id: str
    minute: str
    title: str
    subtitle_template: str
    option_a_short: str
    option_a_title: str
    option_a_desc: str
    option_b_short: str
    option_b_title: str
    option_b_desc: str
    # Surge behavioral priors: (stadion_prob_a, kanapa_prob_a, stadion_bpm_mu, kanapa_bpm_mu)
    surge_profile: tuple[float, float, float, float]


MOMENTS: dict[str, MomentConfig] = {
    "28": MomentConfig(
        id="28",
        minute="28'",
        title="Rzut wolny na 22. metrze",
        subtitle_template="Mecz {matchup} ({score}). Faul tuż przed polem karnym rywala — jaki sygnał wysyłamy strzelcowi i sztabowi?",
        option_a_short="PEŁNA NA PRZÓD",
        option_a_title="PEŁNA NA PRZÓD",
        option_a_desc="Impuls dla wykonawcy: pełne ryzyko, atak i uderzenie na bramkę!",
        option_b_short="AUTOBUS",
        option_b_title="AUTOBUS",
        option_b_desc="Impuls dla zespołu: zero ryzyka, zabezpieczamy wynik i tyły",
        surge_profile=(0.74, 0.42, 126.0, 96.0),
    ),
    "45": MomentConfig(
        id="45",
        minute="45'",
        title="Przerwa — odprawa w szatni",
        subtitle_template="Do przerwy {matchup} ({score}). Co trener i drużyna powinni usłyszeć przed drugą połową?",
        option_a_short="PEŁNA NA PRZÓD",
        option_a_title="PEŁNA NA PRZÓD",
        option_a_desc="Sygnał dla sztabu: wysoki pressing od 46. minuty i ofensywna gra!",
        option_b_short="AUTOBUS",
        option_b_title="AUTOBUS",
        option_b_desc="Sygnał dla zespołu: szczelna defensywa i kontrola przed kontrą",
        surge_profile=(0.71, 0.36, 108.0, 84.0),
    ),
    "84": MomentConfig(
        id="84",
        minute="84'",
        title="Końcówka meczu — 6 minut do końca!",
        subtitle_template="W 84. minucie {matchup} ({score}). Przekaż drużynie, czy idziemy po wygraną, czy pilnujemy wyniku.",
        option_a_short="PEŁNA NA PRZÓD",
        option_a_title="PEŁNA NA PRZÓD",
        option_a_desc="Wezwanie na boisko: pełna ofensywa i walka o pełną pulę do końca!",
        option_b_short="AUTOBUS",
        option_b_title="AUTOBUS",
        option_b_desc="Sygnał dla drużyny: parkujemy autobus, zero ryzyka i pilnujemy wyniku",
        surge_profile=(0.84, 0.40, 142.0, 106.0),
    ),
}

MOMENT_ORDER: tuple[str, ...] = ("28", "45", "84")
VALID_MATCH_MODES: tuple[str, ...] = ("DEMO", "LIVE_MATCH")
VALID_CLOCK_STATES: tuple[str, ...] = ("RUNNING", "PAUSED", "HALFTIME", "FINISHED")
SUPPORTED_TEAMS: tuple[str, ...] = ("home", "away")


@dataclass
class ParticipantRecord:
    voter_id: str
    channel: str  # "stadion" | "kanapa"
    choice: str  # "A" | "B"
    bpm: int | None
    sector: str | None = None
    city: str | None = None
    place: str | None = None  # "dom" | "bar"
    supported_team: str = "home"  # "home" | "away"
    updated_at: float = field(default_factory=time.time)


class MatchEngine:
    """Thread-safe in-memory match state, aggregation, simulation and realtime publisher."""

    def __init__(
        self,
        seed_on_init: bool = True,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._rng = random.Random(2026)
        self._time_fn: Callable[[], float] = time_fn or time.time
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._snapshot_history: deque[tuple[float, dict[str, Any]]] = deque()
        self._active_moment_id: str = "28"
        # Kanoniczny obiekt danych meczowych zasilany przez apply_match_feed()
        # (ten sam format przychodzi z zewnętrznego API/scrapera/webhooka oraz z panelu admina).
        self._match_feed: dict[str, Any] = {
            "home_team": "Polska",
            "away_team": "Holandia",
            "home_score": 1,
            "away_score": 1,
            "source": "domyślne-dane-testowe",
        }
        self._participants: dict[str, dict[str, ParticipantRecord]] = {
            mid: {} for mid in MOMENT_ORDER
        }
        self._sub_votes: dict[str, dict[str, dict[str, Any]]] = {
            mid: {} for mid in MOMENT_ORDER
        }
        self._rosters: dict[str, dict[str, Any]] = {
            "home": get_default_squad(self._match_feed["home_team"]),
            "away": get_default_squad(self._match_feed["away_team"]),
        }
        self._custom_prompt: dict[str, str] = {}
        self._custom_prompt_seq: int = 0
        self._timeline: dict[str, list[dict[str, Any]]] = {mid: [] for mid in MOMENT_ORDER}
        self._last_surge_at: float = 0.0
        self._surge_count: int = 0
        self._match_mode: str = "DEMO"
        self._clock_seconds: int = 28 * 60
        self._clock_state: str = "PAUSED"
        self._match_half: int = 1
        self._stop_event = threading.Event()
        self._clock_thread: threading.Thread | None = None
        self._ai_commentary: dict[str, Any] = {
            "text": "",
            "source": "local",
            "model": "tryb-lokalny",
            "updated_at": "",
        }
        if seed_on_init:
            for mid in MOMENT_ORDER:
                self._seed_moment(mid, count=180)
            self._append_timeline_point(self._active_moment_id, label="Start")
        self._commit_snapshot_locked(reset_history=True)

    def stop(self) -> None:
        """Stop background match clock thread cleanly."""
        self._stop_event.set()
        thread = self._clock_thread
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=2.0)

    def _ensure_clock_thread_locked(self) -> None:
        if self._clock_thread is not None and self._clock_thread.is_alive():
            return
        self._stop_event.clear()
        self._clock_thread = threading.Thread(
            target=self._clock_loop,
            name="match-clock-ticker",
            daemon=True,
        )
        self._clock_thread.start()

    def _clock_loop(self) -> None:
        next_tick = time.monotonic() + 1.0
        while not self._stop_event.is_set():
            delay = max(0.05, next_tick - time.monotonic())
            if self._stop_event.wait(delay):
                break
            now = time.monotonic()
            if now >= next_tick:
                next_tick += 1.0
                if now - next_tick > 2.0:
                    next_tick = now + 1.0
                self.tick_clock(seconds=1)

    def _build_clock_snapshot_locked(self) -> dict[str, Any]:
        mins = self._clock_seconds // 60
        secs = self._clock_seconds % 60
        formatted = f"{mins:02d}:{secs:02d}"
        half_label = "1. POŁOWA" if self._match_half == 1 else "2. POŁOWA"

        if self._clock_state == "HALFTIME":
            status_label = "PRZERWA"
        elif self._clock_state == "FINISHED":
            status_label = "ZAKOŃCZONY"
        elif self._clock_state == "RUNNING":
            prefix = "NA ŻYWO" if self._match_mode == "LIVE_MATCH" else "SYMULACJA"
            status_label = f"{prefix} • {half_label}"
        else:
            prefix = "PAUZA" if self._match_mode == "LIVE_MATCH" else "DEMO"
            status_label = f"{prefix} • {half_label}"

        return {
            "seconds": self._clock_seconds,
            "live_seconds": self._clock_seconds,
            "minute": mins,
            "second": secs,
            "formatted": formatted,
            "minute_display": f"{mins}'",
            "state": self._clock_state,
            "half": self._match_half,
            "half_label": half_label,
            "running": self._match_mode == "LIVE_MATCH" and self._clock_state == "RUNNING",
            "status_label": status_label,
        }

    def _clamp_bpm(self, bpm: int | float | None) -> int | None:
        if bpm is None:
            return None
        return max(52, min(192, int(round(bpm))))

    @staticmethod
    def _format_player(player: dict[str, Any]) -> str:
        return f"#{player['number']} {player['name']}"

    def _seed_sub_pair_locked(self, moment_id: str, vid: str, channel: str, team_side: str) -> None:
        squad = self._rosters.get(team_side) or {}
        starting = squad.get("starting") or []
        bench = squad.get("bench") or []
        if not starting or not bench:
            return
        w_out = [max(1, i + 1) for i in range(len(starting))]
        w_in = [max(1, len(bench) - i) for i in range(len(bench))]
        p_out = self._rng.choices(starting, weights=w_out, k=1)[0]
        p_in = self._rng.choices(bench, weights=w_in, k=1)[0]
        self._sub_votes[moment_id][vid] = {
            "channel": channel,
            "team": team_side,
            "player_out": {"number": p_out["number"], "name": p_out["name"], "label": self._format_player(p_out)},
            "player_in": {"number": p_in["number"], "name": p_in["name"], "label": self._format_player(p_in)},
        }

    def _seed_moment(self, moment_id: str, count: int = 180) -> None:
        cfg = MOMENTS[moment_id]
        p_stad_a, p_kan_a, mu_stad, mu_kan = cfg.surge_profile
        stad_count = int(count * 0.48)
        kan_count = count - stad_count

        for _ in range(stad_count):
            vid = f"seed-s-{uuid.uuid4().hex[:10]}"
            sector = self._rng.choices(
                SECTORS, weights=(0.34, 0.24, 0.22, 0.12, 0.08), k=1
            )[0]
            sector_boost = 9.0 if "Kocioł" in sector else (-6.0 if "Rodzinny" in sector else 0.0)
            choice = "A" if self._rng.random() < p_stad_a else "B"
            supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.70, 0.30), k=1)[0]
            support_boost = 3.5 if supported == "home" else 1.5
            bpm = self._clamp_bpm(self._rng.gauss(mu_stad + sector_boost + support_boost, 10.5))
            self._participants[moment_id][vid] = ParticipantRecord(
                voter_id=vid,
                channel="stadion",
                choice=choice,
                bpm=bpm,
                sector=sector,
                supported_team=supported,
            )
            if self._rng.random() < 0.35:
                self._seed_sub_pair_locked(moment_id, vid, "stadion", supported)

        for _ in range(kan_count):
            vid = f"seed-k-{uuid.uuid4().hex[:10]}"
            city = self._rng.choices(
                CITIES, weights=(0.24, 0.16, 0.12, 0.12, 0.11, 0.10, 0.08, 0.07), k=1
            )[0]
            place = "bar" if self._rng.random() < 0.36 else "dom"
            place_boost = 13.0 if place == "bar" else -3.0
            prob_a = min(0.95, p_kan_a + (0.10 if place == "bar" else -0.02))
            choice = "A" if self._rng.random() < prob_a else "B"
            supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.64, 0.36), k=1)[0]
            support_boost = 2.0 if supported == "home" else 0.5
            bpm = self._clamp_bpm(self._rng.gauss(mu_kan + place_boost + support_boost, 9.0))
            self._participants[moment_id][vid] = ParticipantRecord(
                voter_id=vid,
                channel="kanapa",
                choice=choice,
                bpm=bpm,
                city=city,
                place=place,
                supported_team=supported,
            )
            if self._rng.random() < 0.35:
                self._seed_sub_pair_locked(moment_id, vid, "kanapa", supported)

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=32)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _broadcast(self, snapshot: dict[str, Any]) -> None:
        with self._lock:
            dead: list[queue.Queue[dict[str, Any]]] = []
            for q in self._subscribers:
                try:
                    q.put_nowait(snapshot)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(snapshot)
                    except Exception:
                        dead.append(q)
            for q in dead:
                self._subscribers.discard(q)

    def _compute_group_stats(self, records: list[ParticipantRecord]) -> dict[str, Any]:
        total = len(records)
        count_a = sum(1 for r in records if r.choice == "A")
        count_b = total - count_a
        pct_a = round((count_a / total) * 100, 1) if total else 0.0
        pct_b = round(100.0 - pct_a, 1) if total else 0.0
        bpms = [r.bpm for r in records if r.bpm is not None]
        avg_bpm = round(sum(bpms) / len(bpms), 1) if bpms else 0.0
        peak_bpm = max(bpms) if bpms else 0
        return {
            "votes": total,
            "count_a": count_a,
            "count_b": count_b,
            "pct_a": pct_a,
            "pct_b": pct_b,
            "avg_bpm": avg_bpm,
            "peak_bpm": peak_bpm,
            "bpm_samples": len(bpms),
        }

    def _compute_breakdowns(self, records: list[ParticipantRecord]) -> dict[str, Any]:
        sector_map: dict[str, list[ParticipantRecord]] = {}
        city_map: dict[str, list[ParticipantRecord]] = {}
        place_map: dict[str, list[ParticipantRecord]] = {"dom": [], "bar": []}

        for r in records:
            if r.channel == "stadion" and r.sector:
                sector_map.setdefault(r.sector, []).append(r)
            elif r.channel == "kanapa":
                if r.city:
                    city_map.setdefault(r.city, []).append(r)
                if r.place in place_map:
                    place_map[r.place].append(r)

        sectors_out = []
        for s in SECTORS:
            recs = sector_map.get(s, [])
            st = self._compute_group_stats(recs)
            st["name"] = s
            sectors_out.append(st)

        cities_out = []
        for c in CITIES:
            recs = city_map.get(c, [])
            if recs:
                st = self._compute_group_stats(recs)
                st["name"] = c
                cities_out.append(st)
        cities_out.sort(key=lambda item: item["votes"], reverse=True)

        places_out = {}
        for key, label in COUCH_PLACES.items():
            st = self._compute_group_stats(place_map[key])
            st["label"] = label
            places_out[key] = st

        return {
            "sectors": sectors_out,
            "cities": cities_out[:6],
            "places": places_out,
        }

    def _compute_support_bucket(self, records: list[ParticipantRecord]) -> dict[str, dict[str, Any]]:
        total = len(records)
        out: dict[str, dict[str, Any]] = {}
        for key in SUPPORTED_TEAMS:
            recs = [r for r in records if r.supported_team == key]
            st = self._compute_group_stats(recs)
            st["share_pct"] = round((st["votes"] / total) * 100, 1) if total else 0.0
            out[key] = st
        return out

    def _compute_support_stats(
        self,
        records: list[ParticipantRecord],
        stadion_recs: list[ParticipantRecord],
        kanapa_recs: list[ParticipantRecord],
        home_team: str,
        away_team: str,
    ) -> dict[str, Any]:
        overall = self._compute_support_bucket(records)
        stadion = self._compute_support_bucket(stadion_recs)
        kanapa = self._compute_support_bucket(kanapa_recs)
        home_flag = get_team_flag(home_team)
        away_flag = get_team_flag(away_team)
        labels = {
            "home": (home_team, home_flag),
            "away": (away_team, away_flag),
        }
        for key, (team_label, flag) in labels.items():
            overall[key]["team"] = team_label
            overall[key]["flag"] = flag
            stadion[key]["team"] = team_label
            stadion[key]["flag"] = flag
            kanapa[key]["team"] = team_label
            kanapa[key]["flag"] = flag
        return {
            "overall": overall,
            "stadion": stadion,
            "kanapa": kanapa,
        }

    def _compute_substitution_stats(
        self, moment_id: str, home_team: str = "Gospodarze", away_team: str = "Goście"
    ) -> dict[str, Any]:
        entries = list(self._sub_votes.get(moment_id, {}).values())

        def aggregate_channel(subset: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
            pair_map: dict[tuple[str, str, str], dict[str, Any]] = {}
            out_map: dict[tuple[str, str], dict[str, Any]] = {}
            in_map: dict[tuple[str, str], dict[str, Any]] = {}

            for item in subset:
                team_side = item.get("team", "home")
                p_out = item.get("player_out")
                p_in = item.get("player_in")
                ch = item.get("channel", "")

                if p_out and p_in:
                    out_lbl = p_out["label"]
                    in_lbl = p_in["label"]
                    pk = (team_side, out_lbl, in_lbl)
                    pb = pair_map.setdefault(
                        pk,
                        {
                            "team": team_side,
                            "player_out": dict(p_out),
                            "player_in": dict(p_in),
                            "pair_label": f"{out_lbl} → {in_lbl}",
                            "votes": 0,
                            "stadion_votes": 0,
                            "kanapa_votes": 0,
                        },
                    )
                    pb["votes"] += 1
                    if ch == "stadion":
                        pb["stadion_votes"] += 1
                    elif ch == "kanapa":
                        pb["kanapa_votes"] += 1

                if p_out:
                    out_lbl = p_out["label"]
                    ok = (team_side, out_lbl)
                    ob = out_map.setdefault(
                        ok,
                        {
                            "team": team_side,
                            "number": p_out["number"],
                            "name": p_out["name"],
                            "player": out_lbl,
                            "votes": 0,
                            "stadion_votes": 0,
                            "kanapa_votes": 0,
                        },
                    )
                    ob["votes"] += 1
                    if ch == "stadion":
                        ob["stadion_votes"] += 1
                    elif ch == "kanapa":
                        ob["kanapa_votes"] += 1

                if p_in:
                    in_lbl = p_in["label"]
                    ik = (team_side, in_lbl)
                    ib = in_map.setdefault(
                        ik,
                        {
                            "team": team_side,
                            "number": p_in["number"],
                            "name": p_in["name"],
                            "player": in_lbl,
                            "votes": 0,
                            "stadion_votes": 0,
                            "kanapa_votes": 0,
                        },
                    )
                    ib["votes"] += 1
                    if ch == "stadion":
                        ib["stadion_votes"] += 1
                    elif ch == "kanapa":
                        ib["kanapa_votes"] += 1

            pairs_sorted = sorted(
                pair_map.values(), key=lambda x: (-x["votes"], x["pair_label"])
            )[:6]
            out_sorted = sorted(
                out_map.values(), key=lambda x: (-x["votes"], x["number"], x["name"])
            )[:5]
            in_sorted = sorted(
                in_map.values(), key=lambda x: (-x["votes"], x["number"], x["name"])
            )[:5]
            return {"pairs": pairs_sorted, "out": out_sorted, "in": in_sorted}

        overall_agg = aggregate_channel(entries)
        stad_agg = aggregate_channel([e for e in entries if e["channel"] == "stadion"])
        kan_agg = aggregate_channel([e for e in entries if e["channel"] == "kanapa"])

        home_entries = [e for e in entries if e.get("team", "home") == "home"]
        away_entries = [e for e in entries if e.get("team", "home") == "away"]
        home_overall = aggregate_channel(home_entries)
        home_stad = aggregate_channel([e for e in home_entries if e["channel"] == "stadion"])
        home_kan = aggregate_channel([e for e in home_entries if e["channel"] == "kanapa"])
        away_overall = aggregate_channel(away_entries)
        away_stad = aggregate_channel([e for e in away_entries if e["channel"] == "stadion"])
        away_kan = aggregate_channel([e for e in away_entries if e["channel"] == "kanapa"])

        return {
            "total": len(entries),
            "pairs_total": sum(1 for e in entries if e.get("player_out") and e.get("player_in")),
            "pairs": {
                "overall": overall_agg["pairs"],
                "stadion": stad_agg["pairs"],
                "kanapa": kan_agg["pairs"],
            },
            "out": {
                "overall": overall_agg["out"],
                "stadion": stad_agg["out"],
                "kanapa": kan_agg["out"],
            },
            "in": {
                "overall": overall_agg["in"],
                "stadion": stad_agg["in"],
                "kanapa": kan_agg["in"],
            },
            "out_by_team": {
                "home": {
                    "team": home_team,
                    "flag": get_team_flag(home_team),
                    "total": sum(1 for e in home_entries if e.get("player_out")),
                    "overall": home_overall["out"],
                    "stadion": home_stad["out"],
                    "kanapa": home_kan["out"],
                },
                "away": {
                    "team": away_team,
                    "flag": get_team_flag(away_team),
                    "total": sum(1 for e in away_entries if e.get("player_out")),
                    "overall": away_overall["out"],
                    "stadion": away_stad["out"],
                    "kanapa": away_kan["out"],
                },
            },
            "in_by_team": {
                "home": {
                    "team": home_team,
                    "flag": get_team_flag(home_team),
                    "total": sum(1 for e in home_entries if e.get("player_in")),
                    "overall": home_overall["in"],
                    "stadion": home_stad["in"],
                    "kanapa": home_kan["in"],
                },
                "away": {
                    "team": away_team,
                    "flag": get_team_flag(away_team),
                    "total": sum(1 for e in away_entries if e.get("player_in")),
                    "overall": away_overall["in"],
                    "stadion": away_stad["in"],
                    "kanapa": away_kan["in"],
                },
            },
        }

    def _compute_tension(
        self, stadion_stats: dict[str, Any], kanapa_stats: dict[str, Any]
    ) -> dict[str, Any]:
        s_bpm = stadion_stats["avg_bpm"] or 75.0
        k_bpm = kanapa_stats["avg_bpm"] or 72.0
        bpm_delta = round(s_bpm - k_bpm, 1)
        vote_divergence = round(abs(stadion_stats["pct_a"] - kanapa_stats["pct_a"]), 1)

        bpm_component = max(0.0, min(72.0, ((max(s_bpm, k_bpm) - 70.0) / 85.0) * 72.0))
        div_component = min(22.0, vote_divergence * 0.45)
        surge_bonus = 8.0 if (self._time_fn() - self._last_surge_at) < 12.0 else 0.0
        index = int(max(12, min(99, round(bpm_component + div_component + surge_bonus))))

        if index >= 83:
            level = "WRZENIE NA STADIONIE"
            tone = "critical"
        elif index >= 65:
            level = "WYSOKIE NAPIĘCIE"
            tone = "high"
        elif index >= 42:
            level = "ROSNĄCE EMOCJE"
            tone = "elevated"
        else:
            level = "KONTROLA TAKTYCZNA"
            tone = "calm"

        return {
            "index": index,
            "level": level,
            "tone": tone,
            "bpm_delta": bpm_delta,
            "vote_divergence": vote_divergence,
        }

    def _compute_signal_summary(
        self,
        opt_a_short: str,
        opt_b_short: str,
        stadion_stats: dict[str, Any],
        kanapa_stats: dict[str, Any],
    ) -> dict[str, Any]:
        s_is_a = stadion_stats["pct_a"] >= stadion_stats["pct_b"]
        k_is_a = kanapa_stats["pct_a"] >= kanapa_stats["pct_b"]

        s_label = opt_a_short if s_is_a else opt_b_short
        k_label = opt_a_short if k_is_a else opt_b_short
        s_pct = round(stadion_stats["pct_a"] if s_is_a else stadion_stats["pct_b"])
        k_pct = round(kanapa_stats["pct_a"] if k_is_a else kanapa_stats["pct_b"])
        s_bpm = round(stadion_stats["avg_bpm"])
        k_bpm = round(kanapa_stats["avg_bpm"])

        headline = (
            f"Trybuny mówią zespołowi: {s_label} ({s_pct}%, {s_bpm} BPM) • "
            f"Kanapa mówi zespołowi: {k_label} ({k_pct}%, {k_bpm} BPM)"
        )
        return {
            "stadion_label": s_label,
            "stadion_pct": s_pct,
            "stadion_bpm": s_bpm,
            "kanapa_label": k_label,
            "kanapa_pct": k_pct,
            "kanapa_bpm": k_bpm,
            "aligned": s_label == k_label,
            "headline": headline,
        }

    def _build_snapshot_locked(self) -> dict[str, Any]:
        mid = self._active_moment_id
        cfg = MOMENTS[mid]
        records = list(self._participants[mid].values())
        stadion_recs = [r for r in records if r.channel == "stadion"]
        kanapa_recs = [r for r in records if r.channel == "kanapa"]

        stadion_stats = self._compute_group_stats(stadion_recs)
        kanapa_stats = self._compute_group_stats(kanapa_recs)
        tension = self._compute_tension(stadion_stats, kanapa_stats)
        breakdowns = self._compute_breakdowns(records)

        cp = self._custom_prompt
        opt_a_title = cp.get("option_a_title") or cfg.option_a_title
        opt_a_short = cp.get("option_a_short") or (
            cp["option_a_title"].split("—")[0].strip()[:24] if cp.get("option_a_title") else cfg.option_a_short
        )
        opt_a_desc = cp.get("option_a_desc") or cfg.option_a_desc
        opt_b_title = cp.get("option_b_title") or cfg.option_b_title
        opt_b_short = cp.get("option_b_short") or (
            cp["option_b_title"].split("—")[0].strip()[:24] if cp.get("option_b_title") else cfg.option_b_short
        )
        opt_b_desc = cp.get("option_b_desc") or cfg.option_b_desc

        signal_summary = self._compute_signal_summary(
            opt_a_short, opt_b_short, stadion_stats, kanapa_stats
        )

        home_team = self._match_feed["home_team"]
        away_team = self._match_feed["away_team"]
        home_score = self._match_feed["home_score"]
        away_score = self._match_feed["away_score"]
        home_flag = get_team_flag(home_team)
        away_flag = get_team_flag(away_team)
        home_lang = get_team_language(home_team)
        away_lang = get_team_language(away_team)
        matchup = f"{home_team} vs {away_team}"
        score_str = f"{home_score}:{away_score}"
        clock_snap = self._build_clock_snapshot_locked()
        support_stats = self._compute_support_stats(
            records, stadion_recs, kanapa_recs, home_team, away_team
        )
        substitution_stats = self._compute_substitution_stats(mid, home_team, away_team)

        if self._match_mode == "LIVE_MATCH":
            moment_minute = clock_snap["minute_display"]
            if self._clock_state == "HALFTIME":
                moment_title = "Przerwa — odprawa w szatni"
            elif self._clock_state == "FINISHED":
                moment_title = "Koniec meczu — podsumowanie emocji"
            else:
                moment_title = "Mecz na żywo — wyślij sygnał drużynie"
            moment_subtitle = (
                f"Mecz {matchup} ({score_str}, {clock_snap['formatted']}). "
                "Przekaż zespołowi i trenerowi swój impuls z trybun lub sprzed ekranu."
            )
        else:
            moment_minute = cfg.minute
            moment_title = cfg.title
            moment_subtitle = cfg.subtitle_template.format(matchup=matchup, score=score_str)

        if cp.get("title"):
            moment_title = cp["title"]
        if cp.get("subtitle"):
            moment_subtitle = cp["subtitle"]

        return {
            "active_moment_id": mid,
            "match_mode": self._match_mode,
            "match_clock": clock_snap,
            "match_info": {
                "home_team": home_team,
                "away_team": away_team,
                "home_flag": home_flag,
                "away_flag": away_flag,
                "home_lang": home_lang,
                "away_lang": away_lang,
                "home_score": home_score,
                "away_score": away_score,
                "score": score_str,
                "matchup": matchup,
                "headline": f"{home_team} {home_score} : {away_score} {away_team}",
                "source": self._match_feed["source"],
            },
            "moment": {
                "id": cfg.id,
                "minute": moment_minute,
                "title": moment_title,
                "title_en": cp.get("title_en") or "",
                "subtitle": moment_subtitle,
                "customized": bool(cp),
                "option_a": {
                    "id": "A",
                    "short": opt_a_short,
                    "title": opt_a_title,
                    "title_en": cp.get("option_a_en") or "",
                    "desc": opt_a_desc,
                },
                "option_b": {
                    "id": "B",
                    "short": opt_b_short,
                    "title": opt_b_title,
                    "title_en": cp.get("option_b_en") or "",
                    "desc": opt_b_desc,
                },
            },
            "moments": [
                {
                    "id": MOMENTS[m].id,
                    "minute": MOMENTS[m].minute,
                    "title": MOMENTS[m].title,
                }
                for m in MOMENT_ORDER
            ],
            "rosters": {
                "home": {
                    "starting": [dict(p) for p in self._rosters["home"]["starting"]],
                    "bench": [dict(p) for p in self._rosters["home"]["bench"]],
                    "completed_substitutions": [
                        dict(s) for s in self._rosters["home"].get("completed_substitutions", [])
                    ],
                },
                "away": {
                    "starting": [dict(p) for p in self._rosters["away"]["starting"]],
                    "bench": [dict(p) for p in self._rosters["away"]["bench"]],
                    "completed_substitutions": [
                        dict(s) for s in self._rosters["away"].get("completed_substitutions", [])
                    ],
                },
            },
            "custom_buttons": dict(cp),
            "custom_buttons_seq": self._custom_prompt_seq,
            "total_votes": len(records),
            "stadion": stadion_stats,
            "kanapa": kanapa_stats,
            "support_stats": support_stats,
            "substitution_stats": substitution_stats,
            "signal_summary": signal_summary,
            "tension": tension,
            "breakdowns": breakdowns,
            "timeline": list(self._timeline[mid]),
            "surge_count": self._surge_count,
            "ai_commentary": dict(self._ai_commentary),
            "meta": {
                "sectors": list(SECTORS),
                "cities": list(CITIES),
                "places": dict(COUCH_PLACES),
                "teams": list(TEAMS),
                "team_flags": dict(TEAM_FLAGS),
                "team_languages": dict(TEAM_LANGUAGES),
                "matchup_presets": [
                    {
                        "home_team": h,
                        "away_team": a,
                        "home_flag": get_team_flag(h),
                        "away_flag": get_team_flag(a),
                    }
                    for h, a in MATCHUP_PRESETS
                ],
            },
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def _append_timeline_point(self, moment_id: str, label: str | None = None) -> None:
        records = list(self._participants[moment_id].values())
        stad = self._compute_group_stats([r for r in records if r.channel == "stadion"])
        kan = self._compute_group_stats([r for r in records if r.channel == "kanapa"])
        tension = self._compute_tension(stad, kan)
        now_label = label or datetime.now().strftime("%H:%M:%S")
        point = {
            "label": now_label,
            "stadion_pct_a": stad["pct_a"],
            "kanapa_pct_a": kan["pct_a"],
            "stadion_bpm": stad["avg_bpm"],
            "kanapa_bpm": kan["avg_bpm"],
            "tension": tension["index"],
            "total_votes": len(records),
        }
        hist = self._timeline[moment_id]
        hist.append(point)
        if len(hist) > 32:
            del hist[0 : len(hist) - 32]

    @staticmethod
    def compute_tv_delay(
        stadium_seconds: int,
        tv_seconds: int | None = None,
        tv_minutes: int | None = None,
        tv_sec_part: int | None = None,
    ) -> int:
        """Compute individual TV broadcast delay (in seconds) from stadium clock vs TV screen clock."""
        if tv_seconds is not None:
            target = int(tv_seconds)
        else:
            mins = max(0, int(tv_minutes or 0))
            secs = max(0, min(59, int(tv_sec_part or 0)))
            target = mins * 60 + secs
        return max(0, min(600, int(stadium_seconds) - target))

    def _commit_snapshot_locked(self, reset_history: bool = False) -> dict[str, Any]:
        ts = float(self._time_fn())
        snap = self._build_snapshot_locked()
        snap["snapshot_ts"] = ts
        snap["delay_info"] = {
            "delay_sec": 0.0,
            "live_clock_seconds": self._clock_seconds,
            "snapshot_ts": ts,
            "delayed_clock_seconds": snap["match_clock"]["seconds"],
        }
        if reset_history:
            self._snapshot_history.clear()
        self._snapshot_history.append((ts, copy.deepcopy(snap)))

        cutoff = ts - 420.0
        while len(self._snapshot_history) > 2 and self._snapshot_history[1][0] <= cutoff:
            self._snapshot_history.popleft()
        while len(self._snapshot_history) > 1500:
            self._snapshot_history.popleft()
        return snap

    def get_snapshot(self, delay_sec: float = 0.0, now: float | None = None) -> dict[str, Any]:
        clean_delay = max(0.0, min(600.0, float(delay_sec or 0.0)))
        with self._lock:
            if not self._snapshot_history:
                self._commit_snapshot_locked()
            if clean_delay <= 0.0:
                latest_ts, latest_snap = self._snapshot_history[-1]
                out = copy.deepcopy(latest_snap)
                out["match_clock"]["live_seconds"] = self._clock_seconds
                out["delay_info"] = {
                    "delay_sec": 0.0,
                    "live_clock_seconds": self._clock_seconds,
                    "snapshot_ts": latest_ts,
                    "delayed_clock_seconds": out["match_clock"]["seconds"],
                }
                return out

            ref_now = float(now) if now is not None else float(self._time_fn())
            target_ts = ref_now - clean_delay
            chosen_ts, chosen_snap = self._snapshot_history[0]
            for entry_ts, entry_snap in self._snapshot_history:
                if entry_ts <= target_ts:
                    chosen_ts = entry_ts
                    chosen_snap = entry_snap
                else:
                    break

            out = copy.deepcopy(chosen_snap)
            cp = dict(self._custom_prompt)
            out["custom_buttons"] = cp
            out["custom_buttons_seq"] = self._custom_prompt_seq
            if cp:
                out["moment"]["customized"] = True
                if cp.get("title"):
                    out["moment"]["title"] = cp["title"]
                if cp.get("title_en"):
                    out["moment"]["title_en"] = cp["title_en"]
                if cp.get("subtitle"):
                    out["moment"]["subtitle"] = cp["subtitle"]
                if cp.get("option_a_title"):
                    out["moment"]["option_a"]["title"] = cp["option_a_title"]
                    out["moment"]["option_a"]["short"] = (
                        cp.get("option_a_short")
                        or cp["option_a_title"].split("—")[0].strip()[:24]
                    )
                if cp.get("option_a_desc"):
                    out["moment"]["option_a"]["desc"] = cp["option_a_desc"]
                if cp.get("option_a_en"):
                    out["moment"]["option_a"]["title_en"] = cp["option_a_en"]
                if cp.get("option_b_title"):
                    out["moment"]["option_b"]["title"] = cp["option_b_title"]
                    out["moment"]["option_b"]["short"] = (
                        cp.get("option_b_short")
                        or cp["option_b_title"].split("—")[0].strip()[:24]
                    )
                if cp.get("option_b_desc"):
                    out["moment"]["option_b"]["desc"] = cp["option_b_desc"]
                if cp.get("option_b_en"):
                    out["moment"]["option_b"]["title_en"] = cp["option_b_en"]
            elif out.get("moment", {}).get("customized"):
                d_cfg = MOMENTS.get(out.get("active_moment_id", "28"), MOMENTS["28"])
                out["moment"]["customized"] = False
                out["moment"]["title"] = d_cfg.title
                out["moment"]["title_en"] = ""
                out["moment"]["option_a"] = {
                    "id": "A",
                    "short": d_cfg.option_a_short,
                    "title": d_cfg.option_a_title,
                    "title_en": "",
                    "desc": d_cfg.option_a_desc,
                }
                out["moment"]["option_b"] = {
                    "id": "B",
                    "short": d_cfg.option_b_short,
                    "title": d_cfg.option_b_title,
                    "title_en": "",
                    "desc": d_cfg.option_b_desc,
                }
            out["match_clock"]["live_seconds"] = self._clock_seconds
            out["delay_info"] = {
                "delay_sec": clean_delay,
                "live_clock_seconds": self._clock_seconds,
                "snapshot_ts": chosen_ts,
                "delayed_clock_seconds": out["match_clock"]["seconds"],
            }
            return out

    def apply_match_feed(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Przyjmuje dane meczu w kanonicznym formacie (ze źródła zewnętrznego lub panelu admina).

        Oczekiwany format payloadu:
        {
            "home_team": str (opcjonalnie przy aktualizacji samego wyniku/zegara),
            "away_team": str (opcjonalnie przy aktualizacji samego wyniku/zegara),
            "home_score": int,
            "away_score": int,
            "clock_seconds": int (opcjonalnie),
            "minute": int (opcjonalnie),
            "clock_state": str (opcjonalnie: RUNNING|PAUSED|HALFTIME|FINISHED|1H|HT|2H|FT),
            "half": int (opcjonalnie: 1|2),
            "source": str (opcjonalnie)
        }
        """
        with self._lock:
            home_team = (
                str(payload["home_team"]).strip()
                if "home_team" in payload
                else self._match_feed["home_team"]
            )
            away_team = (
                str(payload["away_team"]).strip()
                if "away_team" in payload
                else self._match_feed["away_team"]
            )
            if not home_team or not away_team:
                raise ValueError("Wymagane są nazwy obu drużyn (home_team, away_team)")
            if home_team == away_team:
                raise ValueError("Drużyna gospodarzy i gości muszą się różnić")

            try:
                raw_home_score = (
                    payload["home_score"]
                    if "home_score" in payload
                    else self._match_feed["home_score"]
                )
                raw_away_score = (
                    payload["away_score"]
                    if "away_score" in payload
                    else self._match_feed["away_score"]
                )
                home_score = max(0, min(99, int(raw_home_score)))
                away_score = max(0, min(99, int(raw_away_score)))
            except (TypeError, ValueError) as exc:
                raise ValueError("Nieprawidłowy format wyniku (home_score, away_score)") from exc

            if bool(payload.get("reset_score", False)):
                home_score = 0
                away_score = 0

            source = str(payload.get("source", "external-feed")).strip() or "external-feed"

            prev_home = self._match_feed["home_team"]
            prev_away = self._match_feed["away_team"]
            self._match_feed = {
                "home_team": home_team,
                "away_team": away_team,
                "home_score": home_score,
                "away_score": away_score,
                "source": source,
            }
            if home_team != prev_home:
                self._rosters["home"] = get_default_squad(home_team)
            if away_team != prev_away:
                self._rosters["away"] = get_default_squad(away_team)

            if bool(payload.get("reset_counters", False)):
                for mid in MOMENT_ORDER:
                    self._participants[mid].clear()
                    self._sub_votes[mid].clear()
                    self._timeline[mid].clear()
                self._surge_count = 0
                self._last_surge_at = 0.0
                self._append_timeline_point(
                    self._active_moment_id,
                    label=self._build_clock_snapshot_locked()["formatted"],
                )

            if "clock_seconds" in payload and payload["clock_seconds"] is not None:
                try:
                    self._clock_seconds = max(0, min(180 * 60, int(payload["clock_seconds"])))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Nieprawidłowy format clock_seconds") from exc
            elif "minute" in payload and payload["minute"] is not None:
                try:
                    self._clock_seconds = max(0, min(180 * 60, int(payload["minute"]) * 60))
                except (TypeError, ValueError) as exc:
                    raise ValueError("Nieprawidłowy format minute") from exc

            if "half" in payload and payload["half"] is not None:
                self._match_half = 2 if int(payload["half"]) == 2 else 1

            raw_state = payload.get("clock_state") or payload.get("status")
            if raw_state is not None:
                norm_state = str(raw_state).strip().upper()
                alias_map = {
                    "1H": ("RUNNING", 1),
                    "FIRST_HALF": ("RUNNING", 1),
                    "2H": ("RUNNING", 2),
                    "SECOND_HALF": ("RUNNING", 2),
                    "HT": ("HALFTIME", None),
                    "HALFTIME": ("HALFTIME", None),
                    "PRZERWA": ("HALFTIME", None),
                    "FT": ("FINISHED", None),
                    "FINISHED": ("FINISHED", None),
                    "ZAKOŃCZONY": ("FINISHED", None),
                    "LIVE": ("RUNNING", None),
                    "RUNNING": ("RUNNING", None),
                    "PAUSED": ("PAUSED", None),
                    "PAUZA": ("PAUSED", None),
                }
                if norm_state in alias_map:
                    mapped_state, mapped_half = alias_map[norm_state]
                    self._clock_state = mapped_state
                    if mapped_half is not None:
                        self._match_half = mapped_half
                elif norm_state in VALID_CLOCK_STATES:
                    self._clock_state = norm_state
                else:
                    raise ValueError(f"Nieznany stan zegara: {raw_state}")

            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def set_match_mode(
        self,
        *,
        mode: str,
        reset_counters: bool = False,
        reset_score: bool = False,
        initial_seconds: int | None = None,
        clock_state: str | None = None,
        half: int | None = None,
        reseed_demo: bool = False,
        home_team: str | None = None,
        away_team: str | None = None,
    ) -> dict[str, Any]:
        norm_mode = str(mode).strip().upper()
        if norm_mode not in VALID_MATCH_MODES:
            raise ValueError(f"Nieprawidłowy tryb meczu: {mode}. Oczekiwano DEMO lub LIVE_MATCH")

        if clock_state is not None:
            norm_state = str(clock_state).strip().upper()
            if norm_state not in VALID_CLOCK_STATES:
                raise ValueError(f"Nieprawidłowy stan zegara: {clock_state}")
        else:
            norm_state = "RUNNING" if norm_mode == "LIVE_MATCH" else "PAUSED"

        with self._lock:
            if home_team is not None or away_team is not None:
                ht = str(home_team if home_team is not None else self._match_feed["home_team"]).strip()
                at = str(away_team if away_team is not None else self._match_feed["away_team"]).strip()
                if not ht or not at:
                    raise ValueError("Wymagane są nazwy obu drużyn (home_team, away_team)")
                if ht == at:
                    raise ValueError("Drużyna gospodarzy i gości muszą się różnić")
                if ht != self._match_feed["home_team"]:
                    self._rosters["home"] = get_default_squad(ht)
                if at != self._match_feed["away_team"]:
                    self._rosters["away"] = get_default_squad(at)
                self._match_feed["home_team"] = ht
                self._match_feed["away_team"] = at

            self._match_mode = norm_mode

            if initial_seconds is not None:
                self._clock_seconds = max(0, min(180 * 60, int(initial_seconds)))

            if half is not None:
                self._match_half = 2 if int(half) == 2 else 1
            elif initial_seconds is not None:
                self._match_half = 2 if (self._clock_seconds >= 45 * 60 and norm_state != "HALFTIME") else 1

            self._clock_state = norm_state

            if reset_score:
                self._match_feed["home_score"] = 0
                self._match_feed["away_score"] = 0
                if norm_mode == "LIVE_MATCH" and self._match_feed["source"] in (
                    "domyślne-dane-testowe",
                    "admin-test",
                ):
                    self._match_feed["source"] = "live-match"

            if reset_counters:
                for mid in MOMENT_ORDER:
                    self._participants[mid].clear()
                    self._sub_votes[mid].clear()
                    self._timeline[mid].clear()
                self._surge_count = 0
                self._last_surge_at = 0.0
                if norm_mode == "DEMO" and reseed_demo:
                    for mid in MOMENT_ORDER:
                        self._seed_moment(mid, count=180)
                    self._append_timeline_point(self._active_moment_id, label="Start")
                else:
                    label = self._build_clock_snapshot_locked()["formatted"]
                    self._append_timeline_point(self._active_moment_id, label=label)

            if norm_mode == "LIVE_MATCH":
                self._ensure_clock_thread_locked()

            snap = self._commit_snapshot_locked(reset_history=bool(reset_counters or reset_score))
        self._broadcast(snap)
        return snap

    def tick_clock(self, seconds: int = 1) -> dict[str, Any] | None:
        with self._lock:
            if self._match_mode != "LIVE_MATCH" or self._clock_state != "RUNNING":
                return None
            self._clock_seconds = max(0, self._clock_seconds + int(seconds))
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def update_clock(
        self,
        *,
        action: str | None = None,
        seconds: int | None = None,
        clock_state: str | None = None,
        half: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if action:
                act = str(action).strip().lower()
                if act in ("start", "resume"):
                    if self._clock_state == "HALFTIME" and self._match_half == 1:
                        self._match_half = 2
                    self._clock_state = "RUNNING"
                elif act == "pause":
                    self._clock_state = "PAUSED"
                elif act == "halftime":
                    self._clock_state = "HALFTIME"
                elif act == "second_half":
                    self._match_half = 2
                    if self._clock_seconds < 45 * 60:
                        self._clock_seconds = 45 * 60
                    self._clock_state = "RUNNING" if self._match_mode == "LIVE_MATCH" else "PAUSED"
                elif act == "finish":
                    self._clock_state = "FINISHED"
                elif act == "set_time":
                    if seconds is None:
                        raise ValueError("Wymagane pole seconds dla akcji set_time")
                    if self._match_mode == "LIVE_MATCH":
                        raise RuntimeError("Ręczna zmiana czasu w trakcie jest dostępna tylko w trybie DEMO")
                    self._clock_seconds = max(0, min(180 * 60, int(seconds)))
                else:
                    raise ValueError(f"Nieznana akcja zegara: {action}")

            if seconds is not None and not action:
                if self._match_mode == "LIVE_MATCH":
                    raise RuntimeError("Ręczne sterowanie czasem jest dostępne tylko w trybie DEMO")
                self._clock_seconds = max(0, min(180 * 60, int(seconds)))

            if half is not None:
                self._match_half = 2 if int(half) == 2 else 1

            if clock_state is not None:
                norm_state = str(clock_state).strip().upper()
                if norm_state not in VALID_CLOCK_STATES:
                    raise ValueError(f"Nieprawidłowy stan zegara: {clock_state}")
                self._clock_state = norm_state

            if self._match_mode == "LIVE_MATCH":
                self._ensure_clock_thread_locked()

            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def set_ai_commentary(self, text: str, source: str, model: str) -> dict[str, Any]:
        with self._lock:
            self._ai_commentary = {
                "text": text,
                "source": source,
                "model": model,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    @staticmethod
    def _parse_squad_entries(raw: Any, default_start_num: int = 1) -> list[dict[str, Any]]:
        items = raw if isinstance(raw, list) else [p.strip() for p in str(raw).replace("\n", ",").split(",") if p.strip()]
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(items):
            out.append(parse_player_entry(item, fallback_number=default_start_num + idx))
        return out

    @staticmethod
    def _resolve_player_in_pool(raw: Any, pool: list[dict[str, Any]]) -> dict[str, Any]:
        if isinstance(raw, dict):
            num = raw.get("number")
            name = str(raw.get("name", "")).strip()
            for p in pool:
                if (num is not None and str(p["number"]) == str(num)) or (name and p["name"].lower() == name.lower()):
                    return dict(p)
            if name:
                parsed = parse_player_entry(raw)
                return parsed
            raise ValueError("Nie znaleziono zawodnika")

        text = str(raw or "").strip()
        if not text:
            raise ValueError("Wymagane wskazanie zawodnika")
        cleaned = text.lstrip("#").strip()
        if cleaned.isdigit():
            target_num = int(cleaned)
            for p in pool:
                if p["number"] == target_num:
                    return dict(p)
        parsed = parse_player_entry(text, fallback_number=0)
        for p in pool:
            if parsed["number"] and p["number"] == parsed["number"] and p["name"].lower() == parsed["name"].lower():
                return dict(p)
            if p["name"].lower() == parsed["name"].lower() or p["name"].lower() == text.lower():
                return dict(p)
        if parsed["number"]:
            return parsed
        raise ValueError(f"Nieznany zawodnik w składzie: {text}")

    def set_rosters(
        self,
        *,
        home_starting: Any = None,
        home_bench: Any = None,
        away_starting: Any = None,
        away_bench: Any = None,
    ) -> dict[str, Any]:
        with self._lock:
            if home_starting is not None:
                parsed = self._parse_squad_entries(home_starting, default_start_num=1)
                if not parsed:
                    raise ValueError("Wyjściowa 11 gospodarzy nie może być pusta")
                self._rosters["home"]["starting"] = parsed[:15]
            if home_bench is not None:
                parsed = self._parse_squad_entries(home_bench, default_start_num=12)
                if not parsed:
                    raise ValueError("Ławka rezerwowych gospodarzy nie może być pusta")
                self._rosters["home"]["bench"] = parsed[:12]
            if away_starting is not None:
                parsed = self._parse_squad_entries(away_starting, default_start_num=1)
                if not parsed:
                    raise ValueError("Wyjściowa 11 gości nie może być pusta")
                self._rosters["away"]["starting"] = parsed[:15]
            if away_bench is not None:
                parsed = self._parse_squad_entries(away_bench, default_start_num=12)
                if not parsed:
                    raise ValueError("Ławka rezerwowych gości nie może być pusta")
                self._rosters["away"]["bench"] = parsed[:12]
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def apply_confirmed_substitution(
        self,
        *,
        side: str,
        player_out: Any,
        player_in: Any,
    ) -> dict[str, Any]:
        clean_side = str(side or "").strip().lower()
        if clean_side not in SUPPORTED_TEAMS:
            raise ValueError("Nieprawidłowa strona drużyny; oczekiwano 'home' lub 'away'")
        with self._lock:
            squad = self._rosters[clean_side]
            starting = squad["starting"]
            bench = squad["bench"]

            out_resolved = self._resolve_player_in_pool(player_out, starting)
            in_resolved = self._resolve_player_in_pool(player_in, bench)

            out_idx = next(
                (i for i, p in enumerate(starting) if p["number"] == out_resolved["number"] and p["name"] == out_resolved["name"]),
                None,
            )
            in_idx = next(
                (i for i, p in enumerate(bench) if p["number"] == in_resolved["number"] and p["name"] == in_resolved["name"]),
                None,
            )
            if out_idx is None:
                raise ValueError(f"Zawodnik {out_resolved['name']} nie znajduje się w wyjściowej 11")
            if in_idx is None:
                raise ValueError(f"Zawodnik {in_resolved['name']} nie znajduje się na ławce rezerwowych")

            starting[out_idx] = dict(in_resolved)
            bench.pop(in_idx)
            squad.setdefault("completed_substitutions", []).append(
                {
                    "player_out": dict(out_resolved),
                    "player_in": dict(in_resolved),
                    "minute": self._build_clock_snapshot_locked()["minute_display"],
                }
            )
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def set_custom_buttons(
        self,
        *,
        title: str | None = None,
        title_en: str | None = None,
        subtitle: str | None = None,
        option_a_title: str | None = None,
        option_a_short: str | None = None,
        option_a_desc: str | None = None,
        option_a_en: str | None = None,
        option_b_title: str | None = None,
        option_b_short: str | None = None,
        option_b_desc: str | None = None,
        option_b_en: str | None = None,
        reset: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if reset:
                self._custom_prompt = {}
            else:
                fields = {
                    "title": title,
                    "title_en": title_en,
                    "subtitle": subtitle,
                    "option_a_title": option_a_title,
                    "option_a_short": option_a_short,
                    "option_a_desc": option_a_desc,
                    "option_a_en": option_a_en,
                    "option_b_title": option_b_title,
                    "option_b_short": option_b_short,
                    "option_b_desc": option_b_desc,
                    "option_b_en": option_b_en,
                }
                updated: dict[str, str] = {}
                for k, v in fields.items():
                    if v is not None:
                        val = str(v).strip()
                        if val:
                            updated[k] = val
                self._custom_prompt = updated
            self._custom_prompt_seq += 1
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def submit_substitution(
        self,
        *,
        channel: str,
        player_out: Any = None,
        player_in: Any = None,
        supported_team: str | None = None,
        voter_id: str | None = None,
        moment_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        if channel not in ("stadion", "kanapa"):
            raise ValueError("Invalid channel; expected 'stadion' or 'kanapa'")
        clean_team = "home"
        if supported_team is not None and str(supported_team).strip() != "":
            norm_team = str(supported_team).strip().lower()
            if norm_team not in SUPPORTED_TEAMS:
                raise ValueError("Invalid supported_team; expected 'home' or 'away'")
            clean_team = norm_team

        has_out = player_out is not None and str(player_out).strip() != ""
        has_in = player_in is not None and str(player_in).strip() != ""
        if not has_out and not has_in:
            raise ValueError("Wymagane wskazanie zawodnika (player_out lub player_in)")

        with self._lock:
            squad = self._rosters[clean_team]
            p_out_obj = None
            if has_out:
                p_out = self._resolve_player_in_pool(player_out, squad["starting"])
                p_out_obj = {
                    "number": p_out["number"],
                    "name": p_out["name"],
                    "label": self._format_player(p_out),
                }
            p_in_obj = None
            if has_in:
                p_in = self._resolve_player_in_pool(player_in, squad["bench"])
                p_in_obj = {
                    "number": p_in["number"],
                    "name": p_in["name"],
                    "label": self._format_player(p_in),
                }

            mid = moment_id if moment_id in MOMENTS else self._active_moment_id
            vid = (voter_id or "").strip() or f"sub-{uuid.uuid4().hex[:12]}"
            self._sub_votes[mid][vid] = {
                "channel": channel,
                "team": clean_team,
                "player_out": p_out_obj,
                "player_in": p_in_obj,
            }
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap, vid

    def submit_vote(
        self,
        *,
        channel: str,
        choice: str,
        bpm: int | float | None = None,
        sector: str | None = None,
        city: str | None = None,
        place: str | None = None,
        supported_team: str | None = None,
        sub_player_out: Any = None,
        sub_player_in: Any = None,
        voter_id: str | None = None,
        moment_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        if channel not in ("stadion", "kanapa"):
            raise ValueError("Invalid channel; expected 'stadion' or 'kanapa'")
        if choice not in ("A", "B"):
            raise ValueError("Invalid choice; expected 'A' or 'B'")

        clean_support = "home"
        if supported_team is not None and str(supported_team).strip() != "":
            norm_support = str(supported_team).strip().lower()
            if norm_support not in SUPPORTED_TEAMS:
                raise ValueError("Invalid supported_team; expected 'home' or 'away'")
            clean_support = norm_support

        with self._lock:
            mid = moment_id if moment_id in MOMENTS else self._active_moment_id
            vid = (voter_id or "").strip() or f"fan-{uuid.uuid4().hex[:12]}"

            clean_sector = sector if sector in SECTORS else (SECTORS[0] if channel == "stadion" else None)
            clean_city = city if city in CITIES else (CITIES[0] if channel == "kanapa" else None)
            clean_place = place if place in COUCH_PLACES else ("dom" if channel == "kanapa" else None)

            self._participants[mid][vid] = ParticipantRecord(
                voter_id=vid,
                channel=channel,
                choice=choice,
                bpm=self._clamp_bpm(bpm),
                sector=clean_sector,
                city=clean_city,
                place=clean_place,
                supported_team=clean_support,
            )
            has_sub_out = sub_player_out is not None and str(sub_player_out).strip() != ""
            has_sub_in = sub_player_in is not None and str(sub_player_in).strip() != ""
            if has_sub_out or has_sub_in:
                squad = self._rosters[clean_support]
                p_out_obj = None
                if has_sub_out:
                    p_out = self._resolve_player_in_pool(sub_player_out, squad["starting"])
                    p_out_obj = {
                        "number": p_out["number"],
                        "name": p_out["name"],
                        "label": self._format_player(p_out),
                    }
                p_in_obj = None
                if has_sub_in:
                    p_in = self._resolve_player_in_pool(sub_player_in, squad["bench"])
                    p_in_obj = {
                        "number": p_in["number"],
                        "name": p_in["name"],
                        "label": self._format_player(p_in),
                    }
                self._sub_votes[mid][vid] = {
                    "channel": channel,
                    "team": clean_support,
                    "player_out": p_out_obj,
                    "player_in": p_in_obj,
                }
            self._append_timeline_point(mid)
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap, vid

    def update_pulse(self, *, voter_id: str, bpm: int | float) -> dict[str, Any] | None:
        with self._lock:
            mid = self._active_moment_id
            rec = self._participants[mid].get(voter_id)
            if rec is None:
                return None
            rec.bpm = self._clamp_bpm(bpm)
            rec.updated_at = self._time_fn()
            self._append_timeline_point(mid)
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def switch_moment(self, moment_id: str) -> dict[str, Any]:
        if moment_id not in MOMENTS:
            raise ValueError(f"Unknown moment_id: {moment_id}")
        with self._lock:
            self._active_moment_id = moment_id
            if self._match_mode == "DEMO":
                if moment_id == "28":
                    self._clock_seconds = 28 * 60
                    self._match_half = 1
                    self._clock_state = "PAUSED"
                elif moment_id == "45":
                    self._clock_seconds = 45 * 60
                    self._match_half = 1
                    self._clock_state = "HALFTIME"
                elif moment_id == "84":
                    self._clock_seconds = 84 * 60
                    self._match_half = 2
                    self._clock_state = "PAUSED"
            if not self._timeline[moment_id]:
                self._append_timeline_point(moment_id, label=MOMENTS[moment_id].minute)
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def simulate_crowd_surge(self, count: int = 200) -> dict[str, Any]:
        count = max(10, min(2000, int(count)))
        with self._lock:
            if self._match_mode == "LIVE_MATCH":
                raise RuntimeError("Symulacja tłumu jest zablokowana w trybie LIVE_MATCH")
            mid = self._active_moment_id
            cfg = MOMENTS[mid]
            p_stad_a, p_kan_a, mu_stad, mu_kan = cfg.surge_profile
            stad_n = int(count * 0.48)
            kan_n = count - stad_n

            surge_bpm_lift = 7.0 if mid == "84" else 4.0

            for _ in range(stad_n):
                vid = f"surge-s-{uuid.uuid4().hex[:10]}"
                sector = self._rng.choices(
                    SECTORS, weights=(0.38, 0.24, 0.20, 0.10, 0.08), k=1
                )[0]
                sector_boost = 11.0 if "Kocioł" in sector else (-5.0 if "Rodzinny" in sector else 1.0)
                choice = "A" if self._rng.random() < min(0.95, p_stad_a + 0.04) else "B"
                supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.72, 0.28), k=1)[0]
                support_boost = 3.5 if supported == "home" else 1.5
                bpm = self._clamp_bpm(self._rng.gauss(mu_stad + surge_bpm_lift + sector_boost + support_boost, 11.0))
                self._participants[mid][vid] = ParticipantRecord(
                    voter_id=vid,
                    channel="stadion",
                    choice=choice,
                    bpm=bpm,
                    sector=sector,
                    supported_team=supported,
                )
                if self._rng.random() < 0.35:
                    self._seed_sub_pair_locked(mid, vid, "stadion", supported)

            for _ in range(kan_n):
                vid = f"surge-k-{uuid.uuid4().hex[:10]}"
                city = self._rng.choices(
                    CITIES, weights=(0.25, 0.16, 0.12, 0.12, 0.11, 0.10, 0.08, 0.06), k=1
                )[0]
                place = "bar" if self._rng.random() < 0.42 else "dom"
                place_boost = 14.0 if place == "bar" else -2.0
                prob_a = min(0.92, p_kan_a + (0.10 if place == "bar" else -0.04))
                choice = "A" if self._rng.random() < prob_a else "B"
                supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.66, 0.34), k=1)[0]
                support_boost = 2.0 if supported == "home" else 0.5
                bpm = self._clamp_bpm(self._rng.gauss(mu_kan + place_boost + support_boost, 9.5))
                self._participants[mid][vid] = ParticipantRecord(
                    voter_id=vid,
                    channel="kanapa",
                    choice=choice,
                    bpm=bpm,
                    city=city,
                    place=place,
                    supported_team=supported,
                )
                if self._rng.random() < 0.35:
                    self._seed_sub_pair_locked(mid, vid, "kanapa", supported)

            self._last_surge_at = self._time_fn()
            self._surge_count += 1
            self._append_timeline_point(mid, label=f"+{count}")
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def reset_moment(self, reseed: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._match_mode == "LIVE_MATCH" and reseed:
                raise RuntimeError("Losowe dopełnianie kibiców (reseed) jest zablokowane w trybie LIVE_MATCH")
            mid = self._active_moment_id
            self._participants[mid].clear()
            self._sub_votes[mid].clear()
            self._timeline[mid].clear()
            if reseed:
                self._seed_moment(mid, count=180)
                self._append_timeline_point(mid, label="Reset")
            else:
                self._surge_count = 0
                self._last_surge_at = 0.0
                self._append_timeline_point(mid, label="0:00")
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def reset_attitude(self, *, clear_substitutions: bool = False) -> dict[str, Any]:
        """Reset tactical attitude counters (A/B signals & BPM) while keeping match teams, score, clock and custom buttons."""
        with self._lock:
            mid = self._active_moment_id
            self._participants[mid].clear()
            if clear_substitutions:
                self._sub_votes[mid].clear()
            self._timeline[mid].clear()
            self._surge_count = 0
            self._last_surge_at = 0.0
            clock_label = self._build_clock_snapshot_locked()["formatted"]
            self._append_timeline_point(mid, label=clock_label)
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap
