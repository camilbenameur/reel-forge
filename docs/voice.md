# Voice

The narration is made by Qwen3-TTS (Apache-2.0) running on a serverless GPU provider. The GPU only makes sound; every judgement
(seeds, take checks, word error rate, best of N, caching) stays in `reelforge/voice.py`.

## Voice providers

| Provider | Use | Notes |
|---|---|---|
| `gpu` | production | Qwen3-TTS 12Hz 1.7B Base cloning of the reference voice |
| `stub` | tests | deterministic beeps sized to the words; no reference voice, no network |

Select with `REELFORGE_VOICE` or `voice --provider`. The default is `stub`, except on a reel voiced on the GPU, or whose
GPU run started and then failed, even before its first take was written: without a provider that voice is kept while it
matches the script, and the step refuses otherwise, so nothing is paid again unasked. The stub never replaces a GPU voice,
even named by the option or by `REELFORGE_VOICE`, unless the step is forced (`voice --provider stub --force`,
`continue --provider stub --force-voice`).

## Reference voice

`voice-reference/reference.wav` (1 to 60 s, mono) and `reference.txt` (its exact transcript) travel with every request.
`reference.source` describes an invented voice (description, language, seed, date, model, SHA-256 of each candidate);
`reference.consent` exists only for a real person's voice and says who consented, when, and where the written consent is
kept. Without it the caption says "generated voice" and never claims a consent. Audio is never committed.

To use a real person's voice after an invented one, move `reference.source` away with the old excerpt: it is what makes the
caption say "AI-invented voice". A `reference.source` written by `design-voice` carries the hashes of its candidates and is
ignored once `reference.wav` is none of them; one without a hash is trusted.

Invent a voice (no person cloned):

    python -m reelforge gpu deploy
    python -m reelforge design-voice                       # default description and text
    python -m reelforge design-voice --seeds 11,23,37,41   # 1 to 8 seeds; one candidate per seed
    python -m reelforge design-voice --language fr         # language of the text
    python -m reelforge design-voice --force               # replace; old files go to previous/

Without `--text`, the text of `reference.txt` is read again, in the language noted in `reference.source` (`Language:`
line); with another `--language` the built-in text is read instead. A text whose language is not noted (`--text`, or a
`reference.source` written by hand or by an older version) is announced in `--language`, else in `REELFORGE_LANGUAGE`.
The built-in English text is known to be English.

Candidates are written to `voice-reference/candidates/`; the best-scoring one becomes the reference. Judge them by ear: to keep
another one, copy it over `voice-reference/reference.wav` (the text is the same).

## The GPU app

`workers/voice/app.py` defines the serverless app `reelforge-voice` (written for the bundled provider adapter, SDK 2, `@app.queue`):

- `voice`: cloning. Takes several texts and several takes of the same text in one request and generates them in passes of
  `batch` segments (`REELFORGE_VOICE_BATCH`; unset, the number of takes per text, so one by one by default; changing it
  does not redo takes already made, `voice --provider gpu --force` does). The token cap is
  proportional to the text length; a take that hits the cap without an end token is flagged `cap_reached` and refused by the
  pipeline. The response is capped at about 9 MB (audio of capped takes is dropped first).
- `voice_design`: invents a voice from a text description (Qwen3-TTS VoiceDesign), one candidate per seed, with the same token
  cap and response limit; `design-voice` never retains a candidate that hit the cap or lost its audio.
- Cards are named one by one (16 GB first, then 24 GB), never MIG slices, where the PyTorch allocator fails.
- Scaling: 0 to 2 workers, second worker only after a job waited 60 s (queue delay scaler), idle timeout 90 s.
- The model is staged with the provider SDK's model cache; the `sox` package has no Linux wheel and is replaced by an empty stub module.

Only the text and the reference excerpt are sent: no key, no personal data.

## Client

`reelforge/gpu/voice.py` sends jobs through the `GPUProvider` interface (see Providers in the README); the HTTP details live in
the adapter, using only the standard library. Every adapter cancels jobs on timeout, polling failure and interruption (Ctrl-C;
SIGTERM, which the CLI turns into one) and logs each job; the bundled one also retries transient errors, redacts secrets in
errors, and the client bounds job size (all segments counted). A job that could not be cancelled is logged as `CANCEL_FAILED`,
and a warning gives its id: stop it from the provider console.

Takes are written to the reel's `voice/raw/` when their job is collected: a run stopped or failed before they are recorded
finds them again instead of paying twice. Jobs are collected in the order they were sent, so a job that ends early is written
after those before it; a process killed outright in between (SIGKILL, out of memory, power cut) loses it. A completed step
removes the copies of the takes it used or recorded; a take that was never used stays for a later run, `--force` included: the
takes a stopped `--force` run has paid for are the ones used next. Delete `voice/raw/` to drop them.

## Strategy: takes and splitting

- `continuous` split (default for `gpu`): consecutive beats are grouped into blocks up to `REELFORGE_VOICE_BLOCK_MAX`
  characters (600), so the model keeps prosody across sentences. Beat boundaries inside a block are found on the transcription.
- `beat` split (default for `stub`): one request per beat, joined by short silences.
- A voice that is up to date keeps the split and the block size it was made with. It is redone when `--split` asks for the
  other split, when `REELFORGE_VOICE_SPLIT` is changed to the other split, or when `REELFORGE_VOICE_BLOCK_MAX` asks for
  another block size. A `REELFORGE_VOICE_SPLIT` that was already set when `--split` was used does not undo it. `--force`
  goes back to the split and block size of the options and variables, else those of the provider.
  On a reel voiced on the GPU, all of this needs the GPU to be asked for (`--provider gpu` or `REELFORGE_VOICE=gpu`). Without
  it, a voice that matches the script is kept as it is, with a warning when a variable asks for another split or block size,
  and `--split` or `--force` is refused.
- `--takes N` (or `REELFORGE_VOICE_TAKES`, 3 or 4 suggested on the GPU): N valid takes per block with different seeds; the best
  is kept (lowest word error rate, then highest score). `--rechoose` re-scores cached takes without any GPU call.
- Every take is checked: silence, duration against word count, silence in the middle, faster-whisper word error rate. A
  refused take is redone with another seed, up to 4 attempts. If all fail, the least bad take is kept so that it can be
  heard, its beats are listed in `rejected_beats` (`voice/takes.json`, `status`), and `continue` stops before `align`.
  Edit the text of these beats in `script.json` and run `continue --provider gpu`, or run `voice --provider gpu --takes N`
  to try other seeds, with N higher than in the last run (`takes_requested` in `voice/takes.json`): the same N or less does
  nothing. Some earlier seeds may be drawn, and paid, again; `--force` draws the same seeds again, and pays again. If the
  take sounds right all the same, run the next steps one by one: `align`, `mouth`, `timeline`, `render`, `check`, `package`.
- Takes are cached under provider, model, reference fingerprint, settings and text.

## Costs

Measured with the bundled adapter (details in the README, Providers):

- Batch of 4 takes of 10 s: 20 s compute in one pass, against 67 s sequentially, on an RTX 4090.
- Cold start: 1.5 to 2.5 minutes, billed until the worker is ready.
- Real bill is about 1.9x the logged compute (cold starts and idle time).
- Daily cap `REELFORGE_GPU_DAILY_CAP` (default 3 USD) across all reels; `gpu costs` shows spend, `gpu balance` the account.

## Known limitations

- French prosody has an audible foreign final-syllable stress.
- Voice quality must be judged by ear.
- Mispronounced words: write them as they should sound in the script's spoken text; the subtitles keep the spelling.
- The reference voice must be a voice you have the right to use; the caption disclosure follows the provenance files.

## Troubleshooting

| Symptom | Check |
|---|---|
| provider credentials missing | the error names the variable: put it in `.env` or `~/.config/reelforge/secrets.env` (mode 600) |
| reference excerpt missing | `python -m reelforge design-voice` |
| daily GPU cap reached | review `gpu costs`, then raise `REELFORGE_GPU_DAILY_CAP` |
| very slow first take | cold start, expected |
