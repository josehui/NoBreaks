# 0006: Scope of M2, and when the web page comes

Date: 2027-01-02. Goal and order come from [prd.md](../prd.md) and [design.md](../design.md).

**Context.** M1 showed that a pack written by hand plays a real game without AI. NoBreaks itself makes no AI calls yet. The Director asked for
three things: learning from a recording of a person, a mode in which the AI plays everything, and a user interface.

**Decision.**

- **Agent mode comes first in M2, and is small.** Asking the AI for one action and carrying it out safely is also what rescue and learning need.
- **Recording moves from "later" to M2**, as a separate step after learning works without it, so that we can measure what it saves.
- **The web page moves from the end to right after M2 (M3).** It wraps the same functions as the commands, so it waits until learn, record and
  agent exist. Later milestones move by one.

**Left out on purpose:**

|Left out|Comes with|
|---|---|
|Reading text from the screen|The first game that needs it|
|Changing a pack after a rescue|M4, repair. In M2 the same pop-up costs a call every time|
|Recording swipes with two fingers, or typing|The first game that needs it|
|An end to AI use in money|Nobody asked; `--max-calls` exists|
|Agent mode that remembers earlier runs|Only if a benchmark shows the need|

**How M2 is judged.** `tests/accept/fake_ai.py` is a fake AI endpoint that can be perfect, useless or hostile, and `fake_adb.py` a person who plays.
They fix the names of commands, tools and files in design.md. They cannot tell whether a real model learns a real game: M2-07 does.
