# 0007: M3 is an easy start, for people and their agents

Date: 2027-01-02. Direction set by the Director: a general, open-source automation tool that is friendly to AI agents. Adds to
[0006](0006-second-milestone.md), which planned only a web page for M3.

**Context.** Setting up M0 and M1 took an agent and a person several hours: Node.js, Java, Android tools, Appium, pairing, and settings that only
showed up as strange failures. Nobody else would get through that. Many future users already have an agent that can do such work.

**Decision.**

- **The agent is a first-class user.** It gets a setup command, MCP tools and a skill file. The commands hold the knowledge; the skill stays short.
- **The user's own agent may do the learning**, with the same tools, guard and trial runs as the built-in loop. This changes the earlier choice
  of a built-in loop only.
- **This brings back a risk the built-in loop avoids, and we accept what is left of it.** Text on the screen or in a pack can mislead an agent that
  has a shell, so files and keys on the computer are at risk, not only the phone. Response: the agent's approval prompts stay on, such text is
  marked as data, and through MCP imported packs can be run but not read or repaired. None of this is a guarantee, and setup says so.
- **Screenshots then go to the agent's provider**, not to an endpoint the user set. The person is told before the first picture, and each one is logged.
- **The person agrees to goals and repairs, not the agent.** The MCP server asks the person directly; no tool takes the answer as an argument.
- **An emulator is optional, and checked before it is built.** It removes the phone from the first try, but games can refuse it.
- **No features for evading detection.** What people do with the tool is their choice; that part does not come from us.
- **The tool will be open source, planned as Apache-2.0.** No licence file yet: see the PRD, Decisions needed.

**The slices of M3.** Only M3-01 is in the task graph now. The others get their acceptance scripts when M2-05 is merged, because they wrap
what M2 builds.

|Task|Result|Needs|
|---|---|---|
|M3-01|We know which real games run on an emulator, and how well|-|
|M3-02|`nobreaks setup` finds what is missing, repairs it or names the next step|M2-01|
|M3-03|The user's own agent learns and runs a game through `nobreaks mcp`, without an AI key, after the person agreed to the goal|M2-05|
|M3-04|Web page: packs, run, stop, live picture, AI use|M2-03|
|M3-05|Web page: learn and record|M3-04, M2-06|
|M3-06|Setup can use an emulator. Dropped if M3-01 says no|M3-01, M3-02|
|M3-07|`SKILL.md`, tried with two different agents on a fresh computer that were given only the link|M3-02, M3-03, M3-05|

**Left out on purpose:** an installer for Windows without WSL, access for chats in a browser, a catalogue of packs, accounts, and remote access.
