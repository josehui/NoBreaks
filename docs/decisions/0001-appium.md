# 0001: Appium controls the phone

Date: 2027-01-01. Approved by the Director.

**Context.** We need to control apps and games we did not write, on a real Android phone. Most games do not expose their buttons, so
images must be recognised. The Director prefers a base that is not Chinese and is used by normal mobile teams.

**Decision.** Use Appium 4 with its UiAutomator2 driver for phone control. Use OpenCV and Tesseract on the screenshots, and Deno to run
pack code. Build only the layer above: packs, run loop, rescue, learning, repair, export and import.

**Consequences.**

- Normal apps are covered too, and iPhone stays possible later.
- The runner computer needs Node.js, Java and the Android SDK, and the phone gets a helper app.
- Speed over Wi-Fi is not yet tested. If the phone check (M0) fails, plain adb replaces Appium; packs stay the same.

Options compared: [design.md](../design.md#framework-choice).
