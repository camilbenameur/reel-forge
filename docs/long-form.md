# Long-form mode

A second output format next to the vertical reel: a 2 to 30 minute landscape video (1920x1080, 30 fps by default) in which a
narrator explains one subject over a sequence of slowly moving still images, with subtitles. It reuses the reel folder, the
fingerprints, the LLM client, the voice providers and the cost ledgers of the short mode; the renderer is ffmpeg, not Remotion.

## Run it

    python -m reelforge long all "How noise-cancelling headphones work" --minutes 8    # new -> script, then STOPS
    $EDITOR reels/<date>-<slug>/script.json                                              # human gate 1
    python -m reelforge long estimate                                                    # what the paid steps will use
    python -m reelforge long continue                                                    # voice -> images -> timeline -> render -> check -> package
    python -m reelforge long status

With the defaults (`REELFORGE_LLM=stub`, `REELFORGE_VOICE=stub`, `REELFORGE_IMAGES=stub`) everything runs offline and free on a
fixture script, placeholder pictures and beeps: that is the way to try it. Each step also runs alone (`long voice`,
`long images`, `long timeline`, `long render`, `long check`, `long package`) and is idempotent (`--force` redoes it).
`--size 640x360` makes a small preview; `--language fr` writes in French.

Asked again for the same reel (same day, same slug), `long all` keeps its length and language unless `--minutes` or `--language`
says otherwise. Another length or language rewrites `script.json`, your edits included.

## Pipeline

| Step | Reads | Writes |
|---|---|---|
| `new` | topic, minutes | `brief.md` (add facts and sources here), `state.json` (`mode: long-form`) |
| `script` | brief | `script.json`: sections of shots (narration + image prompt), sources, title, description, tags |
| `voice` | script | `voice/shots/*.wav` (one checked take per shot, cached), `voice.wav`, `voice/takes.json` |
| `images` | script | `images/*.png` (named by content key; `shot-NNN.png` for `files`), `images/manifest.json` |
| `timeline` | script, takes, manifest | `timeline.json` ([contract](timeline-contract.md#long-form-timeline)) |
| `render` | timeline, voice | `render.mp4`, `subtitles.srt`, cached `segments/` |
| `check` | render, timeline | `qa/report.md`, `qa/contact-sheet.jpg` |
| `package` | script, timeline | `metadata.json` (title, description with chapters and sources, tags), `thumbnail.jpg`, `qa/compliance.md` |

The shot is the unit. Because the voice is synthesised shot by shot, the duration of every shot is measured and the picture
follows the voice exactly, without speech recognition. The first shot of a section starts the section; a section becomes a
chapter in the description.

## Gates and spending

- `all` stops after `script`. `continue` replays every script rule (schema, speakable narration, sources, duration against the
  target) before anything is spent, because the script may have been edited by hand.
- LLM: `REELFORGE_LLM_BUDGET` per reel, as in the short mode.
- Voice: without `--voice-provider` or `REELFORGE_VOICE`, a GPU voice is kept while it matches the script and `continue` refuses
  otherwise; the stub replaces it only with `--force-voice`. GPU voice is capped by `REELFORGE_GPU_DAILY_CAP`; takes are cached
  by text, so only changed shots are paid again.
  A take refused by the checks stops `continue` before images, so you can fix the narration of that shot.
- Images: a provider declares a cost per image; `images` refuses to start when what is missing would take the reel over
  `REELFORGE_IMAGES_BUDGET` (default 2 USD, `0` forbids any paid image). Only changed prompts are regenerated.
- `check` errors (wrong size, wrong duration, no audio) stop `continue` before `package`. A person watches `render.mp4` with
  sound and ticks `qa/compliance.md`. Nothing is ever published.

## Image providers

`REELFORGE_IMAGES` or `--image-provider`:

- `stub`: deterministic placeholder gradients (free). For pacing and tests.
- `files`: pictures you supply in `<reel>/images-in/shot-001.png` (also `.jpg`, `.webp`), scaled and cropped to the video size.
- `package.module:Class`: your own backend. The class is created with the reel, `Class(reel)`, and implements
  `name`, `cost_usd` (per image), `fingerprint()` and `generate(prompt, out_png, *, width, height, seed)` (see
  `reelforge/longform/images.py`). The environment variable names a module that is imported and run: set it only to code you trust.

With neither, the default is `stub`, but it never replaces pictures made by another provider. Those of `files` are read again
from `images-in/` (free). Those of your own backend are kept while they still match the script, and the step refuses otherwise.
Name `stub` to replace them. The voice has its own rule (above).

## Limits

- No image generation backend ships with the repository: use `files` or write a provider. The GPU functions of this repository
  serve the voice only.
- Captions are subtitle cues timed in proportion to characters inside each shot (`subtitles.srt`, not burnt in); there is no
  word-level alignment in this mode.
- One narrator voice, still images with a push-in or pull-out; no music, no transitions other than hard cuts, no b-roll video.
- Rendering is CPU ffmpeg, about real time on a small machine for 1080p; use `--size` for previews.
- The script writer is only as factual as the brief: put the facts and sources there, and check claims before publishing.
