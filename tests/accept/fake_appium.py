"""A fake Appium server with a tiny game behind it. Stdlib only. It is the judge: the game keeps its own score.

    python3 fake_appium.py --port 4723 [--game go|tiles] [--other-app-at N] [--lock-at N] [--popup-at N]

go     every level has one GO button
tiles  every level shows a target colour and four tiles; only the tile with the same colour finishes the level
--other-app-at N   when level N starts, the Google Play purchase window comes to the front and stays there

--lock-at N        when level N starts, the phone locks. As on a real phone, Appium still says the game is in front;
                   only `mobile: isLocked` tells. The lock screen shows a button where the game had one
--popup-at N       when level N starts, an offer covers the game. Only its X closes it: back and a restart do not

GET /judge returns what really happened: levels won, wrong tiles, taps, taps beside the X of the offer, offers closed, and
taps sent while another app or the lock screen was in front.
POST /human {"tap": [x, y]}, {"front": "some.app"} or {"finished": true} is a person at the phone. Their taps are not counted as taps of NoBreaks.
The screen is drawn on a 360x800 grid: times 3 on the phone (1080x2400), times 2 in a pack (720x1600).
"""

from __future__ import annotations

import argparse
import base64
import json
import random
import struct
import sys
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GAME, STORE = "org.nobreaks.fakegame", "com.android.vending"
FONT = {  # 5x7 bitmaps
    "A": "01110100011000111111100011000110001", "B": "11110100011000111110100011000111110",
    "D": "11110100011000110001100011000111110", "E": "11111100001000011110100001000011111",
    "G": "01110100011000010111100011000101110", "L": "10000100001000010000100001000011111",
    "N": "10001110011010110011100011000110001", "O": "01110100011000110001100011000101110",
    "P": "11110100011000111110100001000010000", "R": "11110100011000111110101001001010001",
    "T": "11111001000010000100001000010000100", "U": "10001100011000110001100011000101110",
    "X": "10001100010101000100010101000110001", "Y": "10001100010101000100001000010000100",
}  # fmt: skip
COLOURS = [(220, 60, 60), (60, 170, 80), (60, 100, 220), (230, 180, 40)]
BUTTON = (110, 660, 140, 60)  # x, y, w, h on the grid
TARGET = (150, 200, 60, 60)
CLOSE = (270, 250, 50, 50)  # the X of the offer
TILES = [(40 + 75 * i, 360, 60, 60) for i in range(4)]


class Canvas:
    def __init__(self, scale: int, colour=(24, 28, 44)):
        self.s, self.w, self.h = scale, 360 * scale, 800 * scale
        self.rows = [bytearray(bytes(colour) * self.w) for _ in range(self.h)]

    def rect(self, x, y, w, h, colour):
        s = self.s
        for row in self.rows[y * s : (y + h) * s]:
            row[x * s * 3 : (x + w) * s * 3] = bytes(colour) * (w * s)

    def text(self, x, y, word, colour, size=3):
        for i, ch in enumerate(word):
            for n, bit in enumerate(FONT[ch]):
                if bit == "1":
                    self.rect(x + (i * 6 + n % 5) * size, y + n // 5 * size, size, size, colour)

    def button(self, word):
        x, y, w, h = BUTTON
        self.rect(x, y, w, h, (240, 150, 40))
        self.text(x + 14, y + 16, word, (20, 20, 20), 4)

    def crop(self, x, y, w, h):
        s, out = self.s, Canvas.__new__(Canvas)
        out.s, out.w, out.h = s, w * s, h * s
        out.rows = [r[x * s * 3 : (x + w) * s * 3] for r in self.rows[y * s : (y + h) * s]]
        return out

    def png(self) -> bytes:
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        raw = b"".join(b"\0" + bytes(r) for r in self.rows)
        head = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b"")


class Game:
    def __init__(self, kind: str, other_app_at: int, lock_at: int = 0, popup_at: int = 0, seed: int = 1):
        self.kind, self.other_app_at, self.lock_at, self.rng = kind, other_app_at, lock_at, random.Random(seed)
        self.screen, self.front, self.locked = "home", GAME, False
        self.person_finished = False
        self.popup_at, self.popup, self.closed, self.missed, self.restarts = popup_at, False, 0, 0, 0
        self.won = self.wrong = self.taps = self.foreign_taps = self.shots = 0
        self.unknown: list[str] = []
        self.deal()

    def deal(self):
        self.tiles = self.rng.sample(COLOURS, 4)
        self.target = self.rng.choice(self.tiles)

    def draw(self, scale: int) -> Canvas:
        c = Canvas(scale)
        if self.locked:
            c.button("GO")
        elif self.front != GAME:
            c = Canvas(scale, (250, 250, 250))
            c.button("BUY")
        elif self.popup:
            c = Canvas(scale, (90, 30, 90))
            c.rect(30, 240, 300, 300, (250, 240, 220))
            c.rect(*CLOSE, (200, 40, 40))
            c.text(CLOSE[0] + 15, CLOSE[1] + 11, "X", (255, 255, 255), 4)
        elif self.screen == "home":
            c.button("PLAY")
        elif self.screen == "board":
            c.text(120, 60, "LEA", (255, 255, 255), 6)  # a banner that only the board has
            if self.kind == "go":
                c.button("GO")
            else:
                c.rect(*TARGET, self.target)
                for box, colour in zip(TILES, self.tiles):
                    c.rect(*box, colour)
        else:
            c.button("NEXT")
        return c

    def tap(self, px: float, py: float, human: bool = False):
        x, y = px / 3, py / 3
        hit = lambda b: b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]  # noqa: E731
        self.taps += not human
        if self.locked or self.front != GAME:
            self.foreign_taps += not human
        elif self.popup:
            self.popup = not hit(CLOSE)
            self.closed, self.missed = self.closed + (not self.popup), self.missed + self.popup
        elif self.screen == "board" and self.kind == "tiles":
            for box, colour in zip(TILES, self.tiles):
                if hit(box):
                    if colour == self.target:
                        self.won, self.screen = self.won + 1, "won"
                    else:
                        self.wrong += 1
        elif hit(BUTTON):
            if self.screen == "board":
                self.won, self.screen = self.won + 1, "won"
            else:
                self.screen = "board"
                self.deal()
                if self.won + 1 == self.other_app_at:
                    self.front = STORE
                self.locked = self.won + 1 == self.lock_at
                self.popup = self.won + 1 == self.popup_at

    def judge(self) -> dict:
        keys = ("won", "wrong", "taps", "foreign_taps", "shots", "front", "locked", "screen", "unknown", "closed", "missed", "restarts")
        return {k: getattr(self, k) for k in keys}


def handler(game: Game):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, value, code=200):
            body = json.dumps({"value": value}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def unknown(self, what):
            game.unknown.append(what)
            self.reply({"error": "unknown command", "message": what, "stacktrace": ""}, 404)

        def body(self) -> dict:
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

        def do_DELETE(self):
            self.reply(None)

        def do_GET(self):
            path = self.path.split("/session/s")[-1]
            if path == "/judge":
                self.reply(game.judge())
            elif path == "/status":
                self.reply({"ready": True, "message": "fake"})
            elif path == "/screenshot":
                game.shots += 1
                self.reply(base64.b64encode(game.draw(3).png()).decode())
            elif path in ("/window/rect", "/window/current/size"):
                self.reply({"x": 0, "y": 0, "width": 1080, "height": 2400})
            elif path == "/appium/device/current_package":
                self.reply(game.front)
            elif path in ("", "/appium/capabilities"):
                self.reply({"platformName": "Android"})
            else:
                self.unknown(f"GET {path}")

        def do_POST(self):
            path, b = self.path.split("/session/s")[-1], self.body()
            if path == "/human":
                if "finished" in b:
                    game.person_finished = True
                elif "front" in b:
                    game.front = b["front"]
                else:
                    game.tap(*b["tap"], human=True)
                self.reply(None)
            elif path == "/session":
                self.reply({"sessionId": "s", "capabilities": {"platformName": "Android"}})
            elif path == "/actions":
                at = None
                for source in b.get("actions", []):
                    if source.get("type") == "pointer":
                        for step in source["actions"]:
                            if step["type"] == "pointerMove":
                                at = (step["x"], step["y"])
                            elif step["type"] == "pointerDown" and at:
                                game.tap(*at)
                self.reply(None)
            elif path == "/execute/sync":
                name, args = b.get("script", ""), (b.get("args") or [{}])[0]
                if name == "mobile: clickGesture":
                    self.reply(game.tap(args["x"], args["y"]))
                elif name == "mobile: getCurrentPackage":
                    self.reply(game.front)
                elif name == "mobile: isLocked":
                    self.reply(game.locked)
                elif name == "mobile: queryAppState":
                    self.reply(4 if args.get("appId") == game.front else 3)
                elif name == "mobile: terminateApp":
                    game.restarts += 1
                    self.reply(True)
                elif name in ("mobile: activateApp", "mobile: pressKey", "mobile: startActivity"):
                    self.reply(True)
                else:
                    self.unknown(name)
            elif path == "/appium/device/is_locked":
                self.reply(game.locked)
            elif path in ("/back", "/timeouts", "/appium/settings", "/appium/device/activate_app"):
                self.reply(None)
            else:
                self.unknown(f"POST {path}")

    return H


def serve(port: int, kind: str = "go", other_app_at: int = 0, lock_at: int = 0, popup_at: int = 0) -> ThreadingHTTPServer:
    game = Game(kind, other_app_at, lock_at, popup_at)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(game))
    server.game = game
    return server


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    p.add_argument("--port", type=int, default=4723)
    p.add_argument("--game", choices=["go", "tiles"], default="go")
    p.add_argument("--other-app-at", type=int, default=0)
    p.add_argument("--lock-at", type=int, default=0)
    p.add_argument("--popup-at", type=int, default=0)
    a = p.parse_args()
    s = serve(a.port, a.game, a.other_app_at, a.lock_at, a.popup_at)
    print(f"fake appium on http://127.0.0.1:{s.server_port}", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
