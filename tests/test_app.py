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
            self.assertEqual(reset_btn_snap["moment"]["option_a"]["short"], "Atak")
            self.assertEqual(reset_btn_snap["moment"]["option_b"]["short"], "Kontrola")
            self.assertEqual(reset_btn_snap["moment"]["option_c"]["short"], "Autobus")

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

    def test_stadium_stands_and_away_team_cities_and_couch_places(self) -> None:
        engine = MatchEngine(seed_on_init=False)
        try:
            # 1. Polska vs Szwecja — miasta gospodarzy i przeciwnika + trybuny
            snap_sv = engine.apply_match_feed(
                {"home_team": "Polska", "away_team": "Szwecja", "home_score": 0, "away_score": 0}
            )
            self.assertIn("Warszawa", snap_sv["meta"]["match_cities"]["home"])
            self.assertIn("Sztokholm", snap_sv["meta"]["match_cities"]["away"])
            self.assertIn("Göteborg", snap_sv["meta"]["match_cities"]["away"])
            self.assertIn("Malmö", snap_sv["meta"]["match_cities"]["away"])
            for stand_name in (
                "Trybuna Północna",
                "Trybuna Południowa",
                "Trybuna Wschodnia",
                "Trybuna Zachodnia",
            ):
                self.assertIn(stand_name, snap_sv["meta"]["match_stands"])

            # 2. Przekazywanie trybuny przez stand / zone / fan_zone i zliczanie w breakdowns
            engine.submit_vote(
                channel="stadion",
                choice="A",
                bpm=138,
                stand="Trybuna Północna",
                supported_team="home",
                voter_id="st-1",
            )
            engine.submit_vote(
                channel="stadion",
                choice="B",
                bpm=122,
                zone="Trybuna Południowa",
                supported_team="away",
                voter_id="st-2",
            )
            snap_stands, _ = engine.submit_vote(
                channel="stadion",
                choice="A",
                bpm=130,
                fan_zone="Trybuna Zachodnia",
                supported_team="home",
                voter_id="st-3",
            )
            stand_map = {s["name"]: s for s in snap_stands["breakdowns"]["stands"]}
            sector_map = {s["name"]: s for s in snap_stands["breakdowns"]["sectors"]}
            self.assertEqual(stand_map["Trybuna Północna"]["votes"], 1)
            self.assertEqual(stand_map["Trybuna Północna"]["home_votes"], 1)
            self.assertEqual(stand_map["Trybuna Południowa"]["votes"], 1)
            self.assertEqual(stand_map["Trybuna Południowa"]["away_votes"], 1)
            self.assertEqual(sector_map["Trybuna Zachodnia"]["votes"], 1)

            # 3. Miasta dla przeciwników (Szwecja, Niemcy, Hiszpania, Legia vs Lech) i własne miasto + 3 miejsca kanapowe
            engine.submit_vote(
                channel="kanapa",
                choice="B",
                bpm=92,
                city="Sztokholm",
                place="strefa",
                supported_team="away",
                voter_id="kan-sv-1",
            )
            engine.submit_vote(
                channel="kanapa",
                choice="A",
                bpm=108,
                city="Gdynia",
                place="bar",
                supported_team="home",
                voter_id="kan-custom-1",
            )
            snap_kan, _ = engine.submit_vote(
                channel="kanapa",
                choice="B",
                bpm=82,
                city="Warszawa",
                place="dom",
                supported_team="home",
                voter_id="kan-dom-1",
            )
            city_names = {c["name"]: c for c in snap_kan["breakdowns"]["cities"]}
            self.assertIn("Sztokholm", city_names)
            self.assertEqual(city_names["Sztokholm"]["away_votes"], 1)
            self.assertIn("Gdynia", city_names)
            self.assertIn("Warszawa", city_names)
            places = snap_kan["breakdowns"]["places"]
            self.assertEqual(places["dom"]["votes"], 1)
            self.assertEqual(places["bar"]["votes"], 1)
            self.assertEqual(places["strefa"]["votes"], 1)

            # Sprawdzenie list miast dla Niemiec, Hiszpanii oraz derbów Legia vs Lech
            snap_de = engine.apply_match_feed({"home_team": "Polska", "away_team": "Niemcy"})
            self.assertIn("Berlin", snap_de["meta"]["match_cities"]["away"])
            self.assertIn("Monachium", snap_de["meta"]["match_cities"]["away"])

            snap_es = engine.apply_match_feed({"home_team": "Polska", "away_team": "Hiszpania"})
            self.assertIn("Madryt", snap_es["meta"]["match_cities"]["away"])
            self.assertIn("Barcelona", snap_es["meta"]["match_cities"]["away"])

            snap_pl_club = engine.apply_match_feed(
                {"home_team": "Legia Warszawa", "away_team": "Lech Poznań"}
            )
            self.assertIn("Warszawa", snap_pl_club["meta"]["match_cities"]["home"])
            self.assertIn("Poznań", snap_pl_club["meta"]["match_cities"]["away"])
            self.assertIn("Gniezno", snap_pl_club["meta"]["match_cities"]["away"])
            self.assertTrue(
                any("Żyleta" in st for st in snap_pl_club["meta"]["match_stands"])
            )
        finally:
            engine.stop()

    def test_match_stats_peak_emotions_and_delayed_replays_for_kanapa(self) -> None:
        fake_now = [1000.0]
        engine = MatchEngine(seed_on_init=True, time_fn=lambda: fake_now[0])
        try:
            # W trybie DEMO statystyki i powtórki kluczowych momentów są automatycznie symulowane
            snap_demo_28 = engine.get_snapshot()
            self.assertGreater(snap_demo_28["match_stats"]["home"]["shots"], 0)
            self.assertGreater(len(snap_demo_28["key_moments"]), 0)
            self.assertGreater(len(snap_demo_28["peak_emotions"]), 0)
            self.assertIn("replay", snap_demo_28["key_moments"][0])
            self.assertIn("steps", snap_demo_28["key_moments"][0]["replay"])

            snap_demo_84 = engine.switch_moment("84")
            self.assertGreater(
                snap_demo_84["match_stats"]["home"]["shots"],
                snap_demo_28["match_stats"]["home"]["shots"],
            )
            self.assertGreater(len(snap_demo_84["key_moments"]), len(snap_demo_28["key_moments"]))

            # Przejście na LIVE_MATCH zeruje liczniki, statystyki i powtórki (z zachowaniem 0% przy braku głosów)
            fake_now[0] = 1000.0
            snap_live0 = engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=20 * 60,
                clock_state="PAUSED",
                home_team="Polska",
                away_team="Szwecja",
            )
            self.assertEqual(snap_live0["engagement_stats"]["overall_pct_a"], 0.0)
            self.assertEqual(snap_live0["engagement_stats"]["overall_pct_b"], 0.0)
            self.assertEqual(snap_live0["match_stats"]["home"]["shots"], 0)
            self.assertEqual(snap_live0["match_stats"]["home"]["possession"], 50)
            self.assertEqual(snap_live0["key_moments"], [])

            # W t = 1010.0 pada gol dla gospodarzy oraz admin koryguje statystyki i dodaje akcję
            fake_now[0] = 1010.0
            engine.apply_match_feed({"home_score": 1, "away_score": 0, "clock_seconds": 20 * 60 + 10})
            engine.update_match_stats(
                {
                    "home": {"possession": 62, "shots": 8, "shots_on_target": 4, "corners": 5, "yellow_cards": 1},
                    "away": {"shots": 3, "shots_on_target": 1, "corners": 2, "yellow_cards": 0},
                }
            )
            engine.add_key_moment(
                event_type="shot",
                team="home",
                title="Strzał w poprzeczkę!",
                description="Atomowe uderzenie z 18. metra.",
            )

            # W t = 1020.0 (10s po golu):
            # - /stadion (0s) widzi już 1:0, posiadanie 62%, rzuty rożne 5 oraz powtórkę gola i strzału
            # - /kanapa (bufor 30s) NIE widzi ani nowych statystyk, ani powtórki gola (zero spoilerów!)
            snap_stad = engine.get_snapshot(delay_sec=0, now=1020.0)
            snap_kan_30 = engine.get_snapshot(delay_sec=30, now=1020.0)

            self.assertEqual(snap_stad["match_info"]["home_score"], 1)
            self.assertEqual(snap_stad["match_stats"]["home"]["possession"], 62)
            self.assertEqual(snap_stad["match_stats"]["away"]["possession"], 38)
            self.assertEqual(snap_stad["match_stats"]["home"]["corners"], 5)
            self.assertTrue(any(km["type"] == "goal" for km in snap_stad["key_moments"]))
            self.assertTrue(any("poprzeczkę" in km["title"] for km in snap_stad["key_moments"]))

            self.assertEqual(snap_kan_30["match_info"]["home_score"], 0)
            self.assertEqual(snap_kan_30["match_stats"]["home"]["possession"], 50)
            self.assertEqual(snap_kan_30["match_stats"]["home"]["corners"], 0)
            self.assertEqual(snap_kan_30["key_moments"], [])

            # W t = 1042.0 (32s po golu): /kanapa z buforem 30s odblokowuje już zarówno statystyki jak i powtórki
            snap_kan_30_later = engine.get_snapshot(delay_sec=30, now=1042.0)
            self.assertEqual(snap_kan_30_later["match_info"]["home_score"], 1)
            self.assertEqual(snap_kan_30_later["match_stats"]["home"]["possession"], 62)
            self.assertEqual(snap_kan_30_later["match_stats"]["home"]["corners"], 5)
            self.assertTrue(any(km["type"] == "goal" for km in snap_kan_30_later["key_moments"]))
        finally:
            engine.stop()

    def test_unique_votes_vs_taps_and_antibot_rate_limit(self) -> None:
        fake_now = [2000.0]
        engine = MatchEngine(seed_on_init=False, time_fn=lambda: fake_now[0])
        try:
            snap0 = engine.get_snapshot()
            self.assertEqual(snap0["unique_votes"], 0)
            self.assertEqual(snap0["stadion"]["pct_a"], 0.0)
            self.assertEqual(snap0["stadion"]["pct_b"], 0.0)
            self.assertEqual(snap0["tap_stats"]["total_taps"], 0)

            # 1) Jeden kibic wysyła 25 tapnięć w jednej sekundzie (seria auto-clickera):
            # - unique_votes = 1 (100% na A),
            # - filtr anty-botowy przycina do maks. 10 tapnięć/s (15 odrzuconych).
            snap1, fan1, meta1 = engine.submit_tap_batch(
                channel="stadion",
                signal="A",
                taps=25,
                fan_id="fan-rapid-1",
                supported_team="home",
                stand="Trybuna Północna",
                bpm=134,
            )
            self.assertEqual(fan1, "fan-rapid-1")
            self.assertEqual(meta1["requested_taps"], 25)
            self.assertEqual(meta1["accepted_taps"], 10)
            self.assertEqual(meta1["dropped_taps"], 15)
            self.assertTrue(meta1["rate_limited"])
            self.assertEqual(meta1["fan_total_taps"], 10)
            self.assertEqual(snap1["unique_votes"], 1)
            self.assertEqual(snap1["stadion"]["votes"], 1)
            self.assertEqual(snap1["stadion"]["unique_votes"], 1)
            self.assertEqual(snap1["stadion"]["pct_a"], 100.0)
            self.assertEqual(snap1["stadion"]["pct_b"], 0.0)
            self.assertEqual(snap1["stadion"]["tap_count"], 10)
            self.assertEqual(snap1["tap_stats"]["total_taps"], 10)
            self.assertEqual(snap1["tap_stats"]["taps_a"], 10)
            self.assertEqual(snap1["tap_stats"]["taps_b"], 0)

            # 2) Kolejne tapnięcia tego samego fan_id w tej samej sekundzie (t+0.3s) są całkowicie odrzucane
            fake_now[0] = 2000.3
            snap2, _, meta2 = engine.submit_tap_batch(
                channel="stadion",
                signal="A",
                taps=8,
                fan_id="fan-rapid-1",
            )
            self.assertEqual(meta2["accepted_taps"], 0)
            self.assertEqual(meta2["dropped_taps"], 8)
            self.assertTrue(meta2["rate_limited"])
            self.assertEqual(snap2["unique_votes"], 1)
            self.assertEqual(snap2["tap_stats"]["total_taps"], 10)

            # 3) Po upływie >1s (t+1.1s) ten sam fan_id może znów tapować (6 tapnięć na A), nadal unique_votes = 1
            fake_now[0] = 2001.1
            snap3, _, meta3 = engine.submit_tap_batch(
                channel="stadion",
                signal="A",
                taps=6,
                fan_id="fan-rapid-1",
            )
            self.assertEqual(meta3["accepted_taps"], 6)
            self.assertEqual(meta3["dropped_taps"], 0)
            self.assertFalse(meta3["rate_limited"])
            self.assertEqual(meta3["fan_total_taps"], 16)
            self.assertEqual(snap3["unique_votes"], 1)
            self.assertEqual(snap3["tap_stats"]["total_taps"], 16)
            self.assertEqual(snap3["tap_stats"]["taps_a"], 16)

            # 4) Zmiana wyboru przez tego samego fan_id (z A na B) przenosi jego 1 głos bez dublowania
            fake_now[0] = 2002.2
            snap4, _, meta4 = engine.submit_tap_batch(
                channel="stadion",
                signal="B",
                taps=4,
                fan_id="fan-rapid-1",
            )
            self.assertEqual(meta4["accepted_taps"], 4)
            self.assertEqual(snap4["unique_votes"], 1)
            self.assertEqual(snap4["stadion"]["count_a"], 0)
            self.assertEqual(snap4["stadion"]["count_b"], 1)
            self.assertEqual(snap4["stadion"]["pct_a"], 0.0)
            self.assertEqual(snap4["stadion"]["pct_b"], 100.0)
            self.assertEqual(snap4["tap_stats"]["total_taps"], 20)
            self.assertEqual(snap4["tap_stats"]["taps_a"], 16)
            self.assertEqual(snap4["tap_stats"]["taps_b"], 4)

            # 5) Drugi kibic na /kanapa wspiera gości i klika 5 razy na A:
            # Procenty decyzyjne zależą WYŁĄCZNIE od unique_votes (1 osoba A vs 1 osoba B -> 50% / 50%),
            # mimo że tapnięcia są 21 vs 4!
            snap5, _, meta5 = engine.submit_tap_batch(
                channel="kanapa",
                signal="A",
                taps=5,
                fan_id="fan-couch-2",
                supported_team="away",
                city="Amsterdam",
                place="bar",
                bpm=108,
            )
            self.assertEqual(meta5["accepted_taps"], 5)
            self.assertEqual(snap5["unique_votes"], 2)
            self.assertEqual(snap5["engagement_stats"]["unique_votes"], 2)
            self.assertEqual(snap5["engagement_stats"]["unique_count_a"], 1)
            self.assertEqual(snap5["engagement_stats"]["unique_count_b"], 1)
            self.assertEqual(snap5["engagement_stats"]["overall_pct_a"], 50.0)
            self.assertEqual(snap5["engagement_stats"]["overall_pct_b"], 50.0)
            self.assertEqual(snap5["tap_stats"]["total_taps"], 25)
            self.assertEqual(snap5["tap_stats"]["stadion"]["total_taps"], 20)
            self.assertEqual(snap5["tap_stats"]["kanapa"]["total_taps"], 5)
            self.assertEqual(snap5["tap_stats"]["by_team"]["home"]["total_taps"], 20)
            self.assertEqual(snap5["tap_stats"]["by_team"]["away"]["total_taps"], 5)
            self.assertGreater(snap5["tap_stats"]["taps_per_sec"], 0.0)
            self.assertEqual(snap5["tap_stats"]["taps_per_min"], 25)

            # 6) Reset nastawienia zeruje zarówno głosy indywidualne, jak i tapnięcia
            snap_reset = engine.reset_attitude()
            self.assertEqual(snap_reset["unique_votes"], 0)
            self.assertEqual(snap_reset["tap_stats"]["total_taps"], 0)
            self.assertEqual(snap_reset["engagement_stats"]["overall_pct_a"], 0.0)
            self.assertEqual(snap_reset["engagement_stats"]["overall_pct_b"], 0.0)
        finally:
            engine.stop()

    def test_vote_scenarios_three_options_and_tv_delay(self) -> None:
        fake_now = [3000.0]
        engine = MatchEngine(seed_on_init=False, time_fn=lambda: fake_now[0])
        try:
            # Stan początkowy w t=3000.0: domyślny układ 3 decyzji: Atak, Kontrola, Autobus
            snap_init = engine.get_snapshot(delay_sec=0, now=3000.0)
            self.assertEqual(snap_init["active_scenario_id"], "default")
            self.assertEqual(len(snap_init["moment"]["options"]), 3)
            self.assertEqual(snap_init["moment"]["option_a"]["title"], "Atak")
            self.assertEqual(snap_init["moment"]["option_b"]["title"], "Kontrola")
            self.assertEqual(snap_init["moment"]["option_c"]["title"], "Autobus")
            self.assertEqual(snap_init["moment"]["option_a"]["title_en"], "Attack")
            self.assertEqual(snap_init["moment"]["option_b"]["title_en"], "Control")
            self.assertEqual(snap_init["moment"]["option_c"]["title_en"], "Bus")

            # Scenariusz 2-opcjowy ("yesno" = Tak / Nie) ukrywa 3. przycisk (option_c = None) i odrzuca wybór "C"
            snap_2opt = engine.apply_vote_scenario("yesno", reset_votes=True)
            self.assertEqual(snap_2opt["active_scenario_id"], "yesno")
            self.assertEqual(len(snap_2opt["moment"]["options"]), 2)
            self.assertEqual(snap_2opt["moment"]["option_a"]["title"], "Tak")
            self.assertEqual(snap_2opt["moment"]["option_b"]["title"], "Nie")
            self.assertIsNone(snap_2opt["moment"]["option_c"])
            with self.assertRaises(ValueError):
                engine.submit_vote(channel="stadion", choice="C", voter_id="fan-bad")

            # Powrót do domyślnego 3-opcjowego przed testem opóźnienia TV
            engine.apply_vote_scenario("default", reset_votes=True)

            # W t=3010.0 admin przełącza sytuację boiskową na "foul" (Faul -> 3 opcje)
            fake_now[0] = 3010.0
            snap_foul = engine.apply_vote_scenario("foul", reset_votes=True)
            self.assertEqual(snap_foul["active_scenario_id"], "foul")
            self.assertEqual(len(snap_foul["moment"]["options"]), 3)
            self.assertEqual(snap_foul["moment"]["option_a"]["title"], "Nic (gramy dalej)")
            self.assertEqual(snap_foul["moment"]["option_b"]["title"], "Żółta kartka")
            self.assertEqual(snap_foul["moment"]["option_c"]["title"], "Czerwona kartka")
            self.assertEqual(snap_foul["moment"]["option_a"]["title_en"], "Play on (no card)")
            self.assertEqual(snap_foul["moment"]["option_b"]["title_en"], "Yellow card")
            self.assertEqual(snap_foul["moment"]["option_c"]["title_en"], "Red card")
            # Brak głosów -> 0% dla wszystkich 3 opcji
            self.assertEqual(snap_foul["stadion"]["pct_a"], 0.0)
            self.assertEqual(snap_foul["stadion"]["pct_b"], 0.0)
            self.assertEqual(snap_foul["stadion"]["pct_c"], 0.0)

            # Widz na /kanapa z opóźnieniem TV 25s w t=3010.0 NIE dostaje jeszcze pytania o faul (zero spoilerów!)
            snap_kan_early = engine.get_snapshot(delay_sec=25, now=3010.0)
            self.assertEqual(snap_kan_early["active_scenario_id"], "default")
            self.assertEqual(snap_kan_early["moment"]["option_c"]["title"], "Autobus")

            # W t=3036.0 (26s później) /kanapa z buforem 25s widzi już scenariusz "foul" z 3 opcjami
            snap_kan_synced = engine.get_snapshot(delay_sec=25, now=3036.0)
            self.assertEqual(snap_kan_synced["active_scenario_id"], "foul")
            self.assertEqual(snap_kan_synced["moment"]["option_c"]["title"], "Czerwona kartka")

            # Kibice głosują i tapują na wszystkie 3 opcje A / B / C
            fake_now[0] = 3011.0
            engine.submit_tap_batch(channel="stadion", signal="A", taps=2, fan_id="f-a", supported_team="home")
            engine.submit_tap_batch(channel="stadion", signal="B", taps=4, fan_id="f-b", supported_team="home")
            snap_3, _, _ = engine.submit_tap_batch(
                channel="kanapa", signal="C", taps=6, fan_id="f-c", supported_team="away", city="Amsterdam", place="bar"
            )
            self.assertEqual(snap_3["unique_votes"], 3)
            self.assertEqual(snap_3["engagement_stats"]["unique_count_a"], 1)
            self.assertEqual(snap_3["engagement_stats"]["unique_count_b"], 1)
            self.assertEqual(snap_3["engagement_stats"]["unique_count_c"], 1)
            self.assertAlmostEqual(
                snap_3["engagement_stats"]["overall_pct_a"]
                + snap_3["engagement_stats"]["overall_pct_b"]
                + snap_3["engagement_stats"]["overall_pct_c"],
                100.0,
                places=1,
            )
            self.assertEqual(snap_3["tap_stats"]["taps_a"], 2)
            self.assertEqual(snap_3["tap_stats"]["taps_b"], 4)
            self.assertEqual(snap_3["tap_stats"]["taps_c"], 6)
            self.assertEqual(snap_3["tap_stats"]["total_taps"], 12)

            # Scenariusze VAR i powrót do domyślnego 3-opcjowego (Atak / Kontrola / Autobus)
            snap_var = engine.apply_vote_scenario("var", reset_votes=True)
            self.assertEqual(snap_var["moment"]["option_a"]["title"], "Brak karnego")
            self.assertEqual(snap_var["moment"]["option_b"]["title"], "Rzut karny")
            self.assertEqual(snap_var["moment"]["option_c"]["title"], "Spalony / Anuluj")

            snap_def = engine.apply_vote_scenario("default", reset_votes=True)
            self.assertEqual(snap_def["active_scenario_id"], "default")
            self.assertEqual(len(snap_def["moment"]["options"]), 3)
            self.assertEqual(snap_def["moment"]["option_a"]["short"], "Atak")
            self.assertEqual(snap_def["moment"]["option_b"]["short"], "Kontrola")
            self.assertEqual(snap_def["moment"]["option_c"]["short"], "Autobus")
        finally:
            engine.stop()

    def test_emotional_reactions_timestamps_and_auto_replay_spikes(self) -> None:
        fake_now = [4000.0]
        engine = MatchEngine(seed_on_init=False, time_fn=lambda: fake_now[0])
        try:
            engine.set_match_mode(
                mode="LIVE_MATCH",
                reset_counters=True,
                reset_score=True,
                initial_seconds=28 * 60 + 15,
                clock_state="PAUSED",
            )
            self.assertEqual(engine.get_snapshot(now=4000.0)["key_moments"], [])

            # Pojedyncza reakcja z /kanapa z tv_delay_sec=20 zapisuje efektywny czas meczu 27:55 (bez skoku powtórki)
            fake_now[0] = 4005.0
            snap_r1, _, meta_r1 = engine.submit_reaction_batch(
                channel="kanapa",
                reaction="boo",
                taps=3,
                fan_id="rx-kan-1",
                supported_team="home",
                tv_delay_sec=20,
            )
            self.assertEqual(meta_r1["accepted_taps"], 3)
            self.assertEqual(meta_r1["match_clock"], "27:55")
            self.assertEqual(meta_r1["event_ts"], 4005.0)
            self.assertFalse(meta_r1["spike_triggered"])
            self.assertEqual(snap_r1["reaction_stats"]["totals"]["boo"]["kanapa"], 3)
            self.assertEqual(len(snap_r1["reaction_stats"]["recent_events"]), 1)
            self.assertEqual(snap_r1["reaction_stats"]["recent_events"][0]["match_clock"], "27:55")

            # Nagły skok reakcji "boo" z /stadion (6 tapnięć -> łącznie 9 w oknie 15s >= próg 8):
            # automatycznie tworzy kandydata do powtórki z timestampem 28:15!
            fake_now[0] = 4008.0
            snap_r2, _, meta_r2 = engine.submit_reaction_batch(
                channel="stadion",
                reaction="boo",
                taps=6,
                fan_id="rx-stad-1",
                supported_team="home",
            )
            self.assertTrue(meta_r2["spike_triggered"])
            self.assertIsNotNone(meta_r2["replay_moment_id"])
            self.assertEqual(meta_r2["match_clock"], "28:15")
            spike_kms = [km for km in snap_r2["key_moments"] if km.get("source") == "reaction_spike"]
            self.assertEqual(len(spike_kms), 1)
            self.assertEqual(spike_kms[0]["reaction_type"], "boo")
            self.assertEqual(spike_kms[0]["clock"], "28:15")
            self.assertEqual(spike_kms[0]["reaction_count"], 9)
            self.assertIn("Buczenie / Faul!", spike_kms[0]["title"])
            self.assertIn("Boo / Foul!", spike_kms[0]["title_en"])

            # Kolejna fala tej samej reakcji w ciągu 25s podbija istniejący kandydat (nie dubluje karty)
            fake_now[0] = 4010.0
            snap_r3, _, meta_r3 = engine.submit_reaction_batch(
                channel="stadion",
                reaction="boo",
                taps=5,
                fan_id="rx-stad-2",
                supported_team="away",
            )
            self.assertTrue(meta_r3["spike_triggered"])
            self.assertEqual(meta_r3["replay_moment_id"], meta_r2["replay_moment_id"])
            spike_kms_after = [km for km in snap_r3["key_moments"] if km.get("source") == "reaction_spike"]
            self.assertEqual(len(spike_kms_after), 1)
            self.assertEqual(spike_kms_after[0]["reaction_count"], 14)

            # Widz /kanapa z buforem 30s w t=4010.0 NIE widzi jeszcze kandydata na powtórkę (anty-spoiler!)
            snap_kan_delayed = engine.get_snapshot(delay_sec=30, now=4010.0)
            self.assertEqual(snap_kan_delayed["key_moments"], [])

            # W t=4042.0 (>30s później) widz /kanapa widzi już wygenerowaną powtórkę ze skoku reakcji
            snap_kan_later = engine.get_snapshot(delay_sec=30, now=4042.0)
            self.assertTrue(any(km.get("source") == "reaction_spike" for km in snap_kan_later["key_moments"]))

            # Ochrona anty-botowa dla reakcji (maks. 10/s na jedno fan_id)
            fake_now[0] = 4050.0
            _, _, meta_bot = engine.submit_reaction_batch(
                channel="stadion",
                reaction="goal",
                taps=18,
                fan_id="rx-bot-1",
            )
            self.assertEqual(meta_bot["accepted_taps"], 10)
            self.assertEqual(meta_bot["dropped_taps"], 8)
            self.assertTrue(meta_bot["rate_limited"])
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

    def test_http_stand_zone_fields_and_opponent_cities(self) -> None:
        s_t, _, b_t = self._dispatch(
            "POST",
            "/api/match/teams",
            {
                "home_team": "Polska",
                "away_team": "Szwecja",
                "reset_score": True,
                "reset_counters": True,
            },
        )
        self.assertEqual(s_t, 200)
        jt = json.loads(b_t)
        self.assertIn("Sztokholm", jt["meta"]["match_cities"]["away"])
        self.assertIn("Trybuna Północna", jt["meta"]["match_stands"])

        # Głos ze stadionu z polem stand oraz drugi z fan_zone
        s1, _, _ = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "stadion",
                "choice": "A",
                "bpm": 141,
                "stand": "Trybuna Północna",
                "supported_team": "home",
                "voter_id": "http-stand-1",
            },
        )
        self.assertEqual(s1, 200)
        s2, _, b2 = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "stadion",
                "choice": "B",
                "bpm": 124,
                "fan_zone": "Trybuna Południowa",
                "supported_team": "away",
                "voter_id": "http-stand-2",
            },
        )
        self.assertEqual(s2, 200)
        j2 = json.loads(b2)
        stands = {x["name"]: x for x in j2["breakdowns"]["stands"]}
        self.assertEqual(stands["Trybuna Północna"]["votes"], 1)
        self.assertEqual(stands["Trybuna Południowa"]["votes"], 1)

        # Głosy z kanapy z miastem przeciwnika (Sztokholm), własnym miastem oraz miejscem strefa/bar
        s3, _, _ = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "kanapa",
                "choice": "B",
                "bpm": 96,
                "place": "strefa",
                "city": "Sztokholm",
                "supported_team": "away",
                "voter_id": "http-kan-away",
            },
        )
        self.assertEqual(s3, 200)
        s4, _, b4 = self._dispatch(
            "POST",
            "/api/vote",
            {
                "channel": "kanapa",
                "choice": "A",
                "bpm": 109,
                "place": "bar",
                "city": "Sopot",
                "supported_team": "home",
                "voter_id": "http-kan-custom",
            },
        )
        self.assertEqual(s4, 200)
        j4 = json.loads(b4)
        city_map = {c["name"]: c for c in j4["breakdowns"]["cities"]}
        self.assertEqual(city_map["Sztokholm"]["votes"], 1)
        self.assertEqual(city_map["Sopot"]["votes"], 1)
        self.assertEqual(j4["breakdowns"]["places"]["strefa"]["votes"], 1)
        self.assertEqual(j4["breakdowns"]["places"]["bar"]["votes"], 1)

    def test_http_admin_match_stats_and_key_moments_with_tv_delay(self) -> None:
        s_m, _, b_m = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "initial_seconds": 18 * 60,
                "clock_state": "PAUSED",
                "home_team": "Polska",
                "away_team": "Niemcy",
            },
        )
        self.assertEqual(s_m, 200)
        jm = json.loads(b_m)
        self.assertEqual(jm["engagement_stats"]["overall_pct_a"], 0.0)
        self.assertEqual(jm["match_stats"]["home"]["shots"], 0)
        self.assertEqual(jm["key_moments"], [])
        time.sleep(0.05)

        # Admin koryguje statystyki meczowe w LIVE_MATCH
        s_st, _, b_st = self._dispatch(
            "POST",
            "/api/match/stats",
            {
                "home": {"possession": 60, "shots": 9, "shots_on_target": 4, "corners": 5, "yellow_cards": 1, "red_cards": 0},
                "away": {"shots": 5, "shots_on_target": 2, "corners": 2, "yellow_cards": 2, "red_cards": 0},
            },
        )
        self.assertEqual(s_st, 200)
        jst = json.loads(b_st)
        self.assertEqual(jst["match_stats"]["home"]["possession"], 60)
        self.assertEqual(jst["match_stats"]["away"]["possession"], 40)
        self.assertEqual(jst["match_stats"]["home"]["corners"], 5)
        self.assertEqual(jst["match_stats"]["away"]["yellow_cards"], 2)

        # Admin dodaje kluczowy moment / powtórkę na oś czasu
        s_km, _, b_km = self._dispatch(
            "POST",
            "/api/match/moments",
            {
                "type": "goal",
                "team": "home",
                "title": "Bramka głową po rzucie rożnym!",
                "description": "Dośrodkowanie w pole karne i pewny strzał pod poprzeczkę.",
            },
        )
        self.assertEqual(s_km, 200)
        jkm = json.loads(b_km)
        self.assertTrue(any("Bramka głową" in km["title"] for km in jkm["key_moments"]))

        # Widz /kanapa z buforem 30s NIE dostaje przedwcześnie nowych statystyk ani powtórki gola
        _, _, b_delayed = self._dispatch("GET", "/api/state?delay_sec=30")
        jd = json.loads(b_delayed)
        self.assertEqual(jd["match_stats"]["home"]["possession"], 50)
        self.assertEqual(jd["match_stats"]["home"]["corners"], 0)
        self.assertEqual(jd["key_moments"], [])

        # Widz na żywo (0s) ma dostęp od razu
        _, _, b_live = self._dispatch("GET", "/api/state?delay_sec=0")
        jl = json.loads(b_live)
        self.assertEqual(jl["match_stats"]["home"]["possession"], 60)
        self.assertTrue(any("Bramka głową" in km["title"] for km in jl["key_moments"]))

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
        self.assertFalse((static_dir / "pzpn-logo.svg").exists(), "pzpn-logo.svg should be removed")
        for page in ("stadion.html", "kanapa.html", "live.html", "index.html"):
            content = (static_dir / page).read_text(encoding="utf-8")
            self.assertIn("Powiedz trenerowi i zespołowi", content)
            self.assertIn("matchModeBadge", content)
            self.assertIn("matchClockBadge", content)
            self.assertIn('data-theme="light"', content, f"Missing default data-theme in {page}")
            self.assertIn("gtvk_ui_theme", content, f"Missing theme localStorage bootstrap in {page}")
            # Globalny przełącznik PL | EN oraz przełącznik motywu Jasny/Ciemny w nagłówku (topbar), bez logo PZPN
            header_html = content.split("</header>", 1)[0]
            self.assertNotIn("pzpn-logo.svg", header_html, f"Unexpected PZPN logo in header of {page}")
            self.assertNotIn("pzpnLogoImg", header_html, f"Unexpected pzpnLogoImg in header of {page}")
            self.assertIn('id="btnThemeToggle"', header_html, f"Missing btnThemeToggle in header of {page}")
            self.assertIn('id="themeToggleIcon"', header_html, f"Missing themeToggleIcon in header of {page}")
            self.assertIn('id="themeToggleLabel"', header_html, f"Missing themeToggleLabel in header of {page}")
            self.assertIn('id="langSwitcher"', header_html, f"Missing langSwitcher in header of {page}")
            self.assertIn('id="btnLangPl"', header_html, f"Missing btnLangPl in header of {page}")
            self.assertIn('id="btnLangEn"', header_html, f"Missing btnLangEn in header of {page}")
            self.assertIn('data-lang="pl"', header_html, f"Missing data-lang=pl in header of {page}")
            self.assertIn('data-lang="en"', header_html, f"Missing data-lang=en in header of {page}")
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
            self.assertIn("Atak", fan_content)
            self.assertIn("Kontrola", fan_content)
            self.assertIn("Autobus", fan_content)
            self.assertIn("emotionReactionsCard", fan_content)
            self.assertIn("btnReactGoal", fan_content)
            self.assertIn("btnReactBoo", fan_content)
            self.assertIn("btnReactGasp", fan_content)
            self.assertIn("btnReactCheer", fan_content)
            self.assertIn("fanRoleBadge", fan_content)
            self.assertIn(expected_role, fan_content)
            # Brak przełączników i linków między widokami na stronach kibica
            self.assertNotIn("<a ", fan_content)
            self.assertNotIn('href="/live"', fan_content)
            self.assertNotIn('href="/stadion"', fan_content)
            self.assertNotIn('href="/kanapa"', fan_content)
            self.assertNotIn('href="/"', fan_content)
            # Brak technicznych opisów "od kuchni" na widokach kibica
            fan_lower = fan_content.lower()
            for jargon in (
                "zapisuje czas do powtórek",
                "timestamps replays",
                "trzeci przycisk znika",
                "kandydat do powtórki",
                "twój wybór = 1 głos",
                "bufor",
                "kalibracj",
            ):
                self.assertNotIn(jargon, fan_lower, f"Backend/technical jargon '{jargon}' found in {fan_page}")
        index_lower = (static_dir / "index.html").read_text(encoding="utf-8").lower()
        for jargon in ("bez instalacji", "zegar meczowy 1s", "+200"):
            self.assertNotIn(jargon, index_lower, f"Technical jargon '{jargon}' found in index.html")
        # Na /stadion wybór trybuny/sektora znajduje się w kroku wyboru drużyny (przed opcjami sygnału i zmian)
        stadion_content = (static_dir / "stadion.html").read_text(encoding="utf-8")
        self.assertIn("stadionStandBox", stadion_content)
        self.assertIn("standPickerGroup", stadion_content)
        for stand_label in ("Trybuna Północna", "Trybuna Południowa", "Trybuna Wschodnia", "Trybuna Zachodnia"):
            self.assertIn(stand_label, stadion_content)
        self.assertLess(stadion_content.index('id="teamStepCard"'), stadion_content.index('id="stadionStandBox"'))
        self.assertLess(stadion_content.index('id="stadionStandBox"'), stadion_content.index('id="fanStep2Content"'))
        self.assertEqual(stadion_content.count('id="lblSectorTitle"'), 1)
        # Centrum meczu (statystyki + powtórki) oraz zwijany pasek profilu kibica ("Zmień") na /stadion
        for hub_id in (
            "fanMatchHubCard",
            "tabFanStats",
            "tabFanReplays",
            "fanStatsPane",
            "fanReplaysPane",
            "fanMomentsTimeline",
            "fanReplayStage",
            "userTapCounterBox",
            "userTapCount",
            "stadionProfileSummaryBar",
            "stadionProfileSummaryText",
            "btnOpenStadionProfile",
            "btnConfirmStadionSetup",
            "btnOptC",
        ):
            self.assertIn(hub_id, stadion_content)
        self.assertIn("Daj znać, co widzisz na boisku", stadion_content)
        self.assertIn("Podkręć doping", stadion_content)
        self.assertIn("Kogo zmieniamy?", stadion_content)
        self.assertIn('id="btnOpenStadionProfile">Zmień</button>', stadion_content)

        kanapa_content = (static_dir / "kanapa.html").read_text(encoding="utf-8")
        self.assertIn("tvDelayVal", kanapa_content)
        self.assertIn("tvDelaySlider", kanapa_content)
        self.assertIn("tvSyncMin", kanapa_content)
        self.assertIn("tvSyncSec", kanapa_content)
        self.assertIn("btnSyncTvClock", kanapa_content)
        self.assertIn("tvHeroClockBox", kanapa_content)
        self.assertIn("tvHeroClock", kanapa_content)
        self.assertIn("tvHeroLiveStadium", kanapa_content)
        self.assertIn("btnTvMinUp", kanapa_content)
        self.assertIn("btnTvMinDown", kanapa_content)
        self.assertIn("btnTvSecUp", kanapa_content)
        self.assertIn("btnTvSecDown", kanapa_content)
        for step_spec in ("min:-1", "min:1", "sec:-1", "sec:1"):
            self.assertIn(f'data-tv-field-step="{step_spec}"', kanapa_content)
        self.assertIn("tvBufferBadge", kanapa_content)
        self.assertIn("tvCalibrationCard", kanapa_content)
        self.assertIn("btnConfirmTvDelay", kanapa_content)
        self.assertIn("btnOpenTvCalibration", kanapa_content)
        self.assertIn("tvGateTeamsLabel", kanapa_content)
        self.assertIn("tvGateClockLabel", kanapa_content)
        self.assertIn("kanapaLocationBox", kanapa_content)
        self.assertIn("btnPlaceDom", kanapa_content)
        self.assertIn("btnPlaceBar", kanapa_content)
        self.assertIn("btnPlaceStrefa", kanapa_content)
        self.assertIn("citySelect", kanapa_content)
        self.assertIn("customCityInput", kanapa_content)
        self.assertIn("btnConfirmKanapaSetup", kanapa_content)
        self.assertIn("kanapaProfileSummaryBar", kanapa_content)
        self.assertIn('value="__custom__"', kanapa_content)
        self.assertIn("Amsterdam", kanapa_content)
        for hub_id in ("fanMatchHubCard", "tabFanStats", "tabFanReplays", "fanStatsPane", "fanReplaysPane", "fanMomentsTimeline", "fanReplayStage", "fanHubDelayBadge", "userTapCounterBox", "userTapCount", "btnOptC"):
            self.assertIn(hub_id, kanapa_content)
        self.assertIn("Ustaw czas z TV — gramy bez spoilerów", kanapa_content)
        self.assertIn("Podkręć doping", kanapa_content)
        self.assertIn("Kogo zmieniamy?", kanapa_content)
        self.assertIn('id="btnOpenKanapaProfile">Zmień</button>', kanapa_content)
        self.assertIn('id="btnOpenTvCalibration">Zmień</button>', kanapa_content)
        # Ścisła kolejność na /kanapa:
        # 1) synchronizacja czasu TV -> 2) wybór drużyny + miejsce kibicowania + miasto -> 3) opcje sygnału, zmian, statystyk i powtórek
        self.assertLess(kanapa_content.index('id="tvCalibrationCard"'), kanapa_content.index('id="teamStepCard"'))
        self.assertLess(kanapa_content.index('id="teamStepCard"'), kanapa_content.index('id="kanapaLocationBox"'))
        self.assertLess(kanapa_content.index('id="kanapaLocationBox"'), kanapa_content.index('id="btnPlaceDom"'))
        self.assertLess(kanapa_content.index('id="btnPlaceDom"'), kanapa_content.index('id="citySelect"'))
        self.assertLess(kanapa_content.index('id="citySelect"'), kanapa_content.index('id="btnConfirmKanapaSetup"'))
        self.assertLess(kanapa_content.index('id="btnConfirmKanapaSetup"'), kanapa_content.index('id="fanStep2Content"'))
        self.assertLess(kanapa_content.index('id="fanStep2Content"'), kanapa_content.index('id="btnOptA"'))
        self.assertLess(kanapa_content.index('id="fanStep2Content"'), kanapa_content.index('id="fanMatchHubCard"'))
        self.assertIn('id="teamStepCard" hidden', kanapa_content)
        self.assertIn('id="fanStep2Content" hidden', kanapa_content)
        self.assertIn('id="kanapaProfileSummaryBar" hidden', kanapa_content)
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
        self.assertIn("Atak: 0%", live_content)
        self.assertIn("Kontrola: 0%", live_content)
        self.assertIn("Autobus: 0%", live_content)
        self.assertIn('id="supBarHome" style="width: 0%;"', live_content)
        self.assertIn("liveSubCard", live_content)
        self.assertIn("liveSubOutHomeList", live_content)
        self.assertIn("liveSubOutAwayList", live_content)
        self.assertIn("liveSubInHomeList", live_content)
        self.assertIn("liveSubInAwayList", live_content)
        self.assertIn("stadionSectors", live_content)
        self.assertIn("kanapaPlaces", live_content)
        self.assertIn("kanapaCities", live_content)
        for admin_stat_id in (
            "adminMatchStatsSection",
            "statTotalFans",
            "statChannelSplit",
            "statTacticalSplit",
            "statAvgPeakBpm",
            "liveMatchStatsBars",
            "adminStatsEditor",
            "btnSaveMatchStats",
            "statHomePossession",
            "statHomeShots",
            "statHomeCorners",
            "statHomeYellow",
            "statHomeRed",
            "livePeakEmotions",
            "liveKeyMomentsList",
            "btnAddKeyMoment",
            "liveTotalTaps",
            "stadionTaps",
            "kanapaTaps",
            "adminVotesVsTapsGrid",
            "adminUniqueVotesCard",
            "adminTapEnergyCard",
            "statUniqueTotal",
            "statUniqueSplit",
            "statUniqueChannels",
            "statUniqueTeams",
            "statTapTotal",
            "statTapRate",
            "statTapSplit",
            "statTapChannels",
            "statTapTeams",
            "adminScenariosBar",
            "btnScenarioFoul",
            "btnScenarioVar",
            "btnScenarioChance",
            "btnScenarioYesNo",
            "btnScenarioDefault",
            "adminActiveScenarioBadge",
            "btnCfgOptC",
            "stadionOptCLabel",
            "kanapaOptCLabel",
            "adminReactionsPanel",
            "statReactGoal",
            "statReactBoo",
            "statReactGasp",
            "statReactCheer",
        ):
            self.assertIn(admin_stat_id, live_content)
        styles_css = (static_dir / "styles.css").read_text(encoding="utf-8")
        styles_lower = styles_css.lower()
        self.assertIn(".impulse-btn[hidden]", styles_css)
        self.assertIn("display: none !important;", styles_css)
        # Oryginalny tryb ciemny oraz tryb jasny (styl PZPN bez logo)
        for theme_token in (
            "#07090e",
            "#141a26",
            "#ef233c",
            ':root[data-theme="light"]',
            'html[data-theme="light"]',
            "#f6f3ee",
            "#c8102e",
            "#d5b376",
            "#7a0c1e",
            ".theme-toggle-btn",
            'html[data-theme="light"] .pzpn-logo-wrap',
        ):
            self.assertIn(theme_token, styles_lower, f"Missing theme token '{theme_token}' in styles.css")
        app_js = (static_dir / "app.js").read_text(encoding="utf-8")
        for lang_key in ("pl:", "sv:", "de:", "es:", "en:"):
            self.assertIn(lang_key, app_js)
        self.assertIn("payload.stand = selectedSector", app_js)
        self.assertIn("payload.zone = selectedSector", app_js)
        self.assertIn("payload.fan_zone = selectedSector", app_js)
        self.assertIn("populateKanapaCitySelect", app_js)
        self.assertIn("kanapaSetupConfirmed", app_js)
        self.assertIn("isEditingTvClockFields", app_js)
        self.assertIn("updateTvClockPreview", app_js)
        self.assertIn("buildReplayPitchSVG", app_js)
        self.assertIn("renderFanMatchHub", app_js)
        self.assertIn("document.activeElement !== tvSyncMin", app_js)
        self.assertIn("document.activeElement !== tvSyncSec", app_js)
        # Globalny przełącznik PL | EN: zapis w localStorage, brak przeładowania i priorytet nad językiem drużyny
        self.assertIn("gtvk_ui_lang_override", app_js)
        self.assertIn("setManualUiLang", app_js)
        self.assertIn("initLangSwitcher", app_js)
        self.assertIn("applyStaticDataI18n", app_js)
        self.assertIn("PAGE_I18N", app_js)
        self.assertIn("FAN_EXTRA_I18N", app_js)
        self.assertNotIn("location.reload", app_js)
        # Szybkie tapowanie w stylu TikTok Live + batching 350 ms przez WebSocket
        self.assertIn("const TAP_BATCH_MS = 350;", app_js)
        self.assertIn('type: "tap_batch"', app_js)
        self.assertIn("handleImpulseTap", app_js)
        self.assertIn("spawnTapSpark", app_js)
        self.assertIn("flushTapBatch", app_js)
        self.assertIn("/api/tap-batch", app_js)
        # Zwijanie profilu na /stadion, ukrywanie 3. przycisku przy 2 opcjach, scenariusze i reakcje emocjonalne
        self.assertIn("stadionProfileOpen", app_js)
        self.assertIn("stadionSetupConfirmed", app_js)
        self.assertIn("currentScenarioSeq", app_js)
        self.assertIn("/api/match/scenario", app_js)
        self.assertIn('btnC.style.display = "none"', app_js)
        self.assertIn("impulseGrid.classList.toggle(\"cols-2\", !hasOptC)", app_js)
        self.assertIn("handleEmotionReaction", app_js)
        self.assertIn("flushReactionBatch", app_js)
        self.assertIn("/api/reaction", app_js)
        self.assertIn('type: "reaction_batch"', app_js)

    def test_http_pitch_scenarios_and_delayed_kanapa_state(self) -> None:
        s_m, _, _ = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "home_team": "Polska",
                "away_team": "Holandia",
            },
        )
        self.assertEqual(s_m, 200)
        time.sleep(0.05)

        # Admin klika szybki scenariusz "Faul" -> 3 opcje: Nic / Żółta kartka / Czerwona kartka
        s_sc, _, b_sc = self._dispatch(
            "POST",
            "/api/match/scenario",
            {"scenario_id": "foul", "reset_votes": True},
        )
        self.assertEqual(s_sc, 200)
        jsc = json.loads(b_sc)
        self.assertEqual(jsc["active_scenario_id"], "foul")
        self.assertEqual(jsc["moment"]["option_a"]["title"], "Nic (gramy dalej)")
        self.assertEqual(jsc["moment"]["option_b"]["title"], "Żółta kartka")
        self.assertEqual(jsc["moment"]["option_c"]["title"], "Czerwona kartka")
        self.assertEqual(jsc["engagement_stats"]["overall_pct_c"], 0.0)

        # Kibic głosuje i tapuje na 3. opcję ("C" = Czerwona kartka)
        s_tap, _, b_tap = self._dispatch(
            "POST",
            "/api/tap-batch",
            {
                "channel": "stadion",
                "signal": "C",
                "taps": 5,
                "fan_id": "fan-red-card-1",
                "supported_team": "home",
                "stand": "Trybuna Północna",
                "bpm": 146,
            },
        )
        self.assertEqual(s_tap, 200)
        jtap = json.loads(b_tap)
        self.assertEqual(jtap["unique_votes"], 1)
        self.assertEqual(jtap["stadion"]["count_c"], 1)
        self.assertEqual(jtap["stadion"]["pct_c"], 100.0)
        self.assertEqual(jtap["tap_stats"]["taps_c"], 5)

        # /kanapa z buforem TV 30s NIE otrzymuje przedwcześnie pytania o faul (nadal widzi domyślne Atak/Kontrola/Autobus)
        _, _, b_del = self._dispatch("GET", "/api/state?delay_sec=30")
        jdel = json.loads(b_del)
        self.assertEqual(jdel["active_scenario_id"], "default")
        self.assertEqual(jdel["moment"]["option_c"]["title"], "Autobus")

        # /stadion (0s) widzi scenariusz "foul" i wynik 100% na C od razu
        _, _, b_live = self._dispatch("GET", "/api/state?delay_sec=0")
        jlive = json.loads(b_live)
        self.assertEqual(jlive["active_scenario_id"], "foul")
        self.assertEqual(jlive["stadion"]["pct_c"], 100.0)

        # Przełączenie na scenariusz 2-opcjowy ("yesno" = Tak / Nie) ukrywa 3. opcję (option_c = None)
        s_yn, _, b_yn = self._dispatch("POST", "/api/match/scenario", {"scenario_id": "yesno", "reset_votes": True})
        self.assertEqual(s_yn, 200)
        jyn = json.loads(b_yn)
        self.assertEqual(len(jyn["moment"]["options"]), 2)
        self.assertIsNone(jyn["moment"]["option_c"])
        self.assertEqual(jyn["moment"]["option_a"]["title"], "Tak")
        self.assertEqual(jyn["moment"]["option_b"]["title"], "Nie")

        # Nieznany scenariusz zwraca 400
        s_bad, _, _ = self._dispatch("POST", "/api/match/scenario", {"scenario_id": "nieznany"})
        self.assertEqual(s_bad, 400)

    def test_http_emotional_reactions_and_replay_candidates(self) -> None:
        s_m, _, _ = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "initial_seconds": 32 * 60 + 10,
                "clock_state": "PAUSED",
                "home_team": "Polska",
                "away_team": "Holandia",
            },
        )
        self.assertEqual(s_m, 200)
        time.sleep(0.05)

        # Fala reakcji "goal" (9 tapnięć od 2 kibiców) generuje kandydata do powtórki z timestampem 32:10
        s1, _, b1 = self._dispatch(
            "POST",
            "/api/reaction",
            {"channel": "stadion", "reaction": "goal", "taps": 5, "fan_id": "http-rx-1", "supported_team": "home"},
        )
        self.assertEqual(s1, 200)
        j1 = json.loads(b1)
        self.assertEqual(j1["reaction_result"]["match_clock"], "32:10")
        self.assertFalse(j1["reaction_result"]["spike_triggered"])

        s2, _, b2 = self._dispatch(
            "POST",
            "/api/reaction",
            {"channel": "kanapa", "reaction": "goal", "taps": 4, "fan_id": "http-rx-2", "supported_team": "home", "tv_delay_sec": 15},
        )
        self.assertEqual(s2, 200)
        j2 = json.loads(b2)
        self.assertEqual(j2["reaction_result"]["match_clock"], "31:55")
        self.assertTrue(j2["reaction_result"]["spike_triggered"])
        self.assertEqual(j2["reaction_stats"]["totals"]["goal"]["total"], 9)
        self.assertEqual(len(j2["reaction_stats"]["replay_candidates"]), 1)

        # Na żywo (0s) powtórka jest widoczna od razu, a na /kanapa (30s) jest ukryta przed spoilerem
        _, _, b_live = self._dispatch("GET", "/api/state?delay_sec=0")
        self.assertTrue(any(km.get("source") == "reaction_spike" for km in json.loads(b_live)["key_moments"]))
        _, _, b_del = self._dispatch("GET", "/api/state?delay_sec=30")
        self.assertEqual(json.loads(b_del)["key_moments"], [])

    def test_http_tap_batch_endpoint_and_rate_limit(self) -> None:
        s_mode, _, _ = self._dispatch(
            "POST",
            "/api/match/mode",
            {
                "mode": "LIVE_MATCH",
                "reset_counters": True,
                "reset_score": True,
                "home_team": "Polska",
                "away_team": "Holandia",
            },
        )
        self.assertEqual(s_mode, 200)

        # Jeden fan wysyła serię 18 tapnięć przez POST /api/tap-batch -> 1 głos indywidualny, maks. 10 tapnięć/s
        s_tap, _, b_tap = self._dispatch(
            "POST",
            "/api/tap-batch",
            {
                "channel": "stadion",
                "signal": "A",
                "taps": 18,
                "fan_id": "http-fan-1",
                "supported_team": "home",
                "stand": "Trybuna Północna",
                "bpm": 140,
            },
        )
        self.assertEqual(s_tap, 200)
        j_tap = json.loads(b_tap)
        self.assertEqual(j_tap["fan_id"], "http-fan-1")
        self.assertEqual(j_tap["unique_votes"], 1)
        self.assertEqual(j_tap["tap_result"]["accepted_taps"], 10)
        self.assertEqual(j_tap["tap_result"]["dropped_taps"], 8)
        self.assertTrue(j_tap["tap_result"]["rate_limited"])
        self.assertEqual(j_tap["tap_stats"]["total_taps"], 10)
        self.assertEqual(j_tap["tap_stats"]["stadion"]["total_taps"], 10)
        self.assertEqual(j_tap["engagement_stats"]["unique_votes"], 1)
        self.assertEqual(j_tap["engagement_stats"]["total_taps"], 10)

        # Drugi kibic na /kanapa klika 3 razy na B -> 50% / 50% z unique_votes, 10 vs 3 tapnięć
        s_tap2, _, b_tap2 = self._dispatch(
            "POST",
            "/api/tap-batch",
            {
                "channel": "kanapa",
                "signal": "B",
                "taps": 3,
                "fan_id": "http-fan-2",
                "supported_team": "away",
                "city": "Rotterdam",
                "place": "dom",
                "bpm": 96,
            },
        )
        self.assertEqual(s_tap2, 200)
        j_tap2 = json.loads(b_tap2)
        self.assertEqual(j_tap2["unique_votes"], 2)
        self.assertEqual(j_tap2["engagement_stats"]["overall_pct_a"], 50.0)
        self.assertEqual(j_tap2["engagement_stats"]["overall_pct_b"], 50.0)
        self.assertEqual(j_tap2["tap_stats"]["total_taps"], 13)
        self.assertEqual(j_tap2["tap_stats"]["stadion"]["total_taps"], 10)
        self.assertEqual(j_tap2["tap_stats"]["kanapa"]["total_taps"], 3)
        self.assertEqual(j_tap2["tap_stats"]["by_team"]["home"]["total_taps"], 10)
        self.assertEqual(j_tap2["tap_stats"]["by_team"]["away"]["total_taps"], 3)

        # GET /api/state zwraca spójne rozdzielone metryki dla panelu admina (/live)
        s_state, _, b_state = self._dispatch("GET", "/api/state")
        self.assertEqual(s_state, 200)
        j_state = json.loads(b_state)
        self.assertEqual(j_state["unique_votes"], 2)
        self.assertEqual(j_state["tap_stats"]["total_taps"], 13)

    def test_manual_language_override_priority_and_persistence(self) -> None:
        # Weryfikacja logiki resolveTeamLanguage / setManualUiLang bezpośrednio na kodzie static/app.js
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('if (manualUiLang === "pl" || manualUiLang === "en") {\n      return manualUiLang;\n    }', app_js)
        # Sprawdź w silniku JS (osascript -l JavaScript na macOS, jeśli dostępny) rzeczywiste zachowanie priorytetu
        import shutil
        import subprocess

        if shutil.which("osascript"):
            js_probe = """
const store = {};
const localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
};
let manualUiLang = localStorage.getItem("gtvk_ui_lang_override");
function resolveTeamLanguage(snap, supportSide) {
  if (manualUiLang === "pl" || manualUiLang === "en") return manualUiLang;
  if (!snap || !snap.match_info || !supportSide) return "pl";
  if (supportSide === "home") return snap.match_info.home_lang || "pl";
  if (supportSide === "away") return snap.match_info.away_lang || "en";
  return "pl";
}
function setManualUiLang(lang) {
  manualUiLang = lang === "en" ? "en" : "pl";
  localStorage.setItem("gtvk_ui_lang_override", manualUiLang);
}
const snapSv = { match_info: { home_lang: "pl", away_lang: "sv" } };
const snapDe = { match_info: { home_lang: "pl", away_lang: "de" } };
const results = [
  resolveTeamLanguage(snapSv, "away"),
  (setManualUiLang("pl"), resolveTeamLanguage(snapSv, "away")),
  resolveTeamLanguage(snapDe, "away"),
  (setManualUiLang("en"), resolveTeamLanguage(snapSv, "home")),
  localStorage.getItem("gtvk_ui_lang_override"),
];
JSON.stringify(results);
"""
            res = subprocess.run(
                ["osascript", "-l", "JavaScript", "-e", js_probe],
                capture_output=True,
                text=True,
                check=True,
            )
            parsed = json.loads(res.stdout.strip())
            self.assertEqual(parsed, ["sv", "pl", "pl", "en", "en"])

    def test_theme_toggle_light_dark_and_persistence(self) -> None:
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        for symbol in (
            'const THEME_STORAGE_KEY = "gtvk_ui_theme";',
            "applyUiTheme",
            "toggleUiTheme",
            "initThemeSwitcher",
            "syncThemeToggleUI",
            'setAttribute("data-theme"',
        ):
            self.assertIn(symbol, app_js, f"Missing theme symbol '{symbol}' in app.js")

        # HTTP sprawdzenie obecności przełącznika motywu i braku logo PZPN na wszystkich 4 trasach
        for route in ("/", "/stadion", "/kanapa", "/live"):
            status, _, body = self._dispatch("GET", route)
            self.assertEqual(status, 200)
            self.assertIn(b'id="btnThemeToggle"', body)
            self.assertIn(b'data-theme="light"', body)
            self.assertNotIn(b"pzpn-logo.svg", body)

        import shutil
        import subprocess

        if shutil.which("osascript"):
            js_probe = """
const store = {};
const localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
};
let dataTheme = "light";
let currentUiLang = "pl";
let currentUiTheme = "light";
function labelFor(theme, lang) {
  const isEn = lang !== "pl";
  return theme === "dark" ? (isEn ? "Dark" : "Ciemny") : (isEn ? "Light" : "Jasny");
}
function applyUiTheme(nextTheme) {
  currentUiTheme = nextTheme === "dark" ? "dark" : "light";
  dataTheme = currentUiTheme;
  localStorage.setItem("gtvk_ui_theme", currentUiTheme);
}
function toggleUiTheme() {
  applyUiTheme(currentUiTheme === "dark" ? "light" : "dark");
}
const r1 = [dataTheme, labelFor(currentUiTheme, "pl"), labelFor(currentUiTheme, "en")];
toggleUiTheme();
const r2 = [dataTheme, localStorage.getItem("gtvk_ui_theme"), labelFor(currentUiTheme, "pl"), labelFor(currentUiTheme, "en")];
// Symulacja odświeżenia strony — odczyt z localStorage
const restored = localStorage.getItem("gtvk_ui_theme") === "dark" ? "dark" : "light";
toggleUiTheme();
const r3 = [dataTheme, localStorage.getItem("gtvk_ui_theme"), restored];
JSON.stringify([r1, r2, r3]);
"""
            res = subprocess.run(
                ["osascript", "-l", "JavaScript", "-e", js_probe],
                capture_output=True,
                text=True,
                check=True,
            )
            parsed = json.loads(res.stdout.strip())
            self.assertEqual(
                parsed,
                [
                    ["light", "Jasny", "Light"],
                    ["dark", "dark", "Ciemny", "Dark"],
                    ["light", "light", "dark"],
                ],
            )


if __name__ == "__main__":
    unittest.main()
