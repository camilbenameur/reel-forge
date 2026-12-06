// Mascot animation: pure functions of the current frame and of the seed (no Math.random,
// no clock). Everything the rig needs to know at frame N comes out of computeState().
import { random, spring } from 'remotion';
import { isBigMove } from './body';
import type { AvatarTrack, Expression, MouthShape, Pose, Word } from '../core/types';

export interface FigureState {
  pose: Pose;
  prevPose: Pose | null;     // previous pose, the arms travel from it during the transition
  poseMix: number;           // 0 to 1 (overshoots slightly): progress of the joint interpolation prev -> current pose
  poseAge?: number;          // frames since the current pose run started moving (POSE_LEAD_FRAMES before its key)
  bounce: number;            // 1 at rest, dips towards 0 and back over ~14 frames on a pose change (eased, no step)
  expression: Expression;
  prevExpression?: Expression; // expression of the previous key (looks that blend faces read it with exprMix)
  exprMix?: number;          // 0 to 1: blend prevExpression -> expression over ~6 frames around the key
  mouthA: MouthShape;        // previous shape
  mouthB: MouthShape;        // current shape (anticipated by one frame)
  mouthMix: number;          // 0 to 1: A to B fade over 2 frames
  blink: number;             // 0 open to 1 closed
  gaze: { x: number; y: number };
  brow: number;              // 0 to 1: raised eyebrows (emphasis word)
  nod: number;               // 0 to 1 to 0: head nod (emphasis word)
  smile: number;             // 0 to 1: slight smile on emphasis words
  smirk: number;             // 0 to 1: smirk + raised eyebrows (point-self pose)
  wink: number;              // 0 to 1: right eyelid closed by a one-shot wink
  breathe: number;           // -1 → 1
  sway: number;              // degrees
  slide: number;             // 0 (out of frame, below) to 1 (in place)
  t: number;                 // seconds, for the continuous hand movements
  calm: number;              // 1 = idle arm drift at full amplitude, ramps to 0 over the last 10 frames of the composition
}

export const REST_STATE: FigureState = {
  pose: 'neutral',
  prevPose: null,
  poseMix: 1,
  bounce: 1,
  expression: 'neutral',
  mouthA: 'X',
  mouthB: 'X',
  mouthMix: 1,
  blink: 0,
  gaze: { x: 0, y: 0 },
  brow: 0,
  nod: 0,
  smile: 0,
  smirk: 0,
  wink: 0,
  breathe: 0,
  sway: 0,
  slide: 1,
  t: 0,
  calm: 1,
};

// Mouth lead over the sound, in frames. 0: no lead anywhere (mouth.json follows the sound and the studio adds nothing);
// 1 would put the mouth one frame (33 ms) ahead of the sound. Changing it here is the only place to do it.
export const MOUTH_LEAD_FRAMES = 0;

// Pose transitions: the arms start moving this many frames before the pose key (anticipation) and follow this spring.
export const POSE_LEAD_FRAMES = 3;
const POSE_SPRING = { damping: 16, stiffness: 190, mass: 0.7 } as const;
// Leaving a pose where a hand covers the face: slower and overdamped (no overshoot), the arm retracts in body.tsx.
const EXIT_FRONT_SPRING = { damping: 11, stiffness: 40, mass: 0.7 } as const; // critically damped, ~16-20 frames
const BIG_MOVE_SPRING = { damping: 16.7, stiffness: 100, mass: 0.7 } as const;  // critically damped, ~10 frames
const FRONT_POSES: ReadonlySet<Pose> = new Set<Pose>(['facepalm', 'thinking']);
export const CALM_FRAMES = 10;
const WINK_AFTER_POSE = 8;
const WINK_PROFILE = [0.5, 1, 1, 1, 1, 1, 1, 0.7, 0.3];

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

// ---- Blinks: 5 frames, sometimes doubled, every 2 to 6 s ----------------------------------
const BLINK_PROFILE = [0.4, 1, 1, 0.55, 0.15];
const MAX_FRAMES = 12000; // 400 s at 30 fps, far above 55 s
const blinkCache = new Map<number, number[]>();

const blinkStarts = (seed: number): number[] => {
  const cached = blinkCache.get(seed);
  if (cached) return cached;
  const starts: number[] = [];
  let f = 36 + Math.floor(random(`blink-first-${seed}`) * 50);
  for (let i = 0; f < MAX_FRAMES; i++) {
    starts.push(f);
    if (random(`blink-double-${seed}-${i}`) < 0.22) starts.push(f + 9);
    f += 60 + Math.floor(random(`blink-gap-${seed}-${i}`) * 121); // 2 to 6 s
  }
  blinkCache.set(seed, starts);
  return starts;
};

// Last index i such that arr[i] <= value, or -1.
const lastLE = (arr: number[], value: number): number => {
  let lo = 0;
  let hi = arr.length - 1;
  let res = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] <= value) {
      res = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return res;
};

export const blinkAmount = (frame: number, seed: number): number => {
  const starts = blinkStarts(seed);
  const i = lastLE(starts, frame);
  if (i < 0) return 0;
  const k = frame - starts[i];
  return k < BLINK_PROFILE.length ? BLINK_PROFILE[k] : 0;
};

// ---- Gaze saccades: a new target every 0.6 to 2.2 s ------------------------------
interface GazeKey {
  f: number;
  x: number;
  y: number;
}
const gazeCache = new Map<number, GazeKey[]>();

const gazeKeys = (seed: number): GazeKey[] => {
  const cached = gazeCache.get(seed);
  if (cached) return cached;
  const keys: GazeKey[] = [{ f: 0, x: -1.5, y: 0 }];
  let f = 0;
  for (let i = 0; f < MAX_FRAMES; i++) {
    f += 18 + Math.floor(random(`gaze-gap-${seed}-${i}`) * 49);
    // slight bias to the left: the scene is to the left of the mascot
    keys.push({
      f,
      x: (random(`gaze-x-${seed}-${i}`) - 0.5) * 8 - 1.5,
      y: (random(`gaze-y-${seed}-${i}`) - 0.5) * 4,
    });
  }
  gazeCache.set(seed, keys);
  return keys;
};

export const gazeAt = (frame: number, seed: number) => {
  const keys = gazeKeys(seed);
  const i = lastLE(keys.map((k) => k.f), frame);
  const cur = keys[Math.max(0, i)];
  const prev = keys[Math.max(0, i - 1)];
  const p = clamp01((frame - cur.f + 1) / 3); // fast saccade, 2-3 frames
  return { x: prev.x + (cur.x - prev.x) * p, y: prev.y + (cur.y - prev.y) * p };
};

// ---- Keywords: raised eyebrows and small nod ------------------------------------------------
export const emphasisAt = (words: Word[], t: number) => {
  let brow = 0;
  let nod = 0;
  let smile = 0;
  for (const w of words) {
    if (!w.emphasis) continue;
    if (t < w.start - 0.15 || t > w.end + 0.4) continue;
    const up = clamp01((t - (w.start - 0.1)) / 0.1);
    const down = clamp01((w.end + 0.3 - t) / 0.2);
    brow = Math.max(brow, Math.min(up, down));
    smile = Math.max(smile, Math.min(up, down)); // the smile follows the same envelope as the eyebrows
    const u = (t - w.start) / 0.32;
    if (u >= 0 && u <= 1) nod = Math.max(nod, Math.sin(Math.PI * u));
  }
  return { brow, nod, smile };
};

// ---- Full state at frame `frame` ---------------------------------------------------------------
export const computeState = (
  track: AvatarTrack,
  words: Word[],
  frame: number,
  fps: number,
  // bigMove: which pose changes take the slower spring; a look with its own arms passes its own test (LookDef.isBigMove)
  opts: { still?: boolean; durationInFrames?: number; bigMove?: (from: Pose, to: Pose) => boolean } = {},
): FigureState => {
  const seed = track.seed ?? 0;
  const t = frame / fps;

  // current pose: last key whose time has been reached. The arm move starts POSE_LEAD_FRAMES before the key so the
  // gesture lands on the word instead of trailing it.
  const poses = track.poses;
  let idx = -1;
  for (let i = 0; i < poses.length; i++) {
    if (Math.round(poses[i].t * fps) - POSE_LEAD_FRAMES <= frame) idx = i;
    else break;
  }
  // Expression-only keys (same pose as the previous key) do not restart the arm move or the head dip: walk back to the
  // first key of the run of identical poses.
  let run = idx;
  while (run > 0 && poses[run].pose === poses[run - 1].pose) run--;
  const first = run <= 0; // no key or first key: no transition
  const cur = poses[Math.max(0, idx)] ?? { t: 0, pose: 'neutral' as Pose, expression: 'neutral' as Expression };
  const prev = !first ? poses[run - 1] : null;
  const keyFrame = Math.round(poses[Math.max(0, run)].t * fps) - POSE_LEAD_FRAMES;
  const age = Math.max(0, frame - keyFrame);
  // Joint interpolation driven by a spring: ~7 frames to arrive, ~4 % overshoot, settled at ~14 frames.
  const rawMix = first ? 1 : spring({ frame: age, fps, config: !prev ? POSE_SPRING : FRONT_POSES.has(prev.pose) ? EXIT_FRONT_SPRING : (opts.bigMove ?? isBigMove)(prev.pose, cur.pose) ? BIG_MOVE_SPRING : POSE_SPRING });
  // arms-open reaches the edge of the frame: no overshoot into or out of it
  const poseMix = cur.pose === 'arms-open' || prev?.pose === 'arms-open' ? Math.min(1, rawMix) : rawMix;
  // Head dip on a pose change: eased 0 -> 1 -> 0 over 14 frames (no step on the first frame). bounce = 1 - dip.
  const dipU = first ? 1 : clamp01(age / 14);
  const bounce = 1 - Math.sin(Math.PI * dipU) * (1 - 0.25 * dipU);

  // mouth: key in force at the frame + MOUTH_LEAD_FRAMES. mouth.json follows the sound with no lead (LEAD_FRAMES = 0 in
  // reelforge/mouth.py) and MOUTH_LEAD_FRAMES is 0 too: there is no lead at all; if one is wanted it is applied only here.
  const look = frame + MOUTH_LEAD_FRAMES;
  const mouth = track.mouth;
  let mi = -1;
  for (let lo = 0, hi = mouth.length - 1; lo <= hi; ) {
    const mid = (lo + hi) >> 1;
    if (Math.round(mouth[mid].t * fps) <= look) {
      mi = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  const mouthB: MouthShape = mi >= 0 ? mouth[mi].shape : 'X';
  const mouthA: MouthShape = mi > 0 ? mouth[mi - 1].shape : mouthB;
  const mAge = mi >= 0 ? look - Math.round(mouth[mi].t * fps) : 9;
  // lips close at once on m/b/p (A): with the 2-frame blend a 2-frame closure was fully shut for one frame only
  const mouthMix = mouthB === 'A' ? 1 : clamp01((mAge + 1) / 2);

  if (opts.still) {
    return { ...REST_STATE, pose: cur.pose, prevPose: null, expression: cur.expression, mouthA, mouthB, mouthMix, t,
      wink: cur.expression === 'wink' ? 1 : 0 };
  }

  // 'wink' is a one-shot: the eye closes for a few frames on the key, then the face holds a smile (a wink held for
  // seconds read as a lazy eye). The key's own time is used, not the pose lead.
  // When the wink key also changes the pose, the wink waits for the arm to land (WINK_AFTER_POSE frames) instead of
  // competing with the gesture.
  const winkDelay = cur.expression === 'wink' && !first && run === idx ? WINK_AFTER_POSE : 0;
  const exprAge = frame - Math.round(cur.t * fps) - winkDelay;
  const isWink = cur.expression === 'wink';
  const wink = isWink ? WINK_PROFILE[exprAge] ?? 0 : 0;
  const expression: Expression = isWink && exprAge >= WINK_PROFILE.length ? 'smile' : cur.expression;
  const prevKey = idx > 0 ? poses[idx - 1] : null;
  const prevExpression: Expression = prevKey ? (prevKey.expression === 'wink' ? 'smile' : prevKey.expression) : expression;
  const exprMix = prevKey ? clamp01((frame - Math.round(cur.t * fps) + 3) / 6) : 1;

  const emph = emphasisAt(words, t);
  const ph1 = random(`breath-${seed}`) * Math.PI * 2;
  const ph2 = random(`sway-${seed}`) * Math.PI * 2;

  return {
    pose: cur.pose,
    prevPose: prev ? prev.pose : null,
    poseMix,
    poseAge: age,
    bounce,
    expression,
    prevExpression,
    exprMix,
    mouthA,
    mouthB,
    mouthMix,
    wink,
    blink: blinkAmount(frame, seed),
    gaze: gazeAt(frame, seed),
    brow: emph.brow,
    nod: emph.nod,
    smile: emph.smile,
    smirk: (cur.pose === 'point-self' ? clamp01(poseMix) : 0) + (prev && prev.pose === 'point-self' ? 1 - clamp01(poseMix) : 0),
    breathe: Math.sin((2 * Math.PI * t) / 3.5 + ph1),
    sway: Math.sin((2 * Math.PI * t) / 6.4 + ph2),
    // fully in place from frame 0 (the thumbnail) : no slide-in
    slide: 1,
    t,
    calm: opts.durationInFrames ? clamp01((opts.durationInFrames - 1 - frame) / CALM_FRAMES) : 1,
  };
};
