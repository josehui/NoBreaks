"""An Android phone, controlled through an Appium server."""

import base64
import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class PhoneError(Exception):
    """The phone or Appium did not do what was asked. Nothing is tried twice: a repeated tap may be a second tap."""


class Phone:
    """Use with `with`: it opens the session, and closes it at the end."""

    def __init__(self, url: str):
        try:
            sound = urlsplit(url).scheme in ("http", "https")
        except ValueError:
            sound = False
        if not sound:
            raise PhoneError(f"{url} is not an address of an Appium server, such as http://127.0.0.1:4723")
        self._url = url.rstrip("/")
        self._session = ""
        self.udid: str | None = None  # the name adb has for this phone, if Appium tells
        self._http = build_opener(ProxyHandler({}))  # a proxy must never see the screenshots

    def __enter__(self):
        wanted = {
            "platformName": "Android",
            "appium:automationName": "UiAutomator2",
            "appium:noReset": True,  # keeps the player's progress and login
            "appium:newCommandTimeout": 300,  # a pack may wait for 60 s, which is also Appium's default limit
            "appium:skipUnlock": True,  # otherwise the driver unlocks a phone that has no PIN
        }
        answer = self._call("POST", "/session", {"capabilities": {"alwaysMatch": wanted, "firstMatch": [{}]}}, timeout=180)
        session = answer.get("sessionId") if isinstance(answer, dict) else None
        if not isinstance(session, str) or not session:
            raise PhoneError("Appium gave no session")
        self._session = f"/session/{session}"
        about = answer.get("capabilities")
        udid = about.get("deviceUDID") if isinstance(about, dict) else None
        self.udid = udid if isinstance(udid, str) and udid else None
        return self

    def __exit__(self, *_):
        try:
            self._call("DELETE", "", timeout=5)
        except PhoneError:
            pass  # Appium ends the session by itself after newCommandTimeout

    def screenshot(self) -> bytes:
        try:
            return base64.b64decode(self._call("GET", "/screenshot"), validate=True)
        except (TypeError, ValueError):
            raise PhoneError("Appium sent a broken screenshot") from None

    def front(self) -> str | None:
        """The app in front, or None when Android names none, for example while windows change."""
        app = self._mobile("getCurrentPackage")
        if app is not None and not isinstance(app, str):
            raise PhoneError("Appium did not say which app is in front")
        return app or None

    def locked(self) -> bool:
        """Is the lock screen there, or the screen off? `front` does not tell: it goes on naming the app behind it."""
        locked = self._mobile("isLocked")
        if not isinstance(locked, bool):
            raise PhoneError("Appium did not say whether the phone is locked")
        return locked

    def open(self, app: str) -> None:
        self._mobile("activateApp", appId=app)

    def close(self, app: str) -> None:
        self._mobile("terminateApp", appId=app)

    def back(self) -> None:
        self._call("POST", "/back", {})

    def tap(self, x: int, y: int) -> None:
        self._finger((x, y), {"type": "pause", "duration": 50})

    def swipe(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self._finger((x1, y1), _move(x2, y2, 300))

    def _finger(self, start: tuple[int, int], then: dict) -> None:
        steps = [_move(*start, 0), {"type": "pointerDown", "button": 0}, then, {"type": "pointerUp", "button": 0}]
        finger = {"type": "pointer", "id": "finger", "parameters": {"pointerType": "touch"}, "actions": steps}
        self._call("POST", "/actions", {"actions": [finger]})

    def _mobile(self, command: str, **args):
        return self._call("POST", "/execute/sync", {"script": f"mobile: {command}", "args": [args]})

    def _call(self, method: str, path: str, body: dict | None = None, timeout: float = 60):
        # ponytail: the time limit is for each silence, not in total; enough for an Appium on the same computer.
        data = None if body is None else json.dumps(body).encode()
        request = Request(self._url + self._session + path, data, {"Content-Type": "application/json"}, method=method)
        try:
            try:
                with self._http.open(request, timeout=timeout) as answer:
                    return json.loads(answer.read())["value"]
            except HTTPError as e:
                with e:
                    message = str(json.loads(e.read())["value"]["message"])
        except (KeyError, TypeError, ValueError):
            raise PhoneError(f"the answer from {self._url} is not from Appium") from None
        except (OSError, HTTPException) as e:
            raise PhoneError(f"no answer from Appium at {self._url}: {getattr(e, 'reason', None) or e or type(e).__name__}") from None
        raise PhoneError(f"Appium refused {method} {path or 'the end of the session'}: {message.partition(chr(10))[0]}")


def _move(x: int, y: int, duration: int) -> dict:
    return {"type": "pointerMove", "duration": duration, "x": x, "y": y, "origin": "viewport"}
