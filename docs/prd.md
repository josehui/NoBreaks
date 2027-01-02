# NoBreaks product requirements

Status: draft for the Director's review. How it is built: [design.md](design.md).

## Summary

NoBreaks learns to do a repeated task in a mobile app or game, turns it into a small program, and runs that program on a real
phone. AI is used to learn, to get unstuck and to repair, not to choose every tap. Each automation is a file that can be exported,
shared and imported by someone else.

It is a general tool for repeated work in mobile apps; games come first because they are the harder case. It is made to be used by AI agents
as well as people: give your agent one link, and it sets NoBreaks up, teaches it the task and keeps it running.

## Problem

- AI agents that look at the screen before every tap are slow and use many tokens, even when the task never changes.
- Ordinary macro tools are fast, but break when a button moves or a pop-up appears.
- Existing game bots work well, but each is written by hand for one game and needs constant maintenance.
- An automation made by one person is hard to hand to another: phones, languages and app versions differ.

## Users

|User|Needs|
|---|---|
|**Creator**|Describe a goal, get a working automation without writing code|
|**User of a shared automation**|Import it, see what it may do, run it on their own phone|
|**Us, at first**|Prove the idea on several different games|
|**An AI agent working for any of them**|Set up, learn, run and repair through clear commands and tools, and know when to ask the person|

Users bring their own phone or emulator, their own computer, and their own AI: an agent such as Claude Code or Codex, or an endpoint.

## Goals

1. **Adapt:** learn an unfamiliar game from its name and a goal, and recover when it changes.
2. **Run cheaply:** once learned, normal runs make no AI calls.
3. **Share:** export, import and reuse an automation safely.
4. **Work remotely:** start, watch and stop a run from anywhere.
5. **Start easily:** a person with an AI agent needs one link, and does by hand only what nobody else can do.

## Not goals

- Fast real-time or competitive play, and 3D navigation.
- Modifying apps or reading their memory.
- Hiding automation, or getting around an app's checks for bots or emulators. If an app refuses, NoBreaks says so and stops. How people use the
  tool is their own responsibility, but we neither build nor document this.
- Buying things, solving captchas, or logging in for the user.
- A public marketplace in the first product. Sharing starts with files.
- iPhone support in the first product.

## Requirements

Priority: **P0** first usable version, **P1** needed before others use it, **P2** later.

### Get started

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|G1|P0|Start with one link given to an AI agent|On a fresh computer, a person who has never seen NoBreaks gets a game learned and running with an agent that was given only the link|
|G2|P0|One setup command that checks everything, repairs what it can, and names the one next step|Each missing part is found, and the text is enough for a person or an agent to go on|
|G3|P0|The user's own agent can do the learning|A game is learned through the agent with no AI key set in NoBreaks|
|G4|P1|An emulator instead of a phone|A game is played without a phone. Packs, guard and commands are the same|
|G5|P1|Say early when a game will not work|Before learning, the user is told that a game does not open or refuses the emulator|

What stays with the person: turning on wireless debugging and typing the pairing code, signing in to Google Play, agreeing to the goal, and
approving repairs.

An emulator is for trying things out without a phone, so no accounts on a phone are at risk; the computer still is. Many games and most
reward apps are likely to refuse it, so a real phone stays the main way.

### Learn

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|L1|P0|Learn from an app and a goal in plain language|Three different types of game are learned with no change to the tool|
|L2|P0|Confirm the goal before running: what counts as done, and what counts as progress|The user sees and approves both, also when their own agent does the learning|
|L3|P0|The user can watch and stop learning at any time|Stop takes effect before the next tap|
|L4|P0|Learn from a recording of the user playing|With a recording, the same game is learned with fewer AI calls than without|

### Let the AI play

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|A1|P0|Agent mode: the AI chooses every action, no pack needed|An app and a goal are enough to start; the same guard applies as for packs|
|A2|P0|Compare agent mode with a learned pack|Time, actions, AI calls and tokens are shown for both on the same goal, and a pack does the counting, not the AI|

Agent mode is for tasks too complicated or too rare to learn, and it is our benchmark. It is slower and costs AI use in every run.

### Run and recover

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|R1|P0|Run without AI on known screens|9 of 10 runs after learning make no AI calls, not counting new ads|
|R2|P0|Detect being stuck, including tapping without making progress|Each case in the test games is detected|
|R3|P0|Ask AI for one action when stuck, then return to the program|An unseen pop-up is passed and the run continues|
|R4|P0|Repair the automation after a run, test the repair, and undo it if it is worse|At least 80% of test-game changes are repaired with no manual edit|
|R5|P0|Repairs need approval at first|No repair goes live without approval until 10 have been correct|
|R6|P1|Run on a schedule and send a notification on finish or failure|Both work with the web page closed|

### Share

An exported automation is one file, the **pack**.

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|S1|P0|Every automation is stored as a pack from the first day|No part of an automation lives only in a database or chat history|
|S2|P1|Export to one file|It contains all that is needed to run, and no keys, accounts or local settings|
|S3|P1|Review before export|The user sees every image to be shared and can remove or blur it|
|S4|P1|Show what a pack may do before import|App, actions, author, version, tested phones and whether it contains code are shown|
|S5|P1|An imported pack cannot harm the computer or touch other apps|Test packs that try to read files, use the network or tap another app are all stopped|
|S6|P1|Adapt an imported pack to this phone|A second person, with a different phone, runs it in under 15 minutes without editing files|
|S7|P1|Updates do not destroy local repairs|The user can return to the previous version|
|S8|P2|Signed packs and a shared catalogue|The author can be verified|

### Control and AI

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|C1|P0|Real Android phone over Wi-Fi, no cable in normal use|A dropped connection stops the run cleanly and is reported|
|C2|P0|Command line|Every feature works without the web page|
|C3|P0|Web page on the runner computer: packs, learn, record, run, stop, live picture, AI use|A person who never opens a terminal learns and runs a game with it|
|C7|P1|The same page from elsewhere and on a phone screen, with incidents, approvals, import and export|All of these work remotely over a private network|
|C4|P0|Any OpenAI-compatible endpoint that accepts images, including 9router|Address, key and model are the only settings|
|C5|P0|Show AI use per run and per pack; no spending cap|Totals match the log of calls. For the user's own agent, calls and pictures are counted and tokens are shown as unknown|
|C6|P0|MCP access, so that other AI agents can set up, learn and run|The same functions, guard and limits as the command line, except: only the person agrees to goals and repairs, and the text of imported packs is not shown|

### Safety and privacy

|ID|P|Requirement|Accepted when|
|---|---|---|---|
|P1|P0|Never buy anything|The Google Play purchase window always stops the run|
|P2|P0|Act only in the apps the pack names|Any other app in front blocks taps|
|P3|P0|Tell users which screenshots go to an AI, and to whom: their endpoint, or the provider of their own agent|It is stated at setup, and before an agent gets its first picture. Every picture given is recorded|
|P4|P1|Remind users that an app's terms may forbid automation|Shown when learning or importing|

P1 to P3 hold for everything done through NoBreaks. An agent that may run commands can go around them; see the product risks.

## How we measure success

|Measure|Target|
|---|---|
|Share of runs with no AI call after learning|90%|
|AI cost to learn a game|Recorded from the first game; target set after three games|
|Rescues per hour|Falls over the first 20 runs|
|Repairs that need a manual edit|Below 20%|
|Time from importing to the first successful run|Below 15 minutes|
|Time from the link to the first successful run, on a fresh computer|Measured in M3, target set after that|

Targets are proposals. First real game, with a pack written by hand: [first-game.md](first-game.md).

## Releases

|Release|For|Contains|
|---|---|---|
|**0. Phone check**|Us|Capture, taps and connection reliability on the real phone|
|**1. Personal tool**|Us|All P0 requirements, with setup through an agent and a first web page, proven on three types of game|
|**2. Sharing**|Us and a few testers|Export, import, adapting to another phone, web page from anywhere|
|**3. Product**|Everyone|Open-source tool, support, and optional paid services around it|

## Product risks

|Risk|Response|
|---|---|
|Learning costs too much AI use per game|Record it from day one. Shared packs spread the cost over many users|
|Many games cannot be learned|State which types work. Stop at release 1 if three types cannot be learned|
|App makers forbid automation|We offer a general tool, free and open source, and publish no packs for apps that forbid it. Get legal advice before offering paid services|
|Shared packs contain game artwork|Keep images small and few; get legal advice before opening a catalogue|
|An agent with access to the computer can control the phone directly, around our guard|The skill forbids it, which does not prevent it. Advise a spare phone or an emulator, with no payment method|
|Text on the screen or in a pack misleads the user's own agent, which can reach files and keys on the computer. A spare phone does not help|Tell the user to keep the agent's approval prompts on. Mark such text as data. Agents do not get the text of imported packs from us, and do not repair them. The rest of the risk is accepted, and stated at setup|
|Through the user's own agent, screenshots go to its provider, under terms we do not control|Say so before the first picture, and record each one. Advise a phone with no personal accounts|
|Terms of the Android tools limit their use|Use `adb` built from the open source. Never bundle Google's emulator or its downloads. Get legal advice before offering the emulator to customers|
|Free alternatives exist|Our difference is learning, repair and sharing, not tapping|

## Decisions needed

|#|Question|Recommendation|
|---|---|---|
|1|What will customers pay for, if the tool is free?|Services around it, such as remote access and alerts. The tool stays complete without them|
|2|Which licence for this repo?|Apache-2.0. Until the licence file is added, all rights stay reserved. First: every contributor agrees, and terms for outside contributions are set|
|3|Are normal apps as important as games?|Games first, because they are harder. Normal apps decide whether the tool is general, so try one in M5|
