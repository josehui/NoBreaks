# NoBreaks design

Status: draft for the Director's review. What we build and why: [prd.md](prd.md).

## Overview

```mermaid
flowchart LR
  U[CLI or web page] --> R[Runner]
  R <--> AP[Appium server] <--> D[Android phone]
  P[(Pack)] --> R
  R <--> S[Sandbox: pack code]
  R -- stuck --> AI[User's AI endpoint]
  AI -- one action --> R
  R --> L[(Run log and incidents)]
  L --> A[Learn and repair loop]
  A <--> AI
  A --> G{Tests and approval}
  G -- pass --> P
```

The runner works on an always-on computer on the same network as the phone. You reach it from elsewhere over a private network
such as Tailscale. Full-size screenshots stay at home: one uncompressed 1080x2400 frame is about 10 MB.

## Does the approach work?

|Evidence|Result|
|---|---|
|[ExecDroid](https://arxiv.org/abs/2612.36465), normal apps|Reusing compiled programs cut latency by over 83% and tokens by over 99% against an agent that decides every step|
|[SIGame](https://arxiv.org/abs/2611.24590), 170 game tasks|Code written between attempts reached 47.8% mean progress; a trained model playing live reached 30.9%|
|[NthGame](https://haochen2115.github.io/nthgame-report), 10 browser games|Agents improved only when they stored experience as code|

NthGame also shows the limits. Code that reads the screen broke when colours changed. One program scored anywhere from 0.38 to 1.0
on the same seeds, so one good run proves little. Little carried over between games.

## Framework choice

**Decision: [Appium](https://github.com/appium/appium) controls the phone. We build only the layer above it.** Appium is the
common open-source choice for testing mobile apps, and it works on apps whose code we do not own.
Short record: [decisions/0001-appium.md](decisions/0001-appium.md).

|Part|Use|Licence|
|---|---|---|
|**Appium 4** with its UiAutomator2 driver|Screenshots, taps, swipes, opening apps, which app is in front, buttons of normal apps|Apache-2.0|
|[OpenCV](https://github.com/opencv/opencv)|Find images and colours in a screenshot|Apache-2.0|
|[Tesseract](https://github.com/tesseract-ocr/tesseract)|Read text in a screenshot, including Chinese|Apache-2.0|
|[Deno](https://github.com/denoland/deno)|Run pack code without file or network access|MIT|

**What we build:** the pack format, the run loop, stuck detection and rescue, learning and repair, and safe export and import.
None of the tools below provides these together.

**Why OpenCV directly, when Appium has an [images plugin](https://github.com/appium/appium/tree/master/packages/images-plugin)?**
The plugin is made for finding one image at a time on a live phone. We check many images against one screenshot, and we test packs
against saved screenshots with no phone connected. The plugin also uses OpenCV, so this is the same method.

### How we use Appium

- Connect to the phone over Wi-Fi through adb, which Appium uses underneath.
- Keep the app's data between runs (`noReset`), so the user stays logged in and progress is not lost.
- Listen only on the runner computer. Appium's shell command feature is off by default and stays off.
- Use fixed versions of Appium and its driver, and upgrade on purpose.
- If normal screenshots are too slow, use the driver's
  [live JPEG stream](https://github.com/appium/appium-uiautomator2-driver/blob/master/docs/guides/mjpeg.md). JPEG loses detail, so
  image matching must be tested again with it.

**Costs we accept:** the runner computer needs Node.js, a Java Development Kit and the Android SDK, and Appium installs a helper
app on the phone. Android 8 is the oldest supported version. This is acceptable for us, but an installer must hide it from customers.

### Alternatives checked

|Tool|Made for|Why not the base|
|---|---|---|
|Espresso, XCUITest|Developers testing their own app|Meant for teams that own the app's code|
|[Detox](https://github.com/wix/Detox), [Patrol](https://github.com/leancodepl/patrol)|React Native and Flutter teams|Same reason|
|[AltTester](https://alttester.com/docs/sdk/latest/pages/get-started.html)|Game studios|Must be built into the game|
|[Maestro](https://docs.maestro.dev)|Simple, readable app tests|Depends mainly on screen elements, which most games do not provide|
|[mobilerun](https://github.com/droidrun/mobilerun)|AI agents using normal apps|Its replays use recorded coordinates, so they do not adapt|
|[mobile-mcp](https://github.com/mobile-next/mobile-mcp)|AI agents|AI decides every step, which is what we want to avoid|
|[Airtest](https://github.com/AirtestProject/Airtest)|Game testing by image|Works on any game, but the Director prefers a non-Chinese base; no learning, repair or sandbox|
|[MaaFramework](https://github.com/MaaXYZ/MaaFramework)|Game bots|Most complete for games. Same preference, and its packs can run commands on the computer, which is unsafe to share|
|adb alone|Developers|Fewest parts, but we would maintain more and support only Android. **Fallback if Appium fails the phone check**|

Games are the hard case: Unity and Unreal games
[do not show their buttons to these tools by default](https://docs.saucelabs.com/mobile-apps/automated-testing/appium/appium-for-games/index.html).
That is why packs recognise images first.

### Quick check of the chosen parts

Measured on the development server with generated images. **No phone, game, AI or Appium was used.**

|Operation|Median time|
|---|---|
|Find an image in a full 720x1600 frame|108 ms|
|Find it in a small region|3 ms|
|Read one short line of clear text, English / Traditional Chinese model|11 / 17 ms|
|Send a full frame to sandboxed code and get an answer|85 ms|
|Start the sandbox and get an answer for a 600x480 region|200 to 300 ms, for every answer: each one gets a new process|

Inside the sandbox, attempts to read a file, write a file, use the network, start a program and read an environment variable
were all refused. Tesseract is likely to do worse on decorative game text; packs should prefer images for buttons and use text
reading mainly for numbers.

## Pack: the shareable automation

A pack is a folder while in use and one ZIP file, `<name>-<version>.nbpack`, when shared.

```text
water-sort/
  pack.json          identity, permissions, settings, tested phones
  flow.json          screens, actions and goals
  images/*.png       small pictures to look for
  logic/read.ts      optional: picture of the game board -> game state
  logic/rules.ts     optional: game state -> next move
  tests/cases.json   which screen each test picture should match: {"<picture>.png": "<screen or popup>"}
  tests/frames/*.png full screenshots for tests; not exported by default
  README.md          what it does, its limits, how to start
```

### `pack.json`

```json
{
  "format": 1,
  "id": "josehui/water-sort",
  "version": "1.2.0",
  "title": "Water sort: play levels",
  "author": "josehui",
  "licence": "CC-BY-4.0",
  "apps": [{ "package": "com.example.watersort", "tested_versions": ["3.4.1"] }],
  "screen": { "orientation": "portrait", "short_side": 720, "long_side": 1600 },
  "languages": ["en"],
  "tested_on": [{ "android": 14, "size": "1080x2400" }],
  "actions": ["tap", "swipe", "back"],
  "settings": {
    "levels": { "type": "integer", "default": 10, "min": 1, "max": 100, "label": "Levels to play" }
  }
}
```

Values chosen by the user are saved outside the pack, so they are never exported.

### `flow.json`

```json
{
  "tasks": {
    "play": {
      "start": "home",
      "count": "level_done",
      "done": { "count_reaches": "$levels" },
      "stuck_after_seconds": 60
    }
  },
  "screens": {
    "home": {
      "when": { "image": "play.png", "region": [180, 1250, 360, 180], "anchor": "bottom" },
      "do": { "tap": "match" },
      "next": ["board"]
    },
    "board": {
      "when": { "text": "^Level \\d+$", "region": [0, 0, 400, 120], "anchor": "top" },
      "do": { "logic": { "region": [40, 300, 640, 900], "anchor": "center" } },
      "next": ["board", "level_done"]
    },
    "level_done": {
      "when": { "image": "next.png", "region": [180, 1000, 360, 200], "anchor": "center" },
      "do": { "tap": "match" },
      "next": ["board", "home"]
    }
  },
  "popups": {
    "rate_us": {
      "when": { "image": "rate_close.png", "region": [560, 300, 160, 160], "anchor": "center" },
      "do": { "tap": "match" }
    }
  }
}
```

Besides `image` and `text`, a screen in a normal app can be recognised by `element`, which Appium finds by its label or ID. This is
planned after games work.

|Field|Meaning|
|---|---|
|`when`|`image` or `text` to find inside `region` (`[x, y, width, height]`). `threshold` is optional: how close an image must be, from 0 to 1, normally 0.85|
|`do`|One of `tap` (`"match"` or `[x, y]`), `swipe` (`[x1, y1, x2, y2]`), `back`, `wait` (milliseconds) or `logic`|
|`next`|Screens to look for first. Name the `count` screen only where the action can really finish a level: only such actions are counted|
|`count`|The screen whose appearances are counted. The count is also the sign of progress. See [Counting](#counting)|
|`stuck_after_seconds`|How long the count may stay the same before the runner presses back, then restarts the app, then reports stuck: three times this long in all. Set it longer than the longest level|

Text patterns are regular expressions that cannot hang the runner: at most 100 characters and 2 repeats (`*`, `+`, `?`, `{m,n}`), and no
groups or `|`. The time still grows quickly with the length of the text, so match at most 200 characters at a time.

**How close is an image?** The score is the lower of two: correlation, and 1 minus the difference in colour (root mean square).
Correlation alone also accepts a dimmed button behind a pop-up, and any plain colour. Dark grey buttons are still accepted behind a dark
layer (up to 0.88). Taps then do nothing, and the runner presses back in time. Images may not have transparent parts.

There is no action for running commands. Unknown fields are errors. `nobreaks check` tests both files, and every run does so first.

### Pack code

```ts
// read.ts: gets only the picture of the region named in flow.json. data is RGBA, row by row.
export function read(picture: { width: number; height: number; data: Uint8Array }): State
// rules.ts: gets only the state. Moves use positions inside the same region.
export function nextMove(state: State): ({ tap: [number, number] } | { swipe: [number, number, number, number] })[]
```

An empty list means: nothing to do yet, look again. Code uses it while something on the screen still moves. The moves of one answer are
sent in order, without a new screenshot in between. The first real pack needs both.

One answer may take 10 seconds and 1 GB of memory, and hold at most 50 moves. Code that fails, gives no answer, or returns anything else
ends the run before a tap is sent. Each answer starts from nothing: code cannot remember the previous picture. It cannot use `Deno`,
workers, files, the network or other code. For now it runs only on Linux.

Keeping these apart means a new look needs a change only in `read.ts`, while the solved rules stay as they are. Most simple
packs need neither file.

### Working on different phones

- Frames are scaled to the pack's `short_side`. Regions are written for its `long_side`. On a taller or shorter screen, a region with
  `anchor` `top` stays, `bottom` moves by the whole difference, and `center` by half of it. Without an anchor, `top` is used.
- Fixed points in `tap` and `swipe` move with the anchor of the screen's `when`.
- In landscape the long side is horizontal: `top` means left and `bottom` means right. A phone held the other way matches no screen.
- Packs state their languages. Prefer images over words where possible.
- Different phones can still fail, for example because of notches or other layouts. Import handles this by testing and repairing.

## Running

Each step:

1. Take a screenshot. Check that the phone is not locked and that an app named by the pack is in front; otherwise stop. The same is checked
   again right before every touch.
2. Check the expected screens first, then pop-ups, then all other screens. This lets a run continue from an unexpected place.
3. Do the screen's action. Save the screenshot and action to the log.
4. Check progress. Finish when the goal is reached.

If no screen matches, several repeats bring no progress, or the app closes:

|Level|Action|AI calls|
|---|---|---|
|1|Press back, then restart the app|0|
|2|Ask AI for one action: `tap`, `swipe`, `back`, `wait` or `give_up`|1 per try; stop after 5 failed tries on one screen|
|3|Stop safely, notify, save an incident for repair|0|

A pack never changes during a run.

### Before every touch

Taps, swipes and back leave the runner at one place, which asks Appium two things each time: is the phone locked, and which app is in front?
A pack cannot change this. The run stops, and the touch is not sent, when:

- the phone is locked or its screen is off. Appium goes on naming the game behind the lock screen, so the app in front is not enough.
- another app is in front. One exception: when the runner's own back closed the app and the home screen shows within 5 s, the app is restarted.
  A home screen is recognised by its name (`launcher`, or `home` at the end); one with another name stops the run.
- a swipe starts in the top sixth of the screen's short side. It could pull down the notifications, which Appium does not report.

If Android names no app for a moment, the touch is dropped and the runner looks again.

What this cannot stop:

- A window that opens between the answer and the touch. Appium cannot do both in one step.
- Windows over the game that Appium does not report: notifications pulled down by the user or popping up, floating bubbles, the other half of a
  split screen. Turn on Do Not Disturb, and leave the phone alone during a run.

### Counting

A level counts when the image of the `count` screen is found, and the last action on a screen was on one whose `next` names it, chosen
while that image was not there. One action gives at most one count. After the runner pressed back or restarted the app, the next level
is not counted, because the old "won" dialog may have opened again. So the count is rather too low than too high.

Two cases cannot be told apart from images, and count one too many:

- A "won" dialog from before the run opens a moment after the board. At most once per run.
- The "won" image is hidden for a moment, by an animation, while the board behind it matches. Avoid this by recognising the board by
  something the dialog covers.

## The AI

One setting file, readable only by the user:

```toml
# ~/.nobreaks/config.toml
[ai]
url = "http://127.0.0.1:20128/v1"   # any OpenAI-compatible endpoint; "/chat/completions" is added
key = "..."
model = "..."
```

Each question holds a picture and the tools of the moment, and expects one tool call. It is the same for rescue, agent mode and learning:

- **Places are numbers from 0 to 1000** across and down the picture, whatever its size. Models disagree about pixels once a picture is scaled.
- Every answer is checked in code: known tool, right arguments, place inside the picture. A wrong one is never carried out.
- Touches go through the same guard as those of a pack ([Before every touch](#before-every-touch)). It asks again after the AI has answered.
- Calls and tokens are counted from what the endpoint reports, as `ai_calls`, `tokens_in` and `tokens_out`. The key is never logged or shown.
- Errors never quote a setting or the endpoint, because either can hold the key. They give the HTTP status and the likely causes. An answer
  that holds the key is refused.
- The key and the pictures go only to `url`: no proxy is used, and no redirect is followed. Nothing is asked twice by itself.

`nobreaks ai-check` shows the model a blue square and asks for its colour with a tool. It refuses a `config.toml` that other users can read.

|Tool|Arguments|Rescue|Agent|Learn|
|---|---|---|---|---|
|`tap`|`x`, `y`|yes|yes|yes|
|`swipe`|`x1`, `y1`, `x2`, `y2`|yes|yes|yes|
|`back`| |yes|yes|yes|
|`wait`|`seconds`|yes|yes|yes|
|`give_up`|`reason`|yes|yes|yes|
|`done`|`reason`| |yes| |
|`confirm_goal`|`done`, `progress`: shown to the user, who agrees or not| | |yes, first|
|`look`| | | |yes|
|`cut_image`|`name`, `x`, `y`, `width`, `height`: cuts from the last picture shown, returns the region in the pack's pixels| | |yes|
|`write_pack_file`|`path`, `text`| | |yes|
|`show_step`|`number`: shows the picture of a recorded step| | |with a recording|
|`finish`| : checks the pack and tries it| | |yes|

Builders may add tools for learning, such as finding an image or trying pack code on a picture. None may run commands or reach files
outside the pack being written.

**In-game money is not protected by code.** The Google Play window stops a run, but spending coins inside a game looks like any other button.
The AI is told not to, which is no guarantee.

## Agent mode

```text
nobreaks agent <app> --goal "..." [--max-calls N] [--judge <pack> --set levels=N]
```

The AI chooses every action. No pack is needed, and none is made. Without `--judge`, the run ends when the AI says it is done, and the result
says that this is only the AI's word. With `--judge`, a pack counts as it does in a normal run and decides when the goal is reached. That
makes a fair comparison with the pack itself: same start, same goal, same counter.

## Working with an agent

Planned for M3. Three parts, each thin:

|Part|Does|
|---|---|
|`nobreaks setup`|Checks each requirement in order: tools, phone or emulator, connection, settings of the phone, AI. Repairs what it can, then names the one next step and who has to do it. `--json` for agents|
|`nobreaks mcp`|The commands and the learning tools of [the table above](#the-ai), for an agent on the same computer, over standard input and output. The agent is the AI, so no endpoint is needed|
|`SKILL.md`|In the [Agent Skills](https://agentskills.io/specification) format. Which command when, when to ask the person, what never to do. Facts that can change belong in the output of `setup`, not here|

- **Same guard, same checks.** A touch sent through `nobreaks mcp` passes [Before every touch](#before-every-touch), and a pack counts as
  learned only after three runs without AI. The agent cannot declare it learned.
- **The person agrees to the goal, not the agent.** `confirm_goal` makes the server ask the person, through
  [MCP elicitation](https://modelcontextprotocol.io/specification/2025-06-18/client/elicitation). If the agent's program does not support that,
  the person agrees with a command in their own terminal. Until then every touch is refused. No tool takes the answer as an argument, and
  approving a repair works the same way. An agent with a shell could still run that command itself: the skill forbids it, and its approval
  prompt shows it.
- **AI use:** we count the tool calls and pictures, but cannot see the agent's tokens. They are shown as unknown, not as 0.
- **Rescue in a run that nobody watches still needs an endpoint.** Without one, the run stops and waits for the agent or the person.
- A chat in a browser, without access to the computer, cannot use this.

### What the agent path risks

Such an agent may run any command with the user's rights. We cannot enforce anything outside our own tools, so these risks are reduced, not removed.

|Risk|Response|
|---|---|
|Text on the screen or in a pack misleads the agent, and it reads, changes or sends files and keys on the computer. A spare phone does not help|`setup` and the skill tell the person to keep the agent's approval prompts on, and never to use a mode that skips them. Results of our tools mark text from screens and packs as data, not instructions. Safer still: a separate computer user or a container without private files|
|An imported pack is written to mislead|`nobreaks mcp` can run an imported pack, but does not show its text or repair it. That needs the built-in loop, which has no commands|
|The agent uses `adb` directly, around the guard, the log and the goal question|The skill forbids it, which does not prevent it. Use a phone or emulator without valuable accounts or a payment method|
|Pictures of the screen go to the agent's provider, under its terms|`setup` and the goal question say so before the first picture is given. Each picture given is logged, with the name of the agent's program. Use a phone with no personal accounts|

**What is left:** marking text as data does not stop every attack, and a person can approve a bad command. We accept this for the screens of apps
the user chose and for packs the user made, and say it at setup.

## Emulator

Planned for M3, if the check (M3-01) shows that enough games run. For Appium it is one more device, so packs, guard and runner stay as they are.

- It needs hardware virtualization and several GB of memory and disk. `setup` checks this before anything is downloaded.
- The user installs it and accepts its terms. We never bundle it: the [terms](https://developer.android.com/studio/terms) of Google's Android SDK
  forbid redistribution, and limit use to developing apps.
- Apps can [tell that it is not a real phone](https://developer.android.com/google/play/integrity/verdicts). We do nothing against that.

## Web page

Planned for M3, on the runner computer: packs, learn, record, run, stop, live picture, AI use. It calls the same functions as the commands.
It listens only on this computer. Because any website in the user's browser can send requests there, it must refuse those that do not
come from its own page.

## Recording

```text
nobreaks record <app> --out <folder>      # play, then Ctrl-C
```

A person plays on the phone. Android's `getevent`, through adb, tells where the finger went down and up; it needs no root on our phone. Pictures
are taken all the time through Appium, and each touch is kept with the last picture taken before it.

```text
recording.json   {"app": "...", "size": [1080, 2412], "started": "..."}
steps.jsonl      {"time": "...", "do": {"tap": [x, y]} or {"swipe": [x1, y1, x2, y2]}, "picture": "frames/000001.png"}
frames/          places are pixels of the screen; the last line has "do": null and shows how it ended
```

Only while the named app is in front; everything else is left out. Typing inside that app is recorded, so do not log in while recording.
A recording stays on the computer, but learning from it sends its pictures to the AI endpoint, or to the provider of the user's agent.

It shows the way through menus and what a good move looks like. It does not show why a move was chosen, so the AI still has to work out the
rules, and the pack is tried in the same way as without a recording.

**Is it worth it?** Likely for menus, unproven for rules. In [LearnAct](https://aclanthology.org/2026.findings-acl.1491), one model went from
38.5% to 58.9% on normal apps when it was shown demonstrations. M2 measures it on a game.

## Learning and repair

**Decision: our tools give the AI a few actions, and never the computer.** A small built-in loop uses them with the user's AI endpoint. Some
customers have only an endpoint, and an imported pack may contain text that tries to mislead the AI: our loop can use only the tools of
[the table above](#the-ai). From M3 on, the user's own agent can use the same tools instead. It can also run any command, so this protection does
not hold there: see [What the agent path risks](#what-the-agent-path-risks).

```text
nobreaks learn <app> --goal "..." --out <folder> [--from <recording>] [--max-calls N]
```

**Learn:** confirm the goal with the user, explore or read the recording, name the screens, write the pack, try it, and revise until it reaches
the goal. Before the user agrees, nothing is touched. A pack counts as learned only after three runs without AI, and only then is it
put in `<folder>`.

**Repair:** decide whether navigation, reading or rules broke, then make the smallest change.

A new version must pass, in this order:

1. Both JSON files are valid, and the pack asks for no new permission.
2. Every test picture matches the right screen and no other.
3. The picture that caused the incident is now recognised.
4. Three trial runs finish without AI help at that screen.
5. A person approves it. After 10 correct repairs, changes without code may skip this step. Code and permissions never do.

If the next 10 runs are worse than the previous 10, the old version returns.

## Export and import

### Export

```text
nobreaks export water-sort
```

1. Run the pack's tests.
2. Collect only known file types. Leave out settings, logs, keys and full screenshots.
3. Flag text in images that looks like an email address, phone number or ID. Automatic checks can miss things, so the user
   also reviews every image.
4. Write the ZIP file with a list of file hashes.

Full screenshots can be added by choice. Without them, the receiver builds their own test pictures from their first good runs.

### Import

```text
nobreaks import water-sort-1.2.0.nbpack
```

1. **Check the file:** size limits, allowed file types, no paths outside the folder, no links, hashes match, valid JSON.
2. **Show a summary:** app, actions, author (marked as unverified), tested phones, and whether it contains code. The user accepts
   or cancels.
3. **Install** it as a read-only version. Nothing runs yet.
4. **Check the phone:** is the app installed, and are the version, language and screen size among those tested?
5. **Trial run** with the user watching. If a screen is not recognised, offer a repair.

Hashes detect damage, not a dishonest author. Signatures come with a catalogue.

### Versions and local repairs

```text
packs/josehui/water-sort/
  1.2.0/            as imported, never changed
  1.2.0+local.1/    repaired for this phone
  1.3.0/            update from the author
```

Updating installs the new version next to the old one, tests it on this phone, and then switches. Going back means choosing the old
folder. Combining local repairs with an update is not automatic in the first version; the new version is repaired again if needed.

## Security

The protections hold for what goes through NoBreaks. The user's own agent can also act outside it: see
[What the agent path risks](#what-the-agent-path-risks).

|Threat|Protection|
|---|---|
|Pack code attacks the computer|Deno with no permissions, no package downloads, a memory limit and a time limit per call. Deno itself [advises more than one layer](https://docs.deno.com/runtime/fundamentals/security/), so add operating-system isolation before release 2. Until then, only run packs whose code you wrote or read: a hole in Deno would give that code your rights|
|Pack acts in another app|Before every touch: the phone is not locked and a named app is in front ([limits](#before-every-touch)). Settings, app stores and payment apps can never be named. An agent that uses `adb` directly is not checked|
|Accidental purchase|The Google Play purchase window belongs to another app, so the run stops, unless it opens in the very moment of a touch. In-game money is [not protected by code](#the-ai). An agent that uses `adb` directly is not stopped. Use an account with no payment method|
|Text on screen or in a pack misleads the AI|Built-in loop: the AI can use only the listed tools, and each answer is checked in code. User's own agent: it may have a shell, so files and keys on the computer are at risk too. Keep its approval prompts on; no text or repair of imported packs through MCP|
|Private data in shared files|Settings stay outside packs; images are reviewed before export|
|Screenshots sent to AI|Built-in loop: only to the user's own endpoint, and logged. User's own agent: to its provider; the person is told first, and each picture we give is logged. Use a phone with no personal accounts|
|Someone else controls the phone|Never expose adb or Appium to the internet. Appium listens only on the runner computer|
|Leaked AI key|Stored outside packs, readable only by the user, never logged. The user's own agent has the user's rights and could read it; learning through the agent needs no key|

## Storage and commands

Files, not a database. Git is not required on the user's computer.

```text
~/.nobreaks/  config.toml  packs/  settings/  runs/<time>/{run.json, steps.jsonl, frames/, incidents/}
```

```text
nobreaks devices | ai-check
nobreaks learn <app> --goal "..." --out <folder> [--from <recording>]
nobreaks record <app> --out <folder>
nobreaks agent <app> --goal "..." [--judge <pack>]
nobreaks run <pack> [task] [--set levels=20] [--no-ai]
nobreaks test <pack>
nobreaks repair <incident> | approve <version> | rollback <pack>
nobreaks export <pack> | import <file>
nobreaks status | stop | usage
```

Python 3.12 for the runner; TypeScript only for pack code. One run per phone at a time. Screenshots of good runs are deleted after
7 days. The web page uses the same functions as the commands.

Our own packs live in a separate private repo. Checks in this public repo reject `.nbpack` files and screenshots outside the
test games.

We install Node.js, Java, the Android SDK, Appium and its driver by hand for now, and `nobreaks devices` reports what is missing.
Customers get `adb` built from the open source (Apache-2.0), such as Ubuntu's package, not Google's download.

## Testing

- **Fake games in CI:** small generated games with a fake phone. Each has variants: moved button, new colours, new pop-up, changed
  rule. This tests adaptation without a phone.
- **Bad packs in CI:** path tricks, oversized files, code that reads files or never ends, and packs that tap another app.
- **Recorded AI answers in CI**, so tests are free and repeatable. A real endpoint is used before each release.
- **Real phone:** run by hand at each milestone, and after every Appium upgrade.

## Milestones

|#|Deliver|Done when|
|---|---|---|
|M0|Phone check|100 screenshots and taps succeed through Appium over Wi-Fi; screenshot and tap times are compared with plain adb; dropped connections over 24 hours are recorded; the result confirms Appium or switches to adb|
|M1|Pack format, runner, sandbox, fake games|A hand-written pack plays a fake game and one real game 10 times in a row without AI; bad packs are stopped|
|M2|AI: agent mode, rescue, recording, learning|A real game is learned from a goal with no manual edits; an unseen pop-up is passed through 9router; agent mode and the learned pack are compared|
|M3|Easy start: setup, the user's own agent, first web page, emulator|On a fresh computer, an agent that is given only one link gets a game learned and running; the person can watch and stop it on a web page|
|M4|Repair, approval, rollback|At least 80% of fake-game variants are repaired with no manual edits|
|M5|Adaptation proof|Three real games of different types work with no change to the tool. **Stop or rethink here if not**|
|M6|Export and import|Another person imports a pack on a different phone and runs it in under 15 minutes|
|M7|Web page from anywhere, schedule, notifications|A run is started, watched and stopped from a phone browser|

M0 to M5 form release 1. M6 and M7 form release 2.

## Open points

|#|Question|Settled by|
|---|---|---|
|1|Is Appium fast and stable enough over Wi-Fi?|M0|
|2|Does Tesseract read real game numbers well enough?|M1|
|3|Which AI models learn well enough, and at what cost?|M2|
|4|How often do imported packs work on another phone without repair?|M6|
|5|Which games run on the emulator?|M3|
