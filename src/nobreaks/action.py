"""One action, chosen by the AI and checked here. Nothing in this file touches the phone. Rules: docs/design.md, `The AI`."""

import json
from typing import Annotated, NamedTuple

import cv2
import numpy as np
from pydantic import Field, ValidationError

from nobreaks.ai import AI, AIError
from nobreaks.pack import Part

SHORT_SIDE = 720  # pixels of the picture the AI gets, at most

Place = Annotated[float, Field(ge=0, le=1000)]


class Tap(Part):
    """Touch one place."""

    x: Place
    y: Place


class Swipe(Part):
    """Put the finger down at x1, y1, move it to x2, y2 and lift it."""

    x1: Place
    y1: Place
    x2: Place
    y2: Place


class Back(Part):
    """Press the back button of Android."""


class Wait(Part):
    """Do nothing for some seconds, for example while something moves or loads."""

    seconds: Annotated[float, Field(ge=0, le=60)]


class GiveUp(Part):
    """Stop, because the goal cannot be reached. Say why."""

    reason: str


class Done(Part):
    """Stop, because the goal is reached. Say how you can tell."""

    reason: str


TOOLS: dict[str, type[Part]] = {"tap": Tap, "swipe": Swipe, "back": Back, "wait": Wait, "give_up": GiveUp, "done": Done}


class Action(NamedTuple):
    kind: str  # a name in TOOLS
    at: list[int]  # for tap and swipe: x, y or x1, y1, x2, y2 in pixels of the phone
    seconds: float  # for wait
    reason: str  # for give_up and done
    said: str  # as the AI wrote it, to remind it later

    def shown(self) -> dict:
        """As in the log of a pack."""
        if self.kind == "swipe":
            return {"swipe": [self.at[:2], self.at[2:]]}
        return {self.kind: self.at or self.reason or (round(self.seconds * 1000) if self.kind == "wait" else True)}


def choose(ai: AI, text: str, image: np.ndarray, tools: list[str]) -> Action:
    """Ask once for one action on this screenshot. An AIError if there is no usable answer."""
    height, width = image.shape[:2]
    scale = SHORT_SIDE / min(width, height)
    small = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else image
    kind, arguments = ai.ask(text, cv2.imencode(".png", small)[1].tobytes(), [_described(name) for name in tools])
    try:
        args = TOOLS[kind].model_validate(arguments).model_dump()
    except ValidationError as e:
        error = e.errors(include_url=False, include_input=False)[0]
        # The name of an unknown argument is the endpoint's own text, so it is not repeated.
        what = "unknown argument" if error["type"] == "extra_forbidden" else f"{error['loc'][0]}: {error['msg']}"
        raise AIError(f"the AI used {kind} in a wrong way: {what}") from None
    sides = {"x": width, "y": height}
    at = [min(int(value / 1000 * sides[name[0]]), sides[name[0]] - 1) for name, value in args.items() if name[0] in sides]
    return Action(kind, at, args.get("seconds", 0), args.get("reason", ""), f"{kind} {json.dumps(args)[:300]}")


def _described(name: str) -> dict:
    schema = TOOLS[name].model_json_schema()
    return {"type": "function", "function": {"name": name, "description": schema.pop("description"), "parameters": schema}}
