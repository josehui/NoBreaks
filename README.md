# NoBreaks

Learns repeated tasks in mobile games and apps, runs them on a real Android phone without AI, and repairs them when the screen changes.
Early work: what it will do is in [docs/prd.md](docs/prd.md), how it works in [docs/design.md](docs/design.md).

## Set up your AI endpoint

NoBreaks uses your own AI endpoint: any OpenAI-compatible one whose model takes pictures and uses tools. Write `~/.nobreaks/config.toml`:

```toml
[ai]
url = "https://example.com/v1"   # "/chat/completions" is added
key = "..."
model = "..."
```

Then make it readable only by you, and check it:

```bash
chmod 600 ~/.nobreaks/config.toml
uv run nobreaks ai-check
```

**Screenshots of your phone go to this endpoint** whenever NoBreaks asks the AI. They show everything on the screen, so use a phone
without personal accounts and an endpoint you trust. Running a pack asks no AI.

Use `https://`, unless the endpoint is on this computer or in your private network: with `http://`, others on the way can read the key and
the screenshots. NoBreaks uses no proxy for these questions and never shows the key.
