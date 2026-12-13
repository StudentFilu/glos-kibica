"""Zero-dependency HTTP + WebSocket + SSE server for 'Głos Trybun vs Głos Kanapy + Tętno Meczu'."""

from __future__ import annotations

import base64
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import queue
import select
import socket
import struct
import time
from typing import Any
from urllib.parse import parse_qs, urlparse
# import urllib.request  # Odkomentuj przy przywracaniu pobierania danych z zewnętrznego API/scrapera

from ai_commentator import AICommentator
from engine import MatchEngine
from qr_svg import render_qr_svg

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

PAGE_ROUTES: dict[str, str] = {
    "/": "index.html",
    "/stadion": "stadion.html",
    "/kanapa": "kanapa.html",
    "/live": "live.html",
}


def detect_lan_ip() -> str:
    """Best-effort detection of local Wi-Fi/LAN IPv4 address without external network calls."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def ws_encode_frame(opcode: int, payload: bytes = b"") -> bytes:
    """Encode an unmasked server-to-client RFC 6455 WebSocket frame."""
    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length <= 0xFFFF:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload


def ws_accept_header(sec_key: str) -> str:
    digest = hashlib.sha1((sec_key.strip() + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


class AppContext:
    def __init__(self, port: int = 8080) -> None:
        self.engine = MatchEngine(seed_on_init=True)
        self.ai = AICommentator()
        self.port = port
        self.lan_ip = detect_lan_ip()

        # === ZEWNĘTRZNE ŹRÓDŁO DANYCH MECZOWYCH (API / SCRAPER) — ZAKOMENTOWANE DO TESTÓW ===
        # Aby przywrócić automatyczne pobieranie drużyn i wyniku z zewnętrznego API/scrapera,
        # odkomentuj poniższy blok oraz import urllib.request na górze pliku:
        #
        # external_feed_url = os.environ.get("MATCH_FEED_API_URL", "").strip()
        # if external_feed_url:
        #     try:
        #         with urllib.request.urlopen(external_feed_url, timeout=5.0) as resp:
        #             raw_feed = json.loads(resp.read().decode("utf-8"))
        #         external_payload = {
        #             "home_team": raw_feed["home_team"],
        #             "away_team": raw_feed["away_team"],
        #             "home_score": int(raw_feed.get("home_score", 0)),
        #             "away_score": int(raw_feed.get("away_score", 0)),
        #             "source": "external-api",
        #         }
        #         self.engine.apply_match_feed(external_payload)
        #     except Exception as exc:
        #         print(f"[MATCH FEED] Nie udało się pobrać danych zewnętrznych: {exc}")

        initial_snap = self.engine.get_snapshot()
        res = self.ai.generate(initial_snap)
        self.engine.set_ai_commentary(res["text"], res["source"], res["model"])

    def network_info(self, host_header: str | None = None) -> dict[str, Any]:
        suggested_base = f"http://{self.lan_ip}:{self.port}"
        if host_header and not host_header.startswith(("localhost", "127.0.0.1")):
            suggested_base = f"http://{host_header}"
        return {
            "lan_ip": self.lan_ip,
            "port": self.port,
            "suggested_base_url": suggested_base,
            "ai_status": self.ai.status(),
        }

    def refresh_ai_commentary(self, override: dict[str, str] | None = None) -> dict[str, Any]:
        snap = self.engine.get_snapshot()
        res = self.ai.generate(snap, override=override)
        return self.engine.set_ai_commentary(res["text"], res["source"], res["model"])


def create_handler(ctx: AppContext):
    class MatchRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("VERBOSE_HTTP") == "1":
                super().log_message(format, *args)

        def _send_bytes(
            self, status: int, content_type: str, body: bytes, extra_headers: dict[str, str] | None = None
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", data)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            if length > 262_144:
                raise ValueError("Payload too large")
            raw = self.rfile.read(length)
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object")
            return parsed

        @staticmethod
        def _parse_seconds_param(
            body: dict[str, Any],
            sec_keys: tuple[str, ...],
            min_keys: tuple[str, ...],
            time_keys: tuple[str, ...],
        ) -> int | None:
            for k in sec_keys:
                if k in body and body[k] is not None and body[k] != "":
                    val = int(body[k])
                    if val < 0:
                        raise ValueError("Czas nie może być ujemny")
                    return val
            for k in time_keys:
                if k in body and body[k] is not None and str(body[k]).strip():
                    raw = str(body[k]).strip()
                    if ":" in raw:
                        parts = raw.split(":", 1)
                        mins = int(parts[0])
                        secs = int(parts[1])
                        if mins < 0 or secs < 0 or secs >= 60:
                            raise ValueError("Nieprawidłowy format czasu MM:SS")
                        return mins * 60 + secs
                    val = int(raw)
                    if val < 0:
                        raise ValueError("Czas nie może być ujemny")
                    return val * 60
            for k in min_keys:
                if k in body and body[k] is not None and body[k] != "":
                    mins = int(body[k])
                    if mins < 0:
                        raise ValueError("Minuta nie może być ujemna")
                    return mins * 60
            return None

        def _serve_file(self, rel_path: str) -> None:
            target = (STATIC_DIR / rel_path).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            if target.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            elif target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            elif target.suffix == ".svg":
                ctype = "image/svg+xml; charset=utf-8"
            body = target.read_bytes()
            self._send_bytes(HTTPStatus.OK, ctype or "application/octet-stream", body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"

            if path == "/ws":
                self._handle_websocket()
                return

            if path in PAGE_ROUTES:
                self._serve_file(PAGE_ROUTES[path])
                return

            if path.startswith("/static/"):
                self._serve_file(path[len("/static/") :])
                return

            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True})
                return

            if path == "/api/state":
                qs = parse_qs(parsed.query)
                try:
                    delay_sec = float((qs.get("delay_sec") or ["0"])[0] or 0)
                except (TypeError, ValueError):
                    delay_sec = 0.0
                snap = ctx.engine.get_snapshot(delay_sec=max(0.0, min(600.0, delay_sec)))
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/qr":
                qs = parse_qs(parsed.query)
                target_url = (qs.get("url") or [""])[0].strip()
                if not target_url:
                    route_path = (qs.get("path") or ["/stadion"])[0].strip()
                    if not route_path.startswith("/"):
                        route_path = "/" + route_path
                    base_url = (qs.get("base") or [""])[0].strip().rstrip("/")
                    if not base_url:
                        base_url = ctx.network_info(self.headers.get("Host"))["suggested_base_url"]
                    target_url = f"{base_url}{route_path}"
                try:
                    svg = render_qr_svg(
                        target_url,
                        dark_color="#0A0C12",
                        light_color="#FFFFFF",
                        label=f"Kod QR: {target_url}",
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    "image/svg+xml; charset=utf-8",
                    svg.encode("utf-8"),
                )
                return

            if path == "/api/events":
                self._handle_sse()
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

        def _handle_websocket(self) -> None:
            upgrade = (self.headers.get("Upgrade") or "").lower()
            ws_key = self.headers.get("Sec-WebSocket-Key") or ""
            if upgrade != "websocket" or not ws_key:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "WebSocket upgrade required"})
                return

            accept = ws_accept_header(ws_key)
            handshake = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode("ascii")
            self.connection.sendall(handshake)
            self.close_connection = True

            parsed_ws = urlparse(self.path)
            qs_ws = parse_qs(parsed_ws.query)
            try:
                client_delay_sec = max(0.0, min(600.0, float((qs_ws.get("delay_sec") or ["0"])[0] or 0)))
            except (TypeError, ValueError):
                client_delay_sec = 0.0

            sub_q = ctx.engine.subscribe()
            host_hdr = self.headers.get("Host")
            last_ping = time.time()
            last_delay_check = 0.0
            last_sent_sig: tuple[float, float, int] | None = None

            def send_snapshot(snap: dict[str, Any]) -> None:
                nonlocal last_sent_sig
                snap["network"] = ctx.network_info(host_hdr)
                payload = json.dumps({"type": "state", "data": snap}, ensure_ascii=False).encode("utf-8")
                self.connection.sendall(ws_encode_frame(0x1, payload))
                last_sent_sig = (
                    round(float(snap.get("snapshot_ts", 0.0)), 6),
                    round(client_delay_sec, 2),
                    int(snap.get("custom_buttons_seq", 0)),
                )

            def push_delayed_if_needed(force: bool = False) -> None:
                snap_d = ctx.engine.get_snapshot(delay_sec=client_delay_sec)
                sig = (
                    round(float(snap_d.get("snapshot_ts", 0.0)), 6),
                    round(client_delay_sec, 2),
                    int(snap_d.get("custom_buttons_seq", 0)),
                )
                if force or sig != last_sent_sig:
                    send_snapshot(snap_d)

            try:
                push_delayed_if_needed(force=True)
                last_delay_check = time.monotonic()
                while True:
                    # Wait briefly on socket readability so client pings/close and broadcasts are handled quickly
                    readable, _, _ = select.select([self.connection], [], [], 0.05)
                    if readable:
                        head = self._recv_exact(2)
                        if not head:
                            break
                        b1, b2 = head[0], head[1]
                        opcode = b1 & 0x0F
                        masked = bool(b2 & 0x80)
                        plen = b2 & 0x7F
                        if plen == 126:
                            ext = self._recv_exact(2)
                            if not ext:
                                break
                            plen = struct.unpack("!H", ext)[0]
                        elif plen == 127:
                            ext = self._recv_exact(8)
                            if not ext:
                                break
                            plen = struct.unpack("!Q", ext)[0]
                        mask_key = self._recv_exact(4) if masked else b""
                        payload = self._recv_exact(plen) if plen else b""
                        if masked and payload and len(mask_key) == 4:
                            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

                        if opcode == 0x8:  # Close
                            self.connection.sendall(ws_encode_frame(0x8))
                            break
                        if opcode == 0x9:  # Ping -> Pong
                            self.connection.sendall(ws_encode_frame(0xA, payload))
                        if opcode == 0x1 and payload:  # Text frame (optional WS vote/pulse/delay)
                            try:
                                msg = json.loads(payload.decode("utf-8"))
                                if isinstance(msg, dict) and msg.get("type") == "vote":
                                    raw_taps = msg.get("taps", 1)
                                    snap, _ = ctx.engine.submit_vote(
                                        channel=str(msg.get("channel", "")),
                                        choice=str(msg.get("choice") or msg.get("signal") or ""),
                                        bpm=msg.get("bpm"),
                                        sector=msg.get("sector"),
                                        stand=msg.get("stand"),
                                        zone=msg.get("zone"),
                                        fan_zone=msg.get("fan_zone"),
                                        city=msg.get("city"),
                                        place=msg.get("place"),
                                        supported_team=msg.get("supported_team"),
                                        sub_player_out=msg.get("sub_player_out"),
                                        sub_player_in=msg.get("sub_player_in"),
                                        voter_id=msg.get("voter_id"),
                                        fan_id=msg.get("fan_id"),
                                        taps=int(raw_taps) if raw_taps is not None else 1,
                                        moment_id=msg.get("moment_id"),
                                    )
                                    if snap["total_votes"] % 5 == 0:
                                        ctx.refresh_ai_commentary()
                                elif isinstance(msg, dict) and msg.get("type") == "tap_batch":
                                    snap, vid, tap_meta = ctx.engine.submit_tap_batch(
                                        channel=str(msg.get("channel", "")),
                                        choice=msg.get("choice"),
                                        signal=msg.get("signal"),
                                        taps=int(msg.get("taps", 1) or 1),
                                        fan_id=msg.get("fan_id"),
                                        voter_id=msg.get("voter_id"),
                                        bpm=msg.get("bpm"),
                                        sector=msg.get("sector"),
                                        stand=msg.get("stand"),
                                        zone=msg.get("zone"),
                                        fan_zone=msg.get("fan_zone"),
                                        city=msg.get("city"),
                                        place=msg.get("place"),
                                        supported_team=msg.get("supported_team"),
                                        sub_player_out=msg.get("sub_player_out"),
                                        sub_player_in=msg.get("sub_player_in"),
                                        moment_id=msg.get("moment_id"),
                                    )
                                    ack = json.dumps(
                                        {"type": "tap_ack", "fan_id": vid, "tap_result": tap_meta},
                                        ensure_ascii=False,
                                    ).encode("utf-8")
                                    self.connection.sendall(ws_encode_frame(0x1, ack))
                                    if snap["total_votes"] > 0 and snap["total_votes"] % 5 == 0:
                                        ctx.refresh_ai_commentary()
                                elif isinstance(msg, dict) and msg.get("type") in ("reaction", "reaction_batch"):
                                    snap, vid, rx_meta = ctx.engine.submit_reaction_batch(
                                        channel=str(msg.get("channel", "")),
                                        reaction=str(msg.get("reaction") or msg.get("reaction_id") or ""),
                                        taps=int(msg.get("taps", msg.get("count", 1)) or 1),
                                        fan_id=msg.get("fan_id"),
                                        voter_id=msg.get("voter_id"),
                                        supported_team=msg.get("supported_team"),
                                        tv_delay_sec=msg.get("tv_delay_sec", client_delay_sec),
                                        match_seconds=msg.get("match_seconds"),
                                    )
                                    ack = json.dumps(
                                        {"type": "reaction_ack", "fan_id": vid, "reaction_result": rx_meta},
                                        ensure_ascii=False,
                                    ).encode("utf-8")
                                    self.connection.sendall(ws_encode_frame(0x1, ack))
                                elif isinstance(msg, dict) and msg.get("type") == "pulse":
                                    vid = str(msg.get("voter_id", "")).strip()
                                    if vid and msg.get("bpm") is not None:
                                        ctx.engine.update_pulse(voter_id=vid, bpm=float(msg["bpm"]))
                                elif isinstance(msg, dict) and msg.get("type") == "set_delay":
                                    client_delay_sec = max(
                                        0.0, min(600.0, float(msg.get("delay_sec", 0) or 0))
                                    )
                                    push_delayed_if_needed(force=True)
                                    last_delay_check = time.monotonic()
                                elif isinstance(msg, dict) and msg.get("type") == "set_buttons":
                                    ctx.engine.set_custom_buttons(
                                        title=msg.get("title"),
                                        title_en=msg.get("title_en"),
                                        subtitle=msg.get("subtitle"),
                                        subtitle_en=msg.get("subtitle_en"),
                                        option_a_title=msg.get("option_a_title") or msg.get("option_a"),
                                        option_a_short=msg.get("option_a_short"),
                                        option_a_desc=msg.get("option_a_desc"),
                                        option_a_en=msg.get("option_a_en"),
                                        option_a_desc_en=msg.get("option_a_desc_en"),
                                        option_b_title=msg.get("option_b_title") or msg.get("option_b"),
                                        option_b_short=msg.get("option_b_short"),
                                        option_b_desc=msg.get("option_b_desc"),
                                        option_b_en=msg.get("option_b_en"),
                                        option_b_desc_en=msg.get("option_b_desc_en"),
                                        option_c_title=msg.get("option_c_title") or msg.get("option_c"),
                                        option_c_short=msg.get("option_c_short"),
                                        option_c_desc=msg.get("option_c_desc"),
                                        option_c_en=msg.get("option_c_en"),
                                        option_c_desc_en=msg.get("option_c_desc_en"),
                                        reset=bool(msg.get("reset", False)),
                                    )
                                elif isinstance(msg, dict) and msg.get("type") == "set_scenario":
                                    ctx.engine.apply_vote_scenario(
                                        scenario_id=str(msg.get("scenario_id") or msg.get("scenario") or ""),
                                        reset_votes=bool(msg.get("reset_votes", True)),
                                    )
                                elif isinstance(msg, dict) and msg.get("type") == "reset_attitude":
                                    ctx.engine.reset_attitude(
                                        clear_substitutions=bool(msg.get("clear_substitutions", False))
                                    )
                            except (ValueError, TypeError, json.JSONDecodeError):
                                pass

                    # Drain queued engine snapshots
                    had_queue_event = False
                    latest_q_snap: dict[str, Any] | None = None
                    while True:
                        try:
                            latest_q_snap = sub_q.get_nowait()
                            had_queue_event = True
                            if client_delay_sec <= 0.0:
                                send_snapshot(latest_q_snap)
                        except queue.Empty:
                            break

                    if client_delay_sec > 0.0:
                        now_mono = time.monotonic()
                        if had_queue_event or (now_mono - last_delay_check) >= 0.25:
                            push_delayed_if_needed(force=False)
                            last_delay_check = now_mono

                    if time.time() - last_ping > 20.0:
                        self.connection.sendall(ws_encode_frame(0x9, b"hb"))
                        last_ping = time.time()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                ctx.engine.unsubscribe(sub_q)

        def _recv_exact(self, n: int) -> bytes:
            buf = bytearray()
            while len(buf) < n:
                chunk = self.connection.recv(n - len(buf))
                if not chunk:
                    return b""
                buf.extend(chunk)
            return bytes(buf)

        def _handle_sse(self) -> None:
            parsed_sse = urlparse(self.path)
            qs_sse = parse_qs(parsed_sse.query)
            try:
                client_delay_sec = max(0.0, min(600.0, float((qs_sse.get("delay_sec") or ["0"])[0] or 0)))
            except (TypeError, ValueError):
                client_delay_sec = 0.0

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            sub_q = ctx.engine.subscribe()
            try:
                initial = ctx.engine.get_snapshot(delay_sec=client_delay_sec)
                initial["network"] = ctx.network_info(self.headers.get("Host"))
                self._write_sse_event("state", initial)
                last_sig = (
                    float(initial.get("snapshot_ts", 0.0)),
                    int(initial.get("custom_buttons_seq", 0)),
                )
                last_keepalive = time.monotonic()
                while True:
                    wait_sec = 0.5 if client_delay_sec > 0.0 else 15.0
                    try:
                        snap = sub_q.get(timeout=wait_sec)
                        if client_delay_sec <= 0.0:
                            snap["network"] = ctx.network_info(self.headers.get("Host"))
                            self._write_sse_event("state", snap)
                            last_keepalive = time.monotonic()
                        else:
                            delayed = ctx.engine.get_snapshot(delay_sec=client_delay_sec)
                            dsig = (
                                float(delayed.get("snapshot_ts", 0.0)),
                                int(delayed.get("custom_buttons_seq", 0)),
                            )
                            if dsig != last_sig:
                                last_sig = dsig
                                delayed["network"] = ctx.network_info(self.headers.get("Host"))
                                self._write_sse_event("state", delayed)
                                last_keepalive = time.monotonic()
                    except queue.Empty:
                        if client_delay_sec > 0.0:
                            delayed = ctx.engine.get_snapshot(delay_sec=client_delay_sec)
                            dsig = (
                                float(delayed.get("snapshot_ts", 0.0)),
                                int(delayed.get("custom_buttons_seq", 0)),
                            )
                            if dsig != last_sig:
                                last_sig = dsig
                                delayed["network"] = ctx.network_info(self.headers.get("Host"))
                                self._write_sse_event("state", delayed)
                                last_keepalive = time.monotonic()
                        if time.monotonic() - last_keepalive >= 15.0:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            last_keepalive = time.monotonic()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                ctx.engine.unsubscribe(sub_q)

        def _write_sse_event(self, event_name: str, payload: dict[str, Any]) -> None:
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            frame = f"event: {event_name}\ndata: ".encode("utf-8") + encoded + b"\n\n"
            self.wfile.write(frame)
            self.wfile.flush()

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/")
            try:
                body = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/api/vote":
                try:
                    raw_taps = body.get("taps", 1)
                    snap, voter_id = ctx.engine.submit_vote(
                        channel=str(body.get("channel", "")),
                        choice=str(body.get("choice") or body.get("signal") or ""),
                        bpm=body.get("bpm"),
                        sector=body.get("sector"),
                        stand=body.get("stand"),
                        zone=body.get("zone"),
                        fan_zone=body.get("fan_zone"),
                        city=body.get("city"),
                        place=body.get("place"),
                        supported_team=body.get("supported_team"),
                        sub_player_out=body.get("sub_player_out"),
                        sub_player_in=body.get("sub_player_in"),
                        voter_id=body.get("voter_id"),
                        fan_id=body.get("fan_id"),
                        taps=int(raw_taps) if raw_taps is not None else 1,
                        moment_id=body.get("moment_id"),
                    )
                except (ValueError, TypeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                if snap["total_votes"] % 5 == 0:
                    snap = ctx.refresh_ai_commentary()
                snap["voter_id"] = voter_id
                snap["fan_id"] = voter_id
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/tap-batch":
                try:
                    snap, fan_id, tap_meta = ctx.engine.submit_tap_batch(
                        channel=str(body.get("channel", "")),
                        choice=body.get("choice"),
                        signal=body.get("signal"),
                        taps=int(body.get("taps", 1) or 1),
                        fan_id=body.get("fan_id"),
                        voter_id=body.get("voter_id"),
                        bpm=body.get("bpm"),
                        sector=body.get("sector"),
                        stand=body.get("stand"),
                        zone=body.get("zone"),
                        fan_zone=body.get("fan_zone"),
                        city=body.get("city"),
                        place=body.get("place"),
                        supported_team=body.get("supported_team"),
                        sub_player_out=body.get("sub_player_out"),
                        sub_player_in=body.get("sub_player_in"),
                        moment_id=body.get("moment_id"),
                    )
                except (ValueError, TypeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                if snap["total_votes"] > 0 and snap["total_votes"] % 5 == 0:
                    snap = ctx.refresh_ai_commentary()
                snap["voter_id"] = fan_id
                snap["fan_id"] = fan_id
                snap["tap_result"] = tap_meta
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/reaction", "/api/reactions"):
                try:
                    snap, fan_id, rx_meta = ctx.engine.submit_reaction_batch(
                        channel=str(body.get("channel", "")),
                        reaction=str(body.get("reaction") or body.get("reaction_id") or ""),
                        taps=int(body.get("taps", body.get("count", 1)) or 1),
                        fan_id=body.get("fan_id"),
                        voter_id=body.get("voter_id"),
                        supported_team=body.get("supported_team"),
                        tv_delay_sec=body.get("tv_delay_sec"),
                        match_seconds=body.get("match_seconds"),
                    )
                except (ValueError, TypeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["voter_id"] = fan_id
                snap["fan_id"] = fan_id
                snap["reaction_result"] = rx_meta
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/pulse":
                voter_id = str(body.get("voter_id", "")).strip()
                bpm = body.get("bpm")
                if not voter_id or bpm is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "voter_id and bpm required"})
                    return
                try:
                    bpm_val = float(bpm)
                except (TypeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid bpm"})
                    return
                snap = ctx.engine.update_pulse(voter_id=voter_id, bpm=bpm_val)
                if snap is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Voter not found in active moment"})
                    return
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/demo/moment":
                moment_id = str(body.get("moment_id", "")).strip()
                try:
                    ctx.engine.switch_moment(moment_id)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/demo/surge":
                try:
                    count = int(body.get("count", 200) or 200)
                except (TypeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid count"})
                    return
                try:
                    ctx.engine.simulate_crowd_surge(count=count)
                except RuntimeError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/demo/reset":
                reseed = bool(body.get("reseed", False))
                try:
                    ctx.engine.reset_moment(reseed=reseed)
                except RuntimeError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/match/mode":
                mode = str(body.get("mode", "")).strip()
                reset_counters = bool(body.get("reset_counters", False))
                reset_score = bool(body.get("reset_score", False))
                reseed_demo = bool(body.get("reseed_demo", False))
                clock_state = body.get("clock_state")
                half = body.get("half")
                try:
                    initial_seconds = self._parse_seconds_param(
                        body, ("initial_seconds", "seconds"), ("initial_minute", "minute"), ("initial_time", "time")
                    )
                    ctx.engine.set_match_mode(
                        mode=mode,
                        reset_counters=reset_counters,
                        reset_score=reset_score,
                        initial_seconds=initial_seconds,
                        clock_state=str(clock_state) if clock_state is not None else None,
                        half=int(half) if half is not None else None,
                        reseed_demo=reseed_demo,
                        home_team=str(body["home_team"]).strip() if "home_team" in body else None,
                        away_team=str(body["away_team"]).strip() if "away_team" in body else None,
                    )
                except (TypeError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/match/clock":
                action = body.get("action")
                clock_state = body.get("clock_state")
                half = body.get("half")
                try:
                    seconds = self._parse_seconds_param(
                        body, ("seconds",), ("minute",), ("time",)
                    )
                    ctx.engine.update_clock(
                        action=str(action) if action is not None else None,
                        seconds=seconds,
                        clock_state=str(clock_state) if clock_state is not None else None,
                        half=int(half) if half is not None else None,
                    )
                except RuntimeError as exc:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                    return
                except (TypeError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match-feed", "/api/external/match-webhook"):
                default_source = "external-webhook" if path.endswith("webhook") else "external-feed"
                feed_payload = dict(body)
                if not str(feed_payload.get("source", "")).strip():
                    feed_payload["source"] = default_source
                try:
                    ctx.engine.apply_match_feed(feed_payload)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            # === PANEL ADMINA (DEMO & LIVE_MATCH): WYBÓR DRUŻYN, OPCJONALNY RESET I WYNIK ===
            if path in ("/api/admin/match", "/api/match/teams"):
                admin_payload: dict[str, Any] = {
                    "source": str(body.get("source") or "admin-test").strip() or "admin-test",
                }
                if "home_team" in body:
                    admin_payload["home_team"] = str(body.get("home_team", "")).strip()
                if "away_team" in body:
                    admin_payload["away_team"] = str(body.get("away_team", "")).strip()
                if "home_score" in body:
                    admin_payload["home_score"] = body.get("home_score")
                if "away_score" in body:
                    admin_payload["away_score"] = body.get("away_score")
                for extra_key in (
                    "clock_seconds",
                    "minute",
                    "clock_state",
                    "half",
                    "reset_score",
                    "reset_counters",
                ):
                    if extra_key in body:
                        admin_payload[extra_key] = body[extra_key]
                try:
                    ctx.engine.apply_match_feed(admin_payload)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/substitution":
                try:
                    snap, voter_id = ctx.engine.submit_substitution(
                        channel=str(body.get("channel", "")),
                        player_out=body.get("player_out"),
                        player_in=body.get("player_in"),
                        supported_team=body.get("supported_team"),
                        voter_id=body.get("voter_id"),
                        moment_id=body.get("moment_id"),
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["voter_id"] = voter_id
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/match/rosters":
                try:
                    snap = ctx.engine.set_rosters(
                        home_starting=body.get("home_starting"),
                        home_bench=body.get("home_bench"),
                        away_starting=body.get("away_starting"),
                        away_bench=body.get("away_bench"),
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/match/substitution/confirm":
                try:
                    snap = ctx.engine.apply_confirmed_substitution(
                        side=str(body.get("side", "")),
                        player_out=body.get("player_out"),
                        player_in=body.get("player_in"),
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match/buttons", "/api/admin/buttons"):
                ctx.engine.set_custom_buttons(
                    title=body.get("title"),
                    title_en=body.get("title_en"),
                    subtitle=body.get("subtitle"),
                    subtitle_en=body.get("subtitle_en"),
                    option_a_title=body.get("option_a_title") or body.get("option_a"),
                    option_a_short=body.get("option_a_short"),
                    option_a_desc=body.get("option_a_desc"),
                    option_a_en=body.get("option_a_en"),
                    option_a_desc_en=body.get("option_a_desc_en"),
                    option_b_title=body.get("option_b_title") or body.get("option_b"),
                    option_b_short=body.get("option_b_short"),
                    option_b_desc=body.get("option_b_desc"),
                    option_b_en=body.get("option_b_en"),
                    option_b_desc_en=body.get("option_b_desc_en"),
                    option_c_title=body.get("option_c_title") or body.get("option_c"),
                    option_c_short=body.get("option_c_short"),
                    option_c_desc=body.get("option_c_desc"),
                    option_c_en=body.get("option_c_en"),
                    option_c_desc_en=body.get("option_c_desc_en"),
                    reset=bool(body.get("reset", False)),
                )
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match/scenario", "/api/admin/scenario"):
                scenario_id = str(body.get("scenario_id") or body.get("scenario") or "").strip()
                reset_votes = bool(body.get("reset_votes", True))
                try:
                    ctx.engine.apply_vote_scenario(scenario_id=scenario_id, reset_votes=reset_votes)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match/attitude/reset", "/api/admin/reset-attitude"):
                ctx.engine.reset_attitude(
                    clear_substitutions=bool(body.get("clear_substitutions", False))
                )
                snap = ctx.refresh_ai_commentary()
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match/stats", "/api/admin/stats"):
                try:
                    snap = ctx.engine.update_match_stats(body)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path in ("/api/match/moments", "/api/admin/moments"):
                try:
                    peak_raw = body.get("peak_bpm")
                    peak_val = int(peak_raw) if peak_raw is not None and str(peak_raw).strip() != "" else None
                    snap = ctx.engine.add_key_moment(
                        event_type=str(body.get("type") or body.get("event_type") or "tactical"),
                        title=str(body.get("title") or ""),
                        description=str(body.get("description") or ""),
                        team=str(body.get("team") or "home"),
                        minute=str(body["minute"]) if body.get("minute") else None,
                        peak_bpm=peak_val,
                    )
                except (TypeError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/ai/config":
                status = ctx.ai.configure(
                    provider=str(body.get("provider", "")),
                    api_key=str(body.get("api_key", "")),
                    model=str(body.get("model", "")),
                    base_url=str(body.get("base_url", "")),
                )
                snap = ctx.refresh_ai_commentary()
                snap["ai_status"] = status
                self._send_json(HTTPStatus.OK, snap)
                return

            if path == "/api/ai/commentary":
                override = body if body.get("api_key") else None
                snap = ctx.refresh_ai_commentary(override=override)
                snap["network"] = ctx.network_info(self.headers.get("Host"))
                self._send_json(HTTPStatus.OK, snap)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

    return MatchRequestHandler


def create_server(host: str = "0.0.0.0", port: int = 8080) -> tuple[ThreadingHTTPServer, AppContext]:
    ctx = AppContext(port=port)
    server = ThreadingHTTPServer((host, port), create_handler(ctx))
    server.daemon_threads = True
    return server, ctx


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    server, ctx = create_server(host=host, port=port)
    print("============================================================")
    print("  GŁOS TRYBUN vs GŁOS KANAPY + TĘTNO MECZU")
    print("============================================================")
    print(f"  Lokalnie : http://localhost:{port}/live")
    print(f"  Sieć LAN : http://{ctx.lan_ip}:{port}/live")
    print(f"  /stadion : http://{ctx.lan_ip}:{port}/stadion")
    print(f"  /kanapa  : http://{ctx.lan_ip}:{port}/kanapa")
    print("============================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nZamykanie serwera...")
    finally:
        ctx.engine.stop()
        server.server_close()


if __name__ == "__main__":
    main()
