"""Unit and HTTP handler tests for 'Głos Trybun vs Głos Kanapy + Tętno Meczu'."""

from __future__ import annotations

import io
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_commentator import AICommentator
from app import AppContext, create_handler, ws_accept_header, ws_encode_frame
from engine import MatchEngine
from qr_svg import _format_bits, encode_qr_matrix, render_qr_svg


class TestQRCodeGenerator(unittest.TestCase):
    def test_finder_and_timing_patterns(self) -> None:
        url = "http://192.168.1.42:8080/stadion"
        matrix = encode_qr_matrix(url)
        size = len(matrix)
        self.assertGreaterEqual(size, 25)  # Version >= 2 for ~33-byte URL

        # Top-left, top-right, bottom-left 7x7 finder outer ring + 3x3 center
        for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
            for i in range(7):
                self.assertEqual(matrix[top][left + i], 1)
                self.assertEqual(matrix[top + 6][left + i], 1)
                self.assertEqual(matrix[top + i][left], 1)
                self.assertEqual(matrix[top + i][left + 6], 1)
            for dr in range(2, 5):
                for dc in range(2, 5):
                    self.assertEqual(matrix[top + dr][left + dc], 1)

        # Dark module at (size - 8, 8)
        self.assertEqual(matrix[size - 8][8], 1)

        # Format info consistency between top-left and split bottom-left/top-right copies
        for i in range(6):
            self.assertEqual(matrix[8][i], matrix[size - 1 - i][8])
        self.assertEqual(matrix[8][7], matrix[size - 7][8])
        self.assertEqual(matrix[8][8], matrix[8][size - 8])
        self.assertEqual(matrix[7][8], matrix[8][size - 7])
        for i in range(6):
            self.assertEqual(matrix[i][8], matrix[8][size - 1 - i])

    def test_svg_output_contains_rect_and_path(self) -> None:
        svg = render_qr_svg("http://192.168.0.15:8080/kanapa")
        self.assertTrue(svg.startswith("<svg "))
        self.assertIn("</svg>", svg)
        self.assertIn("<path d=", svg)
        self.assertIn("viewBox=", svg)

    def test_format_bits_match_known_spec_vector(self) -> None:
        # Mask 0, ECC-M (00) => ISO 18004 Table C.1: 0x5412
        self.assertEqual(_format_bits(0), 0x5412)


class TestMatchEngineAndAI(unittest.TestCase):
    def test_vote_surge_and_moment_switch(self) -> None:
        engine = MatchEngine(seed_on_init=False)
        snap0 = engine.get_snapshot()
        self.assertEqual(snap0["active_moment_id"], "28")
        self.assertEqual(snap0["total_votes"], 0)
        # Przy braku sygnałów procenty wynoszą 0% (zamiast 50%)
        self.assertEqual(snap0["stadion"]["pct_a"], 0.0)
        self.assertEqual(snap0["stadion"]["pct_b"], 0.0)
        self.assertEqual(snap0["kanapa"]["pct_a"], 0.0)
        self.assertEqual(snap0["kanapa"]["pct_b"], 0.0)
        self.assertEqual(snap0["support_stats"]["overall"]["home"]["share_pct"], 0.0)

        snap1, vid = engine.submit_vote(
            channel="stadion",
            choice="A",
            bpm=134,
            sector="Sektor D (Kocioł)",
            voter_id="fan-1",
        )
        self.assertEqual(vid, "fan-1")
        self.assertEqual(snap1["stadion"]["votes"], 1)
        self.assertEqual(snap1["stadion"]["pct_a"], 100.0)
        self.assertEqual(snap1["stadion"]["pct_b"], 0.0)
        self.assertEqual(snap1["kanapa"]["pct_a"], 0.0)
        self.assertEqual(snap1["kanapa"]["pct_b"], 0.0)
        self.assertEqual(snap1["stadion"]["avg_bpm"], 134.0)

        # Po głosach z kanapy udział procentowy liczy się z realnej sumy
        engine.submit_vote(channel="kanapa", choice="A", bpm=90, voter_id="kan-1")
        snap1b, _ = engine.submit_vote(channel="kanapa", choice="B", bpm=95, voter_id="kan-2")
        self.assertEqual(snap1b["kanapa"]["pct_a"], 50.0)
        self.assertEqual(snap1b["kanapa"]["pct_b"], 50.0)

        # Updating pulse for same voter updates BPM without duplicating vote count
        snap2 = engine.update_pulse(voter_id="fan-1", bpm=148)
        self.assertIsNotNone(snap2)
        assert snap2 is not None
        self.assertEqual(snap2["stadion"]["votes"], 1)
        self.assertEqual(snap2["stadion"]["avg_bpm"], 148.0)

        # Crowd surge adds +500 fans
        snap3 = engine.simulate_crowd_surge(500)
        self.assertEqual(snap3["total_votes"], 503)
        self.assertEqual(snap3["surge_count"], 1)

        # Switch moments across 28 -> 45 -> 84
        for mid in ("45", "84", "28"):
            msnap = engine.switch_moment(mid)
            self.assertEqual(msnap["active_moment_id"], mid)

    def test_ai_commentator_returns_one_sentence_local(self) -> None:
        engine = MatchEngine(seed_on_init=True)
        ai = AICommentator()
        res = ai.generate(engine.get_snapshot())
        self.assertEqual(res["source"], "local")
        self.assertTrue(len(res["text"]) > 20)
        self.assertTrue(res["text"].endswith((".", "!")))

    def test_mode_switching_reset_options_and_surge_block(self) -> None:
        engine = MatchEngine(seed_on_init=True)
        try:
            snap_demo = engine.get_snapshot()
            self.assertEqual(snap_demo["match_mode"], "DEMO")
            self.assertGreater(snap_demo["total_votes"], 0)
            self.assertGreater(snap_demo["stadion"]["avg_bpm"], 0)

            engine.simulate_crowd_surge(200)
            self.assertEqual(engine.get_snapshot()["surge_count"], 1)

            # Przełączenie na LIVE_MATCH z zerowaniem liczników, tętna i wyniku 0:0 od 00:00
            snap_live = engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=0,
            )
            self.assertEqual(snap_live["match_mode"], "LIVE_MATCH")
            self.assertEqual(snap_live["total_votes"], 0)
            self.assertEqual(snap_live["stadion"]["votes"], 0)
            self.assertEqual(snap_live["stadion"]["avg_bpm"], 0.0)
            self.assertEqual(snap_live["kanapa"]["avg_bpm"], 0.0)
            self.assertEqual(snap_live["surge_count"], 0)
            self.assertEqual(snap_live["match_info"]["home_score"], 0)
            self.assertEqual(snap_live["match_info"]["away_score"], 0)
            self.assertEqual(snap_live["match_clock"]["formatted"], "00:00")
            self.assertEqual(snap_live["match_clock"]["status_label"], "NA ŻYWO • 1. POŁOWA")
            self.assertTrue(snap_live["match_clock"]["running"])

            # Sztuczne dolewanie tłumu i reseed są zablokowane w LIVE_MATCH
            with self.assertRaises(RuntimeError):
                engine.simulate_crowd_surge(200)
            with self.assertRaises(RuntimeError):
                engine.reset_moment(reseed=True)

            # Realne sygnały z /stadion i /kanapa są normalnie zliczane
            snap_vote, vid = engine.submit_vote(
                channel="stadion",
                choice="A",
                bpm=130,
                sector="Sektor D (Kocioł)",
                voter_id="real-fan-1",
            )
            self.assertEqual(vid, "real-fan-1")
            self.assertEqual(snap_vote["total_votes"], 1)
            self.assertEqual(snap_vote["stadion"]["avg_bpm"], 130.0)
        finally:
            engine.stop()

    def test_live_match_clock_ticks_and_transitions(self) -> None:
        engine = MatchEngine(seed_on_init=False)
        sub_q = engine.subscribe()
        try:
            snap = engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=120,
            )
            self.assertEqual(snap["match_clock"]["formatted"], "02:00")

            # Czekamy na naturalny tick zegara co 1s w tle i rozgłoszenie przez subskrypcję
            time.sleep(1.25)
            after_tick = engine.get_snapshot()
            self.assertGreaterEqual(after_tick["match_clock"]["seconds"], 121)

            tick_broadcasts = []
            while not sub_q.empty():
                tick_broadcasts.append(sub_q.get_nowait())
            self.assertTrue(
                any(s["match_clock"]["seconds"] >= 121 for s in tick_broadcasts),
                "Expected backend 1s clock tick to broadcast updated snapshot",
            )

            # Pauza zatrzymuje zegar
            paused = engine.update_clock(action="pause")
            self.assertEqual(paused["match_clock"]["state"], "PAUSED")
            self.assertEqual(paused["match_clock"]["status_label"], "PAUZA • 1. POŁOWA")
            self.assertFalse(paused["match_clock"]["running"])
            self.assertIsNone(engine.tick_clock(1))

            # Przerwa
            ht = engine.update_clock(action="halftime")
            self.assertEqual(ht["match_clock"]["state"], "HALFTIME")
            self.assertEqual(ht["match_clock"]["status_label"], "PRZERWA")
            self.assertFalse(ht["match_clock"]["running"])

            # 2. połowa
            h2 = engine.update_clock(action="second_half")
            self.assertEqual(h2["match_clock"]["half"], 2)
            self.assertGreaterEqual(h2["match_clock"]["seconds"], 45 * 60)
            self.assertEqual(h2["match_clock"]["status_label"], "NA ŻYWO • 2. POŁOWA")
            self.assertTrue(h2["match_clock"]["running"])

            # Zakończony
            fin = engine.update_clock(action="finish")
            self.assertEqual(fin["match_clock"]["state"], "FINISHED")
            self.assertEqual(fin["match_clock"]["status_label"], "ZAKOŃCZONY")
            self.assertFalse(fin["match_clock"]["running"])

            # Powrót do trybu DEMO odblokowuje narzędzia symulacji
            back_demo = engine.set_match_mode(mode="DEMO")
            self.assertEqual(back_demo["match_mode"], "DEMO")
            self.assertFalse(back_demo["match_clock"]["running"])
            surge_again = engine.simulate_crowd_surge(200)
            self.assertEqual(surge_again["total_votes"], 200)
        finally:
            engine.unsubscribe(sub_q)
            engine.stop()

    def test_supported_team_stats_and_ai_narrative(self) -> None:
        engine = MatchEngine(seed_on_init=False)
        ai = AICommentator()
        try:
            engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=0,
                home_team="Polska",
                away_team="Szwecja",
            )
            engine.submit_vote(
                channel="stadion",
                choice="A",
                bpm=140,
                sector="Sektor D (Kocioł)",
                supported_team="home",
                voter_id="s-home-1",
            )
            engine.submit_vote(
                channel="stadion",
                choice="B",
                bpm=120,
                sector="Trybuna Wschodnia",
                supported_team="away",
                voter_id="s-away-1",
            )
            engine.submit_vote(
                channel="kanapa",
                choice="A",
                bpm=100,
                city="Warszawa",
                place="dom",
                supported_team="home",
                voter_id="k-home-1",
            )
            snap, _ = engine.submit_vote(
                channel="kanapa",
                choice="B",
                bpm=80,
                city="Kraków",
                place="dom",
                supported_team="away",
                voter_id="k-away-1",
            )

            self.assertEqual(snap["match_info"]["home_flag"], "🇵🇱")
            self.assertEqual(snap["match_info"]["away_flag"], "🇸🇪")

            sup_all = snap["support_stats"]["overall"]
            self.assertNotIn("neutral", sup_all)
            self.assertEqual(sup_all["home"]["votes"], 2)
            self.assertEqual(sup_all["home"]["avg_bpm"], 120.0)
            self.assertEqual(sup_all["away"]["votes"], 2)
            self.assertEqual(sup_all["away"]["avg_bpm"], 100.0)

            sup_stad = snap["support_stats"]["stadion"]
            self.assertEqual(sup_stad["home"]["votes"], 1)
            self.assertEqual(sup_stad["home"]["avg_bpm"], 140.0)
            self.assertEqual(sup_stad["away"]["votes"], 1)
            self.assertEqual(sup_stad["away"]["avg_bpm"], 120.0)

            sup_kan = snap["support_stats"]["kanapa"]
            self.assertEqual(sup_kan["home"]["votes"], 1)
            self.assertEqual(sup_kan["home"]["avg_bpm"], 100.0)
            self.assertEqual(sup_kan["away"]["votes"], 1)
            self.assertEqual(sup_kan["away"]["avg_bpm"], 80.0)

            # Kategoria neutralna została całkowicie usunięta
            with self.assertRaises(ValueError):
                engine.submit_vote(
                    channel="stadion",
                    choice="A",
                    supported_team="neutral",
                )

            comment = ai.generate(snap)["text"]
            self.assertIn("Polska", comment)
            self.assertIn("Szwecja", comment)
        finally:
            engine.stop()

    def test_team_languages_rosters_substitutions_and_custom_buttons(self) -> None:
        engine = MatchEngine(seed_on_init=False)
        try:
            snap = engine.apply_match_feed(
                {
                    "home_team": "Polska",
                    "away_team": "Szwecja",
                    "home_score": 0,
                    "away_score": 0,
                }
            )
            self.assertEqual(snap["match_info"]["home_lang"], "pl")
            self.assertEqual(snap["match_info"]["away_lang"], "sv")
            # Wyjściowa 11 z numerami + ławka rezerwowych z numerami
            self.assertEqual(len(snap["rosters"]["home"]["starting"]), 11)
            self.assertGreaterEqual(len(snap["rosters"]["home"]["bench"]), 5)
            self.assertEqual(len(snap["rosters"]["away"]["starting"]), 11)
            self.assertTrue(
                any(p["number"] == 9 and "Lewandowski" in p["name"] for p in snap["rosters"]["home"]["starting"])
            )
            self.assertTrue(
                any(p["number"] == 9 and "Isak" in p["name"] for p in snap["rosters"]["away"]["starting"])
            )

            snap_de = engine.apply_match_feed({"home_team": "Niemcy", "away_team": "Hiszpania"})
            self.assertEqual(snap_de["match_info"]["home_lang"], "de")
            self.assertEqual(snap_de["match_info"]["away_lang"], "es")

            snap_fb = engine.apply_match_feed({"home_team": "Holandia", "away_team": "Custom FC"})
            self.assertEqual(snap_fb["match_info"]["home_lang"], "en")
            self.assertEqual(snap_fb["match_info"]["away_lang"], "en")
            self.assertEqual(len(snap_fb["rosters"]["away"]["starting"]), 11)

            # Edycja wyjściowej 11 i ławki z numerami + zliczanie par zmian OUT -> IN
            r_snap = engine.set_rosters(
                home_starting="1. Wojciech Szczęsny, 9. Robert Lewandowski, 10. Piotr Zieliński",
                home_bench="12. Łukasz Skorupski, 23. Krzysztof Piątek, 11. Kamil Grosicki",
            )
            self.assertEqual(r_snap["rosters"]["home"]["starting"][1], {"number": 9, "name": "Robert Lewandowski"})
            self.assertEqual(r_snap["rosters"]["home"]["bench"][1], {"number": 23, "name": "Krzysztof Piątek"})

            engine.submit_substitution(
                channel="stadion",
                player_out={"number": 9, "name": "Robert Lewandowski"},
                player_in={"number": 23, "name": "Krzysztof Piątek"},
                supported_team="home",
                voter_id="sub-1",
            )
            engine.submit_substitution(
                channel="stadion",
                player_out="9. Robert Lewandowski",
                player_in="23. Krzysztof Piątek",
                supported_team="home",
                voter_id="sub-2",
            )
            sub_snap, _ = engine.submit_substitution(
                channel="kanapa",
                player_out="10. Piotr Zieliński",
                player_in="11. Kamil Grosicki",
                supported_team="home",
                voter_id="sub-3",
            )
            self.assertEqual(sub_snap["total_votes"], 0)
            self.assertEqual(sub_snap["substitution_stats"]["total"], 3)
            self.assertEqual(
                sub_snap["substitution_stats"]["pairs"]["stadion"][0]["pair_label"],
                "#9 Robert Lewandowski → #23 Krzysztof Piątek",
            )
            self.assertEqual(sub_snap["substitution_stats"]["pairs"]["stadion"][0]["votes"], 2)
            self.assertEqual(sub_snap["substitution_stats"]["out"]["stadion"][0]["player"], "#9 Robert Lewandowski")
            self.assertEqual(sub_snap["substitution_stats"]["in"]["kanapa"][0]["player"], "#11 Kamil Grosicki")

            # Równoczesne statystyki "kto ma zejść z boiska" dla gospodarzy i gości
            engine.submit_substitution(
                channel="stadion",
                player_out="9. Custom FC #9",
                player_in="12. Custom FC #12",
                supported_team="away",
                voter_id="sub-away-1",
            )
            both_sub_snap, _ = engine.submit_substitution(
                channel="kanapa",
                player_out="9. Custom FC #9",
                player_in="12. Custom FC #12",
                supported_team="away",
                voter_id="sub-away-2",
            )
            out_home = both_sub_snap["substitution_stats"]["out_by_team"]["home"]
            out_away = both_sub_snap["substitution_stats"]["out_by_team"]["away"]
            self.assertEqual(out_home["team"], "Holandia")
            self.assertEqual(out_home["overall"][0]["player"], "#9 Robert Lewandowski")
            self.assertEqual(out_home["overall"][0]["stadion_votes"], 2)
            self.assertEqual(out_away["team"], "Custom FC")
            self.assertEqual(out_away["overall"][0]["player"], "#9 Custom FC #9")
            self.assertEqual(out_away["overall"][0]["votes"], 2)
            self.assertEqual(out_away["overall"][0]["stadion_votes"], 1)
            self.assertEqual(out_away["overall"][0]["kanapa_votes"], 1)

            # Resetuj nastawienie czyści głosy taktyczne zachowując wskazania zmian (domyślnie)
            engine.submit_vote(channel="stadion", choice="A", bpm=128, voter_id="att-1")
            att_rst = engine.reset_attitude()
            self.assertEqual(att_rst["total_votes"], 0)
            self.assertEqual(att_rst["substitution_stats"]["total"], 5)

            # Zatwierdzenie zmiany na boisku przez admina przenosi rezerwowego do 11
            confirmed = engine.apply_confirmed_substitution(
                side="home",
                player_out="9",
                player_in="23",
            )
            starting_names = [p["name"] for p in confirmed["rosters"]["home"]["starting"]]
            bench_names = [p["name"] for p in confirmed["rosters"]["home"]["bench"]]
            self.assertIn("Krzysztof Piątek", starting_names)
            self.assertNotIn("Robert Lewandowski", starting_names)
            self.assertNotIn("Krzysztof Piątek", bench_names)
            self.assertEqual(len(confirmed["rosters"]["home"]["completed_substitutions"]), 1)

            # Zmiana treści przycisków i pytania
            # Zmiana treści przycisków i pytania -> natychmiastowy broadcast bez czekania na tick zegara
            sub_q_btn = engine.subscribe()
            try:
                btn_snap = engine.set_custom_buttons(
                    title="Nowe pytanie taktyczne",
                    title_en="New tactical question",
                    option_a_title="ATAK CAŁYM ZESPOŁEM",
                    option_a_en="ALL OUT ATTACK",
                    option_b_title="GŁĘBOKA OBRONA",
                    option_b_en="LOW BLOCK DEFENSE",
                )
                self.assertTrue(btn_snap["moment"]["customized"])
                self.assertEqual(btn_snap["moment"]["title"], "Nowe pytanie taktyczne")
                self.assertEqual(btn_snap["moment"]["title_en"], "New tactical question")
                self.assertEqual(btn_snap["moment"]["option_a"]["title"], "ATAK CAŁYM ZESPOŁEM")
                self.assertEqual(btn_snap["moment"]["option_a"]["title_en"], "ALL OUT ATTACK")
                self.assertEqual(btn_snap["moment"]["option_b"]["title"], "GŁĘBOKA OBRONA")
                self.assertIn("ATAK CAŁYM ZESPOŁEM", btn_snap["signal_summary"]["headline"])
                # Natychmiastowy broadcast do subskrybentów oraz widoczność na /kanapa mimo opóźnienia TV
                broadcast_btn = sub_q_btn.get_nowait()
                self.assertEqual(broadcast_btn["moment"]["option_a"]["title"], "ATAK CAŁYM ZESPOŁEM")
                delayed_kanapa = engine.get_snapshot(delay_sec=30)
                self.assertEqual(delayed_kanapa["moment"]["option_a"]["title"], "ATAK CAŁYM ZESPOŁEM")
            finally:
                engine.unsubscribe(sub_q_btn)

            reset_btn_snap = engine.set_custom_buttons(reset=True)
            self.assertFalse(reset_btn_snap["moment"]["customized"])
            self.assertEqual(reset_btn_snap["moment"]["option_a"]["short"], "PEŁNA NA PRZÓD")
            self.assertEqual(reset_btn_snap["moment"]["option_b"]["short"], "AUTOBUS")

            # Niezależny wybór tylko player_out, tylko player_in oraz pary player_out + player_in
            engine.submit_substitution(
                channel="stadion",
                player_out="1. Wojciech Szczęsny",
                player_in=None,
                supported_team="home",
                voter_id="only-out-1",
            )
            only_in_snap, _ = engine.submit_substitution(
                channel="kanapa",
                player_out=None,
                player_in="12. Łukasz Skorupski",
                supported_team="home",
                voter_id="only-in-1",
            )
            sub_stats = only_in_snap["substitution_stats"]
            self.assertTrue(any(x["player"] == "#1 Wojciech Szczęsny" for x in sub_stats["out_by_team"]["home"]["overall"]))
            self.assertTrue(any(x["player"] == "#12 Łukasz Skorupski" for x in sub_stats["in_by_team"]["home"]["overall"]))
            # Żaden z nich nie utworzył fałszywej pary (pairs)
            self.assertFalse(any("#1 Wojciech Szczęsny → #12 Łukasz Skorupski" == p["pair_label"] for p in sub_stats["pairs"]["overall"]))
        finally:
            engine.stop()

    def test_tv_delay_calculation_and_buffered_score_disclosure(self) -> None:
        # Wyliczanie opóźnienia TV z różnicy czasu stadionu i ekranu TV
        self.assertEqual(MatchEngine.compute_tv_delay(28 * 60 + 40, tv_minutes=28, tv_sec_part=15), 25)
        self.assertEqual(MatchEngine.compute_tv_delay(600, tv_seconds=615), 0)

        fake_now = [1000.0]
        engine = MatchEngine(seed_on_init=False, time_fn=lambda: fake_now[0])
        try:
            engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=27 * 60,
                clock_state="PAUSED",
                home_team="Polska",
                away_team="Szwecja",
            )

            # Gol pada w t = 1010.0, a przerwa następuje w t = 1012.0
            fake_now[0] = 1010.0
            engine.apply_match_feed({"home_score": 1, "away_score": 0, "clock_seconds": 27 * 60 + 10})

            fake_now[0] = 1012.0
            engine.update_clock(action="halftime")

            # W t = 1020.0 (10s po golu):
            # - widz na stadionie (0s) i widz z opóźnieniem 5s widzą 1:0 i PRZERWA
            # - widz z opóźnieniem 30s (oraz 45s) nadal widzi 0:0 i 1. POŁOWA (brak spoilerów)
            snap_live = engine.get_snapshot(delay_sec=0, now=1020.0)
            snap_5 = engine.get_snapshot(delay_sec=5, now=1020.0)
            snap_30 = engine.get_snapshot(delay_sec=30, now=1020.0)
            self.assertEqual(snap_live["match_info"]["home_score"], 1)
            self.assertEqual(snap_live["match_clock"]["status_label"], "PRZERWA")
            self.assertEqual(snap_5["match_info"]["home_score"], 1)
            self.assertEqual(snap_30["match_info"]["home_score"], 0)
            self.assertEqual(snap_30["match_info"]["away_score"], 0)
            self.assertEqual(snap_30["match_clock"]["state"], "PAUSED")
            self.assertEqual(snap_30["match_clock"]["live_seconds"], 27 * 60 + 10)

            # W t = 1026.0: widz 15s już widzi 1:0, ale widz 45s nadal widzi 0:0
            snap_15_early = engine.get_snapshot(delay_sec=15, now=1026.0)
            snap_45_early = engine.get_snapshot(delay_sec=45, now=1026.0)
            self.assertEqual(snap_15_early["match_info"]["home_score"], 1)
            self.assertEqual(snap_45_early["match_info"]["home_score"], 0)

            # W t = 1041.0 (31s po golu): widz 30s ujawnia już 1:0 (target=1011), jeszcze przed przerwą (1012)
            snap_30_after_goal = engine.get_snapshot(delay_sec=30, now=1041.0)
            self.assertEqual(snap_30_after_goal["match_info"]["home_score"], 1)
            self.assertEqual(snap_30_after_goal["match_clock"]["state"], "PAUSED")

            # W t = 1043.0: widz 30s widzi też PRZERWA, podczas gdy widz 45s wciąż widzi 0:0
            snap_30_after_ht = engine.get_snapshot(delay_sec=30, now=1043.0)
            snap_45_still_old = engine.get_snapshot(delay_sec=45, now=1043.0)
            self.assertEqual(snap_30_after_ht["match_clock"]["status_label"], "PRZERWA")
            self.assertEqual(snap_45_still_old["match_info"]["home_score"], 0)

            # W t = 1060.0: również widz 45s dostaje 1:0 i PRZERWA
            snap_45_done = engine.get_snapshot(delay_sec=45, now=1060.0)
            self.assertEqual(snap_45_done["match_info"]["home_score"], 1)
            self.assertEqual(snap_45_done["match_clock"]["status_label"], "PRZERWA")
        finally:
            engine.stop()


class _FakeSocket:
    def __init__(self, raw_request: bytes) -> None:
        self._in = io.BytesIO(raw_request)
        self._out = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        if "r" in mode:
            return self._in
        return self._out

    def sendall(self, data: bytes) -> None:
        self._out.write(data)


class TestHTTPHandlerInMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.ctx = AppContext(port=8080)
        self.handler_cls = create_handler(self.ctx)

    def tearDown(self) -> None:
        self.ctx.engine.stop()

    def _dispatch(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        headers = [f"{method} {path} HTTP/1.1", "Host: localhost:8080"]
        if body is not None:
            headers.append("Content-Type: application/json")
            headers.append(f"Content-Length: {len(payload)}")
        raw = ("\r\n".join(headers) + "\r\n\r\n").encode("utf-8") + payload
        sock = _FakeSocket(raw)
        self.handler_cls(sock, ("127.0.0.1", 50000), None)
        response_bytes = sock._out.getvalue()
        head, resp_body = response_bytes.split(b"\r\n\r\n", 1)
        head_lines = head.decode("utf-8").split("\r\n")
        status_code = int(head_lines[0].split()[1])
        resp_headers = {}
        for line in head_lines[1:]:
            k, v = line.split(":", 1)
            resp_headers[k.strip().lower()] = v.strip()
        return status_code, resp_headers, resp_body

    def test_pages_qr_and_api_flow(self) -> None:
        for route in ("/", "/stadion", "/kanapa", "/live", "/static/styles.css", "/static/app.js"):
            status, _, body = self._dispatch("GET", route)
            self.assertEqual(status, 200, f"Expected 200 for {route}")
            self.assertGreater(len(body), 100)

        status, hdrs, qr_body = self._dispatch("GET", "/api/qr?path=/stadion")
        self.assertEqual(status, 200)
        self.assertIn("image/svg+xml", hdrs["content-type"])
        self.assertIn(b"<svg", qr_body)

        status, _, vote_body = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "kanapa",
                "choice": "B",
                "bpm": 88,
                "city": "Kraków",
                "place": "dom",
                "voter_id": "test-kanapa-1",
            },
        )
        self.assertEqual(status, 200)
        vote_json = json.loads(vote_body.decode("utf-8"))
        self.assertEqual(vote_json["voter_id"], "test-kanapa-1")
        self.assertGreater(vote_json["kanapa"]["votes"], 0)

        status, _, moment_body = self._dispatch("POST", "/api/demo/moment", {"moment_id": "84"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(moment_body)["active_moment_id"], "84")

        status, _, surge_body = self._dispatch("POST", "/api/demo/surge", {"count": 500})
        self.assertEqual(status, 200)
        surge_json = json.loads(surge_body)
        self.assertEqual(surge_json["surge_count"], 1)
        self.assertTrue(surge_json["ai_commentary"]["text"])
        self.assertIn("Trybuny mówią zespołowi:", surge_json["signal_summary"]["headline"])
        self.assertIn("Kanapa mówi zespołowi:", surge_json["signal_summary"]["headline"])

        # Sekcja testowa admina: ręczny wybór drużyn i wyniku w tym samym formacie co źródło zewnętrzne
        status, _, admin_body = self._dispatch(
            "POST",
            "/api/admin/match",
            {
                "home_team": "Legia Warszawa",
                "away_team": "Lech Poznań",
                "home_score": 2,
                "away_score": 1,
            },
        )
        self.assertEqual(status, 200)
        admin_json = json.loads(admin_body)
        self.assertEqual(admin_json["match_info"]["headline"], "Legia Warszawa 2 : 1 Lech Poznań")
        self.assertEqual(admin_json["match_info"]["source"], "admin-test")
        self.assertIn("Legia Warszawa vs Lech Poznań", admin_json["moment"]["subtitle"])
        self.assertIn("2:1", admin_json["moment"]["subtitle"])

        # Zewnętrzny webhook / feed meczowy aktualizuje drużyny i wynik
        ext_status, _, ext_body = self._dispatch(
            "POST",
            "/api/external/match-webhook",
            {"home_team": "Polska", "away_team": "Niemcy", "home_score": 1, "away_score": 0},
        )
        self.assertEqual(ext_status, 200)
        ext_json = json.loads(ext_body)
        self.assertEqual(ext_json["match_info"]["headline"], "Polska 1 : 0 Niemcy")
        self.assertEqual(ext_json["match_info"]["source"], "external-webhook")

    def test_live_match_mode_clock_and_feed_endpoints(self) -> None:
        # Przełączenie w tryb LIVE_MATCH z zerowaniem liczników, wynikiem 0:0 i startem od 15:00
        status, _, mode_body = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "initial_minute": 15,
            },
        )
        self.assertEqual(status, 200)
        mode_json = json.loads(mode_body)
        self.assertEqual(mode_json["match_mode"], "LIVE_MATCH")
        self.assertEqual(mode_json["total_votes"], 0)
        self.assertEqual(mode_json["match_info"]["home_score"], 0)
        self.assertEqual(mode_json["match_info"]["away_score"], 0)
        self.assertEqual(mode_json["match_clock"]["formatted"], "15:00")
        self.assertEqual(mode_json["match_clock"]["status_label"], "NA ŻYWO • 1. POŁOWA")

        # Sztuczne dolewanie tłumu i reseed są zablokowane (403)
        surge_status, _, _ = self._dispatch("POST", "/api/demo/surge", {"count": 200})
        self.assertEqual(surge_status, 403)
        reset_status, _, _ = self._dispatch("POST", "/api/demo/reset", {"reseed": True})
        self.assertEqual(reset_status, 403)

        # Ręczna zmiana czasu jest zablokowana w LIVE_MATCH (403)
        manual_clock_status, _, _ = self._dispatch("POST", "/api/match/clock", {"seconds": 300})
        self.assertEqual(manual_clock_status, 403)

        # Zewnętrzny feed aktualizuje wynik i fazę meczu
        feed_status, _, feed_body = self._dispatch(
            "POST",
            "/api/match-feed",
            {
                "home_team": "Polska",
                "away_team": "Holandia",
                "home_score": 2,
                "away_score": 1,
                "clock_state": "HALFTIME",
            },
        )
        self.assertEqual(feed_status, 200)
        feed_json = json.loads(feed_body)
        self.assertEqual(feed_json["match_info"]["headline"], "Polska 2 : 1 Holandia")
        self.assertEqual(feed_json["match_info"]["source"], "external-feed")
        self.assertEqual(feed_json["match_clock"]["status_label"], "PRZERWA")

        # Sterowanie zegarem w LIVE_MATCH: 2. połowa -> pauza -> start -> koniec
        s_h2, _, b_h2 = self._dispatch("POST", "/api/match/clock", {"action": "second_half"})
        self.assertEqual(s_h2, 200)
        self.assertEqual(json.loads(b_h2)["match_clock"]["status_label"], "NA ŻYWO • 2. POŁOWA")

        s_fin, _, b_fin = self._dispatch("POST", "/api/match/clock", {"action": "finish"})
        self.assertEqual(s_fin, 200)
        self.assertEqual(json.loads(b_fin)["match_clock"]["status_label"], "ZAKOŃCZONY")

        # Powrót do trybu DEMO pozwala ręcznie ustawić czas i wywołać +200
        s_demo, _, _ = self._dispatch("POST", "/api/match/mode", {"mode": "DEMO"})
        self.assertEqual(s_demo, 200)
        s_time, _, b_time = self._dispatch(
            "POST", "/api/match/clock", {"time": "33:45", "clock_state": "PAUSED", "half": 1}
        )
        self.assertEqual(s_time, 200)
        self.assertEqual(json.loads(b_time)["match_clock"]["formatted"], "33:45")
        s_surge, _, _ = self._dispatch("POST", "/api/demo/surge", {"count": 200})
        self.assertEqual(s_surge, 200)

    def test_live_match_team_selection_and_supported_team_vote(self) -> None:
        # Przejście na LIVE_MATCH z wyborem drużyn od razu przy konfiguracji
        status, _, body = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "initial_seconds": 0,
                "home_team": "Polska",
                "away_team": "Szwecja",
            },
        )
        self.assertEqual(status, 200)
        snap = json.loads(body)
        self.assertEqual(snap["match_mode"], "LIVE_MATCH")
        self.assertEqual(snap["match_info"]["headline"], "Polska 0 : 0 Szwecja")
        self.assertEqual(snap["match_info"]["home_flag"], "🇵🇱")
        self.assertEqual(snap["match_info"]["away_flag"], "🇸🇪")

        # Wysyłanie sygnałów z polem supported_team (home / away / neutral)
        s1, _, b1 = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "stadion",
                "choice": "A",
                "bpm": 135,
                "sector": "Sektor D (Kocioł)",
                "supported_team": "home",
                "voter_id": "fan-home-1",
            },
        )
        self.assertEqual(s1, 200)
        s2, _, b2 = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "kanapa",
                "choice": "B",
                "bpm": 95,
                "city": "Warszawa",
                "place": "dom",
                "supported_team": "away",
                "voter_id": "fan-away-1",
            },
        )
        self.assertEqual(s2, 200)
        j2 = json.loads(b2)
        self.assertEqual(j2["support_stats"]["overall"]["home"]["votes"], 1)
        self.assertEqual(j2["support_stats"]["overall"]["away"]["votes"], 1)
        self.assertEqual(j2["support_stats"]["stadion"]["home"]["avg_bpm"], 135.0)
        self.assertEqual(j2["support_stats"]["kanapa"]["away"]["avg_bpm"], 95.0)

        # Niepoprawna (oraz usunięta neutral) wartość supported_team zwraca 400
        for bad_val in ("invalid", "neutral"):
            bad_s, _, _ = self._dispatch(
                "POST",
                "/api/vote",
                {"channel": "stadion", "choice": "A", "supported_team": bad_val},
            )
            self.assertEqual(bad_s, 400)

        # Zmiana drużyn (w tym własna nazwa) w panelu admina również w trybie LIVE_MATCH
        t_status, _, t_body = self._dispatch(
            "POST",
            "/api/match/teams",
            {
                "home_team": "Polska",
                "away_team": "Własna Reprezentacja",
                "reset_score": True,
                "reset_counters": True,
            },
        )
        self.assertEqual(t_status, 200)
        t_json = json.loads(t_body)
        self.assertEqual(t_json["match_mode"], "LIVE_MATCH")
        self.assertEqual(t_json["match_info"]["headline"], "Polska 0 : 0 Własna Reprezentacja")
        self.assertEqual(t_json["match_info"]["away_flag"], "⚽")
        self.assertEqual(t_json["total_votes"], 0)

    def test_substitution_rosters_and_buttons_http_endpoints(self) -> None:
        s_m, _, _ = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "home_team": "Polska",
                "away_team": "Szwecja",
            },
        )
        self.assertEqual(s_m, 200)

        s_r, _, b_r = self._dispatch(
            "POST",
            "/api/match/rosters",
            {
                "home_starting": "1. Wojciech Szczęsny, 9. Robert Lewandowski, 8. Jakub Moder",
                "home_bench": "12. Łukasz Skorupski, 23. Krzysztof Piątek",
                "away_starting": [{"number": 9, "name": "Alexander Isak"}],
                "away_bench": [{"number": 11, "name": "Anthony Elanga"}],
            },
        )
        self.assertEqual(s_r, 200)
        j_r = json.loads(b_r)
        self.assertEqual(j_r["rosters"]["home"]["starting"][1], {"number": 9, "name": "Robert Lewandowski"})
        self.assertEqual(j_r["rosters"]["home"]["bench"][1], {"number": 23, "name": "Krzysztof Piątek"})
        self.assertEqual(j_r["rosters"]["away"]["starting"][0], {"number": 9, "name": "Alexander Isak"})

        s_sub, _, b_sub = self._dispatch(
            "POST",
            "/api/substitution",
            {
                "channel": "stadion",
                "player_out": "8. Jakub Moder",
                "player_in": "23. Krzysztof Piątek",
                "supported_team": "home",
                "voter_id": "v1",
            },
        )
        self.assertEqual(s_sub, 200)
        j_sub = json.loads(b_sub)
        self.assertEqual(
            j_sub["substitution_stats"]["pairs"]["stadion"][0]["pair_label"],
            "#8 Jakub Moder → #23 Krzysztof Piątek",
        )

        # Zatwierdzenie zmiany na boisku przez panel admina
        s_conf, _, b_conf = self._dispatch(
            "POST",
            "/api/match/substitution/confirm",
            {"side": "home", "player_out": "8", "player_in": "23"},
        )
        self.assertEqual(s_conf, 200)
        j_conf = json.loads(b_conf)
        self.assertTrue(
            any(p["number"] == 23 and p["name"] == "Krzysztof Piątek" for p in j_conf["rosters"]["home"]["starting"])
        )

        s_btn, _, b_btn = self._dispatch(
            "POST",
            "/api/match/buttons",
            {
                "title": "Kogo wprowadzić?",
                "title_en": "Who comes on?",
                "option_a_title": "ŚWIEŻY NAPASTNIK",
                "option_a_en": "FRESH STRIKER",
                "option_b_title": "DEFENSYWNY POMOCNIK",
                "option_b_en": "HOLDING MIDFIELDER",
            },
        )
        self.assertEqual(s_btn, 200)
        j_btn = json.loads(b_btn)
        self.assertEqual(j_btn["moment"]["title"], "Kogo wprowadzić?")
        self.assertEqual(j_btn["moment"]["option_a"]["title"], "ŚWIEŻY NAPASTNIK")
        self.assertEqual(j_btn["moment"]["option_b"]["title_en"], "HOLDING MIDFIELDER")

        s_rst, _, b_rst = self._dispatch("POST", "/api/match/buttons", {"reset": True})
        self.assertEqual(s_rst, 200)
        self.assertFalse(json.loads(b_rst)["moment"]["customized"])

        # Głosy taktyczne + wskazania zejścia dla obu drużyn + reset nastawienia przez admina
        self._dispatch(
            "POST",
            "/api/vote",
            {"channel": "stadion", "choice": "A", "bpm": 132, "supported_team": "home", "voter_id": "v-att-1"},
        )
        self._dispatch(
            "POST",
            "/api/vote",
            {"channel": "kanapa", "choice": "B", "bpm": 98, "supported_team": "away", "voter_id": "v-att-2"},
        )
        self._dispatch(
            "POST",
            "/api/substitution",
            {
                "channel": "kanapa",
                "player_out": "9. Alexander Isak",
                "player_in": "11. Anthony Elanga",
                "supported_team": "away",
                "voter_id": "sub-away-http",
            },
        )
        self._dispatch("POST", "/api/match-feed", {"home_score": 2, "away_score": 1})
        self._dispatch(
            "POST",
            "/api/match/buttons",
            {
                "option_a_title": "PRESJA WYSOKO",
                "option_b_title": "OBRONA NISKO",
            },
        )

        # Resetuj nastawienie (zeruje a/b dla trybun i kanapy, zachowuje drużyny, wynik, przyciski i wskazania zmian)
        r_att, _, b_att = self._dispatch(
            "POST",
            "/api/match/attitude/reset",
            {"clear_substitutions": False},
        )
        self.assertEqual(r_att, 200)
        j_att = json.loads(b_att)
        self.assertEqual(j_att["total_votes"], 0)
        self.assertEqual(j_att["stadion"]["count_a"], 0)
        self.assertEqual(j_att["stadion"]["count_b"], 0)
        self.assertEqual(j_att["kanapa"]["count_a"], 0)
        self.assertEqual(j_att["kanapa"]["count_b"], 0)
        self.assertEqual(j_att["match_info"]["headline"], "Polska 2 : 1 Szwecja")
        self.assertEqual(j_att["moment"]["option_a"]["title"], "PRESJA WYSOKO")
        self.assertEqual(
            j_att["substitution_stats"]["out_by_team"]["away"]["overall"][0]["player"],
            "#9 Alexander Isak",
        )
        self.assertEqual(
            j_att["substitution_stats"]["in_by_team"]["away"]["overall"][0]["player"],
            "#11 Anthony Elanga",
        )

        # Niezależny sygnał zmiany przez HTTP: sam player_out oraz sam player_in
        s_only_out, _, b_oo = self._dispatch(
            "POST",
            "/api/substitution",
            {"channel": "stadion", "player_out": "9. Alexander Isak", "supported_team": "away", "voter_id": "http-oo"},
        )
        self.assertEqual(s_only_out, 200)
        s_only_in, _, b_oi = self._dispatch(
            "POST",
            "/api/substitution",
            {"channel": "kanapa", "player_in": "11. Anthony Elanga", "supported_team": "away", "voter_id": "http-oi"},
        )
        self.assertEqual(s_only_in, 200)
        j_oi = json.loads(b_oi)
        self.assertEqual(j_oi["substitution_stats"]["out_by_team"]["away"]["overall"][0]["votes"], 2)
        self.assertEqual(j_oi["substitution_stats"]["in_by_team"]["away"]["overall"][0]["votes"], 2)
        self.assertEqual(j_oi["substitution_stats"]["pairs_total"], 2)
        self.assertEqual(json.loads(b_oo)["stadion"]["pct_a"], 0.0)
        self.assertEqual(j_oi["kanapa"]["pct_b"], 0.0)

    def test_http_delayed_state_endpoint_for_kanapa(self) -> None:
        s0, _, _ = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "initial_seconds": 600,
                "clock_state": "PAUSED",
            },
        )
        self.assertEqual(s0, 200)
        time.sleep(0.05)

        sg, _, _ = self._dispatch(
            "POST",
            "/api/match-feed",
            {"home_score": 1, "away_score": 0, "clock_seconds": 605},
        )
        self.assertEqual(sg, 200)

        # Od razu po golu widz z opóźnieniem 30s i 0.25s nadal widzą 0:0
        _, _, b_30_now = self._dispatch("GET", "/api/state?delay_sec=30")
        _, _, b_short_now = self._dispatch("GET", "/api/state?delay_sec=0.25")
        self.assertEqual(json.loads(b_30_now)["match_info"]["home_score"], 0)
        self.assertEqual(json.loads(b_short_now)["match_info"]["home_score"], 0)

        # Po 0.35s widz z opóźnieniem 0.25s już widzi 1:0, a widz 30s nadal 0:0
        time.sleep(0.35)
        _, _, b_short_later = self._dispatch("GET", "/api/state?delay_sec=0.25")
        _, _, b_30_later = self._dispatch("GET", "/api/state?delay_sec=30")
        self.assertEqual(json.loads(b_short_later)["match_info"]["home_score"], 1)
        self.assertEqual(json.loads(b_30_later)["match_info"]["home_score"], 0)

    def test_websocket_rfc6455_helpers_and_ui_copy(self) -> None:
        # RFC 6455 Section 1.3 known test vector
        self.assertEqual(
            ws_accept_header("dGhlIHNhbXBsZSBub25jZQ=="),
            "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=",
        )
        frame = ws_encode_frame(0x1, b"hello")
        self.assertEqual(frame, b"\x81\x05hello")

        static_dir = ROOT / "static"
        forbidden = ("ankieta", "ankiety", "sondaż", "głosowanie", "zagłosuj")
        for path in static_dir.glob("*"):
            if path.suffix in (".html", ".js"):
                text = path.read_text(encoding="utf-8").lower()
                for word in forbidden:
                    self.assertNotIn(word, text, f"Forbidden word '{word}' in {path.name}")
        for page in ("stadion.html", "kanapa.html", "live.html", "index.html"):
            content = (static_dir / page).read_text(encoding="utf-8")
            self.assertIn("Powiedz trenerowi i zespołowi", content)
            self.assertIn("matchModeBadge", content)
            self.assertIn("matchClockBadge", content)
        for fan_page, expected_role in (("stadion.html", "STADION"), ("kanapa.html", "KANAPA")):
            fan_content = (static_dir / fan_page).read_text(encoding="utf-8")
            self.assertIn("Komu kibicujesz?", fan_content)
            self.assertIn("btnSupportHome", fan_content)
            self.assertIn("btnSupportAway", fan_content)
            self.assertNotIn("btnSupportNeutral", fan_content)
            self.assertNotIn("Neutralny", fan_content)
            self.assertIn("fanStep2Content", fan_content)
            self.assertIn("subOutList", fan_content)
            self.assertIn("subInList", fan_content)
            self.assertIn('id="subBenchBox">', fan_content)
            self.assertIn("PEŁNA NA PRZÓD", fan_content)
            self.assertIn("AUTOBUS", fan_content)
            self.assertIn("fanRoleBadge", fan_content)
            self.assertIn(expected_role, fan_content)
            # Brak przełączników i linków między widokami na stronach kibica
            self.assertNotIn("<a ", fan_content)
            self.assertNotIn('href="/live"', fan_content)
            self.assertNotIn('href="/stadion"', fan_content)
            self.assertNotIn('href="/kanapa"', fan_content)
            self.assertNotIn('href="/"', fan_content)
        kanapa_content = (static_dir / "kanapa.html").read_text(encoding="utf-8")
        self.assertIn("tvDelayVal", kanapa_content)
        self.assertIn("tvDelaySlider", kanapa_content)
        self.assertIn("tvSyncMin", kanapa_content)
        self.assertIn("tvSyncSec", kanapa_content)
        self.assertIn("btnSyncTvClock", kanapa_content)
        self.assertIn("tvBufferBadge", kanapa_content)
        self.assertIn("tvCalibrationCard", kanapa_content)
        self.assertIn("btnConfirmTvDelay", kanapa_content)
        self.assertIn("btnOpenTvCalibration", kanapa_content)
        self.assertIn("tvGateTeamsLabel", kanapa_content)
        self.assertIn("tvGateClockLabel", kanapa_content)
        # Na /kanapa kalibracja TV jest przed wyborem drużyny; grające drużyny i czas gry są widoczne, ale wynik (1 : 1) jest ukryty na starcie
        self.assertLess(kanapa_content.index('id="tvCalibrationCard"'), kanapa_content.index('id="teamStepCard"'))
        self.assertIn('id="teamStepCard" hidden', kanapa_content)
        self.assertIn('id="fanScoreboard">', kanapa_content)
        self.assertIn("Polska vs Holandia", kanapa_content)
        self.assertNotIn("Polska 1 : 1 Holandia", kanapa_content)
        self.assertIn('id="optAPct">0%</span>', kanapa_content)
        self.assertIn('id="optBPct">0%</span>', kanapa_content)
        for delta_val in ("-5", "-1", "1", "5"):
            self.assertIn(f'data-tv-delta="{delta_val}"', kanapa_content)
        live_content = (static_dir / "live.html").read_text(encoding="utf-8")
        self.assertIn('href="/stadion"', live_content)
        self.assertIn('href="/kanapa"', live_content)
        self.assertIn("matchTeamsBar", live_content)
        self.assertIn("liveSupportCard", live_content)
        self.assertIn("adminCustomizePanel", live_content)
        self.assertIn("btnResetAttitude", live_content)
        self.assertIn("Zastosuj przyciski", live_content)
        self.assertIn("PEŁNA NA PRZÓD", live_content)
        self.assertIn("AUTOBUS", live_content)
        self.assertIn("PEŁNA NA PRZÓD: 0%", live_content)
        self.assertIn("AUTOBUS: 0%", live_content)
        self.assertIn('id="supBarHome" style="width: 0%;"', live_content)
        self.assertIn("liveSubCard", live_content)
        self.assertIn("liveSubOutHomeList", live_content)
        self.assertIn("liveSubOutAwayList", live_content)
        self.assertIn("liveSubInHomeList", live_content)
        self.assertIn("liveSubInAwayList", live_content)
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        for lang_key in ("pl:", "sv:", "de:", "es:", "en:"):
            self.assertIn(lang_key, app_js)


if __name__ == "__main__":
    unittest.main()
