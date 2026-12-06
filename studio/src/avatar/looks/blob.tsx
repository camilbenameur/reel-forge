// Look "blob": a flat brand-mascot bean in the accent color with a thick ink outline, big googly-but-expressive eyes,
// noodle arms and mitten hands. Everything is a pure function of the FigureState: the body squashes and stretches with
// bounce / breathe / nod, leans into the gesture, and the arms interpolate joint by joint between two pose tables.
import React from 'react';
import type { Expression, MouthShape, Pose } from '../../core/types';
import type { Palette } from '../../core/theme';
import type { LookDef, LookProps } from './types';

type V = [number, number];

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const lerpV = (a: V, b: V, k: number): V => [lerp(a[0], b[0], k), lerp(a[1], b[1], k)];
const lerpDeg = (a: number, b: number, k: number) => {
  let d = (b - a) % 360;
  if (d > 180) d -= 360;
  if (d < -180) d += 360;
  return a + d * k;
};
const f = (n: number) => n.toFixed(1);

const STROKE = 8;

// ---- body ----------------------------------------------------------------------------------------------------
// Local body coordinates: origin at the middle of the base, y grows downwards (the body is at negative y).
const BASE: V = [300, 648];
const BODY =
  'M 0,-478 C 74,-478 114,-396 116,-290 C 118,-200 126,-112 120,-44 C 116,-10 94,2 60,2 L -60,2 C -94,2 -116,-10 -120,-44 C -126,-112 -118,-200 -116,-290 C -114,-396 -74,-478 0,-478 Z';
// flat darker accent shape for volume: the right flank and the lower belly (clipped by the body)
const SHADE = 'M 128,-420 L 150,-420 L 150,12 L 30,12 C 84,-50 96,-150 80,-250 C 72,-320 96,-390 128,-420 Z';
const SHOULDER_X = 114;
const SHOULDER_Y = -178;

// ---- hands ---------------------------------------------------------------------------------------------------
// A hand is a palm disc plus three optional parts: a mitten (all the fingers together), an index finger and a thumb.
// The hand is drawn pointing up at the origin (the wrist) and rotated afterwards.
interface HandP {
  rot: number; // degrees, 0 = fingers up, positive = clockwise
  size: number;
  pr: number;  // palm radius
  mit: number; // 0..1 mitten length (open hand)
  ix: number;  // 0..1 index finger length
  tl: number;  // 0..1 thumb length
  ta: number;  // thumb angle (degrees from up, towards the palm's own side)
}
const HAND = {
  relax: { pr: 17, mit: 0.5, ix: 0, tl: 0.45, ta: 40 },
  open: { pr: 19, mit: 1, ix: 0, tl: 0.75, ta: 62 },
  fist: { pr: 23, mit: 0, ix: 0, tl: 0.15, ta: 30 },
  point: { pr: 19, mit: 0, ix: 1, tl: 0.4, ta: 58 },
  thumb: { pr: 22, mit: 0, ix: 0, tl: 1, ta: 10 },
};
const hand = (kind: keyof typeof HAND, rot: number, size = 1): HandP => ({ ...HAND[kind], rot, size });

interface ArmP {
  e: V; // elbow, relative to the shoulder
  w: V; // wrist, relative to the shoulder
  h: HandP;
}
interface PoseP {
  L: ArmP;
  R: ArmP;
  lean: number; // degrees of body tilt (negative = towards the left of the screen)
  sq: number;   // vertical stretch (+) / squash (-)
}
const mirror = (a: ArmP): ArmP => ({ e: [-a.e[0], a.e[1]], w: [-a.w[0], a.w[1]], h: { ...a.h, rot: -a.h.rot } });

const IDLE_L: ArmP = { e: [-38, 52], w: [-32, 116], h: hand('relax', 184, 0.9) };
const IDLE_R: ArmP = mirror(IDLE_L);
const OPEN_L: ArmP = { e: [-50, 46], w: [-78, -8], h: hand('open', -56, 1.05) };
const FISTS_L: ArmP = { e: [-76, -46], w: [-72, -178], h: hand('fist', -10, 1.15) };

const POSE_TABLE: Record<Pose, PoseP> = {
  neutral: { L: IDLE_L, R: IDLE_R, lean: 0, sq: 0 },
  'point-up': { L: IDLE_L, R: { e: [60, 6], w: [56, -112], h: hand('point', 4) }, lean: 2, sq: 0.01 },
  'point-scene': { L: { e: [-64, -6], w: [-106, -98], h: hand('point', -44, 1.05) }, R: IDLE_R, lean: -5, sq: 0.01 },
  wave: { L: IDLE_L, R: { e: [74, -32], w: [68, -148], h: hand('open', 8) }, lean: 3, sq: 0.015 },
  'thumbs-up': { L: { e: [-70, -4], w: [-90, -94], h: hand('thumb', -8, 1.1) }, R: IDLE_R, lean: -3, sq: 0.01 },
  thinking: { L: IDLE_L, R: { e: [14, 44], w: [-52, -36], h: hand('point', 6, 0.9) }, lean: 4, sq: -0.01 },
  facepalm: { L: { e: [-104, -70], w: [26, -236], h: hand('open', 78, 0.9) }, R: IDLE_R, lean: -5, sq: -0.05 },
  'arms-open': { L: OPEN_L, R: mirror(OPEN_L), lean: 0, sq: 0.02 },
  celebrate: { L: FISTS_L, R: mirror(FISTS_L), lean: 0, sq: 0.07 },
  'point-down': { L: { e: [-70, 40], w: [-104, 112], h: hand('point', -168, 1.05) }, R: IDLE_R, lean: -3, sq: 0.025 },
  'point-self': { L: IDLE_L, R: { e: [34, 34], w: [-84, 54], h: hand('point', -82) }, lean: 3, sq: 0 },
};

const blendHand = (a: HandP, b: HandP, k: number): HandP => ({
  rot: lerpDeg(a.rot, b.rot, k),
  size: lerp(a.size, b.size, k),
  pr: lerp(a.pr, b.pr, k),
  mit: lerp(a.mit, b.mit, k),
  ix: lerp(a.ix, b.ix, k),
  tl: lerp(a.tl, b.tl, k),
  ta: lerp(a.ta, b.ta, k),
});

const WHITE = (pal: Palette, night: boolean) => (night ? pal.ink : pal.card);

const Hand: React.FC<{ h: HandP; flip: boolean; outline: string; fill: string; detail: string }> = ({ h, flip, outline, fill, detail }) => {
  const pr = h.pr;
  const mitRy = 0.01 + pr * 1.4 * h.mit;
  const mitCy = -pr * 0.78 * h.mit;
  const ixLen = 40 * h.ix;
  const ixTop = -pr * 0.55 - ixLen;
  const ta = (h.ta * Math.PI) / 180;
  const tLen = 4 + 28 * h.tl;
  const t0: V = [pr * 0.62, -pr * 0.1];
  const t1: V = [t0[0] + Math.sin(ta) * tLen, t0[1] - Math.cos(ta) * tLen];
  const OW = 14; // extra stroke width of the outline pass (7 px visible)
  const parts = (pass: 'o' | 'f') => {
    const o = pass === 'o';
    const stroke = o ? outline : fill;
    const grow = o ? OW : 0;
    return (
      <g fill="none" stroke={stroke} strokeLinecap="round" strokeLinejoin="round">
        <circle cx={0} cy={0} r={pr + grow / 2} fill={stroke} stroke="none" />
        <ellipse cx={0} cy={mitCy} rx={pr * 0.95 + grow / 2} ry={mitRy + grow / 2} fill={stroke} stroke="none" />
        <path d={`M -3,${f(-pr * 0.55)} L -3,${f(ixTop)}`} strokeWidth={13 + grow} />
        <path d={`M ${f(t0[0])},${f(t0[1])} L ${f(t1[0])},${f(t1[1])}`} strokeWidth={13 + grow} />
      </g>
    );
  };
  return (
    <g transform={`rotate(${f(h.rot)}) scale(${flip ? -h.size * 1.3 : h.size * 1.3} ${h.size * 1.3})`}>
      {parts('o')}
      {parts('f')}
      {/* finger lines, drawn dark so the mitten reads as a hand */}
      <g fill="none" stroke={detail} strokeWidth={4} strokeLinecap="round">
        <path d={`M 0,${f(mitCy - mitRy * 0.35)} L 0,${f(mitCy - mitRy * 0.95)}`} opacity={clamp01(h.mit * 1.4 - 0.4)} />
        <path d={`M -9,-3 Q 0,${f(-6 - h.ix * 2)} 9,-3`} opacity={clamp01(1 - h.mit - h.ix * 0.6) * 0.9} />
        <path d={`M ${f(-3 + 6.5)},${f(-pr * 0.55 + 4)} L ${f(-3 + 6.5)},${f(-pr * 0.55 - 6)}`} opacity={clamp01(h.ix) * 0.0} />
      </g>
    </g>
  );
};

// ---- face ----------------------------------------------------------------------------------------------------
interface MouthP {
  w: number;  // half width
  hu: number; // opening above the corner line
  hd: number; // opening below the corner line
  k: number;  // 0 = wide pill, 1 = round
  tt: number; // teeth height (top row)
  tg: number; // tongue visibility 0..1
  curl: number;
}
const MOUTH: Record<MouthShape, MouthP> = {
  X: { w: 21, hu: 0, hd: 0, k: 0, tt: 0, tg: 0, curl: 3 },
  A: { w: 27, hu: 0, hd: 0, k: 0, tt: 0, tg: 0, curl: 0 },
  B: { w: 30, hu: 3, hd: 10, k: 0.1, tt: 8, tg: 0, curl: 2 },
  C: { w: 34, hu: 6, hd: 23, k: 0.2, tt: 10, tg: 0.25, curl: 2 },
  D: { w: 37, hu: 8, hd: 42, k: 0.3, tt: 10, tg: 0.55, curl: 2 },
  E: { w: 20, hu: 16, hd: 22, k: 0.85, tt: 0, tg: 0.3, curl: 0 },
  F: { w: 12, hu: 12, hd: 14, k: 1, tt: 0, tg: 0, curl: 0 },
  G: { w: 33, hu: 5, hd: 9, k: 0.05, tt: 15, tg: 0, curl: 0 },
  H: { w: 31, hu: 6, hd: 24, k: 0.15, tt: 7, tg: 1, curl: 2 },
};
const blendMouth = (a: MouthP, b: MouthP, k: number): MouthP => ({
  w: lerp(a.w, b.w, k),
  hu: lerp(a.hu, b.hu, k),
  hd: lerp(a.hd, b.hd, k),
  k: lerp(a.k, b.k, k),
  tt: lerp(a.tt, b.tt, k),
  tg: lerp(a.tg, b.tg, k),
  curl: lerp(a.curl, b.curl, k),
});

const Mouth: React.FC<{
  id: string;
  m: MouthP;
  lift: number; // both corners up
  asym: number; // right corner extra lift
  dark: string;
  white: string;
  tongue: string;
}> = ({ id, m, lift, asym, dark, white, tongue }) => {
  const yl = -lift;
  const yr = -lift - asym;
  const y0 = (yl + yr) / 2 + m.curl;
  const kx = lerp(0.6, 1.25, m.k) * m.w;
  const yt = y0 - m.hu * 1.33;
  const yb = y0 + m.hd * 1.33;
  const d =
    `M ${f(-m.w)},${f(yl)} C ${f(-kx)},${f(yt)} ${f(kx)},${f(yt)} ${f(m.w)},${f(yr)} ` +
    `C ${f(kx)},${f(yb)} ${f(-kx)},${f(yb)} ${f(-m.w)},${f(yl)} Z`;
  const top = y0 - m.hu;
  const bottom = y0 + m.hd;
  const open = m.hu + m.hd;
  const tt = Math.min(m.tt, open * 0.85);
  const tongueCy = lerp(bottom + 6, y0 + m.hd * 0.28 + (m.tt > 0 ? 3 : 0), m.tg);
  const showInside = open > 1.2;
  return (
    <g>
      <clipPath id={id}>
        <path d={d} />
      </clipPath>
      {showInside && (
        <g clipPath={`url(#${id})`}>
          <rect x={-60} y={-60 + y0} width={120} height={120} fill={dark} />
          {m.tg > 0.02 && <ellipse cx={0} cy={f2(tongueCy)} rx={m.w * 0.62} ry={m.hd * 0.55 + 4} fill={tongue} stroke={dark} strokeWidth={4} />}
          {tt > 0.5 && <rect x={-m.w - 4} y={top - 3} width={2 * m.w + 8} height={tt + 3} fill={white} stroke={dark} strokeWidth={0} />}
          {tt > 0.5 && <path d={`M ${f(-m.w)},${f(top + tt)} L ${f(m.w)},${f(top + tt)}`} stroke={dark} strokeWidth={3} />}
        </g>
      )}
      <path d={d} fill="none" stroke={dark} strokeWidth={7} strokeLinejoin="round" strokeLinecap="round" />
    </g>
  );
};
const f2 = (n: number) => Number(n.toFixed(1));

const Brow: React.FC<{ x: number; y: number; rot: number; dark: string }> = ({ x, y, rot, dark }) => (
  <path d="M -19,3 Q 0,-6 19,3" transform={`translate(${f(x)} ${f(y)}) rotate(${f(rot)})`} fill="none" stroke={dark} strokeWidth={9} strokeLinecap="round" />
);

const Eye: React.FC<{
  id: string;
  cx: number;
  cy: number;
  open: number; // 0..1 eyelid opening (blink)
  grow: number; // size multiplier
  px: number;
  py: number;
  pupil: number;
  lid: number;  // 0..1 half-lid from above
  happy: boolean;
  dark: string;
  white: string;
  body: string;
}> = ({ id, cx, cy, open, grow, px, py, pupil, lid, happy, dark, white, body }) => {
  if (happy) {
    return <path d={`M ${f(cx - 27)},${f(cy + 10)} Q ${f(cx)},${f(cy - 30)} ${f(cx + 27)},${f(cy + 10)}`} fill="none" stroke={dark} strokeWidth={10} strokeLinecap="round" />;
  }
  const rx = 33 * grow;
  const ryFull = 41 * grow;
  const ry = Math.max(3.2, ryFull * open);
  const yc = -ry + clamp01(lid) * 2 * ry;
  const hx = rx * Math.sqrt(Math.max(0, 1 - (yc / ry) * (yc / ry)));
  return (
    <g transform={`translate(${f(cx)} ${f(cy)})`}>
      <clipPath id={id}>
        <ellipse cx={0} cy={0} rx={rx} ry={ry} />
      </clipPath>
      <ellipse cx={0} cy={0} rx={rx} ry={ry} fill={white} />
      <g clipPath={`url(#${id})`}>
        <circle cx={f2(px)} cy={f2(py)} r={pupil} fill={dark} />
        <circle cx={f2(px - pupil * 0.32)} cy={f2(py - pupil * 0.36)} r={pupil * 0.3} fill={white} />
        {lid > 0.02 && (
          <path
            d={`M ${f(-hx)},${f(yc)} A ${f(rx)} ${f(ry)} 0 ${yc > 0 ? 1 : 0} 1 ${f(hx)},${f(yc)} Q 0,${f(yc + 4)} ${f(-hx)},${f(yc)} Z`}
            fill={body}
            stroke={dark}
            strokeWidth={7}
            strokeLinejoin="round"
          />
        )}
      </g>
      <ellipse cx={0} cy={0} rx={rx} ry={ry} fill="none" stroke={dark} strokeWidth={7} />
    </g>
  );
};

// ---- main ----------------------------------------------------------------------------------------------------
const exprOf = (e: Expression) => ({
  smile: e === 'smile' ? 1 : 0,
  laugh: e === 'laugh',
  surprised: e === 'surprised',
  skeptical: e === 'skeptical',
});

const Figure: React.FC<LookProps> = ({ state: s, pal, theme }) => {
  const uid = React.useId().replace(/[^a-zA-Z0-9]/g, '');
  const night = theme === 'night';
  const OUT = pal.ink; // silhouette / noodle color
  const DARK = night ? pal.bg : pal.ink; // marks drawn on the body (eyes, mouth, brows)
  const WH = WHITE(pal, night);

  const k = s.prevPose && s.prevPose !== s.pose ? s.poseMix : 1;
  const from = POSE_TABLE[s.prevPose ?? s.pose];
  const to = POSE_TABLE[s.pose];
  const lean = lerp(from.lean, to.lean, k);
  const sqPose = lerp(from.sq, to.sq, k);
  const amount = (p: Pose) => (s.pose === p ? clamp01(k) : 0) + (s.prevPose === p && s.prevPose !== s.pose ? 1 - clamp01(k) : 0);

  // ---- body deformation
  const calm = s.calm;
  const dip = clamp01(1 - s.bounce);
  const idle = calm * Math.sin(s.t * 2.1);
  const sy = 1 + sqPose - 0.1 * dip + 0.014 * s.breathe * calm - 0.028 * s.nod + 0.004 * idle;
  const sx = 1 + 0.07 * dip - 0.007 * s.breathe * calm + 0.012 * s.nod - 0.003 * idle;
  const angle = lean + s.sway * 0.7 + 1.2 * calm * Math.sin(s.t * 1.3) + 1.6 * s.nod;
  const slideY = (1 - s.slide) * 720;
  const bx = BASE[0];
  const by = BASE[1] + slideY;
  const ar = (angle * Math.PI) / 180;
  const T = (p: V): V => {
    const x = p[0] * sx;
    const y = p[1] * sy;
    return [bx + x * Math.cos(ar) - y * Math.sin(ar), by + x * Math.sin(ar) + y * Math.cos(ar)];
  };

  // ---- face
  const FACE_Y = 6 * s.nod + 3 * dip;
  const faceX = -lean * 0.9 + s.gaze.x * 0.9;
  const faceY = FACE_Y + s.gaze.y * 0.6;
  const ex = exprOf(s.expression);
  const smileAmt = clamp01(Math.max(s.smile, ex.smile));
  const happyEyes = ex.laugh;
  const open = clamp01(1 - s.blink) * (ex.surprised ? 1 : 1 - 0.1 * smileAmt);
  const winkOpen = clamp01(1 - Math.max(s.blink, s.wink));
  const grow = ex.surprised ? 1.1 : 1;
  const pupil = ex.surprised ? 13 : 17;
  const gx = Math.max(-6, Math.min(6, s.gaze.x));
  const gy = Math.max(-6, Math.min(6, s.gaze.y));
  const pmaxX = 33 * grow - pupil - 3;
  const pmaxY = 41 * grow - pupil - 3;
  const px = Math.max(-pmaxX, Math.min(pmaxX, gx * 2.4));
  const py = Math.max(-pmaxY, Math.min(pmaxY, gy * 3));
  const lidAmt = ex.skeptical ? 0.3 : 0;
  const browUp = 9 * s.brow + (ex.surprised ? 16 : 0) + 3 * smileAmt;
  const EY = -326;
  const EX = 50;
  const browY = EY - 58 - browUp;
  const browL = ex.skeptical ? { y: browY + 8, r: 10 } : { y: browY - 4 * s.smirk, r: -3 * s.brow };
  const browR = ex.skeptical ? { y: browY - 12, r: -6 } : { y: browY - 12 * s.smirk, r: 3 * s.brow + 6 * s.smirk };

  // mouth: blend of the two shapes, then the expression
  const mm = blendMouth(MOUTH[s.mouthA], MOUTH[s.mouthB], clamp01(s.mouthMix));
  let lift = 7 * smileAmt;
  let asym = 9 * s.smirk;
  if (ex.laugh) {
    lift = 12;
    mm.w = Math.max(mm.w, 38);
    mm.hd = Math.max(mm.hd, 30);
    mm.hu = Math.max(mm.hu, 6);
    mm.tt = Math.max(mm.tt, 10);
    mm.tg = Math.max(mm.tg, 0.5);
    mm.k = Math.min(mm.k, 0.2);
  } else if (ex.surprised) {
    mm.hd = Math.max(mm.hd, 16);
    mm.hu = Math.max(mm.hu, 10);
    mm.w = Math.min(mm.w, 20) + 0;
    mm.k = Math.max(mm.k, 0.9);
  } else if (ex.skeptical) {
    lift = -2;
    asym = 8;
    mm.curl = Math.min(mm.curl, 0);
  }
  mm.w += 5 * smileAmt;
  mm.curl += 4 * smileAmt;
  const mouthY = -232;

  // ---- arms
  const flipSide = { L: false, R: true };
  const arms = (['L', 'R'] as const).map((side) => {
    const a = from[side];
    const b = to[side];
    const sh = T([side === 'L' ? -SHOULDER_X : SHOULDER_X, SHOULDER_Y]);
    const out = side === 'L' ? -1 : 1;
    const dist = Math.hypot(b.w[0] - a.w[0], b.w[1] - a.w[1]);
    const kc = clamp01(k);
    const bow = Math.min(46, 0.22 * dist) * Math.sin(Math.PI * kc);
    let e = lerpV(a.e, b.e, k);
    let w = lerpV(a.w, b.w, k);
    e = [e[0] + out * bow * 0.5, e[1]];
    w = [w[0] + out * bow, w[1] + bow * 0.2];
    // continuous gestures
    const ph = side === 'L' ? 0 : 2.1;
    const wv = calm * 9 * Math.sin(2 * Math.PI * 1.6 * s.t) * amount('wave') * (side === 'R' ? 1 : 0);
    const shake = calm * 5 * Math.sin(2 * Math.PI * 3 * s.t) * amount('celebrate');
    const dx = calm * 3 * Math.sin(2 * Math.PI * s.t / 4.7 + ph);
    const dy = calm * 3.5 * Math.sin(2 * Math.PI * s.t / 3.9 + ph + 1);
    e = [e[0] + dx * 0.5, e[1] + dy * 0.5];
    w = [w[0] + dx + wv * 1.4, w[1] + dy + shake * (side === 'L' ? 1 : -1)];
    const h = blendHand(a.h, b.h, k);
    h.rot += calm * 3 * Math.sin(2 * Math.PI * s.t / 3.4 + ph) + (side === 'R' ? wv * 2.4 : 0) + shake * (side === 'L' ? 1 : -1);
    const se: V = [sh[0] + e[0], sh[1] + e[1]];
    const sw: V = [sh[0] + w[0], sh[1] + w[1]];
    const c: V = [2 * se[0] - (sh[0] + sw[0]) / 2, 2 * se[1] - (sh[1] + sw[1]) / 2];
    return { side, sh, sw, se, c, h };
  });

  const eyeProps = { dark: DARK, white: WH, body: pal.accent };
  const bodyT = `translate(${f(bx)} ${f(by)}) rotate(${f(angle)}) scale(${sx.toFixed(4)} ${sy.toFixed(4)})`;
  const gShadowK = 1 + 0.08 * dip;

  return (
    <g strokeLinecap="round" strokeLinejoin="round">
      {/* flat ground shadow */}
      <ellipse cx={bx} cy={BASE[1] + 4 + slideY} rx={124 * gShadowK} ry={12} fill={OUT} opacity={0.2} />
      {/* body */}
      <g transform={bodyT}>
        <clipPath id={`${uid}b`}>
          <path d={BODY} />
        </clipPath>
        <path d={BODY} fill={pal.accent} />
        <g clipPath={`url(#${uid}b)`}>
          <path d={SHADE} fill={pal.accentDark} />
        </g>
        <path d={BODY} fill="none" stroke={OUT} strokeWidth={STROKE + 1} strokeLinejoin="round" />
        <g transform={`translate(${f(faceX)} ${f(faceY)})`}>
          {/* blush */}
          <ellipse cx={-80} cy={-258} rx={14} ry={8} fill={pal.accentDark} opacity={0.35 + 0.55 * smileAmt} />
          <ellipse cx={80} cy={-258} rx={14} ry={8} fill={pal.accentDark} opacity={0.35 + 0.55 * smileAmt} />
          <Eye id={`${uid}l`} cx={-EX} cy={EY} open={open} grow={grow} px={px} py={py} pupil={pupil} lid={lidAmt} happy={happyEyes} {...eyeProps} />
          <Eye id={`${uid}r`} cx={EX} cy={EY} open={winkOpen * (ex.surprised ? 1 : 1 - 0.1 * smileAmt)} grow={grow} px={px} py={py} pupil={pupil} lid={lidAmt} happy={happyEyes} {...eyeProps} />
          <Brow x={-EX} y={browL.y} rot={browL.r} dark={DARK} />
          <Brow x={EX} y={browR.y} rot={browR.r} dark={DARK} />
          <g transform={`translate(0 ${mouthY})`}>
            <Mouth id={`${uid}m`} m={mm} lift={lift} asym={asym} dark={DARK} white={WH} tongue={pal.accent} />
          </g>
        </g>
      </g>
      {/* arms and hands, in front of the body */}
      {arms.map((a) => (
        <g key={a.side}>
          <path d={`M ${f(a.sh[0])},${f(a.sh[1])} Q ${f(a.se[0])},${f(a.se[1])} ${f((a.se[0] + a.sw[0]) / 2)},${f((a.se[1] + a.sw[1]) / 2)} L ${f(a.sw[0])},${f(a.sw[1])}`} fill="none" stroke={OUT} strokeWidth={STROKE + 1} />
          <g transform={`translate(${f(a.sw[0])} ${f(a.sw[1])})`}>
            <Hand h={a.h} flip={flipSide[a.side]} outline={OUT} fill={night ? pal.bg : WH} detail={night ? pal.ink : DARK} />
          </g>
        </g>
      ))}
    </g>
  );
};

export const LOOK: LookDef = { Figure, shadow: false, label: 'blob' };
