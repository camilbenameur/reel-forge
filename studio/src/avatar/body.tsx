// Bust: torso (t-shirt + open overshirt), neck, and arms per pose (sleeves + hands).
import React from 'react';
import type { Pose } from '../core/types';
import { Hand, type HandType } from './hands';
import type { AvatarStyle } from './style';

type P = [number, number];

interface HandDef {
  type: HandType;
  rot: number;
  flip?: boolean;
  over?: boolean; // drawn over the sleeve (the hand covers its own sleeve)
  spread?: number;
  len?: number;
  size?: number; // overall hand scale (1 = normal)
}

interface ArmDef {
  s: P; // shoulder
  e: P; // elbow
  w: P; // wrist
  hand?: HandDef;
}

// A hand to draw: shape, opacity and scale (0 = not there yet, drawn under the sleeve so it grows out of the cuff).
interface HandInst {
  h: HandDef;
  o: number;
  sc: number;
}
export interface BlendedArm {
  s: P;
  e: P;
  w: P;
  hands: HandInst[];
}

interface PoseDef {
  L: ArmDef; // left arm on screen
  R: ArmDef; // right arm on screen
  front?: boolean; // drawn in front of the head (hand on the face)
  frontSide?: 'L' | 'R' | 'both';
}

// The arm table below is written in the coordinates of the former wide torso (shoulders at x 108 / 492, y 520).
// The slim torso puts the shoulders SHOULDER_IN px further in and SHOULDER_DOWN px lower: slimArm() shifts each arm
// as a whole, so the arm lengths and angles of every pose are kept.
const SHOULDER_IN = 38;
const SHOULDER_DOWN = 10;
const SL: P = [108, 520];
const SR: P = [492, 520];

const IDLE_L: ArmDef = { s: SL, e: [66, 632], w: [92, 730] };
const IDLE_R: ArmDef = { s: SR, e: [536, 632], w: [510, 730] };

const RAW_POSES: Record<Pose, PoseDef> = {
  // relaxed rest: arms hang slightly forward, hands loose at hip height with the fingers down (not clasped on the chest)
  neutral: {
    L: { s: SL, e: [38, 604], w: [84, 652], hand: { type: 'open', rot: 162, spread: 0.3, len: 0.85, size: 0.95 } },
    R: { s: SR, e: [562, 604], w: [516, 652], hand: { type: 'open', rot: -162, spread: 0.3, len: 0.85, size: 0.95, flip: true } },
  },
  'point-up': {
    L: { s: SL, e: [14, 650], w: [64, 478], hand: { type: 'point', rot: 7 } },
    R: IDLE_R,
  },
  // the index finger aims up and to the left, at the scene card above the mascot (rot 0 = finger straight up, negative =
  // counter-clockwise): elbow out to the side, wrist clearly above it, finger about 40 degrees left of vertical.
  'point-scene': {
    L: { s: SL, e: [12, 596], w: [-26, 478], hand: { type: 'point', rot: -40, size: 1.1 } },
    R: IDLE_R,
  },
  wave: {
    L: { s: SL, e: [-2, 640], w: [48, 440], hand: { type: 'open', rot: 6 } },
    R: IDLE_R,
  },
  // a big thumb held forward and away from the body (elbow out, forearm up, fist well in front of the shoulder)
  'thumbs-up': {
    L: { s: SL, e: [-14, 620], w: [22, 470], hand: { type: 'thumb', rot: -6, size: 1.15 } },
    R: IDLE_R,
  },
  thinking: {
    L: IDLE_L,
    R: { s: SR, e: [540, 620], w: [388, 400], hand: { type: 'fist', rot: -34, flip: true } },
    front: true,
    frontSide: 'R',
  },
  facepalm: {
    // palm flat on the forehead / temple (fingers up and slightly inward), the mouth stays visible
    L: { s: SL, e: [24, 414], w: [176, 252], hand: { type: 'open', rot: 14, spread: 0.4, len: 0.9, size: 0.95 } },
    R: IDLE_R,
    front: true,
    frontSide: 'L',
  },
  // open, welcoming "let me explain": elbows low and out, forearms out and slightly up, palms up/forward at chest-to-waist height
  'arms-open': {
    L: { s: SL, e: [60, 664], w: [48, 626], hand: { type: 'open', rot: -60, spread: 1, size: 1.1 } },
    R: { s: SR, e: [540, 664], w: [552, 626], hand: { type: 'open', rot: 60, spread: 1, flip: true, size: 1.1 } },
  },
  // victory: both fists high above the shoulders, kept inside the frame
  celebrate: {
    L: { s: SL, e: [38, 530], w: [62, 350], hand: { type: 'fist', rot: 10, size: 1.2 } },
    R: { s: SR, e: [562, 530], w: [538, 350], hand: { type: 'fist', rot: -10, flip: true, size: 1.2 } },
  },
  // Name kept for the timeline contract. It used to point down; it now aims at the CTA card / comment box ABOVE the
  // mascot: a steeper, higher index than 'point-scene' (about 18 degrees left of vertical), elbow closer to the body.
  'point-down': {
    L: { s: SL, e: [-4, 610], w: [-24, 440], hand: { type: 'point', rot: -16, size: 1.1 } },
    R: IDLE_R,
  },
  // the index finger of the mascot's right hand (on the left of the screen, heart side) aims at the middle of the chest
  'point-self': {
    L: IDLE_L,
    R: { s: SR, e: [560, 612], w: [462, 520], hand: { type: 'point', rot: -70 } },
  },
};

const slimArm = (arm: ArmDef, side: 'L' | 'R'): ArmDef => {
  const dx = side === 'L' ? SHOULDER_IN : -SHOULDER_IN;
  const mv = (p: P): P => [p[0] + dx, p[1] + SHOULDER_DOWN];
  return { ...arm, s: mv(arm.s), e: mv(arm.e), w: mv(arm.w) };
};

export const POSES: Record<Pose, PoseDef> = Object.fromEntries(
  (Object.entries(RAW_POSES) as [Pose, PoseDef][]).map(([k, d]) => [k, { ...d, L: slimArm(d.L, 'L'), R: slimArm(d.R, 'R') }]),
) as Record<Pose, PoseDef>;

// ---- pose transitions: joint interpolation (no cross-fade of two arm sets) ----------------------------------
const angleOf = (a: P, b: P) => Math.atan2(b[1] - a[1], b[0] - a[0]);
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const lerpAngle = (a: number, b: number, k: number) => {
  let d = b - a;
  while (d > Math.PI) d -= 2 * Math.PI;
  while (d < -Math.PI) d += 2 * Math.PI;
  return a + d * k;
};
const lerpDeg = (a: number, b: number, k: number) => (lerpAngle((a * Math.PI) / 180, (b * Math.PI) / 180, k) * 180) / Math.PI;

const smooth = (x: number) => {
  const c = Math.min(1, Math.max(0, x));
  return c * c * (3 - 2 * c);
};
const rotAround = (p: P, c: P, ang: number): P => {
  const co = Math.cos(ang);
  const si = Math.sin(ang);
  const dx = p[0] - c[0];
  const dy = p[1] - c[1];
  return [c[0] + dx * co - dy * si, c[1] + dx * si + dy * co];
};

// Arm between two poses at progress k (0 = a, 1 = b; slightly above 1 during the overshoot). The shoulder stays put,
// the upper arm and the forearm rotate (shortest way): the hand travels on an arc, like a real arm. Limb lengths go to
// the destination ones within the first 30 % of the move (no length lerp over the whole move). The hand is continuous:
// a hand that has no counterpart grows out of the cuff (scale 0 -> 1 over k = 0.25..0.75) and two hand shapes crossfade
// over k = 0.35..0.65.
export interface BlendOpts {
  hold?: boolean;              // hand keeps its shape (and its angle relative to the forearm) until the swap window
  swap?: [number, number];     // window of k in which the hand shape of b replaces the one of a
}
const normRad = (d: number) => {
  while (d > Math.PI) d -= 2 * Math.PI;
  while (d < -Math.PI) d += 2 * Math.PI;
  return d;
};
const normDeg = (d: number) => (normRad((d * Math.PI) / 180) * 180) / Math.PI;

export const blendArm = (a: ArmDef, b: ArmDef, k: number, opt?: BlendOpts): BlendedArm => {
  if (k === 1) return { s: b.s, e: b.e, w: b.w, hands: b.hand ? [{ h: b.hand, o: 1, sc: 1 }] : [] };
  const kl = smooth(k / 0.3);
  const len = (p: ArmDef, i: 'e' | 'w') => (i === 'e' ? Math.hypot(p.e[0] - p.s[0], p.e[1] - p.s[1]) : Math.hypot(p.w[0] - p.e[0], p.w[1] - p.e[1]));
  const lu = lerp(len(a, 'e'), len(b, 'e'), kl);
  const lf = lerp(len(a, 'w'), len(b, 'w'), kl);
  // the upper arm turns about the shoulder (shortest way) and the elbow BEND is interpolated, not the absolute forearm
  // angle: the forearm folds with the arm instead of sweeping through the torso on its own
  const ua = angleOf(a.s, a.e);
  const ub = angleOf(b.s, b.e);
  const au = lerpAngle(ua, ub, k);
  const bendA = normRad(angleOf(a.e, a.w) - ua);
  const bendB = bendA + normRad(normRad(angleOf(b.e, b.w) - ub) - bendA);
  const af = au + lerp(bendA, bendB, k);
  const s1: P = [lerp(a.s[0], b.s[0], k), lerp(a.s[1], b.s[1], k)];
  let e: P = [s1[0] + Math.cos(au) * lu, s1[1] + Math.sin(au) * lu];
  // keep the elbow near the span of its two poses: the angle interpolation can swing it far outside the body
  const M = 24;
  const ex: P = [
    Math.min(Math.max(e[0], Math.min(a.e[0], b.e[0]) - M), Math.max(a.e[0], b.e[0]) + M),
    Math.min(Math.max(e[1], Math.min(a.e[1], b.e[1]) - M), Math.max(a.e[1], b.e[1]) + M),
  ];
  e = ex;
  const w: P = [e[0] + Math.cos(af) * lf, e[1] + Math.sin(af) * lf];

  const ha = a.hand;
  const hb = b.hand;
  const hands: HandInst[] = [];
  if (opt?.hold && ha) {
    // hand kept at (almost) full size all along: shape swap only inside the swap window, angle relative to the forearm
    const relA = ha.rot - rotOf(a.e, a.w);
    const relB = hb ? relA + normDeg(hb.rot - rotOf(b.e, b.w) - relA) : relA;
    const [w0, w1] = opt.swap ?? [2, 3];
    const sw = smooth((k - w0) / (w1 - w0));
    const base = hb && sw >= 0.5 ? hb : ha;
    const rot = rotOf(e, w) + lerp(relA, relB, sw);
    const sc = hb ? 1 - 0.15 * Math.sin(Math.PI * sw) : 1 - smooth((k - 0.7) / 0.3);
    if (sc > 0.01) hands.push({ h: { ...base, rot, spread: lerp(ha.spread ?? 1, hb?.spread ?? ha.spread ?? 1, sw), len: lerp(ha.len ?? 1, hb?.len ?? ha.len ?? 1, sw), size: lerp(ha.size ?? 1, hb?.size ?? ha.size ?? 1, sw) }, o: 1, sc });
  } else if (ha && hb) {
    // sequential swap, never two half-transparent hands: the old hand shrinks to 0.6, the new one grows from 0.6
    const c = smooth((k - 0.3) / 0.4);
    const rot = lerpDeg(ha.rot, hb.rot, k);
    const sp = lerp(ha.spread ?? 1, hb.spread ?? 1, k);
    const ln = lerp(ha.len ?? 1, hb.len ?? 1, k);
    const size = lerp(ha.size ?? 1, hb.size ?? 1, k);
    const first = c < 0.5;
    const base = first ? ha : hb;
    const sc = first ? lerp(1, 0.85, c * 2) : lerp(0.85, 1, (c - 0.5) * 2);
    hands.push({ h: { ...base, rot, spread: sp, len: ln, size, over: base.over }, o: 1, sc });
  } else if (ha || hb) {
    const g = smooth((k - 0.25) / 0.5); // 0 -> 1
    const h = (hb ?? ha) as HandDef;
    const sc = hb ? g : 1 - g;
    // the missing side of the rotation is the forearm direction (a relaxed hand hanging along the forearm)
    const idleRot = rotOf(e, w);
    const rot = hb ? lerpDeg(idleRot, h.rot, k) : lerpDeg(h.rot, idleRot, k);
    if (sc > 0.01) hands.push({ h: { ...h, rot, over: false }, o: 1, sc });
  }
  return { s: s1, e, w, hands };
};

const rotOf = (a: P, b: P) => (Math.atan2(b[0] - a[0], -(b[1] - a[1])) * 180) / Math.PI;

const unit = (a: P, b: P): P => {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const l = Math.hypot(dx, dy) || 1;
  return [dx / l, dy / l];
};
// quadrilateral of a sleeve between a and b, of width wa at a and wb at b
const sleeveQuad = (a: P, b: P, wa: number, wb: number): string => {
  const [ux, uy] = unit(a, b);
  const nx = -uy;
  const ny = ux;
  const f = (n: number) => n.toFixed(1);
  return (
    `M ${f(a[0] + nx * wa / 2)},${f(a[1] + ny * wa / 2)} L ${f(b[0] + nx * wb / 2)},${f(b[1] + ny * wb / 2)} ` +
    `L ${f(b[0] - nx * wb / 2)},${f(b[1] - ny * wb / 2)} L ${f(a[0] - nx * wa / 2)},${f(a[1] - ny * wa / 2)} Z`
  );
};

const HAND_SCALE = 1.0;

// Sleeve: rounded shoulder, arm tapering to the cuff, concentric folds at the elbow, folds at the wrist.
const Arm: React.FC<{ arm: BlendedArm; s: AvatarStyle; wave?: number }> = ({ arm, s, wave = 0 }) => {
  const WS = 46; // width at the shoulder
  const WE = 36; // at the elbow
  const WW = 30; // at the wrist
  const f = (n: number) => n.toFixed(1);
  const u1 = unit(arm.e, arm.s); // from the elbow to the shoulder
  const u2 = unit(arm.e, arm.w); // from the elbow to the wrist
  const fd = unit(arm.e, arm.w); // direction of the forearm
  const cb: P = [arm.w[0] - fd[0] * 17, arm.w[1] - fd[1] * 17];
  const upper = sleeveQuad(arm.s, arm.e, WS, WE);
  const fore = sleeveQuad(arm.e, arm.w, WE, WW + 2);
  const cuff = sleeveQuad(cb, arm.w, WW + 3, WW + 1);
  // concentric folds on the inner side of the elbow
  const cross = u1[0] * u2[1] - u1[1] * u2[0];
  const ang1 = Math.atan2(u1[1], u1[0]);
  const ang2 = Math.atan2(u2[1], u2[0]);
  let d = ang2 - ang1;
  while (d > Math.PI) d -= 2 * Math.PI;
  while (d < -Math.PI) d += 2 * Math.PI;
  const bendMag = Math.abs(d); // 0 = straight arm, pi = folded
  const folds = [9, 14, 19].map((r, i) => {
    const a0 = ang1 + d * (0.2 + 0.03 * i);
    const a1 = ang1 + d * (0.8 - 0.03 * i);
    const p0 = `${f(arm.e[0] + Math.cos(a0) * r)},${f(arm.e[1] + Math.sin(a0) * r)}`;
    const p1 = `${f(arm.e[0] + Math.cos(a1) * r)},${f(arm.e[1] + Math.sin(a1) * r)}`;
    return <path key={i} d={`M ${p0} A ${r} ${r} 0 0 ${d > 0 ? 1 : 0} ${p1}`} stroke={s.overshirtShade} strokeWidth={3} opacity={0.5 + Math.min(0.4, bendMag * 0.25)} />;
  });
  // folds at the wrist, perpendicular to the forearm
  const wrist = [0.22, 0.36].map((k, i) => {
    const c: P = [cb[0] - fd[0] * (14 * (i + 1)), cb[1] - fd[1] * (14 * (i + 1))];
    const nx = -fd[1];
    const ny = fd[0];
    const w = 14 - i * 3;
    return (
      <path
        key={k}
        d={`M ${f(c[0] - nx * w)},${f(c[1] - ny * w)} Q ${f(c[0] + fd[0] * 5)},${f(c[1] + fd[1] * 5)} ${f(c[0] + nx * w)},${f(c[1] + ny * w)}`}
        stroke={s.overshirtShade}
        strokeWidth={2.6}
        opacity={0.7}
      />
    );
  });
  // shoulder seam: arc that separates the shoulder from the arm
  const su = unit(arm.s, arm.e);
  const sn: P = [-su[1], su[0]];
  const seamC: P = [arm.s[0] + su[0] * 24, arm.s[1] + su[1] * 24];
  const handNode = (over: boolean) =>
    arm.hands
      .filter((i) => !!i.h.over === over)
      .map((i, n) => (
        <g
          key={n}
          opacity={i.o}
          transform={`translate(${arm.w[0]} ${arm.w[1]}) rotate(${i.h.rot + wave}) scale(${(i.h.flip ? -HAND_SCALE : HAND_SCALE) * i.sc * (i.h.size ?? 1)} ${HAND_SCALE * i.sc * (i.h.size ?? 1)})`}
        >
          <Hand type={i.h.type} s={s} spread={i.h.spread} len={i.h.len} />
        </g>
      ));
  const line = s.overshirtLine;
  return (
    <g strokeLinecap="round" strokeLinejoin="round" fill="none">
      {/* hand first: the sleeve covers the wrist */}
      {handNode(false)}
      {/* outlines */}
      <g fill={line} stroke={line} strokeWidth={4.5}>
        <path d={upper} />
        <path d={fore} />
        <circle cx={arm.e[0]} cy={arm.e[1]} r={WE / 2 - 1} />
        <circle cx={arm.s[0]} cy={arm.s[1]} r={WS / 2 - 2} />
        <path d={cuff} />
      </g>
      {/* flat fills */}
      <g fill={s.overshirt} stroke="none">
        <path d={upper} />
        <path d={fore} />
        <circle cx={arm.e[0]} cy={arm.e[1]} r={WE / 2 - 1} />
        <circle cx={arm.s[0]} cy={arm.s[1]} r={WS / 2 - 2} />
      </g>
      {folds}
      {wrist}
      <path d={cuff} fill={s.overshirtShade} stroke={s.overshirtLine} strokeWidth={2.5} />
      <circle cx={arm.w[0] - fd[0] * 8 - fd[1] * 14} cy={arm.w[1] - fd[1] * 8 + fd[0] * 14} r={2.6} fill={s.button} stroke="none" />
      <path
        d={`M ${f(seamC[0] + sn[0] * 27)},${f(seamC[1] + sn[1] * 27)} Q ${f(seamC[0] + su[0] * 7)},${f(seamC[1] + su[1] * 7)} ${f(seamC[0] - sn[0] * 27)},${f(seamC[1] - sn[1] * 27)}`}
        stroke={s.overshirtShade}
        strokeWidth={3}
        opacity={0.8}
      />
      {handNode(true)}
    </g>
  );
};

// Idle micro-motion on every held pose (deterministic from the time): slow wrist / forearm drift, a tiny elbow float and
// finger-spread breathing, with different phases per arm.
const drift = (arm: BlendedArm, side: 'L' | 'R', t: number, calm = 1): BlendedArm => {
  const ph = side === 'L' ? 0 : 2.1;
  const D = Math.PI / 180;
  const du = calm * 1.1 * D * Math.sin((2 * Math.PI * t) / 6.3 + ph); // upper arm about the shoulder
  const df = calm * 2.6 * D * Math.sin((2 * Math.PI * t) / 4.7 + ph * 1.7 + 1); // forearm about the elbow
  const dh = calm * 3 * Math.sin((2 * Math.PI * t) / 3.9 + ph * 0.6 + 2); // wrist (degrees)
  const e = rotAround(arm.e, arm.s, du);
  const w = rotAround(rotAround(arm.w, arm.s, du), e, df);
  const br = calm * 0.06 * Math.sin((2 * Math.PI * t) / 3.1 + ph + 0.5);
  return {
    s: arm.s,
    e,
    w,
    hands: arm.hands.map((i) => ({ ...i, h: { ...i.h, rot: i.h.rot + dh + (df * 180) / Math.PI + (du * 180) / Math.PI, spread: (i.h.spread ?? 1) * (1 + br) } })),
  };
};

// ---- unified pose transition ---------------------------------------------------------------------------------
// Every arm move uses the same model, so no pair of poses can produce a special-case glitch:
// - the WRIST travels on a straight line between its two positions, bowed outward (away from the body) by a fraction
//   of the distance, so a hand leaving the face passes beside it, not over the mouth, and never crosses the torso;
// - the ELBOW follows its own straight path between its two positions, bowed outward too (no flip of the bend, no arm
//   flung out sideways);
// - elbow and wrist stay inside the frame (local x range of the figure box);
// - the HAND is always a full-size hand locked to the forearm (its angle relative to the forearm is interpolated); a
//   pose without a hand (arm hanging along the body) gets a relaxed hand hanging along the forearm, which only shrinks
//   away in the last quarter of the move, when the wrist is already down at the hip; two different shapes swap in
//   sequence (0.85 scale at the swap), early in the move so the gesture reads by the time the arm arrives.
const X_MIN = -40;  // left frame edge in figure coordinates, with a margin
const X_MAX = 640;  // right frame edge (figure box at x 465, scale 0.82: the frame edge is at x ~ 693), with a margin
const FLIP_RAD = (100 * Math.PI) / 180; // forearm turning by more than this: rotated about the elbow (transArm)
const dist2 = (p: P, q: P) => Math.hypot(q[0] - p[0], q[1] - p[1]);
const relaxed = (arm: ArmDef, side: 'L' | 'R'): HandDef => ({ type: 'open', rot: rotOf(arm.e, arm.w), spread: 0.35, len: 0.9, flip: side === 'R' });
// wide: the arm enters or leaves a hand-on-face pose (facepalm). A plain bow would drag the hand down over the neck and the
// chest; the wide bow takes it sideways off the face, outside the shoulder, then down (and the reverse on the way in).
export const transArm = (a: ArmDef, b: ArmDef, k: number, side: 'L' | 'R', wide = false): BlendedArm => {
  if (k === 1) return blendArm(a, b, 1);
  const out = side === 'L' ? -1 : 1;
  const s: P = [lerp(a.s[0], b.s[0], k), lerp(a.s[1], b.s[1], k)];
  // The pose drawings use foreshortened forearms (40 px to 270 px long), so a two-bone solve with eased lengths can
  // throw a straight rod across the body: the joints are interpolated as 2D positions instead (the segments shorten and
  // lengthen like a foreshortened arm), each on a path bowed outward, away from the face and the torso.
  const kc = Math.min(1, Math.max(0, k));
  const bowW = (wide ? Math.min(110, 0.3 * dist2(a.w, b.w)) : Math.min(40, 0.18 * dist2(a.w, b.w))) * Math.sin(Math.PI * kc);
  const bowE = Math.min(28, 0.15 * dist2(a.e, b.e)) * Math.sin(Math.PI * kc);
  const e: P = [Math.min(X_MAX, Math.max(X_MIN, lerp(a.e[0], b.e[0], k) + out * bowE)), lerp(a.e[1], b.e[1], k)];
  let w: P = [Math.min(X_MAX, Math.max(X_MIN, lerp(a.w[0], b.w[0], k) + out * bowW)), lerp(a.w[1], b.w[1], k) + 0.25 * bowW];
  // A forearm that turns around (raised -> hanging, hanging -> raised: more than FLIP_RAD) would collapse through the
  // elbow with lerped positions: its vector shrinks to ~0 and flips in one frame (hands snapping across the chest, a
  // hand-less sleeve stub). It is rotated about the elbow instead, its length eased between the two drawings, the way
  // that keeps the hand outward / down rather than across the torso (the longer way only if it is under 250 degrees).
  const fa = angleOf(a.e, a.w);
  const dShort = normRad(angleOf(b.e, b.w) - fa);
  if (Math.abs(dShort) > FLIP_RAD) {
    const dLong = dShort - Math.sign(dShort) * 2 * Math.PI;
    const outward = (d: number) => out * Math.cos(fa + d / 2) + 0.5 * Math.sin(fa + d / 2);
    const d = Math.abs(dLong) < (250 * Math.PI) / 180 && outward(dLong) > outward(dShort) ? dLong : dShort;
    const ang = fa + d * k;
    const len = lerp(dist2(a.e, a.w), dist2(b.e, b.w), kc);
    w = [Math.min(X_MAX, Math.max(X_MIN, e[0] + len * Math.cos(ang))), e[1] + len * Math.sin(ang)];
  }
  if (!a.hand && !b.hand) return { s, e, w, hands: [] }; // hanging arm on both sides: no hand drawn
  const ha = a.hand ?? relaxed(a, side);
  const hb = b.hand ?? relaxed(b, side);
  const relA = ha.rot - rotOf(a.e, a.w);
  const relB = hb.rot - rotOf(b.e, b.w);
  const sw = smooth((k - 0.15) / 0.35); // 0 -> 1 over k = 0.15..0.5
  const rot = rotOf(e, w) + relA + normDeg(relB - relA) * sw;
  const same = ha.type === hb.type && !!ha.flip === !!hb.flip;
  const first = !same && sw < 0.5;
  const base = same ? hb : first ? ha : hb;
  let sc = same ? 1 : first ? lerp(1, 0.85, sw * 2) : lerp(0.85, 1, (sw - 0.5) * 2);
  if (!a.hand) sc *= smooth(k / 0.25);       // relaxed hand leaving the hip grows in while still down there
  if (!b.hand) sc *= 1 - smooth((k - 0.75) / 0.25); // and shrinks away only once back down at the hip
  const hands: HandInst[] = sc > 0.01
    ? [{ h: { ...base, rot, spread: lerp(ha.spread ?? 1, hb.spread ?? 1, sw), len: lerp(ha.len ?? 1, hb.len ?? 1, sw), size: lerp(ha.size ?? 1, hb.size ?? 1, sw), over: base.over }, o: 1, sc }]
    : [];
  return { s, e, w, hands };
};

// A big move (an upper arm or a forearm turning by more than 90 degrees): slower critically damped spring (anim.ts) and
// a hand that swaps shape at the end of the move.
export const isBigMove = (from: Pose, to: Pose): boolean => {
  const A = POSES[from];
  const B = POSES[to];
  return (['L', 'R'] as const).some((sd) => {
    const dU = Math.abs(normRad(angleOf(B[sd].s, B[sd].e) - angleOf(A[sd].s, A[sd].e)));
    const dF = Math.abs(normRad(angleOf(B[sd].e, B[sd].w) - angleOf(A[sd].e, A[sd].w)));
    return Math.max(dU, dF) > Math.PI / 2;
  });
};

// the hand of this side rests on the face in this pose (wide entry / exit path in transArm)
const faceSide = (p: Pose | null, side: 'L' | 'R') => p === 'facepalm' && (POSES[p].frontSide ?? 'both') !== (side === 'L' ? 'R' : 'L');

export const PoseArms: React.FC<{
  pose: Pose;
  prevPose: Pose | null;
  k: number; // transition progress from prevPose to pose (0..1, may overshoot slightly)
  s: AvatarStyle;
  layer: 'back' | 'front';
  t: number;
  calm?: number; // 1 = full idle drift / gestures, 0 = still (end of the reel)
}> = ({ pose, prevPose, k, s, layer, t, calm = 1 }) => {
  const cur = POSES[pose];
  const prv = prevPose && k < 1 ? POSES[prevPose] : cur;
  const kk = prv === cur ? 1 : k;
  // continuous gestures (wave, celebrate shake) fade in and out with the transition
  const amount = (p: Pose) => (pose === p ? kk : 0) + (prv !== cur && prevPose === p ? 1 - kk : 0);
  const wave = calm * 9 * Math.sin(2 * Math.PI * 1.6 * t) * amount('wave');
  const shake = calm * 5 * Math.sin(2 * Math.PI * 3 * t) * amount('celebrate');
  const draw = (side: 'L' | 'R') => {
    // layer (behind / in front of the head) of the pose that dominates at this instant
    const def = kk < 0.5 ? prv : cur;
    const frontSide = def.frontSide ?? 'both';
    const thisFront = !!def.front && (frontSide === 'both' || frontSide === side);
    if ((layer === 'front') !== thisFront) return null;
    const blended = prv === cur || prv[side] === cur[side] ? blendArm(cur[side], cur[side], 1) : transArm(prv[side], cur[side], kk, side, faceSide(prevPose, side) || faceSide(pose, side));
    const arm = drift(blended, side, t, calm);
    return <Arm key={side} arm={arm} s={s} wave={side === 'L' ? wave + shake : -wave - shake} />;
  };
  return (
    <g>
      {draw('L')}
      {draw('R')}
    </g>
  );
};

// Slim torso: sloped shoulders about 2.1 head widths apart, long visible neck (the person is tall and thin).
export const Torso: React.FC<{ s: AvatarStyle }> = ({ s }) => {
  const outer = 'M 56,900 L 70,566 C 82,500 144,458 248,442 L 352,442 C 456,458 518,500 530,566 L 544,900 Z';
  const lapel = 'M 252,438 C 232,444 212,454 198,468 L 230,522 C 250,520 268,526 286,534 C 268,506 258,472 252,438 Z';
  return (
    <g strokeLinejoin="round" strokeLinecap="round">
      {/* overshirt */}
      <path d={outer} fill={s.overshirt} stroke={s.overshirtLine} strokeWidth={4} />
      <path d="M 428,458 C 482,472 512,510 522,566 L 536,900 L 428,900 C 438,612 442,522 428,458 Z" fill={s.overshirtShade} opacity={0.55} />
      {/* neck */}
      <path d="M 252,330 L 348,330 L 352,454 C 330,476 270,476 248,454 Z" fill={s.skin} />
      <path d="M 250,392 C 280,424 320,424 350,392 L 352,454 C 330,476 270,476 248,454 Z" fill={s.skinShade} />
      {/* white t-shirt, round neckline */}
      <path
        d="M 254,442 C 258,478 276,494 300,494 C 324,494 342,478 346,442 L 366,900 L 234,900 Z"
        fill={s.tee}
        stroke={s.overshirtLine}
        strokeWidth={3}
      />
      <path d="M 268,464 C 280,488 320,488 332,464" fill="none" stroke={s.teeLine} strokeWidth={4} opacity={0.9} />
      {/* overshirt lapels */}
      <path d={lapel} fill={s.overshirtLight} stroke={s.overshirtLine} strokeWidth={3.5} />
      <path d={lapel} transform="translate(600 0) scale(-1 1)" fill={s.overshirtLight} stroke={s.overshirtLine} strokeWidth={3.5} />
      {/* edges of the open overshirt */}
      <path d="M 240,534 L 234,900 M 360,534 L 366,900" stroke={s.overshirtLine} strokeWidth={3} fill="none" />
      <path d="M 250,534 L 246,900 M 350,534 L 354,900" stroke={s.overshirtShade} strokeWidth={2.5} fill="none" opacity={0.7} />
      {/* chest pocket, right side on screen */}
      <g fill="none" stroke={s.overshirtLine} strokeWidth={3}>
        <path d="M 386,568 L 438,568 L 438,626 C 424,634 400,634 386,626 Z" fill={s.overshirtShade} fillOpacity={0.35} />
        <path d="M 386,582 L 438,582" />
      </g>
      <circle cx={412} cy={592} r={4} fill={s.button} />
      {/* shoulder seams */}
      <path d="M 156,500 C 136,518 124,538 118,566 M 444,500 C 464,518 476,538 482,566" stroke={s.overshirtShade} strokeWidth={3} fill="none" opacity={0.8} />
    </g>
  );
};
