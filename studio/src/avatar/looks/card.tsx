// Look "card": the presenter is one of the reel's UI cards come alive. Same card language as the scenes (thin border,
// 28-ish radius, two off-white cards stacked behind, soft shadow, mono label), a face drawn like the reel's line icons,
// thin arms and accent mittens. One parametric mitten (finger and thumb extensions) morphs between rest, open, point,
// thumb and fist, so a hand never swaps shape in one frame. Everything is a pure function of the FigureState.
import React from 'react';
import { FONTS, type Palette } from '../../core/theme';
import type { Expression, MouthShape, Pose, Theme } from '../../core/types';
import type { FigureState } from '../anim';
import type { LookDef, LookProps } from './types';

// ---- geometry (card frame, local 520x630 box) ---------------------------------------------------------------------
const S = 1.3; // overall scale about the card's bottom centre (x 0.82 canvas scale: 1 unit ≈ 1.07 screen px)
const CX = 300;
const BASE = 626;
const CW = 250;
const CH = 316;
const TOP = BASE - CH;
const RAD = 26;
const SHOULDER_Y = 482;
const EYE_Y = 424;
const EYE_DX = 52;
const MOUTH_Y = 502;
const BORDER = 3.2; // the scene cards' border (3 px on screen)
const FACE_W = 6.5; // brows, laugh eyes: the weight of the scene icons
const ARM_W = 6;
const HAND_OL = 3.6;
const HAND_INK = '#0A0A0A'; // both accents are light: the mittens keep a dark outline on both themes

const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const lerpArr = (a: number[], b: number[], k: number) => a.map((v, i) => lerp(v, b[i], k));
const lerpDeg = (a: number, b: number, k: number) => {
  const d = ((((b - a) % 360) + 540) % 360) - 180; // shortest way round
  return a + d * k;
};
const rad = (deg: number) => (deg * Math.PI) / 180;

// ---- the mitten --------------------------------------------------------------------------------------------------------
// [index, middle, ring, little (extension 0 curled .. 1 straight), spread 0..1, thumb extension 0..1, thumb angle (deg,
// away from the fingers), size]
type HandP = number[];
const REST: HandP = [0.45, 0.45, 0.42, 0.36, 0.15, 0.45, 35, 0.95];
const OPEN: HandP = [1, 1, 1, 0.9, 1, 1, 62, 1.05];
const POINT: HandP = [1, 0, 0, 0, 0, 0.25, 32, 1];
const THUMB: HandP = [0, 0, 0, 0, 0, 1.15, 16, 1.14];
const FIST: HandP = [0, 0, 0, 0, 0, 0.3, 40, 1.05];

const PALM_W = 34;
const PALM_TOP = -36;
const PALM_BOT = -4;
const FINGER_W = 12;
const FINGER_X = [-11, -3.7, 3.7, 11]; // index next to the thumb (thumb side is -x)
const FINGER_LEN = [24, 26, 24, 20];
const THUMB_W = 13;
const THUMB_UP_W = 16; // a raised thumb is drawn thicker so a thumbs-up reads at phone size

// Wrist at (0,0), fingers toward -y before rotation. `flip` mirrors it (thumb on +x).
const Mitten: React.FC<{ x: number; y: number; rot: number; h: HandP; flip: boolean; fill: string }> = ({ x, y, rot, h, flip, fill }) => {
  const [spread, tExt, tAng, size] = [h[4], h[5], h[6], h[7]];
  const fingers = FINGER_X.map((fx, i) => {
    const a = rad((i - 1.5) * 11 * spread); // fanned out when open so the tips separate
    const len = 3 + FINGER_LEN[i] * h[i];
    const by = PALM_TOP + 6;
    return { x1: fx, y1: by, x2: fx + Math.sin(a) * len, y2: by - Math.cos(a) * len };
  });
  const ta = rad(-tAng);
  const tb = { x: -PALM_W / 2 + 2, y: -15 };
  const tl = 5 + 21 * tExt;
  // thumbs-up: fingers curled and thumb raised. The curled fingers then show as horizontal grooves on the front of the fist
  // (seen from the side) instead of knuckle ticks on top where the thumb rises.
  const curl = 1 - Math.max(h[1], h[2], h[3]);
  const thumbUp = clamp01((tExt - 0.7) / 0.4) * clamp01(curl * 2 - 1) * (1 - h[0]);
  const tw = lerp(THUMB_W, THUMB_UP_W, thumbUp);
  const thumb = { x1: tb.x, y1: tb.y, x2: tb.x + Math.sin(ta) * tl, y2: tb.y - Math.cos(ta) * tl };
  const parts = (pass: 'ol' | 'fill') => {
    const extra = pass === 'ol' ? HAND_OL * 2 : 0;
    const col = pass === 'ol' ? HAND_INK : fill;
    return (
      <g>
        <rect x={-PALM_W / 2 - extra / 2} y={PALM_TOP - extra / 2} width={PALM_W + extra} height={PALM_BOT - PALM_TOP + extra} rx={13 + extra / 2} fill={col} />
        {fingers.map((f, i) => (
          <line key={i} {...f} stroke={col} strokeWidth={FINGER_W + extra} strokeLinecap="round" />
        ))}
        <line {...thumb} stroke={col} strokeWidth={tw + extra} strokeLinecap="round" />
      </g>
    );
  };
  const grooves = clamp01(curl * 2.5 - 1.5);
  // open hand: an ink line between neighbouring straight fingers, from the knuckles to just short of the tips, so the
  // fingers read as separate lobes instead of one fused wedge
  const gaps = fingers.slice(0, -1).map((f, i) => {
    const g = fingers[i + 1];
    const k = clamp01(Math.min(h[i], h[i + 1]) * 1.6 - 0.6) * clamp01(spread * 1.5);
    const tip = Math.min(FINGER_LEN[i] * h[i], FINGER_LEN[i + 1] * h[i + 1]) * 0.78;
    const mx = (f.x1 + g.x1) / 2;
    const dx = (f.x2 - f.x1 + g.x2 - g.x1) / 2;
    const dy = (f.y2 - f.y1 + g.y2 - g.y1) / 2;
    const n = Math.hypot(dx, dy) || 1;
    return { k, x1: mx, y1: PALM_TOP + 7, x2: mx + (dx / n) * tip, y2: PALM_TOP + 6 + (dy / n) * tip };
  });
  return (
    <g transform={`translate(${x} ${y}) rotate(${rot}) scale(${flip ? -size : size} ${size})`}>
      {parts('ol')}
      {parts('fill')}
      <g stroke={HAND_INK} strokeWidth={2.6} strokeLinecap="round">
        {[-7.4, 0, 7.4].map((gx) => (
          <line key={gx} x1={gx} y1={PALM_TOP + 1} x2={gx} y2={PALM_TOP + 9} opacity={grooves * (1 - thumbUp)} />
        ))}
        {gaps.map((g, i) => (
          <line key={`gap${i}`} x1={g.x1} y1={g.y1} x2={g.x2} y2={g.y2} opacity={g.k} />
        ))}
        {[-27, -19, -11].map((gy) => (
          <line key={gy} x1={-3} y1={gy} x2={PALM_W / 2 - 3} y2={gy} opacity={grooves * thumbUp} />
        ))}
      </g>
    </g>
  );
};

// ---- poses ---------------------------------------------------------------------------------------------------------
// Arm: [elbow dx, elbow y, wrist dx, wrist y, hand rotation (deg, 0 = fingers up), ...HandP] (dx from CX).
type ArmP = number[];
const arm = (e: [number, number], w: [number, number], rot: number, h: HandP): ArmP => [e[0], e[1], w[0], w[1], rot, ...h];
const mirror = (a: ArmP): ArmP => [-a[0], a[1], -a[2], a[3], -a[4], ...a.slice(5)];
const HANG_L = arm([-150, 545], [-146, 572], 185, REST);
const HANG_R = mirror(HANG_L);

interface PoseDef {
  L: ArmP;
  R: ArmP;
  tilt: number; // degrees, negative: the top goes left
  sy: number; // vertical squash of the card
  gx: number; // gaze offset added by the pose
  gy: number;
  shut: number; // 0..1 eyes squeezed shut
  front: number; // card shift (dx)
  brows?: [number, number]; // extra brow offsets (negative = up), e.g. one raised brow while thinking
}

const OPEN_L = arm([-190, 488], [-206, 440], 305, OPEN);
const FISTS_L = arm([-192, 440], [-176, 352], 352, FIST);

const POSES: Record<Pose, PoseDef> = {
  neutral: { L: HANG_L, R: HANG_R, tilt: 0, sy: 1, gx: -1, gy: 0, shut: 0, front: 0 },
  'point-up': { L: arm([-178, 462], [-168, 392], 355, POINT), R: HANG_R, tilt: 2, sy: 1, gx: -1, gy: -3, shut: 0, front: 0 },
  'point-scene': { L: arm([-186, 452], [-212, 384], 318, POINT), R: HANG_R, tilt: -4, sy: 1, gx: -6, gy: -3, shut: 0, front: 0 },
  wave: { L: HANG_L, R: arm([182, 455], [176, 378], 12, OPEN), tilt: 3, sy: 1, gx: 2, gy: -1, shut: 0, front: 0 },
  'thumbs-up': { L: arm([-182, 505], [-184, 432], 352, THUMB), R: HANG_R, tilt: 3, sy: 1, gx: -1, gy: 0, shut: 0, front: 0 },
  // thinking: hand beside the card, index finger tapping its side at eye height (the temple); head leans into it, eyes up,
  // one brow raised
  thinking: { L: HANG_L, R: arm([212, 494], [186, 406], -88, POINT), tilt: 3, sy: 1, gx: 9, gy: -22, shut: 0, front: 0, brows: [2, -11] },
  facepalm: { L: arm([-166, 474], [-94, 456], 44, OPEN), R: HANG_R, tilt: -7, sy: 0.95, gx: 0, gy: 3, shut: 1, front: -4 },
  'arms-open': { L: OPEN_L, R: mirror(OPEN_L), tilt: 0, sy: 1.02, gx: 0, gy: 0, shut: 0, front: 0 },
  celebrate: { L: FISTS_L, R: mirror(FISTS_L), tilt: 0, sy: 1.03, gx: 0, gy: -2, shut: 0, front: 0 },
  // point-down is used on the call to action: the comment box sits above-left in the scene, the finger aims at it
  'point-down': { L: arm([-184, 478], [-204, 420], 312, POINT), R: HANG_R, tilt: -3, sy: 1, gx: -6, gy: -4, shut: 0, front: 0 },
  'point-self': { L: HANG_L, R: arm([180, 570], [112, 560], -72, POINT), tilt: -3, sy: 1, gx: 2, gy: 2, shut: 0, front: 0 },
};

// Arms blend in joint space: the upper arm turns about the shoulder and the forearm about the elbow (shortest way round,
// lengths lerped), so an arm keeps its shape mid-move instead of folding into a hook as a straight point lerp would.
const SHOULDER_DX = CW / 2 - 2;
// Poses where a hand sits on the face are left and entered through a waypoint away from it (the hand first goes out to the
// side, then on to its target), so the hand never sweeps across the eyes and mouth while the card is talking.
const VIA: Partial<Record<Pose, Partial<Record<'L' | 'R', ArmP>>>> = {
  facepalm: { L: arm([-196, 478], [-214, 420], 300, OPEN) },
  thinking: { R: arm([188, 588], [168, 612], -10, REST) },
};
// Leaving a pose: a low waypoint, so the hand drops off the face instead of waving goodbye on the way out.
const VIA_OUT: Partial<Record<Pose, Partial<Record<'L' | 'R', ArmP>>>> = {
  facepalm: { L: arm([-166, 530], [-178, 548], 215, REST) },
  thinking: VIA.thinking,
};
const VIA_AT = 0.45; // share of the move spent reaching the waypoint

const blendArmVia = (a: ArmP, b: ArmP, k: number, side: 'L' | 'R', from: Pose | null, to: Pose): ArmP => {
  const via = (from && from !== to ? VIA_OUT[from]?.[side] : undefined) ?? (from && from !== to ? VIA[to]?.[side] : undefined);
  if (!via) return blendArm(a, b, k, side);
  return k < VIA_AT ? blendArm(a, via, k / VIA_AT, side) : blendArm(via, b, (k - VIA_AT) / (1 - VIA_AT), side);
};

const blendArm = (a: ArmP, b: ArmP, k: number, side: 'L' | 'R'): ArmP => {
  const out = lerpArr(a, b, k);
  const sx = side === 'L' ? -SHOULDER_DX : SHOULDER_DX;
  const polar = (p: ArmP) => {
    const ux = p[0] - sx;
    const uy = p[1] - SHOULDER_Y;
    const vx = p[2] - p[0];
    const vy = p[3] - p[1];
    return { ua: Math.atan2(uy, ux), ul: Math.hypot(ux, uy), va: Math.atan2(vy, vx), vl: Math.hypot(vx, vy) };
  };
  const pa = polar(a);
  const pb = polar(b);
  const angle = (x: number, y: number) => rad(lerpDeg((x * 180) / Math.PI, (y * 180) / Math.PI, k));
  const ua = angle(pa.ua, pb.ua);
  const va = angle(pa.va, pb.va);
  const ul = lerp(pa.ul, pb.ul, k);
  const vl = lerp(pa.vl, pb.vl, k);
  out[0] = sx + Math.cos(ua) * ul;
  out[1] = SHOULDER_Y + Math.sin(ua) * ul;
  out[2] = out[0] + Math.cos(va) * vl;
  out[3] = out[1] + Math.sin(va) * vl;
  out[4] = lerpDeg(a[4], b[4], k);
  return out;
};

// ---- face ----------------------------------------------------------------------------------------------------------
// [width, top peak, bottom peak, roundness 0..1, teeth 0..1, lip line 0..1, tongue 0..1, tongue height 0..1]
// Peaks are measured from the corner line (positive = lower).
const MOUTHS: Record<MouthShape, number[]> = {
  X: [44, 3, 3, 0, 0, 0, 0, 0],
  A: [50, 1.2, 1.2, 0, 0, 0, 0, 0],
  B: [54, 2, 14, 0.1, 1, 0, 0, 0],
  C: [52, -3, 24, 0.3, 0.5, 0, 0, 0],
  D: [56, -8, 40, 0.45, 0.4, 0, 0.8, 0],
  E: [36, -14, 28, 1, 0, 0, 0.3, 0],
  F: [22, -11, 19, 1, 0, 0, 0, 0],
  G: [50, 0, 10, 0, 1, 1, 0, 0],
  H: [48, -2, 20, 0.2, 0.35, 0, 1, 1],
};

interface FaceMods {
  eyeL: number;
  eyeR: number;
  eyeW: number;
  browL: number; // brow offsets (negative = up)
  browR: number;
  tiltL: number; // brow tilt (deg)
  tiltR: number;
  lift: number; // mouth corners up
  skew: number; // right corner higher
  extraOpen: number;
  arcs: number; // laughing eyes
}
const FACE_KEYS: (keyof FaceMods)[] = ['eyeL', 'eyeR', 'eyeW', 'browL', 'browR', 'tiltL', 'tiltR', 'lift', 'skew', 'extraOpen', 'arcs'];

const BASE_FACE: FaceMods = { eyeL: 44, eyeR: 44, eyeW: 24, browL: 0, browR: 0, tiltL: 0, tiltR: 0, lift: 0, skew: 0, extraOpen: 0, arcs: 0 };
const FACES: Record<Expression, FaceMods> = {
  neutral: BASE_FACE,
  smile: { ...BASE_FACE, eyeL: 40, eyeR: 40, browL: -4, browR: -4, lift: 13 },
  surprised: { ...BASE_FACE, eyeL: 54, eyeR: 54, eyeW: 27, browL: -12, browR: -12, extraOpen: 6 },
  // doubtful, not smug: near-equal eyes, one brow up, a small sideways mouth (it can be held for seconds)
  skeptical: { ...BASE_FACE, eyeL: 38, eyeR: 44, browL: 3, browR: -9, tiltL: 4, tiltR: -6, lift: -1, skew: 3 },
  laugh: { ...BASE_FACE, eyeL: 36, eyeR: 36, browL: -7, browR: -7, lift: 10, extraOpen: 10, arcs: 1 },
  wink: { ...BASE_FACE, eyeL: 38, eyeR: 38, browL: -3, browR: -5, lift: 7, skew: 3 },
};

const faceAt = (s: FigureState): FaceMods => {
  const a = FACES[s.prevExpression ?? s.expression];
  const b = FACES[s.expression];
  const k = clamp01(s.exprMix ?? 1);
  const out = { ...b };
  for (const key of FACE_KEYS) out[key] = lerp(a[key], b[key], k);
  return out;
};

const OPENNESS: Record<MouthShape, number> = { A: 0, B: 0.3, C: 0.6, D: 1, E: 0.7, F: 0.45, G: 0.25, H: 0.5, X: 0 };

const themeColors = (pal: Palette, theme: Theme) => ({
  card: theme === 'night' ? '#1C1C1C' : pal.card, // a touch lighter than the night scene cards: the mascot must not sink
  edge: theme === 'night' ? 'rgba(244,242,238,0.48)' : pal.line,
  back: theme === 'night' ? '#272727' : '#FBFAF7',
  mouthFill: theme === 'night' ? pal.bg : pal.ink,
  teeth: theme === 'night' ? pal.ink : '#FFFFFF',
});

const Figure: React.FC<LookProps> = ({ state: s, pal, theme }) => {
  const uid = React.useId().replace(/[^a-zA-Z0-9]/g, '');
  const col = themeColors(pal, theme);
  const k = s.prevPose ? s.poseMix : 1;
  const A = POSES[s.prevPose ?? s.pose];
  const B = POSES[s.pose];
  const mix = (f: (p: PoseDef) => number) => lerp(f(A), f(B), k);
  const weight = (p: Pose) => (s.pose === p ? clamp01(k) : 0) + (s.prevPose === p ? 1 - clamp01(k) : 0);
  const calm = s.calm;

  const open = lerp(OPENNESS[s.mouthA], OPENNESS[s.mouthB], clamp01(s.mouthMix));

  // body: squash and settle on pose changes, breathing, a small lift with the voice, celebrate hops
  // celebrate: hops that start on the key, squash on each landing and calm down into a light bounce
  const cele = weight('celebrate');
  // hops slow down (7.5 -> ~4.9 rad/s) and shrink to a light bounce; the fists pump down on each landing
  const age = s.pose === 'celebrate' ? (s.poseAge ?? 0) : 0;
  const ageS = age / 30;
  const env = (0.15 + 0.85 * Math.exp(-age / 35)) * cele * calm;
  const hopPh = 7.5 * (0.65 * ageS + 0.35 * 1.2 * (1 - Math.exp(-ageS / 1.2)));
  const air = Math.abs(Math.sin(hopPh));
  const contact = Math.pow(1 - air, 3);
  const hop = -air * 20 * env;
  const hopRot = Math.sin(hopPh) * 3 * env;
  const dip = 1 - s.bounce;
  const poseSy = mix((p) => p.sy);
  const sy = poseSy * (1 - 0.09 * dip) * (1 + 0.012 * s.breathe * calm) * (1 + 0.012 * open) * (1 - 0.07 * contact * env);
  const sx = (1 + 0.06 * dip) * (1 + (1 - poseSy) * 0.4) * (1 + 0.05 * contact * env);
  const tilt = mix((p) => p.tilt) + s.sway * 0.9 * calm + s.nod * 2.5 + hopRot;
  const shiftX = mix((p) => p.front);
  const slideY = (1 - s.slide) * 720;

  // card-frame point -> local point (squash about the bottom centre)
  const fx = (x: number) => CX + (x - CX) * sx;
  const fy = (y: number) => BASE - (BASE - y) * sy;

  // arms
  const wave = weight('wave');
  const L = blendArmVia(A.L, B.L, k, 'L', s.prevPose, s.pose);
  const R = blendArmVia(A.R, B.R, k, 'R', s.prevPose, s.pose);
  const drift = (ph: number) => [Math.sin(s.t * 1.7 + ph) * 2.2 * calm, Math.sin(s.t * 2.1 + ph) * 2.6 * calm];
  const dl = drift(0.4);
  const dr = drift(2.1);
  L[2] += dl[0];
  L[3] += dl[1];
  R[2] += dr[0];
  R[3] += dr[1];
  R[4] += Math.sin(s.t * 11) * 14 * wave * calm;
  const think = weight('thinking');
  const tap = Math.pow(Math.max(0, Math.sin(s.t * 2 * Math.PI * 1.6)), 6) * think * calm; // the finger taps the temple
  R[2] -= tap * 6;
  R[4] -= tap * 12;
  const pump = contact * 9 * env; // follow-through of the raised fists
  L[3] += pump;
  R[3] += pump;

  const cardL = CX - CW / 2;
  const cardR = CX + CW / 2;
  const drawArm = (a: ArmP, side: 'L' | 'R') => {
    const sx0 = fx(side === 'L' ? cardL + 2 : cardR - 2);
    const sy0 = fy(SHOULDER_Y);
    const ex = fx(CX + a[0]);
    const ey = fy(a[1]);
    const wx = fx(CX + a[2]);
    const wy = fy(a[3]);
    return (
      <g key={side}>
        <path d={`M ${sx0} ${sy0} Q ${ex} ${ey} ${wx} ${wy}`} fill="none" stroke={pal.line} strokeWidth={ARM_W} strokeLinecap="round" />
        <Mitten x={wx} y={wy} rot={a[4]} h={a.slice(5)} flip={side === 'L'} fill={pal.accent} />
      </g>
    );
  };

  // face
  const fm = faceAt(s);
  // thinking keeps whatever expression the script gives, but pulls the mouth into a small sideways pout for the first
  // second of the pose (the question), then lets go so the answer is not said with a doubtful face
  const thinkAge = s.pose === 'thinking' ? (s.poseAge ?? 0) : 99;
  const pout = think * (1 - clamp01((thinkAge - 20) / 10));
  fm.lift = lerp(fm.lift, Math.min(fm.lift, 1), pout);
  fm.skew = lerp(fm.skew, 4, pout);
  const shut = mix((p) => p.shut);
  const gx = s.gaze.x * 0.9 + mix((p) => p.gx);
  const gy = s.gaze.y * 0.9 + mix((p) => p.gy);
  const faceX = gx * 0.7;
  const faceY = s.nod * 8 + gy * 0.6 + shut * 3;
  const lid = 1 - 0.86 * shut;
  const morphing = fm.arcs > 0.01 && fm.arcs < 0.99; // no blink on top of the laugh-eye morph (the face would go blank)
  const blink = morphing ? 0 : s.blink;
  const eyeHL = fm.eyeL * lid * (1 - 0.9 * blink);
  const eyeHR = fm.eyeR * lid * (1 - 0.9 * Math.max(blink, s.wink));
  const browUp = s.brow * 8;
  const pb = (i: 0 | 1) => mix((p) => (p.brows ? p.brows[i] : 0));
  const bl = fm.browL - browUp + shut * 5 + pb(0);
  const br = fm.browR - browUp - s.smirk * 10 + shut * 5 + pb(1);
  const smileAmt = Math.max(s.smile, s.smirk * 0.6);

  const eye = (cx: number, h: number, i: number) => {
    const w = fm.eyeW;
    const ex = cx + gx * 0.6;
    const ey = EYE_Y + gy * 0.4;
    // laughing eyes: the pill flattens to a line, then the line bends into an arc (a morph, never two eyes at once)
    // the flat-line middle of the morph is crossed in ~2 frames of the 6-frame expression blend
    const ua = clamp01((fm.arcs - 0.35) / 0.3);
    const arc = ua * ua * (3 - 2 * ua);
    if (arc < 0.5) {
      const hh = Math.max(6, h * (1 - 2 * arc));
      return <rect key={i} x={ex - w / 2} y={ey - hh / 2} width={w} height={hh} rx={Math.min(w, hh) / 2} fill={pal.ink} />;
    }
    const u = (arc - 0.5) * 2;
    return <path key={i} d={`M ${ex - 13} ${ey + 3 + 3 * u} Q ${ex} ${ey + 3 - 21 * u} ${ex + 13} ${ey + 3 + 3 * u}`} fill="none" stroke={pal.ink} strokeWidth={FACE_W + 0.5} strokeLinecap="round" />;
  };
  const brow = (cx: number, dy: number, rot: number, i: number) => (
    <line key={i} x1={cx - 15} y1={0} x2={cx + 15} y2={0} stroke={pal.ink} strokeWidth={FACE_W} strokeLinecap="round" transform={`translate(${gx * 0.4} ${EYE_Y - 40 + dy + gy * 0.3}) rotate(${rot} ${cx} 0)`} />
  );

  // mouth
  const a = MOUTHS[s.mouthA];
  const b = MOUTHS[s.mouthB];
  const mp = lerpArr(a, b, clamp01(s.mouthMix)).map((v, i) => (i <= 2 ? v * 1.25 : v));
  const mw = mp[0] * (1 + smileAmt * 0.06);
  const lift = fm.lift + smileAmt * 10 - shut * 3;
  const skew = fm.skew + s.smirk * 6;
  const extra = fm.extraOpen * (mp[2] > 10 ? 0.7 : 0.25) * (s.mouthB === 'X' || s.mouthB === 'A' ? 0 : 1);
  const topPk = mp[1];
  const botPk = mp[2] + extra;
  const q = 0.3 + 0.7 * mp[3];
  const cy = MOUTH_Y - lift;
  const yl = cy + skew;
  const yr = cy - skew;
  const ym = (yl + yr) / 2;
  const x0 = -mw / 2;
  const x1 = mw / 2;
  const topC = ym + topPk / 0.75;
  const botC = ym + botPk / 0.75;
  const mouthD = `M ${x0} ${yl} C ${x0 * q} ${topC} ${x1 * q} ${topC} ${x1} ${yr} C ${x1 * q} ${botC} ${x0 * q} ${botC} ${x0} ${yl} Z`;
  const teethH = 11 * mp[4];
  const teethY = ym + topPk * 0.75 - 1;
  const tongueCy = ym + lerp(botPk * 0.62, topPk * 0.75 + teethH + 7, mp[7]);
  const tongueR = 10 + 5 * mp[6];

  const stack = [
    { dx: 10, dy: 8, rot: 5 },
    { dx: -8, dy: 12, rot: -4 },
  ];

  return (
    <g transform={`translate(${shiftX} ${slideY + hop}) rotate(${tilt} ${CX} ${BASE}) translate(${CX} ${BASE}) scale(${S}) translate(${-CX} ${-BASE})`}>
      <g transform={`translate(${CX} ${BASE}) scale(${sx} ${sy}) translate(${-CX} ${-BASE})`}>
        {/* the two cards stacked behind, as in the scenes */}
        {stack.map((st, i) => (
          <rect
            key={i}
            x={cardL + st.dx}
            y={TOP + st.dy}
            width={CW}
            height={CH}
            rx={RAD}
            fill={col.back}
            stroke={col.edge}
            strokeWidth={BORDER}
            opacity={0.7}
            transform={`rotate(${st.rot} ${CX} ${TOP + CH / 2})`}
          />
        ))}
        <rect x={cardL} y={TOP} width={CW} height={CH} rx={RAD} fill={col.card} stroke={col.edge} strokeWidth={BORDER} />
        {/* chrome: mono label, recording dot, pager */}
        <text x={cardL + 20} y={TOP + 36} fontFamily={FONTS.mono} fontSize={17} fill={pal.muted} letterSpacing={0.4}>
          {'// host'}
        </text>
        <circle cx={cardR - 26} cy={TOP + 30} r={8} fill={pal.accent} />
        {[-14, 0, 14].map((d, i) => (
          <circle key={i} cx={CX + d} cy={BASE - 22} r={i === 1 ? 4.5 : 3.6} fill={i === 1 ? pal.accent : pal.muted} opacity={i === 1 ? 1 : 0.6} />
        ))}
        {/* face */}
        <g transform={`translate(${faceX} ${faceY})`}>
          {eye(CX - EYE_DX, eyeHL, 0)}
          {eye(CX + EYE_DX, eyeHR, 1)}
          {brow(CX - EYE_DX, bl, fm.tiltL, 0)}
          {brow(CX + EYE_DX, br, fm.tiltR, 1)}
          <g transform={`translate(${CX} 0)`}>
            <defs>
              <clipPath id={`m${uid}`}>
                <path d={mouthD} />
              </clipPath>
            </defs>
            <path d={mouthD} fill={col.mouthFill} />
            <g clipPath={`url(#m${uid})`}>
              <rect x={x0 - 4} y={teethY} width={mw + 8} height={teethH} fill={col.teeth} />
              <ellipse cx={0} cy={tongueCy} rx={tongueR} ry={tongueR * 0.62} fill={pal.accent} opacity={clamp01(mp[6] * 1.4)} />
              <line x1={x0} y1={teethY + teethH} x2={x1} y2={teethY + teethH} stroke={col.mouthFill} strokeWidth={4} opacity={mp[5]} />
            </g>
            <path d={mouthD} fill="none" stroke={pal.ink} strokeWidth={FACE_W} strokeLinejoin="round" strokeLinecap="round" />
          </g>
        </g>
      </g>
      {/* arms and mittens in front of the card */}
      {drawArm(L, 'L')}
      {drawArm(R, 'R')}
    </g>
  );
};

// Raised and pulled left from the old figure's anchor: the card sits right under the scene cards (it points at them) and
// stays clear of the platform's bottom caption band and right action column.
// A big move (upper arm or forearm turning by more than 90 degrees) takes the slower spring of anim.ts, so a hand
// travelling from the hip to above the card arcs over ~10 frames instead of flicking in 3.
const isBigMove = (from: Pose, to: Pose): boolean => {
  const turn = (d: number) => Math.abs(((((d + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) - Math.PI);
  return (['L', 'R'] as const).some((sd) => {
    const a = POSES[from]?.[sd];
    const b = POSES[to]?.[sd];
    if (!a || !b) return false;
    const sx = sd === 'L' ? -SHOULDER_DX : SHOULDER_DX;
    const upper = (p: ArmP) => Math.atan2(p[1] - SHOULDER_Y, p[0] - sx);
    const fore = (p: ArmP) => Math.atan2(p[3] - p[1], p[2] - p[0]);
    return Math.max(turn(upper(b) - upper(a)), turn(fore(b) - fore(a))) > Math.PI / 2;
  });
};

export const LOOK: LookDef = { Figure, shadow: true, label: 'card', place: { dx: -40, dy: -150 }, isBigMove };
