# 0003: pydantic checks the pack files

Date: 2027-01-01. Task M1-01.

**Context.** `pack.json` and `flow.json` come from strangers. Every field, type and range must be checked, and unknown fields refused.

**Decision.** Describe both files as pydantic models in `src/nobreaks/pack.py`, in strict mode. The runner uses the same objects.
Duplicate keys are checked separately, because pydantic silently keeps the last one. PNG files are checked with the standard library,
before any image library sees them.

**Consequences.** One dependency with a compiled part. In return the format is described in one place, and a field that nobody
described is refused without extra code. A change to the format is a change to these models and to [design.md](../design.md).
