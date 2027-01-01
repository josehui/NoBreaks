# 0002: Scope of the first two milestones

Date: 2027-01-01. Goal and order come from [prd.md](../prd.md) and [design.md](../design.md).

**M0, phone check.** An experiment, not a feature: a throwaway script measures Appium and adb on the real phone, and only the result is
kept. It can run at the same time as M1.

**M1, a hand-written pack runs safely.** Check a pack, run it, run its code in a sandbox, never tap in another app, then play one real
game.

**Left out on purpose:**

|Left out|Comes with|
|---|---|
|Reading text from the screen (`when.text` is checked but not run)|The first pack that needs it|
|`element` matching for normal apps|After games work|
|AI calls, rescue, learning|M2|
|Export, import, versions|M5|
|A second way to control the phone|Only if M0 rejects Appium|

**How M1 is judged.** `tests/accept/` contains a fake Appium server with a small game that keeps its own score. The runner talks to it
exactly as to a real phone, so there is no special test mode in the product. Builders do not change these files; a wrong one is fixed
in a `plan` PR.
