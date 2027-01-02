# Review instructions

Failure in this repo means the tool does something on the phone that the user did not ask for, or it crashes.
Both are always Important. Examples: a tap in the wrong app or on the wrong screen, a tap after "stop", an action the pack does
not declare, a run that dies and leaves the phone in the middle of a task.

- A claim about behavior needs a file and line, or the output of a command, as evidence.
- If a bug is one of a kind, name the kind, so every instance gets fixed at once.
- Skip lockfiles, generated code, and anything CI already checks.
- Style and naming are a Nit; report five at most.
