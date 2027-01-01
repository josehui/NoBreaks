# 0004: OpenCV finds the pictures, and no client library for Appium

Date: 2027-01-02. Task M1-02.

**Context.** The runner looks for many small pictures in each screenshot, and controls the phone through Appium.

**Decision.** Add `opencv-python-headless`, as [design.md](../design.md#framework-choice) planned. It is the version without windows and
brings NumPy. Talk to Appium with the standard library: about eight plain HTTP calls in `src/nobreaks/phone.py`.

**Consequences.** One large dependency (about 75 MB to download with NumPy), loaded only by `run`. Without Appium's Python client there
is no Selenium to keep up with, but an Appium upgrade that changes one of these calls has to be followed by hand. Calls are never
repeated automatically, because a repeated tap may be a second tap.
