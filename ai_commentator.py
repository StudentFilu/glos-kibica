"""AI commentary module for 'Głos Trybun vs Głos Kanapy + Tętno Meczu'.

Provides a single-sentence Polish broadcast commentary summarizing what the team
and coach hear right now from the stands vs from viewers in front of screens.
Ready for external AI assistant APIs (OpenAI-compatible / Google Gemini) via
environment variables or runtime demo settings, with an instant local fallback.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


class AICommentator:
    """Generates one-sentence tactical & emotional signal commentary for team & coach."""

    def __init__(self, timeout_seconds: float = 6.0) -> None:
        self.timeout_seconds = timeout_seconds
        self._runtime_config: dict[str, str] = {}
        self._variant_idx = 0

    def configure(self, provider: str = "", api_key: str = "", model: str = "", base_url: str = "") -> dict[str, Any]:
        """Store in-memory external AI API configuration for the current demo session."""
        self._runtime_config = {
            "provider": provider.strip().lower(),
            "api_key": api_key.strip(),
            "model": model.strip(),
            "base_url": base_url.strip(),
        }
        return self.status()

    def status(self) -> dict[str, Any]:
        provider, api_key, model, _ = self._resolve_credentials()
        return {
            "external_configured": bool(api_key),
            "provider": provider or "local",
            "model": model or "tryb-lokalny-v1",
        }

    def _resolve_credentials(self, override: dict[str, str] | None = None) -> tuple[str, str, str, str]:
        cfg = override or self._runtime_config
        provider = (cfg.get("provider") or "").lower()
        api_key = cfg.get("api_key") or ""
        model = cfg.get("model") or ""
        base_url = cfg.get("base_url") or ""

        if not api_key:
            if os.environ.get("OPENAI_API_KEY"):
                provider = provider or "openai"
                api_key = os.environ["OPENAI_API_KEY"]
                model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
                base_url = base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
            elif os.environ.get("GEMINI_API_KEY"):
                provider = provider or "gemini"
                api_key = os.environ["GEMINI_API_KEY"]
                model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        else:
            if provider == "gemini":
                model = model or "gemini-2.5-flash"
            else:
                provider = provider or "openai"
                model = model or "gpt-4o-mini"
                base_url = base_url or "https://api.openai.com/v1"

        return provider, api_key, model, base_url

    def _build_prompt(self, snapshot: dict[str, Any]) -> str:
        m = snapshot["moment"]
        mi = snapshot.get("match_info", {})
        s = snapshot["stadion"]
        k = snapshot["kanapa"]
        t = snapshot["tension"]
        places = snapshot.get("breakdowns", {}).get("places", {})
        bar_bpm = places.get("bar", {}).get("avg_bpm", 0)
        dom_bpm = places.get("dom", {}).get("avg_bpm", 0)
        strefa_bpm = places.get("strefa", {}).get("avg_bpm", 0)
        sup = snapshot.get("support_stats", {}).get("overall", {})
        sup_home = sup.get("home", {})
        sup_away = sup.get("away", {})
        home_team = mi.get("home_team", "Gospodarze")
        away_team = mi.get("away_team", "Goście")

        return (
            "Jesteś asystentem AI studia meczowego przy linii bocznej boiska. "
            "Napisz DOKŁADNIE JEDNO dynamiczne zdanie po polsku (maksymalnie 32 słowa), które "
            "streszcza, co dokładnie drużyna i trener słyszą dziś od kibiców na trybunach, "
            "a co od widzów na kanapie oraz jaki jest podział wsparcia między kibiców obu drużyn. "
            "Nie używaj słów 'ankieta', 'sondaż' ani 'głosowanie'.\n"
            f"Dane na żywo:\n"
            f"- Mecz: {mi.get('headline', 'Mecz na żywo')}\n"
            f"- Moment: {m['minute']} {m['title']}\n"
            f"- Impuls A: {m['option_a']['title']} | Impuls B: {m['option_b']['title']}\n"
            f"- Trybuny mówią zespołowi: {s['pct_a']}% za A, {s['pct_b']}% za B, średnie tętno {s['avg_bpm']} BPM ({s['votes']} sygnałów)\n"
            f"- Kanapa mówi zespołowi: {k['pct_a']}% za A, {k['pct_b']}% za B, średnie tętno {k['avg_bpm']} BPM "
            f"(dom {dom_bpm} BPM vs pub/bar {bar_bpm} BPM vs strefa kibica {strefa_bpm} BPM, {k['votes']} sygnałów)\n"
            f"- Wsparcie drużyn: {home_team} {sup_home.get('votes', 0)} kibiców ({sup_home.get('avg_bpm', 0)} BPM) vs "
            f"{away_team} {sup_away.get('votes', 0)} kibiców ({sup_away.get('avg_bpm', 0)} BPM)\n"
            f"- Różnica tętna: {t['bpm_delta']} BPM, rozbieżność sygnałów: {t['vote_divergence']} pp.\n"
            "Zwróć samo zdanie podsumowania, bez cudzysłowów i bez wstępu."
        )

    def _call_openai(self, prompt: str, api_key: str, model: str, base_url: str) -> str:
        url = base_url.rstrip("/") + "/chat/completions"
        payload = json.dumps(
            {
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": "Odpowiadaj wyłącznie jednym dynamicznym zdaniem po polsku o sygnałach kibiców dla trenera i drużyny.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "max_tokens": 95,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"].strip()
        return self._normalize_one_sentence(text)

    def _call_gemini(self, prompt: str, api_key: str, model: str) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={api_key}"
        )
        payload = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.7, "maxOutputTokens": 95},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        return self._normalize_one_sentence(text)

    @staticmethod
    def _normalize_one_sentence(text: str) -> str:
        cleaned = " ".join(text.strip().strip('"„”').split())
        for sep in (". ", "! ", "? "):
            if sep in cleaned:
                first = cleaned.split(sep, 1)[0].strip()
                if len(first) > 20:
                    return first + sep[0]
        return cleaned

    def _local_one_sentence(self, snapshot: dict[str, Any]) -> str:
        m = snapshot["moment"]
        mi = snapshot.get("match_info", {})
        match_label = mi.get("headline", "Mecz")
        s = snapshot["stadion"]
        k = snapshot["kanapa"]
        t = snapshot["tension"]

        s_bpm = int(round(s["avg_bpm"] or 0))
        k_bpm = int(round(k["avg_bpm"] or 0))
        bpm_diff = abs(s_bpm - k_bpm)
        s_pref = m["option_a"]["short"] if s["pct_a"] >= s["pct_b"] else m["option_b"]["short"]
        k_pref = m["option_a"]["short"] if k["pct_a"] >= k["pct_b"] else m["option_b"]["short"]
        s_lead = round(max(s["pct_a"], s["pct_b"]))
        k_lead = round(max(k["pct_a"], k["pct_b"]))

        sectors = snapshot.get("breakdowns", {}).get("sectors", [])
        hottest_sector = max(sectors, key=lambda x: x.get("avg_bpm", 0), default=None)
        sector_name = hottest_sector["name"] if hottest_sector and hottest_sector.get("votes") else "Trybuny"

        places = snapshot.get("breakdowns", {}).get("places", {})
        dom_bpm = int(round(places.get("dom", {}).get("avg_bpm", 0)))
        bar_bpm = int(round(places.get("bar", {}).get("avg_bpm", 0)))

        home_team = mi.get("home_team", "Gospodarze")
        away_team = mi.get("away_team", "Goście")
        sup_overall = snapshot.get("support_stats", {}).get("overall", {})
        sup_home = sup_overall.get("home", {})
        sup_away = sup_overall.get("away", {})
        home_votes = int(sup_home.get("votes", 0) or 0)
        away_votes = int(sup_away.get("votes", 0) or 0)
        home_bpm = int(round(sup_home.get("avg_bpm", 0) or 0))
        away_bpm = int(round(sup_away.get("avg_bpm", 0) or 0))
        support_clause = ""
        if home_votes or away_votes:
            support_clause = f", przy wsparciu {home_team} ({home_votes} os., {home_bpm} BPM) vs {away_team} ({away_votes} os., {away_bpm} BPM)"

        self._variant_idx += 1
        v = self._variant_idx % 3

        if s_pref != k_pref:
            templates = [
                f"W meczu {match_label} ({m['minute']}) trener i zespół słyszą dwugłos: trybuny przy {s_bpm} BPM naciskają na „{s_pref}” ({s_lead}%), gdy kanapa ({k_bpm} BPM) podpowiada „{k_pref}” ({k_lead}%){support_clause}.",
                f"Na boisko podczas {match_label} płyną sprzeczne impulsy — {sector_name} wrze przy {s_bpm} BPM z sygnałem „{s_pref}”, a widzowie sprzed ekranów ({k_bpm} BPM) studzą sztab hasłem „{k_pref}”{support_clause}.",
                f"Aż {t['vote_divergence']} pkt proc. rozbieżności w {m['minute']} ({match_label}): drużyna czuje ze stadionu presję „{s_pref}” ({s_bpm} BPM), podczas gdy z domów płynie chłodne „{k_pref}” ({k_bpm} BPM){support_clause}.",
            ]
            return templates[v]

        if bpm_diff >= 15:
            templates = [
                f"W starciu {match_label} ({m['minute']}) sztab otrzymuje jednolity przekaz „{s_pref}”, a stadion bije o {bpm_diff} BPM mocniej niż kanapa ({s_bpm} vs {k_bpm} BPM){support_clause}!",
                f"Trybuny ({s_bpm} BPM) i kanapa ({dom_bpm or k_bpm} BPM) w meczu {match_label} wysyłają trenerowi wspólny sygnał „{s_pref}”, choć emocjonalny ciężar dźwiga dziś stadion{support_clause}.",
                f"W {m['minute']} ({match_label}) drużyna słyszy z obu stron „{s_pref}”, a bary ({bar_bpm or k_bpm} BPM) dokładają ognia trybunom ({s_bpm} BPM) przy spokojniejszym pulsie z domów ({dom_bpm or k_bpm} BPM){support_clause}.",
            ]
            return templates[v]

        return (
            f"Pełna zgodność dla trenera i zespołu w meczu {match_label} ({m['minute']}): trybuny ({s_bpm} BPM) i kanapa ({k_bpm} BPM) "
            f"wysyłają na boisko ten sam impuls „{s_pref}” z {s_lead}% poparciem stadionu{support_clause}."
        )

    def generate(self, snapshot: dict[str, Any], override: dict[str, str] | None = None) -> dict[str, Any]:
        provider, api_key, model, base_url = self._resolve_credentials(override)
        if api_key:
            prompt = self._build_prompt(snapshot)
            try:
                if provider == "gemini":
                    text = self._call_gemini(prompt, api_key, model)
                else:
                    text = self._call_openai(prompt, api_key, model, base_url)
                if text:
                    return {"text": text, "source": provider, "model": model}
            except (urllib.error.URLError, urllib.error.HTTPError, KeyError, IndexError, TimeoutError, ValueError) as exc:
                fallback = self._local_one_sentence(snapshot)
                return {
                    "text": fallback,
                    "source": "local-fallback",
                    "model": f"fallback ({type(exc).__name__})",
                }

        return {
            "text": self._local_one_sentence(snapshot),
            "source": "local",
            "model": "analizator-lokalny",
        }
