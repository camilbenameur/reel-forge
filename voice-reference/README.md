# Reference voice

The GPU voice clones the voice found here. Audio is never committed (`.gitignore`); this folder is empty on a fresh clone.

Files, all written next to each other:

- `reference.wav`: the excerpt (1 to 60 s, mono).
- `reference.txt`: the exact transcript of the excerpt.
- `reference.source`: provenance of an INVENTED voice (description, language, seed, date, model, SHA-256 of
  every candidate). Written by
  `design-voice`; ignored once `reference.wav` is none of its candidates. A note without the SHA-256 cannot detect the
  replacement: add the line `SHA-256: <hash>` (first column of `sha256sum reference.wav`) while the invented excerpt is still
  in place, or delete the note when you replace it. Next to a `reference.consent`, such a note claims nothing. So does a
  note whose `SHA-256` line holds no whole 64-character hash.
- `reference.consent`: only for a real person's voice: a short note saying who consented, when, and where the written consent
  is kept. Without it the caption says "generated voice" and never claims a consent.

To use a real person's voice after an invented one, move `reference.source` away with the old excerpt: it is what makes the
caption say "AI-invented voice". A `reference.source` written by `design-voice` carries the hashes of its candidates and is
ignored once `reference.wav` is none of them; one without a hash is trusted.

Get a reference with no person cloned:

    python -m reelforge design-voice                 # needs the GPU provider credentials and a deployed app (python -m reelforge gpu deploy)
    python -m reelforge design-voice --force         # replace the reference (the old files go to previous/)

`voice --provider gpu` fails with a clear message while `reference.wav` and `reference.txt` are missing.
The `stub` voice provider needs none of this.
