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


STADIUM_STANDS: tuple[str, ...] = (
    "Trybuna Północna",
    "Trybuna Południowa",
    "Trybuna Wschodnia",
    "Trybuna Zachodnia",
    "Sektor D (Kocioł)",
    "Sektor Gości",
    "Sektor Rodzinny",
    "Strefa VIP",
)

SECTORS: tuple[str, ...] = STADIUM_STANDS

TEAM_STANDS: dict[str, tuple[str, ...]] = {
    "Legia Warszawa": (
        "Trybuna Północna (Żyleta)",
        "Trybuna Południowa",
        "Trybuna Wschodnia",
        "Trybuna Zachodnia",
        "Sektor Gości",
        "Sektor Rodzinny",
        "Strefa VIP",
    ),
    "Lech Poznań": (
        "Trybuna Północna",
        "Trybuna Południowa (Kocioł)",
        "Trybuna Wschodnia",
        "Trybuna Zachodnia",
        "Sektor Gości",
        "Sektor Rodzinny",
        "Strefa VIP",
    ),
}

CITIES: tuple[str, ...] = (
    "Warszawa",
    "Kraków",
    "Gdańsk",
    "Wrocław",
    "Poznań",
    "Katowice",
    "Łódź",
    "Szczecin",
    "Inne miasto",
)

TEAM_CITIES: dict[str, tuple[str, ...]] = {
    "Polska": ("Warszawa", "Kraków", "Gdańsk", "Wrocław", "Poznań", "Katowice", "Łódź", "Szczecin", "Lublin", "Białystok"),
    "Szwecja": ("Sztokholm", "Göteborg", "Malmö", "Uppsala", "Västerås", "Örebro", "Linköping"),
    "Holandia": ("Amsterdam", "Rotterdam", "Haga", "Utrecht", "Eindhoven", "Groningen"),
    "Niemcy": ("Berlin", "Monachium", "Hamburg", "Kolonia", "Frankfurt", "Stuttgart", "Dortmund", "Lipsk"),
    "Francja": ("Paryż", "Marsylia", "Lyon", "Tuluza", "Nicea", "Lille", "Bordeaux"),
    "Hiszpania": ("Madryt", "Barcelona", "Walencja", "Sewilla", "Bilbao", "Malaga", "Saragossa"),
    "Anglia": ("Londyn", "Manchester", "Liverpool", "Birmingham", "Leeds", "Newcastle", "Bristol"),
    "Włochy": ("Rzym", "Mediolan", "Neapol", "Turyn", "Florencja", "Bolonia", "Wenecja"),
    "Portugalia": ("Lizbona", "Porto", "Braga", "Coimbra", "Faro"),
    "Dania": ("Kopenhaga", "Aarhus", "Odense", "Aalborg"),
    "Chorwacja": ("Zagrzeb", "Split", "Rijeka", "Osijek"),
    "Brazylia": ("São Paulo", "Rio de Janeiro", "Brasília", "Belo Horizonte"),
    "Argentyna": ("Buenos Aires", "Córdoba", "Rosario", "Mendoza"),
    "Belgia": ("Bruksela", "Antwerpia", "Gandawa", "Brugia"),
    "Ukraina": ("Kijów", "Lwów", "Charków", "Odessa", "Dnipro"),
    "Czechy": ("Praga", "Brno", "Ostrawa", "Pilzno"),
    "Austria": ("Wiedeń", "Graz", "Linz", "Salzburg"),
    "Szwajcaria": ("Zurych", "Genewa", "Bazylea", "Berno"),
    "Legia Warszawa": ("Warszawa", "Piaseczno", "Pruszków", "Radom", "Płock", "Siedlce", "Ostrołęka"),
    "Lech Poznań": ("Poznań", "Gniezno", "Leszno", "Piła", "Konin", "Kalisz", "Ostrów Wielkopolski"),
    "Raków Częstochowa": ("Częstochowa", "Katowice", "Kłobuck", "Myszków", "Zawiercie", "Sosnowiec"),
    "Jagiellonia Białystok": ("Białystok", "Suwałki", "Łomża", "Augustów", "Bielsk Podlaski", "Ełk"),
    "Wisła Kraków": ("Kraków", "Tarnów", "Nowy Sącz", "Wieliczka", "Oświęcim", "Zakopane"),
    "Śląsk Wrocław": ("Wrocław", "Legnica", "Wałbrzych", "Jelenia Góra", "Lubin", "Opole"),
}

COUCH_PLACES: dict[str, str] = {
    "dom": "Dom / kanapa",
    "bar": "Pub / sport bar",
    "strefa": "Strefa kibica / znajomi",
}

PLACE_ALIASES: dict[str, str] = {
    "dom": "dom",
    "home": "dom",
    "kanapa": "dom",
    "couch": "dom",
    "bar": "bar",
    "pub": "bar",
    "sport_bar": "bar",
    "sport bar": "bar",
    "strefa": "strefa",
    "strefa_kibica": "strefa",
    "znajomi": "strefa",
    "friends": "strefa",
    "fanzone": "strefa",
    "fan_zone": "strefa",
}


def get_match_stands(home_team: str) -> list[str]:
    clean = home_team.strip()
    if clean in TEAM_STANDS:
        return list(TEAM_STANDS[clean])
    low = clean.lower()
    for name, stands in TEAM_STANDS.items():
        if name.lower() == low:
            return list(stands)
    return list(STADIUM_STANDS)


def get_team_cities(team_name: str) -> list[str]:
    clean = team_name.strip()
    if clean in TEAM_CITIES:
        return list(TEAM_CITIES[clean])
    low = clean.lower()
    for name, cities in TEAM_CITIES.items():
        if name.lower() == low:
            return list(cities)
    return [c for c in CITIES if c != "Inne miasto"]


def normalize_stand(raw: Any, match_stands: list[str] | None = None) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    pool = list(match_stands or ()) + list(STADIUM_STANDS)
    low = text.lower()
    for candidate in pool:
        if candidate.lower() == low:
            return candidate
    return text[:60]


def normalize_city(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    low = text.lower()
    for c in CITIES:
        if c.lower() == low:
            return c
    for cities in TEAM_CITIES.values():
        for c in cities:
            if c.lower() == low:
                return c
    return text[:60]


def normalize_place(raw: Any) -> str | None:
    text = str(raw or "").strip().lower()
    if not text:
        return None
    if text in COUCH_PLACES:
        return text
    return PLACE_ALIASES.get(text)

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
    option_c_short: str
    option_c_title: str
    option_c_desc: str
    # Surge behavioral priors: (stadion_prob_a, kanapa_prob_a, stadion_bpm_mu, kanapa_bpm_mu)
    surge_profile: tuple[float, float, float, float]


MOMENTS: dict[str, MomentConfig] = {
    "28": MomentConfig(
        id="28",
        minute="28'",
        title="Rzut wolny na 22. metrze",
        subtitle_template="Mecz {matchup} ({score}). Faul tuż przed polem karnym — jak gramy teraz?",
        option_a_short="Atak",
        option_a_title="Atak",
        option_a_desc="Wysoki pressing i pełny atak na bramkę!",
        option_b_short="Kontrola",
        option_b_title="Kontrola",
        option_b_desc="Spokojne utrzymanie piłki i kontrola tempa",
        option_c_short="Autobus",
        option_c_title="Autobus",
        option_c_desc="Szczelna obrona wyniku, zero ryzyka",
        surge_profile=(0.64, 0.36, 126.0, 96.0),
    ),
    "45": MomentConfig(
        id="45",
        minute="45'",
        title="Przerwa — odprawa w szatni",
        subtitle_template="Do przerwy {matchup} ({score}). Jaki plan na drugą połowę?",
        option_a_short="Atak",
        option_a_title="Atak",
        option_a_desc="Wysoki pressing od 46. minuty i ofensywa!",
        option_b_short="Kontrola",
        option_b_title="Kontrola",
        option_b_desc="Mądre rozgrywanie i kontrola środka pola",
        option_c_short="Autobus",
        option_c_title="Autobus",
        option_c_desc="Szczelna defensywa i pilnowanie wyniku",
        surge_profile=(0.58, 0.32, 108.0, 84.0),
    ),
    "84": MomentConfig(
        id="84",
        minute="84'",
        title="Końcówka meczu — 6 minut do końca!",
        subtitle_template="W 84. minucie {matchup} ({score}). Idziemy po wygraną czy bronimy wyniku?",
        option_a_short="Atak",
        option_a_title="Atak",
        option_a_desc="Pełna ofensywa i walka o zwycięskiego gola!",
        option_b_short="Kontrola",
        option_b_title="Kontrola",
        option_b_desc="Utrzymanie piłki z dala od własnej bramki",
        option_c_short="Autobus",
        option_c_title="Autobus",
        option_c_desc="Parkujemy autobus, zero ryzyka do końcowego gwizdka",
        surge_profile=(0.72, 0.34, 142.0, 106.0),
    ),
}

MOMENT_ORDER: tuple[str, ...] = ("28", "45", "84")
VALID_MATCH_MODES: tuple[str, ...] = ("DEMO", "LIVE_MATCH")
VALID_CLOCK_STATES: tuple[str, ...] = ("RUNNING", "PAUSED", "HALFTIME", "FINISHED")
SUPPORTED_TEAMS: tuple[str, ...] = ("home", "away")
MAX_TAPS_PER_SECOND: int = 10
REACTION_SPIKE_WINDOW_SEC: float = 15.0
REACTION_SPIKE_THRESHOLD: int = 8
REACTION_SPIKE_COOLDOWN_SEC: float = 25.0

EMOTION_REACTIONS: dict[str, dict[str, str]] = {
    "goal": {
        "id": "goal",
        "icon": "⚽",
        "label_pl": "Gol! / Gratulacje",
        "label_en": "Goal! / Congrats",
        "moment_type": "goal",
        "spike_title_pl": "Fala radości: Gol! / Gratulacje",
        "spike_title_en": "Crowd surge: Goal! / Congrats",
    },
    "boo": {
        "id": "boo",
        "icon": "👎",
        "label_pl": "Buczenie / Faul!",
        "label_en": "Boo / Foul!",
        "moment_type": "card",
        "spike_title_pl": "Protest kibiców: Buczenie / Faul!",
        "spike_title_en": "Crowd protest: Boo / Foul!",
    },
    "gasp": {
        "id": "gasp",
        "icon": "😱",
        "label_pl": "O krok od gola!",
        "label_en": "So close!",
        "moment_type": "shot",
        "spike_title_pl": "Gorąco pod bramką: O krok od gola!",
        "spike_title_en": "Heart-stopping chance: So close!",
    },
    "cheer": {
        "id": "cheer",
        "icon": "🔥",
        "label_pl": "Jedziemy!",
        "label_en": "Let's go!",
        "moment_type": "bpm_spike",
        "spike_title_pl": "Wybuch dopingu: Jedziemy!",
        "spike_title_en": "Roar of support: Let's go!",
    },
}

REACTION_ORDER: tuple[str, ...] = ("goal", "boo", "gasp", "cheer")

VOTE_SCENARIOS: dict[str, dict[str, Any]] = {
    "foul": {
        "id": "foul",
        "icon": "⚠️",
        "label_pl": "Faul",
        "label_en": "Foul",
        "title": "Faul na boisku — co powinien zrobić sędzia?",
        "title_en": "Foul on the pitch — what's the call?",
        "subtitle": "Daj znać, co widzisz na boisku.",
        "subtitle_en": "Tell us what you saw on the pitch.",
        "option_a_title": "Nic (gramy dalej)",
        "option_a_short": "Nic",
        "option_a_desc": "Czysta walka bark w bark — gramy dalej",
        "option_a_en": "Play on (no card)",
        "option_a_desc_en": "Fair challenge — keep playing",
        "option_b_title": "Żółta kartka",
        "option_b_short": "Żółta kartka",
        "option_b_desc": "Wyraźny faul — należy się żółta kartka",
        "option_b_en": "Yellow card",
        "option_b_desc_en": "Clear foul — book him",
        "option_c_title": "Czerwona kartka",
        "option_c_short": "Czerwona kartka",
        "option_c_desc": "Brutalne wejście — wyrzucenie z boiska!",
        "option_c_en": "Red card",
        "option_c_desc_en": "Reckless tackle — send him off!",
    },
    "var": {
        "id": "var",
        "icon": "📺",
        "label_pl": "Kontrowersja / VAR",
        "label_en": "VAR / Penalty",
        "title": "Kontrowersja w polu karnym — decyzja VAR!",
        "title_en": "Box controversy — VAR decision!",
        "subtitle": "Sędzia sprawdza akcję — jaka jest Twoja decyzja?",
        "subtitle_en": "Ref is checking the monitor — what's your call?",
        "option_a_title": "Brak karnego",
        "option_a_short": "Brak karnego",
        "option_a_desc": "Czysta interwencja — gramy dalej",
        "option_a_en": "No penalty",
        "option_a_desc_en": "Clean challenge in the box",
        "option_b_title": "Rzut karny",
        "option_b_short": "Rzut karny",
        "option_b_desc": "Faul w szesnastce — wskazujemy na wapno!",
        "option_b_en": "Penalty kick",
        "option_b_desc_en": "Foul in the box — point to the spot!",
        "option_c_title": "Spalony / Anuluj",
        "option_c_short": "Spalony / Anuluj",
        "option_c_desc": "Spalony lub faul w ataku — anulować akcję",
        "option_c_en": "Offside / Disallow",
        "option_c_desc_en": "Offside or attacking foul — cancel it",
    },
    "chance": {
        "id": "chance",
        "icon": "🎯",
        "label_pl": "Sytuacja podbramkowa",
        "label_en": "Big chance",
        "title": "Gorąco pod bramką — co teraz?",
        "title_en": "Big chance in the box — what next?",
        "subtitle": "Podpowiedz drużynie w kluczowej akcji!",
        "subtitle_en": "Call the play right now!",
        "option_a_title": "Strzelaj od razu!",
        "option_a_short": "Strzelaj",
        "option_a_desc": "Uderzenie z pierwszej piłki na bramkę",
        "option_a_en": "Shoot now!",
        "option_a_desc_en": "First-time strike at goal",
        "option_b_title": "Podaj na bok",
        "option_b_short": "Podaj",
        "option_b_desc": "Wyłóż koledze na czystą pozycję",
        "option_b_en": "Square the ball",
        "option_b_desc_en": "Pass to the open teammate",
        "option_c_title": "Wrzutka w pole karne",
        "option_c_short": "Wrzutka",
        "option_c_desc": "Dośrodkowanie na głowę napastnika",
        "option_c_en": "Cross into the box",
        "option_c_desc_en": "Whip a cross for the striker",
    },
    "tactics": {
        "id": "tactics",
        "icon": "🧭",
        "label_pl": "Taktyka: Atak / Kontrola / Autobus",
        "label_en": "Tactics: Attack / Control / Bus",
        "title": "Zmiana taktyki — jak gramy teraz?",
        "title_en": "Tactical shift — how should we play?",
        "subtitle": "Daj znać trenerowi, jaki plan na kolejne minuty.",
        "subtitle_en": "Tell the coach the game plan for the next minutes.",
        "option_a_title": "Atak",
        "option_a_short": "Atak",
        "option_a_desc": "Wysoki pressing i pełny atak na bramkę",
        "option_a_en": "Attack",
        "option_a_desc_en": "High press and full attack",
        "option_b_title": "Kontrola",
        "option_b_short": "Kontrola",
        "option_b_desc": "Spokojne utrzymanie piłki i kontrola tempa",
        "option_b_en": "Control",
        "option_b_desc_en": "Keep possession and control the tempo",
        "option_c_title": "Autobus",
        "option_c_short": "Autobus",
        "option_c_desc": "Szczelna defensywa i obrona wyniku",
        "option_c_en": "Bus",
        "option_c_desc_en": "Park the bus and protect the score",
    },
    "yesno": {
        "id": "yesno",
        "icon": "⚖️",
        "label_pl": "Szybka decyzja: Tak / Nie (2 opcje)",
        "label_en": "Quick call: Yes / No (2 options)",
        "title": "Szybka decyzja kibiców — Tak czy Nie?",
        "title_en": "Quick fan call — Yes or No?",
        "subtitle": "Wybierz jedną z 2 opcji — trzeci przycisk znika automatycznie.",
        "subtitle_en": "Pick one of 2 options — the 3rd button hides automatically.",
        "option_a_title": "Tak",
        "option_a_short": "Tak",
        "option_a_desc": "Zdecydowanie tak — słuszna decyzja",
        "option_a_en": "Yes",
        "option_a_desc_en": "Definitely yes — right call",
        "option_b_title": "Nie",
        "option_b_short": "Nie",
        "option_b_desc": "Nie zgadzam się — inna decyzja",
        "option_b_en": "No",
        "option_b_desc_en": "No way — wrong call",
    },
}

SCENARIO_ORDER: tuple[str, ...] = ("foul", "var", "chance", "tactics", "yesno")


@dataclass
class ParticipantRecord:
    voter_id: str
    channel: str  # "stadion" | "kanapa"
    choice: str  # "A" | "B" | "C"
    bpm: int | None
    sector: str | None = None
    city: str | None = None
    place: str | None = None  # "dom" | "bar"
    supported_team: str = "home"  # "home" | "away"
    updated_at: float = field(default_factory=time.time)


DEMO_MATCH_STATS: dict[str, dict[str, dict[str, int]]] = {
    "28": {
        "home": {"possession": 53, "shots": 7, "shots_on_target": 3, "corners": 4, "yellow_cards": 1, "red_cards": 0},
        "away": {"possession": 47, "shots": 6, "shots_on_target": 2, "corners": 3, "yellow_cards": 1, "red_cards": 0},
    },
    "45": {
        "home": {"possession": 51, "shots": 10, "shots_on_target": 4, "corners": 5, "yellow_cards": 1, "red_cards": 0},
        "away": {"possession": 49, "shots": 9, "shots_on_target": 4, "corners": 4, "yellow_cards": 2, "red_cards": 0},
    },
    "84": {
        "home": {"possession": 55, "shots": 16, "shots_on_target": 7, "corners": 8, "yellow_cards": 2, "red_cards": 0},
        "away": {"possession": 45, "shots": 12, "shots_on_target": 5, "corners": 5, "yellow_cards": 3, "red_cards": 0},
    },
}

KEY_MOMENT_ICONS: dict[str, str] = {
    "goal": "⚽",
    "shot": "🎯",
    "card": "🟨",
    "red_card": "🟥",
    "substitution": "🔁",
    "bpm_spike": "🔥",
    "free_kick": "⚡",
    "tactical": "📣",
}


def _zero_match_stats() -> dict[str, dict[str, int]]:
    return {
        "home": {"possession": 50, "shots": 0, "shots_on_target": 0, "corners": 0, "yellow_cards": 0, "red_cards": 0},
        "away": {"possession": 50, "shots": 0, "shots_on_target": 0, "corners": 0, "yellow_cards": 0, "red_cards": 0},
    }


def _build_replay_data(event_type: str, team_side: str, title: str, description: str) -> dict[str, Any]:
    attack_right = team_side != "away"
    if event_type == "goal":
        pts = (
            {"start_x": 58, "start_y": 54, "mid_x": 79, "mid_y": 36, "end_x": 96, "end_y": 50}
            if attack_right
            else {"start_x": 42, "start_y": 46, "mid_x": 21, "mid_y": 64, "end_x": 4, "end_y": 50}
        )
        steps = [
            "Szybkie otwarcie akcji ze środka pola",
            "Dynamiczne dogranie w pole karne przeciwnika",
            f"GOL! {title} — eksplozja radości na trybunach!",
        ]
        zone = "pole karne — bramka"
    elif event_type == "shot":
        pts = (
            {"start_x": 66, "start_y": 62, "mid_x": 81, "mid_y": 48, "end_x": 94, "end_y": 44}
            if attack_right
            else {"start_x": 34, "start_y": 38, "mid_x": 19, "mid_y": 52, "end_x": 6, "end_y": 56}
        )
        steps = [
            "Wypracowanie przestrzeni przed szesnastką",
            "Mocne uderzenie w światło bramki",
            description or "Groźny strzał — puls kibiców gwałtownie rośnie!",
        ]
        zone = "strefa strzału"
    elif event_type in ("card", "red_card"):
        pts = {"start_x": 48, "start_y": 60, "mid_x": 54, "mid_y": 54, "end_x": 56, "end_y": 50}
        steps = [
            "Ostre starcie w walce o piłkę",
            "Gwizdek sędziego i przerwanie gry",
            description or f"Upomnienie kartkowe — {title}",
        ]
        zone = "środek boiska"
    elif event_type == "substitution":
        pts = {"start_x": 50, "start_y": 92, "mid_x": 50, "mid_y": 66, "end_x": 56, "end_y": 48}
        steps = [
            "Decyzja sztabu szkoleniowego przy linii bocznej",
            "Zmiana taktyczna i świeże siły na murawie",
            description or title,
        ]
        zone = "linia boczna — zmiana"
    elif event_type == "free_kick":
        pts = (
            {"start_x": 74, "start_y": 34, "mid_x": 86, "mid_y": 40, "end_x": 95, "end_y": 49}
            if attack_right
            else {"start_x": 26, "start_y": 66, "mid_x": 14, "mid_y": 60, "end_x": 5, "end_y": 51}
        )
        steps = [
            "Ustawienie piłki na 22. metrze i mur obrońców",
            "Cisza na stadionie przed rozbiegiem",
            description or "Mocne dośrodkowanie / uderzenie ze stałego fragmentu!",
        ]
        zone = "22. metr — rzut wolny"
    else:
        pts = (
            {"start_x": 38, "start_y": 52, "mid_x": 64, "mid_y": 40, "end_x": 86, "end_y": 50}
            if attack_right
            else {"start_x": 62, "start_y": 48, "mid_x": 36, "mid_y": 60, "end_x": 14, "end_y": 50}
        )
        steps = [
            "Wysoki pressing i narastająca presja trybun",
            "Gwałtowny skok tętna kibiców na stadionie",
            description or title,
        ]
        zone = "całe boisko — skok emocji"

    return {
        "zone": zone,
        **pts,
        "steps": steps,
    }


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
        self._tap_buckets: dict[str, dict[tuple[str, str, str], int]] = {
            mid: {} for mid in MOMENT_ORDER
        }
        self._fan_tap_totals: dict[str, dict[str, int]] = {
            mid: {} for mid in MOMENT_ORDER
        }
        self._tap_events: dict[str, deque[tuple[float, int, str, str, str]]] = {
            mid: deque() for mid in MOMENT_ORDER
        }
        self._fan_tap_window: dict[str, deque[tuple[float, int]]] = {}
        self._reaction_events: list[dict[str, Any]] = []
        self._reaction_totals: dict[str, dict[str, int]] = {
            rid: {"total": 0, "stadion": 0, "kanapa": 0} for rid in REACTION_ORDER
        }
        self._reaction_window: deque[tuple[float, str, int, str, int, str]] = deque()
        self._reaction_rate_window: dict[str, deque[tuple[float, int]]] = {}
        self._reaction_spike_moments: dict[str, tuple[float, str]] = {}
        self._sub_votes: dict[str, dict[str, dict[str, Any]]] = {
            mid: {} for mid in MOMENT_ORDER
        }
        self._rosters: dict[str, dict[str, Any]] = {
            "home": get_default_squad(self._match_feed["home_team"]),
            "away": get_default_squad(self._match_feed["away_team"]),
        }
        self._custom_prompt: dict[str, str] = {}
        self._custom_prompt_seq: int = 0
        self._active_scenario_id: str = "default"
        self._scenario_seq: int = 0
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
        self._match_stats: dict[str, dict[str, int]] = (
            self._demo_stats_for_moment(self._active_moment_id)
            if seed_on_init
            else _zero_match_stats()
        )
        self._key_moments: list[dict[str, Any]] = []
        self._peak_emotions: list[dict[str, Any]] = []
        if seed_on_init:
            for mid in MOMENT_ORDER:
                self._seed_moment(mid, count=180)
            self._append_timeline_point(self._active_moment_id, label="Start")
            self._key_moments = self._build_demo_key_moments_locked(self._active_moment_id)
            self._seed_peak_emotions_locked()
        self._commit_snapshot_locked(reset_history=True)

    def _clear_taps_locked(self, moment_id: str | None = None) -> None:
        if moment_id is None:
            for mid in MOMENT_ORDER:
                self._tap_buckets[mid].clear()
                self._fan_tap_totals[mid].clear()
                self._tap_events[mid].clear()
            self._fan_tap_window.clear()
        else:
            self._tap_buckets[moment_id].clear()
            self._fan_tap_totals[moment_id].clear()
            self._tap_events[moment_id].clear()
            self._fan_tap_window.clear()

    def _clear_reactions_locked(self) -> None:
        self._reaction_events.clear()
        for rid in REACTION_ORDER:
            self._reaction_totals[rid] = {"total": 0, "stadion": 0, "kanapa": 0}
        self._reaction_window.clear()
        self._reaction_rate_window.clear()
        self._reaction_spike_moments.clear()

    def _apply_reaction_rate_limit_locked(self, fan_id: str, requested_taps: int) -> tuple[int, int]:
        req = max(0, int(requested_taps))
        if req <= 0:
            return 0, 0
        now = float(self._time_fn())
        win = self._reaction_rate_window.setdefault(fan_id, deque())
        while win and (now - win[0][0]) >= 1.0:
            win.popleft()
        used = sum(cnt for _, cnt in win)
        allowed = max(0, MAX_TAPS_PER_SECOND - used)
        accepted = min(req, allowed)
        dropped = req - accepted
        if accepted > 0:
            win.append((now, accepted))
        return accepted, dropped

    def _compute_reaction_stats_locked(self) -> dict[str, Any]:
        now = float(self._time_fn())
        while self._reaction_window and (now - self._reaction_window[0][0]) > REACTION_SPIKE_WINDOW_SEC:
            self._reaction_window.popleft()

        recent_counts: dict[str, int] = {rid: 0 for rid in REACTION_ORDER}
        for _ts, rid, cnt, _ch, _ms, _mc in self._reaction_window:
            if rid in recent_counts:
                recent_counts[rid] += cnt

        totals_out: dict[str, dict[str, Any]] = {}
        total_all = 0
        stad_all = 0
        kan_all = 0
        for rid in REACTION_ORDER:
            meta = EMOTION_REACTIONS[rid]
            t = self._reaction_totals[rid]
            total_all += t["total"]
            stad_all += t["stadion"]
            kan_all += t["kanapa"]
            totals_out[rid] = {
                "id": rid,
                "icon": meta["icon"],
                "label_pl": meta["label_pl"],
                "label_en": meta["label_en"],
                "total": t["total"],
                "stadion": t["stadion"],
                "kanapa": t["kanapa"],
                "recent_15s": recent_counts[rid],
            }

        replay_candidates = [
            {
                "id": km["id"],
                "reaction_type": km.get("reaction_type", ""),
                "reaction_count": km.get("reaction_count", 0),
                "clock": km.get("clock", ""),
                "minute": km.get("minute", ""),
                "title": km.get("title", ""),
                "created_ts": km.get("created_ts", 0.0),
            }
            for km in self._key_moments
            if km.get("source") == "reaction_spike"
        ]

        return {
            "total_reactions": total_all,
            "stadion_reactions": stad_all,
            "kanapa_reactions": kan_all,
            "spike_threshold": REACTION_SPIKE_THRESHOLD,
            "spike_window_sec": REACTION_SPIKE_WINDOW_SEC,
            "totals": totals_out,
            "recent_events": [dict(ev) for ev in self._reaction_events[-15:]],
            "replay_candidates": replay_candidates,
        }

    def _apply_tap_rate_limit_locked(self, fan_id: str, requested_taps: int) -> tuple[int, int]:
        req = max(0, int(requested_taps))
        if req <= 0:
            return 0, 0
        now = float(self._time_fn())
        win = self._fan_tap_window.setdefault(fan_id, deque())
        while win and (now - win[0][0]) >= 1.0:
            win.popleft()
        used = sum(cnt for _, cnt in win)
        allowed = max(0, MAX_TAPS_PER_SECOND - used)
        accepted = min(req, allowed)
        dropped = req - accepted
        if accepted > 0:
            win.append((now, accepted))
        return accepted, dropped

    def _record_taps_locked(
        self,
        *,
        moment_id: str,
        fan_id: str,
        channel: str,
        supported_team: str,
        choice: str,
        count: int,
        enforce_limit: bool = True,
    ) -> tuple[int, int]:
        if enforce_limit:
            accepted, dropped = self._apply_tap_rate_limit_locked(fan_id, count)
        else:
            accepted, dropped = max(0, int(count)), 0
        if accepted > 0:
            key = (channel, supported_team, choice)
            self._tap_buckets[moment_id][key] = self._tap_buckets[moment_id].get(key, 0) + accepted
            self._fan_tap_totals[moment_id][fan_id] = self._fan_tap_totals[moment_id].get(fan_id, 0) + accepted
            now = float(self._time_fn())
            evq = self._tap_events[moment_id]
            evq.append((now, accepted, channel, supported_team, choice))
            while evq and (now - evq[0][0]) > 60.0:
                evq.popleft()
        return accepted, dropped

    def _compute_tap_stats_locked(
        self, moment_id: str, home_team: str, away_team: str
    ) -> dict[str, Any]:
        buckets = self._tap_buckets.get(moment_id, {})

        def sum_taps(ch: str | None = None, team: str | None = None, choice: str | None = None) -> int:
            total = 0
            for (b_ch, b_team, b_choice), cnt in buckets.items():
                if ch is not None and b_ch != ch:
                    continue
                if team is not None and b_team != team:
                    continue
                if choice is not None and b_choice != choice:
                    continue
                total += cnt
            return total

        now = float(self._time_fn())
        evq = self._tap_events.get(moment_id, deque())
        while evq and (now - evq[0][0]) > 60.0:
            evq.popleft()

        def rate_for(ch: str | None = None) -> tuple[float, int]:
            last_5s = 0
            last_60s = 0
            for ts, cnt, e_ch, _e_team, _e_choice in evq:
                if ch is not None and e_ch != ch:
                    continue
                age = now - ts
                if age <= 60.0:
                    last_60s += cnt
                    if age <= 5.0:
                        last_5s += cnt
            return round(last_5s / 5.0, 1), last_60s

        all_tps, all_tpm = rate_for(None)
        stad_tps, stad_tpm = rate_for("stadion")
        kan_tps, kan_tpm = rate_for("kanapa")

        return {
            "total_taps": sum_taps(),
            "taps_a": sum_taps(choice="A"),
            "taps_b": sum_taps(choice="B"),
            "taps_c": sum_taps(choice="C"),
            "taps_per_sec": all_tps,
            "taps_per_min": all_tpm,
            "rate_limit_per_sec": MAX_TAPS_PER_SECOND,
            "stadion": {
                "total_taps": sum_taps(ch="stadion"),
                "taps_a": sum_taps(ch="stadion", choice="A"),
                "taps_b": sum_taps(ch="stadion", choice="B"),
                "taps_c": sum_taps(ch="stadion", choice="C"),
                "taps_per_sec": stad_tps,
                "taps_per_min": stad_tpm,
            },
            "kanapa": {
                "total_taps": sum_taps(ch="kanapa"),
                "taps_a": sum_taps(ch="kanapa", choice="A"),
                "taps_b": sum_taps(ch="kanapa", choice="B"),
                "taps_c": sum_taps(ch="kanapa", choice="C"),
                "taps_per_sec": kan_tps,
                "taps_per_min": kan_tpm,
            },
            "by_team": {
                "home": {
                    "team": home_team,
                    "flag": get_team_flag(home_team),
                    "total_taps": sum_taps(team="home"),
                    "taps_a": sum_taps(team="home", choice="A"),
                    "taps_b": sum_taps(team="home", choice="B"),
                    "taps_c": sum_taps(team="home", choice="C"),
                    "stadion_taps": sum_taps(ch="stadion", team="home"),
                    "kanapa_taps": sum_taps(ch="kanapa", team="home"),
                },
                "away": {
                    "team": away_team,
                    "flag": get_team_flag(away_team),
                    "total_taps": sum_taps(team="away"),
                    "taps_a": sum_taps(team="away", choice="A"),
                    "taps_b": sum_taps(team="away", choice="B"),
                    "taps_c": sum_taps(team="away", choice="C"),
                    "stadion_taps": sum_taps(ch="stadion", team="away"),
                    "kanapa_taps": sum_taps(ch="kanapa", team="away"),
                },
            },
        }

    @staticmethod
    def _demo_stats_for_moment(moment_id: str) -> dict[str, dict[str, int]]:
        preset = DEMO_MATCH_STATS.get(moment_id, DEMO_MATCH_STATS["28"])
        return {
            "home": dict(preset["home"]),
            "away": dict(preset["away"]),
        }

    def _build_demo_key_moments_locked(self, moment_id: str) -> list[dict[str, Any]]:
        ht = self._match_feed["home_team"]
        at = self._match_feed["away_team"]
        hf = get_team_flag(ht)
        af = get_team_flag(at)
        base_ts = float(self._time_fn()) - 180.0
        h_star = self._rosters["home"]["starting"][-2]["name"] if len(self._rosters["home"]["starting"]) >= 2 else ht
        a_star = self._rosters["away"]["starting"][-2]["name"] if len(self._rosters["away"]["starting"]) >= 2 else at
        h_bench = self._rosters["home"]["bench"][-1]["name"] if self._rosters["home"]["bench"] else "Rezerwowy"

        all_demo = [
            (
                12,
                "goal",
                "home",
                f"Gol dla {ht}! {h_star} otwiera wynik",
                f"Dynamiczna akcja prawym skrzydłem i precyzyjne wykończenie {h_star} — eksplozja radości na trybunach!",
                "1 : 0",
                148.0,
                114.0,
                166,
            ),
            (
                21,
                "goal",
                "away",
                f"Wyrównanie {at} — {a_star} trafia z 14. metra",
                f"Szybka kontra {at} i mocny strzał przy słupku — napięcie na stadionie sięga zenitu.",
                "1 : 1",
                139.0,
                108.0,
                158,
            ),
            (
                25,
                "card",
                "away",
                f"Żółta kartka dla {at} za przerwanie kontry",
                "Taktyczny faul tuż przed polem karnym po rajdzie skrzydłem — gwizdy trybun.",
                "1 : 1",
                126.0,
                96.0,
                142,
            ),
            (
                28,
                "free_kick",
                "home",
                "Rzut wolny na 22. metrze — szczyt napięcia!",
                f"Piłka ustawiona naprzeciwko bramki {at} — trybuny (132 BPM) domagają się bezpośredniego strzału!",
                "1 : 1",
                134.0,
                99.0,
                154,
            ),
            (
                39,
                "shot",
                "home",
                f"Groźny strzał w poprzeczkę ({ht})",
                f"Potężne uderzenie z dystansu wstrząsnęło poprzeczką bramki {at} — stadion na nogach!",
                "1 : 1",
                141.0,
                104.0,
                162,
            ),
            (
                62,
                "substitution",
                "home",
                f"Zmiana taktyczna {ht}: wchodzi {h_bench}",
                "Świeże siły w ofensywie — kibice na trybunach i kanapie nagradzają decyzję brawami.",
                f"{self._match_feed['home_score']} : {self._match_feed['away_score']}",
                128.0,
                97.0,
                146,
            ),
            (
                76,
                "shot",
                "away",
                f"Świetna interwencja bramkarza po strzale {at}",
                "Obrona na linii bramkowej ratuje remis — gwałtowny skok tętna w obu obozach!",
                f"{self._match_feed['home_score']} : {self._match_feed['away_score']}",
                146.0,
                112.0,
                169,
            ),
            (
                83,
                "bpm_spike",
                "both",
                "Wrzenie na trybunach — końcówka meczu!",
                "Ponad 144 BPM na stadionie i szturm na bramkę w ostatnich minutach spotkania.",
                f"{self._match_feed['home_score']} : {self._match_feed['away_score']}",
                147.0,
                110.0,
                172,
            ),
        ]

        max_min = 28 if moment_id == "28" else (45 if moment_id == "45" else 90)
        out: list[dict[str, Any]] = []
        for idx, (m_min, ev_type, side, title, desc, score_str, s_bpm, k_bpm, peak) in enumerate(all_demo):
            if m_min > max_min:
                continue
            t_name = ht if side == "home" else (at if side == "away" else f"{ht} vs {at}")
            t_flag = hf if side == "home" else (af if side == "away" else "🔥")
            out.append(
                {
                    "id": f"km-demo-{moment_id}-{idx + 1}",
                    "type": ev_type,
                    "icon": KEY_MOMENT_ICONS.get(ev_type, "⚡"),
                    "minute": f"{m_min}'",
                    "clock": f"{m_min:02d}:00",
                    "team": side,
                    "team_name": t_name,
                    "team_flag": t_flag,
                    "title": title,
                    "description": desc,
                    "score": score_str,
                    "stadion_bpm": s_bpm,
                    "kanapa_bpm": k_bpm,
                    "peak_bpm": peak,
                    "created_ts": base_ts + idx,
                    "replay": _build_replay_data(ev_type, side, title, desc),
                }
            )
        return out

    def _seed_peak_emotions_locked(self) -> None:
        self._peak_emotions = [
            {
                "minute": km["minute"],
                "clock": km["clock"],
                "label": km["title"],
                "stadion_bpm": km["stadion_bpm"],
                "kanapa_bpm": km["kanapa_bpm"],
                "peak_bpm": km["peak_bpm"],
                "tension_index": min(99, max(45, int(round((km["peak_bpm"] - 65) * 0.85)))),
                "votes": len(self._participants[self._active_moment_id]),
            }
            for km in sorted(self._key_moments, key=lambda x: x["peak_bpm"], reverse=True)[:4]
        ]

    def _record_peak_emotion_locked(
        self,
        label: str,
        stadion_stats: dict[str, Any],
        kanapa_stats: dict[str, Any],
        tension: dict[str, Any],
        total_votes: int,
    ) -> None:
        peak_bpm = max(int(stadion_stats.get("peak_bpm") or 0), int(kanapa_stats.get("peak_bpm") or 0))
        if peak_bpm <= 0 and total_votes <= 0:
            return
        clock = self._build_clock_snapshot_locked()
        entry = {
            "minute": clock["minute_display"],
            "clock": clock["formatted"],
            "label": label,
            "stadion_bpm": float(stadion_stats.get("avg_bpm") or 0.0),
            "kanapa_bpm": float(kanapa_stats.get("avg_bpm") or 0.0),
            "peak_bpm": peak_bpm,
            "tension_index": int(tension.get("index") or 0),
            "votes": int(total_votes),
        }
        # Avoid spamming duplicates at the exact same minute+label
        self._peak_emotions = [
            e for e in self._peak_emotions if not (e["minute"] == entry["minute"] and e["label"] == entry["label"])
        ]
        self._peak_emotions.append(entry)
        self._peak_emotions.sort(
            key=lambda e: (e["peak_bpm"], e["tension_index"], e["stadion_bpm"]),
            reverse=True,
        )
        self._peak_emotions = self._peak_emotions[:6]

    def _append_key_moment_locked(
        self,
        *,
        event_type: str,
        title: str,
        description: str = "",
        team: str = "home",
        minute: str | None = None,
        peak_bpm: int | None = None,
    ) -> dict[str, Any]:
        clean_type = str(event_type or "tactical").strip().lower()
        if clean_type not in KEY_MOMENT_ICONS:
            clean_type = "tactical"
        clean_side = str(team or "home").strip().lower()
        if clean_side not in ("home", "away", "both"):
            clean_side = "home"

        ht = self._match_feed["home_team"]
        at = self._match_feed["away_team"]
        t_name = ht if clean_side == "home" else (at if clean_side == "away" else f"{ht} vs {at}")
        t_flag = get_team_flag(ht) if clean_side == "home" else (get_team_flag(at) if clean_side == "away" else "🔥")
        clock = self._build_clock_snapshot_locked()
        mid = self._active_moment_id
        records = list(self._participants[mid].values())
        stad = self._compute_group_stats([r for r in records if r.channel == "stadion"])
        kan = self._compute_group_stats([r for r in records if r.channel == "kanapa"])
        tension = self._compute_tension(stad, kan)

        computed_peak = (
            int(peak_bpm)
            if peak_bpm is not None
            else max(int(stad["peak_bpm"]), int(kan["peak_bpm"]), int(round(stad["avg_bpm"] or 118)))
        )
        km = {
            "id": f"km-{uuid.uuid4().hex[:10]}",
            "type": clean_type,
            "icon": KEY_MOMENT_ICONS[clean_type],
            "minute": str(minute).strip() if minute else clock["minute_display"],
            "clock": clock["formatted"],
            "team": clean_side,
            "team_name": t_name,
            "team_flag": t_flag,
            "title": str(title).strip() or "Kluczowy moment meczu",
            "description": str(description).strip() or f"{t_name} — {clock['formatted']}",
            "score": f"{self._match_feed['home_score']} : {self._match_feed['away_score']}",
            "stadion_bpm": stad["avg_bpm"],
            "kanapa_bpm": kan["avg_bpm"],
            "peak_bpm": computed_peak,
            "created_ts": float(self._time_fn()),
            "replay": _build_replay_data(clean_type, clean_side, title, description),
        }
        self._key_moments.append(km)
        if len(self._key_moments) > 30:
            del self._key_moments[0 : len(self._key_moments) - 30]
        self._record_peak_emotion_locked(km["title"], stad, kan, tension, len(records))
        return km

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

    def _pick_seeded_stand_locked(self, supported: str) -> str:
        stands = get_match_stands(self._match_feed["home_team"])
        weights: list[float] = []
        for s in stands:
            low = s.lower()
            if supported == "away" and "gości" in low:
                weights.append(0.42)
            elif supported == "home" and ("kocioł" in low or "żyleta" in low or "północna" in low):
                weights.append(0.26)
            elif "wschodnia" in low or "zachodnia" in low or "południowa" in low:
                weights.append(0.18)
            elif "vip" in low:
                weights.append(0.06)
            elif "gości" in low:
                weights.append(0.03)
            else:
                weights.append(0.10)
        return self._rng.choices(stands, weights=weights, k=1)[0]

    def _pick_seeded_city_locked(self, supported: str) -> str:
        team_name = self._match_feed["home_team"] if supported == "home" else self._match_feed["away_team"]
        team_cities = get_team_cities(team_name)
        if not team_cities:
            return CITIES[0]
        weights = [max(1.0, len(team_cities) - i * 0.7) for i in range(len(team_cities))]
        return self._rng.choices(team_cities, weights=weights, k=1)[0]

    def _seed_moment(self, moment_id: str, count: int = 180) -> None:
        cfg = MOMENTS[moment_id]
        p_stad_a, p_kan_a, mu_stad, mu_kan = cfg.surge_profile
        stad_count = int(count * 0.48)
        kan_count = count - stad_count

        for _ in range(stad_count):
            vid = f"seed-s-{uuid.uuid4().hex[:10]}"
            supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.70, 0.30), k=1)[0]
            sector = self._pick_seeded_stand_locked(supported)
            sector_boost = (
                9.0
                if ("Kocioł" in sector or "Żyleta" in sector or "Północna" in sector)
                else (-6.0 if "Rodzinny" in sector else 0.0)
            )
            r_choice = self._rng.random()
            if r_choice < p_stad_a:
                choice = "A"
            elif self._has_option_c_locked() and r_choice >= p_stad_a + (1.0 - p_stad_a) * 0.52:
                choice = "C"
            else:
                choice = "B"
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
            self._record_taps_locked(
                moment_id=moment_id,
                fan_id=vid,
                channel="stadion",
                supported_team=supported,
                choice=choice,
                count=self._rng.randint(2, 7),
                enforce_limit=False,
            )
            if self._rng.random() < 0.35:
                self._seed_sub_pair_locked(moment_id, vid, "stadion", supported)

        for _ in range(kan_count):
            vid = f"seed-k-{uuid.uuid4().hex[:10]}"
            supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.64, 0.36), k=1)[0]
            city = self._pick_seeded_city_locked(supported)
            place = self._rng.choices(("dom", "bar", "strefa"), weights=(0.54, 0.28, 0.18), k=1)[0]
            place_boost = 13.0 if place == "bar" else (8.0 if place == "strefa" else -3.0)
            prob_a = min(0.95, p_kan_a + (0.10 if place == "bar" else (0.06 if place == "strefa" else -0.02)))
            r_choice = self._rng.random()
            if r_choice < prob_a:
                choice = "A"
            elif self._has_option_c_locked() and r_choice >= prob_a + (1.0 - prob_a) * 0.45:
                choice = "C"
            else:
                choice = "B"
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
            self._record_taps_locked(
                moment_id=moment_id,
                fan_id=vid,
                channel="kanapa",
                supported_team=supported,
                choice=choice,
                count=self._rng.randint(1, 5),
                enforce_limit=False,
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

    def _has_option_c_locked(self) -> bool:
        if not self._custom_prompt:
            return True
        return bool(self._custom_prompt.get("option_c_title"))

    def _compute_group_stats(
        self, records: list[ParticipantRecord], has_option_c: bool = False
    ) -> dict[str, Any]:
        total = len(records)
        count_a = sum(1 for r in records if r.choice == "A")
        count_b = sum(1 for r in records if r.choice == "B")
        count_c = sum(1 for r in records if r.choice == "C")
        if not total:
            pct_a = 0.0
            pct_b = 0.0
            pct_c = 0.0
        elif has_option_c or count_c > 0:
            pct_a = round((count_a / total) * 100, 1)
            pct_b = round((count_b / total) * 100, 1)
            pct_c = round(max(0.0, 100.0 - pct_a - pct_b), 1)
        else:
            pct_a = round((count_a / total) * 100, 1)
            pct_b = round(100.0 - pct_a, 1)
            pct_c = 0.0
        bpms = [r.bpm for r in records if r.bpm is not None]
        avg_bpm = round(sum(bpms) / len(bpms), 1) if bpms else 0.0
        peak_bpm = max(bpms) if bpms else 0
        return {
            "votes": total,
            "unique_votes": total,
            "count_a": count_a,
            "count_b": count_b,
            "count_c": count_c,
            "pct_a": pct_a,
            "pct_b": pct_b,
            "pct_c": pct_c,
            "avg_bpm": avg_bpm,
            "peak_bpm": peak_bpm,
            "bpm_samples": len(bpms),
        }

    def _compute_breakdowns(self, records: list[ParticipantRecord]) -> dict[str, Any]:
        sector_map: dict[str, list[ParticipantRecord]] = {}
        city_map: dict[str, list[ParticipantRecord]] = {}
        place_map: dict[str, list[ParticipantRecord]] = {k: [] for k in COUCH_PLACES}

        for r in records:
            if r.channel == "stadion" and r.sector:
                sector_map.setdefault(r.sector, []).append(r)
            elif r.channel == "kanapa":
                if r.city:
                    city_map.setdefault(r.city, []).append(r)
                if r.place in place_map:
                    place_map[r.place].append(r)

        match_stands = get_match_stands(self._match_feed["home_team"])
        ordered_stands: list[str] = list(match_stands)
        for s in SECTORS:
            if s not in ordered_stands:
                ordered_stands.append(s)
        for s in sector_map:
            if s not in ordered_stands:
                ordered_stands.append(s)

        sectors_out: list[dict[str, Any]] = []
        for idx, s in enumerate(ordered_stands):
            recs = sector_map.get(s, [])
            if not recs and s not in match_stands:
                continue
            st = self._compute_group_stats(recs)
            st["name"] = s
            st["stand"] = s
            st["home_votes"] = sum(1 for r in recs if r.supported_team == "home")
            st["away_votes"] = sum(1 for r in recs if r.supported_team == "away")
            st["_order"] = idx
            sectors_out.append(st)
        sectors_out.sort(key=lambda item: (-item["votes"], item["_order"]))
        for item in sectors_out:
            item.pop("_order", None)

        cities_out: list[dict[str, Any]] = []
        for c, recs in city_map.items():
            if recs:
                st = self._compute_group_stats(recs)
                st["name"] = c
                st["home_votes"] = sum(1 for r in recs if r.supported_team == "home")
                st["away_votes"] = sum(1 for r in recs if r.supported_team == "away")
                cities_out.append(st)
        cities_out.sort(key=lambda item: (-item["votes"], -item["avg_bpm"], item["name"]))

        places_out: dict[str, dict[str, Any]] = {}
        for key, label in COUCH_PLACES.items():
            st = self._compute_group_stats(place_map[key])
            st["label"] = label
            places_out[key] = st

        return {
            "sectors": sectors_out,
            "stands": [dict(item) for item in sectors_out],
            "cities": cities_out[:8],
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
        opt_c_short: str | None = None,
    ) -> dict[str, Any]:
        def pick_leader(st: dict[str, Any]) -> tuple[str, int]:
            candidates = [
                (st["pct_a"], opt_a_short),
                (st["pct_b"], opt_b_short),
            ]
            if opt_c_short:
                candidates.append((st.get("pct_c", 0.0), opt_c_short))
            best_pct, best_lbl = max(candidates, key=lambda x: x[0])
            return best_lbl, round(best_pct)

        s_label, s_pct = pick_leader(stadion_stats)
        k_label, k_pct = pick_leader(kanapa_stats)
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

        cp = self._custom_prompt
        is_default_layout = not bool(cp)
        has_opt_c = is_default_layout or bool(cp.get("option_c_title"))
        stadion_stats = self._compute_group_stats(stadion_recs, has_option_c=has_opt_c)
        kanapa_stats = self._compute_group_stats(kanapa_recs, has_option_c=has_opt_c)
        tension = self._compute_tension(stadion_stats, kanapa_stats)
        breakdowns = self._compute_breakdowns(records)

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

        opt_c_obj: dict[str, Any] | None = None
        opt_c_short: str | None = None
        if has_opt_c:
            if is_default_layout:
                opt_c_title = cfg.option_c_title
                opt_c_short = cfg.option_c_short
                opt_c_desc = cfg.option_c_desc
                opt_c_en = "Bus"
                opt_c_desc_en = "Park the bus & protect the score"
            else:
                opt_c_title = cp["option_c_title"]
                opt_c_short = cp.get("option_c_short") or opt_c_title.split("—")[0].strip()[:24]
                opt_c_desc = cp.get("option_c_desc") or ""
                opt_c_en = cp.get("option_c_en") or ""
                opt_c_desc_en = cp.get("option_c_desc_en") or ""
            opt_c_obj = {
                "id": "C",
                "short": opt_c_short,
                "title": opt_c_title,
                "title_en": opt_c_en,
                "desc": opt_c_desc,
                "desc_en": opt_c_desc_en,
            }

        signal_summary = self._compute_signal_summary(
            opt_a_short, opt_b_short, stadion_stats, kanapa_stats, opt_c_short=opt_c_short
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
        tap_stats = self._compute_tap_stats_locked(mid, home_team, away_team)
        stadion_stats["tap_count"] = tap_stats["stadion"]["total_taps"]
        stadion_stats["taps_a"] = tap_stats["stadion"]["taps_a"]
        stadion_stats["taps_b"] = tap_stats["stadion"]["taps_b"]
        stadion_stats["taps_c"] = tap_stats["stadion"]["taps_c"]
        stadion_stats["taps_per_sec"] = tap_stats["stadion"]["taps_per_sec"]
        stadion_stats["taps_per_min"] = tap_stats["stadion"]["taps_per_min"]
        kanapa_stats["tap_count"] = tap_stats["kanapa"]["total_taps"]
        kanapa_stats["taps_a"] = tap_stats["kanapa"]["taps_a"]
        kanapa_stats["taps_b"] = tap_stats["kanapa"]["taps_b"]
        kanapa_stats["taps_c"] = tap_stats["kanapa"]["taps_c"]
        kanapa_stats["taps_per_sec"] = tap_stats["kanapa"]["taps_per_sec"]
        kanapa_stats["taps_per_min"] = tap_stats["kanapa"]["taps_per_min"]

        for side in ("home", "away"):
            support_stats["overall"][side]["unique_votes"] = support_stats["overall"][side]["votes"]
            support_stats["overall"][side]["tap_count"] = tap_stats["by_team"][side]["total_taps"]
            support_stats["stadion"][side]["unique_votes"] = support_stats["stadion"][side]["votes"]
            support_stats["stadion"][side]["tap_count"] = tap_stats["by_team"][side]["stadion_taps"]
            support_stats["kanapa"][side]["unique_votes"] = support_stats["kanapa"][side]["votes"]
            support_stats["kanapa"][side]["tap_count"] = tap_stats["by_team"][side]["kanapa_taps"]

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
                "Daj znać, co widzisz na boisku."
            )
        else:
            moment_minute = cfg.minute
            moment_title = cfg.title
            moment_subtitle = cfg.subtitle_template.format(matchup=matchup, score=score_str)

        if cp.get("title"):
            moment_title = cp["title"]
        if cp.get("subtitle"):
            moment_subtitle = cp["subtitle"]

        all_bpms = [r.bpm for r in records if r.bpm is not None]
        avg_bpm_overall = round(sum(all_bpms) / len(all_bpms), 1) if all_bpms else 0.0
        peak_bpm_overall = max(all_bpms) if all_bpms else 0
        active_stands = [s for s in breakdowns["stands"] if s["votes"] > 0]
        top_stand = active_stands[0] if active_stands else None
        top_city = breakdowns["cities"][0] if breakdowns["cities"] else None
        overall_stats = self._compute_group_stats(records, has_option_c=has_opt_c)

        engagement_stats = {
            "active_fans": len(records),
            "total_signals": len(records),
            "unique_votes": len(records),
            "unique_count_a": overall_stats["count_a"],
            "unique_count_b": overall_stats["count_b"],
            "unique_count_c": overall_stats["count_c"],
            "stadion_fans": stadion_stats["votes"],
            "kanapa_fans": kanapa_stats["votes"],
            "home_fans": support_stats["overall"]["home"]["votes"],
            "away_fans": support_stats["overall"]["away"]["votes"],
            "overall_pct_a": overall_stats["pct_a"],
            "overall_pct_b": overall_stats["pct_b"],
            "overall_pct_c": overall_stats["pct_c"],
            "total_taps": tap_stats["total_taps"],
            "taps_a": tap_stats["taps_a"],
            "taps_b": tap_stats["taps_b"],
            "taps_c": tap_stats["taps_c"],
            "taps_per_sec": tap_stats["taps_per_sec"],
            "taps_per_min": tap_stats["taps_per_min"],
            "stadion_taps": tap_stats["stadion"]["total_taps"],
            "kanapa_taps": tap_stats["kanapa"]["total_taps"],
            "home_taps": tap_stats["by_team"]["home"]["total_taps"],
            "away_taps": tap_stats["by_team"]["away"]["total_taps"],
            "scenario_id": self._active_scenario_id,
            "options_count": 3 if has_opt_c else 2,
            "avg_bpm_overall": avg_bpm_overall,
            "peak_bpm_overall": peak_bpm_overall,
            "top_stand": {"name": top_stand["name"], "votes": top_stand["votes"], "avg_bpm": top_stand["avg_bpm"]} if top_stand else None,
            "top_city": {"name": top_city["name"], "votes": top_city["votes"], "avg_bpm": top_city["avg_bpm"]} if top_city else None,
            "peak_emotions": [dict(pe) for pe in self._peak_emotions],
        }

        opt_a_obj = {
            "id": "A",
            "short": opt_a_short,
            "title": opt_a_title,
            "title_en": "Attack" if is_default_layout else (cp.get("option_a_en") or ""),
            "desc": opt_a_desc,
            "desc_en": "High press & attack" if is_default_layout else (cp.get("option_a_desc_en") or ""),
        }
        opt_b_obj = {
            "id": "B",
            "short": opt_b_short,
            "title": opt_b_title,
            "title_en": "Control" if is_default_layout else (cp.get("option_b_en") or ""),
            "desc": opt_b_desc,
            "desc_en": "Steady possession & midfield control" if is_default_layout else (cp.get("option_b_desc_en") or ""),
        }
        options_list = [opt_a_obj, opt_b_obj] + ([opt_c_obj] if opt_c_obj else [])
        reaction_stats = self._compute_reaction_stats_locked()

        return {
            "active_moment_id": mid,
            "active_scenario_id": self._active_scenario_id,
            "scenario_seq": self._scenario_seq,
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
                "scenario_id": self._active_scenario_id,
                "scenario_seq": self._scenario_seq,
                "minute": moment_minute,
                "title": moment_title,
                "title_en": cp.get("title_en") or "",
                "subtitle": moment_subtitle,
                "subtitle_en": cp.get("subtitle_en") or "",
                "customized": bool(cp),
                "option_a": opt_a_obj,
                "option_b": opt_b_obj,
                "option_c": opt_c_obj,
                "options": options_list,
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
            "unique_votes": len(records),
            "tap_stats": tap_stats,
            "reaction_stats": reaction_stats,
            "stadion": stadion_stats,
            "kanapa": kanapa_stats,
            "support_stats": support_stats,
            "substitution_stats": substitution_stats,
            "signal_summary": signal_summary,
            "tension": tension,
            "breakdowns": breakdowns,
            "match_stats": copy.deepcopy(self._match_stats),
            "key_moments": [copy.deepcopy(km) for km in self._key_moments],
            "peak_emotions": [dict(pe) for pe in self._peak_emotions],
            "engagement_stats": engagement_stats,
            "timeline": list(self._timeline[mid]),
            "surge_count": self._surge_count,
            "ai_commentary": dict(self._ai_commentary),
            "meta": {
                "sectors": list(SECTORS),
                "stands": list(STADIUM_STANDS),
                "match_stands": get_match_stands(home_team),
                "cities": list(CITIES),
                "team_cities": {k: list(v) for k, v in TEAM_CITIES.items()},
                "match_cities": {
                    "home": get_team_cities(home_team),
                    "away": get_team_cities(away_team),
                    "general": [c for c in CITIES if c != "Inne miasto"],
                },
                "places": dict(COUCH_PLACES),
                "teams": list(TEAMS),
                "team_flags": dict(TEAM_FLAGS),
                "team_languages": dict(TEAM_LANGUAGES),
                "scenarios": [
                    {
                        "id": sid,
                        "icon": VOTE_SCENARIOS[sid]["icon"],
                        "label_pl": VOTE_SCENARIOS[sid]["label_pl"],
                        "label_en": VOTE_SCENARIOS[sid]["label_en"],
                        "options_count": 3 if VOTE_SCENARIOS[sid].get("option_c_title") else 2,
                    }
                    for sid in SCENARIO_ORDER
                ],
                "reactions": [
                    {
                        "id": rid,
                        "icon": EMOTION_REACTIONS[rid]["icon"],
                        "label_pl": EMOTION_REACTIONS[rid]["label_pl"],
                        "label_en": EMOTION_REACTIONS[rid]["label_en"],
                    }
                    for rid in REACTION_ORDER
                ],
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
            out["key_moments"] = [
                km for km in out.get("key_moments", [])
                if float(km.get("created_ts", 0.0)) <= target_ts
            ]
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
            prev_home_score = int(self._match_feed["home_score"])
            prev_away_score = int(self._match_feed["away_score"])
            reset_score_flag = bool(payload.get("reset_score", False))
            reset_counters_flag = bool(payload.get("reset_counters", False))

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

            if reset_counters_flag:
                for mid in MOMENT_ORDER:
                    self._participants[mid].clear()
                    self._sub_votes[mid].clear()
                    self._timeline[mid].clear()
                self._clear_taps_locked()
                self._clear_reactions_locked()
                self._surge_count = 0
                self._last_surge_at = 0.0
                self._peak_emotions.clear()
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

            if reset_score_flag or reset_counters_flag:
                self._match_stats = (
                    _zero_match_stats()
                    if self._match_mode == "LIVE_MATCH"
                    else self._demo_stats_for_moment(self._active_moment_id)
                )
                self._key_moments = (
                    []
                    if self._match_mode == "LIVE_MATCH"
                    else self._build_demo_key_moments_locked(self._active_moment_id)
                )
            else:
                if home_team != prev_home or away_team != prev_away:
                    if self._match_mode == "DEMO":
                        self._key_moments = self._build_demo_key_moments_locked(self._active_moment_id)
                if home_score > prev_home_score:
                    self._match_stats["home"]["shots"] = max(self._match_stats["home"]["shots"], home_score)
                    self._match_stats["home"]["shots_on_target"] = max(
                        self._match_stats["home"]["shots_on_target"], home_score
                    )
                    self._append_key_moment_locked(
                        event_type="goal",
                        team="home",
                        title=f"GOL dla {home_team}! ({home_score}:{away_score})",
                        description=f"{home_team} trafia do siatki — wynik zmienia się na {home_score}:{away_score}!",
                    )
                if away_score > prev_away_score:
                    self._match_stats["away"]["shots"] = max(self._match_stats["away"]["shots"], away_score)
                    self._match_stats["away"]["shots_on_target"] = max(
                        self._match_stats["away"]["shots_on_target"], away_score
                    )
                    self._append_key_moment_locked(
                        event_type="goal",
                        team="away",
                        title=f"GOL dla {away_team}! ({home_score}:{away_score})",
                        description=f"{away_team} zdobywa bramkę — wynik zmienia się na {home_score}:{away_score}!",
                    )

            if isinstance(payload.get("match_stats"), dict):
                self._apply_match_stats_dict_locked(payload["match_stats"], log_events=False)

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
                self._match_stats = (
                    _zero_match_stats()
                    if norm_mode == "LIVE_MATCH"
                    else self._demo_stats_for_moment(self._active_moment_id)
                )
                if norm_mode == "LIVE_MATCH":
                    self._key_moments.clear()

            if reset_counters:
                for mid in MOMENT_ORDER:
                    self._participants[mid].clear()
                    self._sub_votes[mid].clear()
                    self._timeline[mid].clear()
                self._clear_taps_locked()
                self._clear_reactions_locked()
                self._surge_count = 0
                self._last_surge_at = 0.0
                self._peak_emotions.clear()
                if norm_mode == "DEMO" and reseed_demo:
                    for mid in MOMENT_ORDER:
                        self._seed_moment(mid, count=180)
                    self._append_timeline_point(self._active_moment_id, label="Start")
                    self._match_stats = self._demo_stats_for_moment(self._active_moment_id)
                    self._key_moments = self._build_demo_key_moments_locked(self._active_moment_id)
                    self._seed_peak_emotions_locked()
                else:
                    label = self._build_clock_snapshot_locked()["formatted"]
                    self._append_timeline_point(self._active_moment_id, label=label)
                    if norm_mode == "LIVE_MATCH":
                        self._key_moments.clear()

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
            minute_disp = self._build_clock_snapshot_locked()["minute_display"]
            squad.setdefault("completed_substitutions", []).append(
                {
                    "player_out": dict(out_resolved),
                    "player_in": dict(in_resolved),
                    "minute": minute_disp,
                }
            )
            team_name = self._match_feed["home_team"] if clean_side == "home" else self._match_feed["away_team"]
            self._append_key_moment_locked(
                event_type="substitution",
                team=clean_side,
                minute=minute_disp,
                title=f"Zmiana ({team_name}): #{out_resolved['number']} {out_resolved['name']} → #{in_resolved['number']} {in_resolved['name']}",
                description=f"Z boiska schodzi #{out_resolved['number']} {out_resolved['name']}, wchodzi #{in_resolved['number']} {in_resolved['name']}.",
            )
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def _apply_match_stats_dict_locked(self, payload: dict[str, Any], log_events: bool = True) -> None:
        prev = copy.deepcopy(self._match_stats)
        stat_keys = ("possession", "shots", "shots_on_target", "corners", "yellow_cards", "red_cards")

        home_in = payload.get("home") if isinstance(payload.get("home"), dict) else {}
        away_in = payload.get("away") if isinstance(payload.get("away"), dict) else {}

        home_pos_given = "possession" in home_in or "home_possession" in payload
        away_pos_given = "possession" in away_in or "away_possession" in payload

        for side, nested in (("home", home_in), ("away", away_in)):
            for key in stat_keys:
                flat_key = f"{side}_{key}"
                raw_val = nested.get(key) if key in nested else payload.get(flat_key)
                if raw_val is None or raw_val == "":
                    continue
                try:
                    num = int(round(float(raw_val)))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Nieprawidłowa wartość statystyki {flat_key}") from exc
                if key == "possession":
                    self._match_stats[side][key] = max(0, min(100, num))
                elif key in ("yellow_cards", "red_cards"):
                    self._match_stats[side][key] = max(0, min(15, num))
                else:
                    self._match_stats[side][key] = max(0, min(99, num))

        if home_pos_given and not away_pos_given:
            self._match_stats["away"]["possession"] = max(0, 100 - self._match_stats["home"]["possession"])
        elif away_pos_given and not home_pos_given:
            self._match_stats["home"]["possession"] = max(0, 100 - self._match_stats["away"]["possession"])
        elif home_pos_given and away_pos_given:
            total_pos = self._match_stats["home"]["possession"] + self._match_stats["away"]["possession"]
            if total_pos > 0 and total_pos != 100:
                h_norm = int(round((self._match_stats["home"]["possession"] / total_pos) * 100))
                self._match_stats["home"]["possession"] = h_norm
                self._match_stats["away"]["possession"] = 100 - h_norm

        for side in ("home", "away"):
            if self._match_stats[side]["shots_on_target"] > self._match_stats[side]["shots"]:
                self._match_stats[side]["shots"] = self._match_stats[side]["shots_on_target"]

        if log_events:
            for side in ("home", "away"):
                t_name = self._match_feed["home_team"] if side == "home" else self._match_feed["away_team"]
                if self._match_stats[side]["red_cards"] > prev[side]["red_cards"]:
                    self._append_key_moment_locked(
                        event_type="red_card",
                        team=side,
                        title=f"Czerwona kartka dla {t_name}!",
                        description=f"Wykluczenie zawodnika {t_name} — gra w osłabieniu!",
                    )
                elif self._match_stats[side]["yellow_cards"] > prev[side]["yellow_cards"]:
                    self._append_key_moment_locked(
                        event_type="card",
                        team=side,
                        title=f"Żółta kartka dla {t_name}",
                        description=f"Sędzia sięga po żółtą kartkę dla {t_name}.",
                    )
                elif self._match_stats[side]["shots_on_target"] > prev[side]["shots_on_target"]:
                    self._append_key_moment_locked(
                        event_type="shot",
                        team=side,
                        title=f"Groźny strzał celny ({t_name})",
                        description=f"Celne uderzenie {t_name} (strzały celne: {self._match_stats[side]['shots_on_target']}).",
                    )

    def update_match_stats(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._apply_match_stats_dict_locked(payload, log_events=True)
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def add_key_moment(
        self,
        *,
        event_type: str,
        title: str,
        description: str = "",
        team: str = "home",
        minute: str | None = None,
        peak_bpm: int | None = None,
    ) -> dict[str, Any]:
        if not str(title or "").strip():
            raise ValueError("Wymagany tytuł kluczowego momentu")
        with self._lock:
            self._append_key_moment_locked(
                event_type=event_type,
                title=title,
                description=description,
                team=team,
                minute=minute,
                peak_bpm=peak_bpm,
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
        subtitle_en: str | None = None,
        option_a_title: str | None = None,
        option_a_short: str | None = None,
        option_a_desc: str | None = None,
        option_a_en: str | None = None,
        option_a_desc_en: str | None = None,
        option_b_title: str | None = None,
        option_b_short: str | None = None,
        option_b_desc: str | None = None,
        option_b_en: str | None = None,
        option_b_desc_en: str | None = None,
        option_c_title: str | None = None,
        option_c_short: str | None = None,
        option_c_desc: str | None = None,
        option_c_en: str | None = None,
        option_c_desc_en: str | None = None,
        reset: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if reset:
                self._custom_prompt = {}
                self._active_scenario_id = "default"
            else:
                fields = {
                    "title": title,
                    "title_en": title_en,
                    "subtitle": subtitle,
                    "subtitle_en": subtitle_en,
                    "option_a_title": option_a_title,
                    "option_a_short": option_a_short,
                    "option_a_desc": option_a_desc,
                    "option_a_en": option_a_en,
                    "option_a_desc_en": option_a_desc_en,
                    "option_b_title": option_b_title,
                    "option_b_short": option_b_short,
                    "option_b_desc": option_b_desc,
                    "option_b_en": option_b_en,
                    "option_b_desc_en": option_b_desc_en,
                    "option_c_title": option_c_title,
                    "option_c_short": option_c_short,
                    "option_c_desc": option_c_desc,
                    "option_c_en": option_c_en,
                    "option_c_desc_en": option_c_desc_en,
                }
                updated: dict[str, str] = {}
                for k, v in fields.items():
                    if v is not None:
                        val = str(v).strip()
                        if val:
                            updated[k] = val
                self._custom_prompt = updated
                self._active_scenario_id = "custom" if updated else "default"
            self._custom_prompt_seq += 1
            self._scenario_seq += 1
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap

    def apply_vote_scenario(
        self,
        scenario_id: str,
        *,
        reset_votes: bool = True,
    ) -> dict[str, Any]:
        norm_id = str(scenario_id or "").strip().lower()
        if norm_id not in ("default", *VOTE_SCENARIOS.keys()):
            raise ValueError(
                f"Unknown scenario_id: {scenario_id}. Expected one of: default, {', '.join(SCENARIO_ORDER)}"
            )
        with self._lock:
            mid = self._active_moment_id
            if norm_id == "default":
                self._custom_prompt = {}
                self._active_scenario_id = "default"
            else:
                preset = VOTE_SCENARIOS[norm_id]
                self._custom_prompt = {
                    k: str(v)
                    for k, v in preset.items()
                    if k not in ("id", "icon", "label_pl", "label_en")
                }
                self._active_scenario_id = norm_id

            if reset_votes:
                self._participants[mid].clear()
                self._clear_taps_locked(mid)
                self._timeline[mid].clear()
                self._surge_count = 0
                self._last_surge_at = 0.0
                clock_label = self._build_clock_snapshot_locked()["formatted"]
                self._append_timeline_point(mid, label=clock_label)

            self._custom_prompt_seq += 1
            self._scenario_seq += 1
            # Keep snapshot history intact so /kanapa TV delay buffer (tv_delay_sec) does NOT spoil new scenarios!
            snap = self._commit_snapshot_locked(reset_history=False)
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
        stand: str | None = None,
        zone: str | None = None,
        fan_zone: str | None = None,
        city: str | None = None,
        place: str | None = None,
        supported_team: str | None = None,
        sub_player_out: Any = None,
        sub_player_in: Any = None,
        voter_id: str | None = None,
        fan_id: str | None = None,
        taps: int = 1,
        moment_id: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        if channel not in ("stadion", "kanapa"):
            raise ValueError("Invalid channel; expected 'stadion' or 'kanapa'")
        clean_choice = str(choice or "").strip().upper()
        if clean_choice not in ("A", "B", "C"):
            raise ValueError("Invalid choice; expected 'A', 'B' or 'C'")

        clean_support = "home"
        if supported_team is not None and str(supported_team).strip() != "":
            norm_support = str(supported_team).strip().lower()
            if norm_support not in SUPPORTED_TEAMS:
                raise ValueError("Invalid supported_team; expected 'home' or 'away'")
            clean_support = norm_support

        with self._lock:
            if clean_choice == "C" and not self._has_option_c_locked():
                raise ValueError("Invalid choice; option C is only available in 3-option scenarios")
            mid = moment_id if moment_id in MOMENTS else self._active_moment_id
            vid = (fan_id or voter_id or "").strip() or f"fan-{uuid.uuid4().hex[:12]}"

            match_stands = get_match_stands(self._match_feed["home_team"])
            raw_stand = stand or zone or fan_zone or sector
            if channel == "stadion":
                clean_sector = normalize_stand(raw_stand, match_stands) or match_stands[0]
            else:
                clean_sector = None

            if channel == "kanapa":
                team_for_city = (
                    self._match_feed["home_team"]
                    if clean_support == "home"
                    else self._match_feed["away_team"]
                )
                fallback_cities = get_team_cities(team_for_city)
                clean_city = normalize_city(city) or (fallback_cities[0] if fallback_cities else CITIES[0])
                clean_place = normalize_place(place) or "dom"
            else:
                clean_city = None
                clean_place = None

            self._participants[mid][vid] = ParticipantRecord(
                voter_id=vid,
                channel=channel,
                choice=clean_choice,
                bpm=self._clamp_bpm(bpm),
                sector=clean_sector,
                city=clean_city,
                place=clean_place,
                supported_team=clean_support,
            )
            req_taps = max(0, int(taps))
            if req_taps > 0:
                self._record_taps_locked(
                    moment_id=mid,
                    fan_id=vid,
                    channel=channel,
                    supported_team=clean_support,
                    choice=clean_choice,
                    count=req_taps,
                    enforce_limit=True,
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
            if bpm is not None and self._clamp_bpm(bpm) and (self._clamp_bpm(bpm) or 0) >= 135:
                records_now = list(self._participants[mid].values())
                stad_now = self._compute_group_stats([r for r in records_now if r.channel == "stadion"])
                kan_now = self._compute_group_stats([r for r in records_now if r.channel == "kanapa"])
                tens_now = self._compute_tension(stad_now, kan_now)
                self._record_peak_emotion_locked(
                    f"Skok emocji ({channel.upper()})",
                    stad_now,
                    kan_now,
                    tens_now,
                    len(records_now),
                )
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap, vid

    def submit_tap_batch(
        self,
        *,
        channel: str,
        choice: str | None = None,
        signal: str | None = None,
        taps: int = 1,
        fan_id: str | None = None,
        voter_id: str | None = None,
        bpm: int | float | None = None,
        sector: str | None = None,
        stand: str | None = None,
        zone: str | None = None,
        fan_zone: str | None = None,
        city: str | None = None,
        place: str | None = None,
        supported_team: str | None = None,
        sub_player_out: Any = None,
        sub_player_in: Any = None,
        moment_id: str | None = None,
    ) -> tuple[dict[str, Any], str, dict[str, Any]]:
        if channel not in ("stadion", "kanapa"):
            raise ValueError("Invalid channel; expected 'stadion' or 'kanapa'")
        resolved_choice = str(choice or signal or "").strip().upper()
        if resolved_choice not in ("A", "B", "C"):
            raise ValueError("Invalid signal/choice; expected 'A', 'B' or 'C'")

        try:
            req_taps = max(1, min(1000, int(taps)))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid taps count") from exc

        with self._lock:
            if resolved_choice == "C" and not self._has_option_c_locked():
                raise ValueError("Invalid signal/choice; option C is only available in 3-option scenarios")
            mid = moment_id if moment_id in MOMENTS else self._active_moment_id
            vid = (fan_id or voter_id or "").strip() or f"fan-{uuid.uuid4().hex[:12]}"
            existing = self._participants[mid].get(vid)

            if supported_team is not None and str(supported_team).strip() != "":
                norm_support = str(supported_team).strip().lower()
                if norm_support not in SUPPORTED_TEAMS:
                    raise ValueError("Invalid supported_team; expected 'home' or 'away'")
                clean_support = norm_support
            elif existing is not None:
                clean_support = existing.supported_team
            else:
                clean_support = "home"

            match_stands = get_match_stands(self._match_feed["home_team"])
            raw_stand = stand or zone or fan_zone or sector
            if channel == "stadion":
                clean_sector = (
                    normalize_stand(raw_stand, match_stands)
                    or (existing.sector if existing and existing.channel == "stadion" else None)
                    or match_stands[0]
                )
            else:
                clean_sector = None

            if channel == "kanapa":
                team_for_city = (
                    self._match_feed["home_team"]
                    if clean_support == "home"
                    else self._match_feed["away_team"]
                )
                fallback_cities = get_team_cities(team_for_city)
                clean_city = (
                    normalize_city(city)
                    or (existing.city if existing and existing.channel == "kanapa" else None)
                    or (fallback_cities[0] if fallback_cities else CITIES[0])
                )
                clean_place = (
                    normalize_place(place)
                    or (existing.place if existing and existing.channel == "kanapa" else None)
                    or "dom"
                )
            else:
                clean_city = None
                clean_place = None

            final_bpm = self._clamp_bpm(bpm) if bpm is not None else (existing.bpm if existing else None)
            self._participants[mid][vid] = ParticipantRecord(
                voter_id=vid,
                channel=channel,
                choice=resolved_choice,
                bpm=final_bpm,
                sector=clean_sector,
                city=clean_city,
                place=clean_place,
                supported_team=clean_support,
            )

            accepted, dropped = self._record_taps_locked(
                moment_id=mid,
                fan_id=vid,
                channel=channel,
                supported_team=clean_support,
                choice=resolved_choice,
                count=req_taps,
                enforce_limit=True,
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

            if existing is None or existing.choice != resolved_choice or accepted > 0:
                self._append_timeline_point(mid)
            if final_bpm is not None and final_bpm >= 135 and (existing is None or (existing.bpm or 0) < 135):
                records_now = list(self._participants[mid].values())
                stad_now = self._compute_group_stats([r for r in records_now if r.channel == "stadion"])
                kan_now = self._compute_group_stats([r for r in records_now if r.channel == "kanapa"])
                tens_now = self._compute_tension(stad_now, kan_now)
                self._record_peak_emotion_locked(
                    f"Skok emocji ({channel.upper()})",
                    stad_now,
                    kan_now,
                    tens_now,
                    len(records_now),
                )

            tap_meta = {
                "requested_taps": req_taps,
                "accepted_taps": accepted,
                "dropped_taps": dropped,
                "rate_limited": dropped > 0,
                "max_taps_per_sec": MAX_TAPS_PER_SECOND,
                "fan_total_taps": self._fan_tap_totals[mid].get(vid, 0),
            }
            snap = self._commit_snapshot_locked()
        self._broadcast(snap)
        return snap, vid, tap_meta

    def submit_reaction_batch(
        self,
        *,
        channel: str,
        reaction: str,
        taps: int = 1,
        fan_id: str | None = None,
        voter_id: str | None = None,
        supported_team: str | None = None,
        tv_delay_sec: float | int | None = None,
        match_seconds: int | None = None,
    ) -> tuple[dict[str, Any], str, dict[str, Any]]:
        if channel not in ("stadion", "kanapa"):
            raise ValueError("Invalid channel; expected 'stadion' or 'kanapa'")
        rid = str(reaction or "").strip().lower()
        if rid not in EMOTION_REACTIONS:
            raise ValueError(f"Invalid reaction; expected one of: {', '.join(REACTION_ORDER)}")
        try:
            req_taps = max(1, min(500, int(taps)))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid taps count") from exc

        clean_support = "home"
        if supported_team is not None and str(supported_team).strip() != "":
            norm_s = str(supported_team).strip().lower()
            if norm_s in SUPPORTED_TEAMS:
                clean_support = norm_s

        delay_val = 0.0
        if tv_delay_sec is not None:
            try:
                delay_val = max(0.0, min(600.0, float(tv_delay_sec)))
            except (TypeError, ValueError):
                delay_val = 0.0

        with self._lock:
            now = float(self._time_fn())
            vid = (fan_id or voter_id or "").strip() or f"fan-{uuid.uuid4().hex[:12]}"
            accepted, dropped = self._apply_reaction_rate_limit_locked(vid, req_taps)

            if match_seconds is not None:
                eff_sec = max(0, min(180 * 60, int(match_seconds)))
            elif channel == "kanapa" and delay_val > 0.0:
                eff_sec = max(0, int(round(self._clock_seconds - delay_val)))
            else:
                eff_sec = self._clock_seconds
            mm = eff_sec // 60
            ss = eff_sec % 60
            clock_str = f"{mm:02d}:{ss:02d}"
            minute_str = f"{mm}'"

            spike_triggered = False
            replay_moment_id: str | None = None
            window_count = 0

            if accepted > 0:
                self._reaction_totals[rid]["total"] += accepted
                self._reaction_totals[rid][channel] += accepted
                ev = {
                    "id": f"rx-{uuid.uuid4().hex[:10]}",
                    "reaction": rid,
                    "count": accepted,
                    "channel": channel,
                    "supported_team": clean_support,
                    "fan_id": vid,
                    "ts": now,
                    "match_seconds": eff_sec,
                    "match_clock": clock_str,
                    "match_minute": minute_str,
                    "tv_delay_sec": round(delay_val, 1),
                }
                self._reaction_events.append(ev)
                if len(self._reaction_events) > 500:
                    del self._reaction_events[0 : len(self._reaction_events) - 500]

                self._reaction_window.append((now, rid, accepted, channel, eff_sec, clock_str))
                while self._reaction_window and (now - self._reaction_window[0][0]) > REACTION_SPIKE_WINDOW_SEC:
                    self._reaction_window.popleft()

                stad_w = 0
                kan_w = 0
                for _ts, w_rid, w_cnt, w_ch, _ms, _mc in self._reaction_window:
                    if w_rid == rid:
                        window_count += w_cnt
                        if w_ch == "stadion":
                            stad_w += w_cnt
                        else:
                            kan_w += w_cnt

                if window_count >= REACTION_SPIKE_THRESHOLD:
                    spike_triggered = True
                    rmeta = EMOTION_REACTIONS[rid]
                    prev_spike = self._reaction_spike_moments.get(rid)
                    boosted_km = None
                    if prev_spike and (now - prev_spike[0]) <= REACTION_SPIKE_COOLDOWN_SEC:
                        prev_id = prev_spike[1]
                        for km in self._key_moments:
                            if km.get("id") == prev_id:
                                boosted_km = km
                                break

                    if boosted_km is not None:
                        boosted_km["reaction_count"] = max(int(boosted_km.get("reaction_count", 0)), window_count)
                        boosted_km["stadion_reactions"] = stad_w
                        boosted_km["kanapa_reactions"] = kan_w
                        boosted_km["description"] = (
                            f"Skok reakcji kibiców ({boosted_km['reaction_count']}× w {int(REACTION_SPIKE_WINDOW_SEC)} s • "
                            f"Trybuny: {stad_w}, Kanapa: {kan_w}) — kandydat do powtórki z {boosted_km['clock']}."
                        )
                        boosted_km["description_en"] = (
                            f"Crowd reaction spike ({boosted_km['reaction_count']}× in {int(REACTION_SPIKE_WINDOW_SEC)}s • "
                            f"Stands: {stad_w}, Couch: {kan_w}) — replay candidate at {boosted_km['clock']}."
                        )
                        replay_moment_id = boosted_km["id"]
                    else:
                        team_side = clean_support if rid in ("goal", "gasp") else "both"
                        km = self._append_key_moment_locked(
                            event_type=rmeta["moment_type"],
                            team=team_side,
                            title=f"{rmeta['spike_title_pl']} ({clock_str})",
                            description=(
                                f"Skok reakcji kibiców ({window_count}× w {int(REACTION_SPIKE_WINDOW_SEC)} s • "
                                f"Trybuny: {stad_w}, Kanapa: {kan_w}) — kandydat do powtórki z {clock_str}."
                            ),
                            minute=minute_str,
                        )
                        km["icon"] = rmeta["icon"]
                        km["clock"] = clock_str
                        km["source"] = "reaction_spike"
                        km["reaction_type"] = rid
                        km["reaction_count"] = window_count
                        km["stadion_reactions"] = stad_w
                        km["kanapa_reactions"] = kan_w
                        km["reaction_timestamp"] = now
                        km["title_en"] = f"{rmeta['spike_title_en']} ({clock_str})"
                        km["description_en"] = (
                            f"Crowd reaction spike ({window_count}× in {int(REACTION_SPIKE_WINDOW_SEC)}s • "
                            f"Stands: {stad_w}, Couch: {kan_w}) — replay candidate at {clock_str}."
                        )
                        self._reaction_spike_moments[rid] = (now, km["id"])
                        replay_moment_id = km["id"]

            reaction_meta = {
                "reaction": rid,
                "requested_taps": req_taps,
                "accepted_taps": accepted,
                "dropped_taps": dropped,
                "rate_limited": dropped > 0,
                "event_ts": now,
                "match_seconds": eff_sec,
                "match_clock": clock_str,
                "window_count": window_count,
                "spike_triggered": spike_triggered,
                "replay_moment_id": replay_moment_id,
            }
            snap = self._commit_snapshot_locked(reset_history=False)
        self._broadcast(snap)
        return snap, vid, reaction_meta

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
                self._match_stats = self._demo_stats_for_moment(moment_id)
                self._key_moments = self._build_demo_key_moments_locked(moment_id)
                self._seed_peak_emotions_locked()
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
                supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.72, 0.28), k=1)[0]
                sector = self._pick_seeded_stand_locked(supported)
                sector_boost = (
                    11.0
                    if ("Kocioł" in sector or "Żyleta" in sector or "Północna" in sector)
                    else (-5.0 if "Rodzinny" in sector else 1.0)
                )
                prob_s_a = min(0.95, p_stad_a + 0.04)
                r_sc = self._rng.random()
                if r_sc < prob_s_a:
                    choice = "A"
                elif self._has_option_c_locked() and r_sc >= prob_s_a + (1.0 - prob_s_a) * 0.52:
                    choice = "C"
                else:
                    choice = "B"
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
                self._record_taps_locked(
                    moment_id=mid,
                    fan_id=vid,
                    channel="stadion",
                    supported_team=supported,
                    choice=choice,
                    count=self._rng.randint(3, 9),
                    enforce_limit=False,
                )
                if self._rng.random() < 0.35:
                    self._seed_sub_pair_locked(mid, vid, "stadion", supported)

            for _ in range(kan_n):
                vid = f"surge-k-{uuid.uuid4().hex[:10]}"
                supported = self._rng.choices(SUPPORTED_TEAMS, weights=(0.66, 0.34), k=1)[0]
                city = self._pick_seeded_city_locked(supported)
                place = self._rng.choices(("dom", "bar", "strefa"), weights=(0.48, 0.32, 0.20), k=1)[0]
                place_boost = 14.0 if place == "bar" else (9.0 if place == "strefa" else -2.0)
                prob_a = min(0.92, p_kan_a + (0.10 if place == "bar" else (0.06 if place == "strefa" else -0.04)))
                r_kc = self._rng.random()
                if r_kc < prob_a:
                    choice = "A"
                elif self._has_option_c_locked() and r_kc >= prob_a + (1.0 - prob_a) * 0.45:
                    choice = "C"
                else:
                    choice = "B"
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
                self._record_taps_locked(
                    moment_id=mid,
                    fan_id=vid,
                    channel="kanapa",
                    supported_team=supported,
                    choice=choice,
                    count=self._rng.randint(2, 6),
                    enforce_limit=False,
                )
                if self._rng.random() < 0.35:
                    self._seed_sub_pair_locked(mid, vid, "kanapa", supported)

            self._last_surge_at = self._time_fn()
            self._surge_count += 1
            self._match_stats["home"]["shots"] = min(99, self._match_stats["home"]["shots"] + 1)
            self._match_stats["home"]["corners"] = min(99, self._match_stats["home"]["corners"] + 1)
            self._append_timeline_point(mid, label=f"+{count}")
            self._append_key_moment_locked(
                event_type="bpm_spike",
                team="both",
                title=f"Fala emocji +{count} kibiców ({MOMENTS[mid].minute})",
                description=f"Gwałtowny napływ sygnałów z trybun i sprzed ekranów — wzrost napięcia meczu!",
            )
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
            self._clear_taps_locked(mid)
            self._clear_reactions_locked()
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
            self._clear_taps_locked(mid)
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
