# reelforge

reelforge turns a one-line brief into a vertical short video (1080x1920, 30 fps, 38 to 55 seconds) in a fixed, recognisable
format, with a human review before anything is spent or published.

A Python package (`reelforge`) orchestrates the work; a Remotion project (`studio/`) renders the pixels. The only contract
between the two is one file, `timeline.json` ([docs/timeline-contract.md](docs/timeline-contract.md)).

Besides the vertical reel, reelforge has a **long-form mode** (2 to 30 minute landscape videos): see [Long-form mode](#long-form-mode).

## The format

- Cream dotted-paper background (`#F5F3EF`).
- A mono section label at the top left (`// 01 — the hook`) and a counter at the top right.
- Word-by-word captions near the top, with 3 to 6 emphasised keywords in an italic serif, accent colour `#FF4A20`.
- One flat illustration scene in the centre, appearing on its cue word.
- A 2D SVG mascot at the bottom right, lip-synced (about 10 mouth shapes per second).
- A "night" variant of the look, used only for a reveal.
- A comment-a-word call to action in the last 6 seconds.

Reel language is configurable: `en` (default) or `fr`. French keeps its full typography rules (non-breaking spaces before
`; : ! ?`, guillemets, French mouth-shape rules and script rules).

## Quick start (Linux)

Requirements: Python 3.11+, Node 20+, ffmpeg.

    python -m venv .venv && . .venv/bin/activate
    pip install -e '.[quality,recognition,llm,test]'     # add ',deploy' to deploy the GPU worker
    (cd studio && npm ci --ignore-scripts)
    (cd studio && npx remotion browser ensure)           # headless browser of `render` (network; again after each `npm ci`)
    cp .env.example .env                                 # then fill in only the names you need

With the defaults (`REELFORGE_LLM=stub`, `REELFORGE_VOICE=stub`) the whole pipeline runs offline once installed, for free, on
fixtures and deterministic beeps. That is the way to try it first:

    python -m reelforge all "How freelancers automate invoicing"      # new -> script, then STOPS for review
    $EDITOR reels/<date>-<slug>/script.json                           # human gate 1: review the script
    python -m reelforge continue                                      # voice -> align -> mouth -> timeline -> render -> check -> package
    python -m reelforge status                                        # what exists, what is missing

`all --approve-script` skips the stop and goes straight to `package`; use it for tests, not for publishing.

## Human gates

reelforge never publishes anything. Two points always need a person:

1. **Script review.** `all` stops after `script` so the text can be read and edited before any paid step. `continue`
   revalidates the (possibly hand-edited) script in full before spending anything.
2. **Render review.** `check` runs objective measurements (dimensions, audio present, frozen frames, empty screens; errors
   stop `continue` and `all` before `package`; the `package` command run by hand does not look at them) and writes a contact
   sheet to `qa/`. `--review` adds an advisory visual review by a vision model. A person still watches `render.mp4` with sound
   before posting.

`package` writes `caption.txt` and `cover.jpg` and a `qa/compliance.md` listing what the publisher must tick by hand (AI label,
voice consent, licences, caption). Publishing is manual.

## Long-form mode

A narrator explains one subject over a sequence of slowly moving still images, with subtitles, in 1920x1080. The unit is the
shot (a few sentences + one image prompt); the voice is synthesised shot by shot, so the picture follows the voice without any
speech recognition. Same human gates as the reels: the script is reviewed before anything is spent, and nothing is published.

    python -m reelforge long all "How noise-cancelling headphones work" --minutes 8   # script, then STOPS for review
    $EDITOR reels/<date>-<slug>/script.json
    python -m reelforge long estimate                                                 # what the paid steps will use
    python -m reelforge long continue                                                 # voice -> images -> render -> check -> package

Defaults run offline and free (stub LLM, voice and images). Images come from `files` (your pictures) or a provider you plug in
with `REELFORGE_IMAGES=package.module:Class`; no image backend ships with this repository, and captions are an SRT file, not
burnt in. Spending is capped per reel (`REELFORGE_LLM_BUDGET`, `REELFORGE_IMAGES_BUDGET`) and per day (GPU voice). Details,
limits and the timeline contract: [docs/long-form.md](docs/long-form.md).

## Secrets

Read when asked for, never at import. The CLI loads them once at start (`reelforge.secrets.load(".env")`). First source that
defines a variable wins:

1. the process environment
2. the repository `.env` (git-ignored)
3. `~/.config/reelforge/secrets.env` (mode 600), or the file named by `REELFORGE_SECRETS`

CRLF and BOM files are read correctly. A secret value is never printed, logged or written; errors redact it.

| Variable | Meaning |
|---|---|
| `REELFORGE_LLM` | `stub` (default, fixtures) / `api` (publishable) / `claude-code` (test only: reel flagged not publishable) |
| `REELFORGE_ANTHROPIC_API_KEY` | key for `api` mode |
| `REELFORGE_LLM_BUDGET` | LLM cap per reel in USD (default 5; `0` forbids spending; `off` removes the cap) |
| `REELFORGE_VOICE` | `stub` (default) / `gpu`; a GPU voice is never replaced or paid again unasked |
| `REELFORGE_GPU_PROVIDER` | serverless GPU provider (default: the bundled adapter, see [Providers](#providers)) |
| `REELFORGE_GPU_DAILY_CAP` | daily GPU cap in USD, all reels together (default 3) |
| `REELFORGE_LANGUAGE` | default reel language (`en` or `fr`) |
| `REELFORGE_IMAGES` | long-form images: `stub` (default) / `files` / `package.module:Class` |
| `REELFORGE_IMAGES_BUDGET` | long-form image cap per reel in USD (default 2; `0` forbids paid images) |

`.env.example` lists every name; the docstring of `reelforge/config.py` documents the tuning variables.

## GPU voice

The production voice is Qwen3-TTS (12Hz 1.7B Base, voice cloning) on a serverless GPU provider, one app `reelforge-voice`
(`workers/voice/app.py`) with two functions: `voice` and `voice_design`. Details: [docs/voice.md](docs/voice.md). The pipeline
only talks to a provider-neutral interface; see [Providers](#providers).

    python -m reelforge gpu deploy            # needs the provider's credentials and tooling; starts no GPU
    python -m reelforge design-voice          # invent the reference voice (no real person cloned)
    python -m reelforge voice --provider gpu
    python -m reelforge continue              # keeps the GPU voice of the reel
    python -m reelforge gpu status | balance | costs | stop

Without `--provider` or `REELFORGE_VOICE`, a reel voiced on the GPU keeps that voice while it matches the script, and the step
refuses otherwise: nothing is paid again unasked. The stub refuses to replace a GPU voice, even with `REELFORGE_VOICE=stub`,
unless the voice step is forced (`voice --provider stub --force`).

Measured numbers: see the table of the bundled adapter in [Providers](#providers).

### Providers

All GPU work goes through the `GPUProvider` interface (`reelforge/gpu/base.py`): submit a job, track it, cancel it, deploy and
remove the worker, read the balance, estimate a cost. The provider is chosen by `REELFORGE_GPU_PROVIDER` (default `runpod`);
an unknown name stops with the list of available providers.

| Provider | Adapter | Credentials |
|---|---|---|
| `runpod` (default) | `reelforge/gpu/providers/runpod.py` | `RUNPOD_API_KEY` (environment, `.env` or `~/.config/reelforge/secrets.env`); `pip install -e '.[deploy]'` for `gpu deploy` |

**RunPod adapter.** Serverless endpoints reached through the `flash` routes of `api.runpod.ai` (headers `X-Flash-App`,
`X-Flash-Environment`, `X-Flash-Endpoint`), standard library only; deployment with the SDK `rp flash deploy`; balance and status
through the GraphQL API; card prices in the adapter. The worker in `workers/voice/` is the code deployed there. Optional
settings: `REELFORGE_GPU_ENV` (environment name), `REELFORGE_GPU_APP_<FUNCTION>` (app of one function, for trials on a copy),
`RUNPOD_ENDPOINT_BASE_URL`.

Measured numbers (RunPod adapter, serverless, 2026-11-18):

| Measure | Value |
|---|---|
| Batch of 4 takes of 10 s in one pass (RTX 4090) | 20 s compute, against 67 s run sequentially |
| Cold start | 1.5 to 2.5 minutes, billed |
| Billing vs logged compute | about 1.9x (cold starts and idle time included) |
| Cards used | 16 GB cards first (0.58 USD/h), then 24 GB (up to 1.34 USD/h for a 4090) |
| Scale | 0 to 2 workers; nothing runs and nothing is billed at rest |

**Adding a provider.** Write a class with the methods of `GPUProvider` in `reelforge/gpu/providers/<name>.py` (the `call` and
`call_many` helpers, the cancel-on-failure and journal-once guarantees are documented in `base.py`; the RunPod adapter is the
reference), give it a `name`, a static `credentials_problem()` returning `None` or a fix-it message, a static
`estimate_cost(gpu, compute_s, queue_s=0.0)` and `plan_estimate` so the daily cap keeps working. The class is created as
`Class(journal=...)`, where `journal(function, result)` is to be called once for every job that ends (and its `submitted`
attribute, when it has one, for every job submitted), and as `Class()` by `gpu status | balance`. `call_many` must accept
`on_result` and call it for each successful result, even when the call then raises. Register it in
`reelforge/gpu/registry.py` (`register("<name>", "module:Class")` or an entry of the built-in table), then select it with
`REELFORGE_GPU_PROVIDER=<name>`. Test it with HTTP doubles, never a real account:
`reelforge/gpu/providers/runpod_fake.py` shows the pattern.

The client uses only the standard library, cancels jobs on timeout, polling failure, Ctrl-C or SIGTERM (a warning names a job
that could not be cancelled), retries transient errors, and bounds job size. Every finished job is logged to the reel's
`costs.jsonl` and to a machine-wide ledger (`~/.config/reelforge/gpu-spend.jsonl`) that carries the daily cap: a call is refused
before submission if its conservative estimate would pass `REELFORGE_GPU_DAILY_CAP`. That ledger also gets each job as soon as it
is submitted, so a job left behind by a killed process counts in the cap and is listed by `gpu costs`.

## Commands

`python -m reelforge <command> [reel]`; `reel` defaults to the latest. Every step is idempotent; `--force` redoes it.

| Command | What it does |
|---|---|
| `new <topic>` | create `reels/<date>-<slug>/brief.md` (never overwrites a brief) |
| `script` | write and validate `script.json` with the LLM |
| `voice` | `voice.wav`: synthesis, take checks, best of N, assembly, loudness (`--provider`, `--split`, `--takes`, `--rechoose`) |
| `align` | `words.json`: every script word with start and end (faster-whisper) |
| `mouth` | `mouth.json`: mouth shapes from text and audio energy |
| `timeline` | `timeline.json`: the contract read by the studio |
| `render` | `render.mp4` with Remotion (h264) |
| `check` | technical check, frozen frames, contact sheet, `qa/report.md` (`--review` adds a vision-model review) |
| `package` | `caption.txt`, `cover.jpg`, `qa/compliance.md` |
| `all <topic>` | `new` to `package`, STOPS after `script` unless `--approve-script` |
| `continue` | `voice` to `package` on a reviewed script |
| `status` | progress of a reel |
| `catalog` | list the scene catalog (`--export` regenerates it) |
| `design-voice` | invent the reference voice and keep the best candidate |
| `gpu deploy\|status\|balance\|stop\|costs` | manage the serverless voice app |

The render (port 4310) and the studio (`cd studio && npm run dev`, port 4311) listen on every network interface and ask for
no password. On a shared network or a server, block both ports with a firewall
([details](docs/architecture.md#studio)).

## Reel folder

    reels/<YYYY-MM-DD>-<slug>/
      brief.md  script.json  voice.wav  words.json  mouth.json  timeline.json
      render.mp4  qa/report.md  caption.txt  cover.jpg  costs.jsonl

`reels/` is git-ignored. `voice-reference/reference.wav` and `reference.txt` (plus `reference.source` describing an invented
voice) hold the reference voice; audio is never committed.

## Languages

`en` is the default. `fr` is fully supported: script rules, typography, mouth-shape rules and text normalisation exist per
language. Choose per reel with `--language`, or set `REELFORGE_LANGUAGE`.

## Known limitations

- French prosody of Qwen3-TTS has an audible foreign final-syllable stress. It is a property of the model, not something the
  pipeline can remove.
- Voice quality must be judged by ear. The automatic checks (duration, silences, word error rate, take scoring) catch broken
  takes, not a voice that sounds wrong.
- The first call after idle pays a cold start of 1.5 to 2.5 minutes.
- Mouth shapes come from approximate grapheme-to-sound rules, not a phoneme recogniser.

## Tests

    OMP_NUM_THREADS=2 python -m pytest -q -p no:cacheprovider --timeout=300
    (cd studio && npx tsc --noEmit)

No test touches the network. CI (`.github/workflows/ci.yml`) runs `ruff check`, the suite with `-m "not gpu and not network"`
and the studio typecheck.

## Layout

    reelforge/     Python package (CLI, steps, GPU provider interface and adapters, LLM client, text tools)
    reelforge/longform/  long-form mode (script, voice per shot, images, ffmpeg render, check, package)
    studio/        Remotion project (composition, scenes, mascot)
    workers/voice/ worker source deployed on the GPU provider
    voice-reference/  reference voice (audio git-ignored)
    docs/          timeline contract, architecture, voice
    tests/         offline test suite

## License

MIT, see [LICENSE](LICENSE).
