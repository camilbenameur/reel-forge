// Look "ink": a friendly flat cartoon presenter drawn like the reel's line-art icons: thick ink outlines, flat fills,
// one accent (the sweater), rubber-hose arms ending in round white gloves. The figure is a pure function of the state.
import React from 'react';
import type { Expression, Pose } from '../../core/types';
import type { LookDef, LookProps } from './types';
import { InkHand, type HandP } from './ink-hand';
import { Mouth, MOUTHS, mixMouth } from './ink-face';

const OL = 6; // outline width of the big shapes

// ---- gestures ---------------------------------------------------------------------------------------------------
const H = {
  relaxed: (rot: number, size = 1): HandP => ({ rot, ext: [0.6, 0.6, 0.55, 0.5], th: 0.55, thAng: 38, spread: 0.45, size }),
  point: (rot: number, size = 1.05): HandP => ({ rot, ext: [1, 0, 0, 0], th: 0.15, thAng: 60, spread: 0, size }),
  open: (rot: number, size = 1.05): HandP => ({ rot, ext: [1, 1, 1, 1], th: 1, thAng: 52, spread: 1, size }),
  fist: (rot: number, size = 1.05): HandP => ({ rot, ext: [0, 0, 0, 0], th: 0.2, thAng: 62, spread: 0, size }),
  thumb: (rot: number, size = 1.1): HandP => ({ rot, ext: [0, 0, 0, 0], th: 1, thAng: 4, spread: 0, size }),
};

interface ArmP {
  x: number; // palm centre
  y: number;
  b: number; // bend of the noodle (px, sign = side of the bulge)
  hand: HandP;
}
interface PoseP {
  L: ArmP; // arm on the left of the screen
  R: ArmP;
}

const SL = { x: 252, y: 440 };
const SR = { x: 348, y: 440 };
const REST_L: ArmP = { x: 170, y: 590, b: 34, hand: H.relaxed(176) };
const REST_R: ArmP = { x: 430, y: 590, b: -34, hand: H.relaxed(-176) };

const POSES: Record<Pose, PoseP> = {
  neutral: { L: REST_L, R: REST_R },
  'point-up': { L: { x: 196, y: 292, b: 34, hand: H.point(4, 1.15) }, R: REST_R },
  'point-scene': { L: { x: 140, y: 374, b: 34, hand: H.point(-54, 1.15) }, R: REST_R },
  wave: { L: { x: 176, y: 286, b: 36, hand: H.open(-6, 1.1) }, R: REST_R },
  'thumbs-up': { L: { x: 170, y: 404, b: 40, hand: H.thumb(-4, 1.15) }, R: REST_R },
  thinking: { L: REST_L, R: { x: 342, y: 358, b: 22, hand: H.fist(-14, 0.95) } },
  facepalm: { L: { x: 252, y: 236, b: -74, hand: H.open(10, 1) }, R: REST_R },
  'arms-open': { L: { x: 132, y: 506, b: 36, hand: H.open(-72, 1.12) }, R: { x: 468, y: 506, b: -36, hand: H.open(72, 1.12) } },
  celebrate: { L: { x: 168, y: 290, b: 52, hand: H.fist(-14, 1.15) }, R: { x: 432, y: 290, b: -52, hand: H.fist(14, 1.15) } },
  'point-down': { L: { x: 142, y: 500, b: 26, hand: H.point(-172, 1.2) }, R: REST_R },
  'point-self': { L: REST_L, R: { x: 352, y: 514, b: -26, hand: H.point(-96, 1.1) } },
};

const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const lerpDeg = (a: number, b: number, k: number) => {
  let d = ((b - a + 540) % 360) - 180;
  return a + d * k;
};
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

const mixHand = (p: HandP, q: HandP, k: number): HandP => ({
  rot: lerpDeg(p.rot, q.rot, k),
  ext: [0, 1, 2, 3].map((i) => clamp01(lerp(p.ext[i], q.ext[i], k))) as HandP['ext'],
  th: clamp01(lerp(p.th, q.th, k)),
  thAng: lerp(p.thAng, q.thAng, k),
  spread: lerp(p.spread, q.spread, k),
  size: lerp(p.size, q.size, k),
});
const mixArm = (p: ArmP, q: ArmP, k: number): ArmP => ({
  x: lerp(p.x, q.x, k),
  y: lerp(p.y, q.y, k),
  b: lerp(p.b, q.b, k),
  hand: mixHand(p.hand, q.hand, k),
});

// ---- face --------------------------------------------------------------------------------------------------------
interface Face {
  lid: number;     // 0..1 half-closed upper lid (skeptical)
  arc: number;     // 0..1 eye turned into a happy arc
  big: number;     // eye size factor
  browL: number;   // brow raise (px, + = up)
  browR: number;
  tilt: number;    // brow tilt (px, + = outer end higher)
  lift: number;    // mouth corner raise
  liftSkew: number; // extra raise on the right corner
}
const FACES: Record<Expression, Face> = {
  neutral: { lid: 0, arc: 0, big: 1, browL: 0, browR: 0, tilt: 0, lift: 2, liftSkew: 0 },
  smile: { lid: 0, arc: 0, big: 1, browL: 2, browR: 2, tilt: 0, lift: 9, liftSkew: 0 },
  surprised: { lid: 0, arc: 0, big: 1.22, browL: 11, browR: 11, tilt: 0, lift: 0, liftSkew: 0 },
  skeptical: { lid: 0.42, arc: 0, big: 1, browL: -3, browR: 9, tilt: -3, lift: 0, liftSkew: 7 },
  laugh: { lid: 0, arc: 1, big: 1, browL: 6, browR: 6, tilt: 0, lift: 13, liftSkew: 0 },
  wink: { lid: 0, arc: 0, big: 1, browL: 2, browR: 2, tilt: 0, lift: 9, liftSkew: 2 },
};
const REST_MOUTH: Record<Expression, keyof typeof MOUTHS> = { neutral: 'X', smile: 'X', surprised: 'E', skeptical: 'X', laugh: 'D', wink: 'X' };

const Figure: React.FC<LookProps> = ({ state: s, pal, theme }) => {
  const uid = React.useId().replace(/[^a-zA-Z0-9]/g, '');
  const night = theme === 'night';
  const skin = night ? pal.ink : pal.card; // the face stays light on both themes, the drawing lines stay dark in night
  const line = night ? pal.bg : pal.ink;
  const sweater = pal.accent;
  const swLine = line;
  const calm = s.calm;

  // --- global motion ---
  const squash = 1 - s.bounce;
  const gx = 1 + 0.045 * squash;
  const gy = 1 - 0.06 * squash;
  const rootT = `translate(0 ${(1 - s.slide) * 720}) rotate(${s.sway * 0.9} 300 700) translate(300 660) scale(${gx} ${gy}) translate(-300 -660)`;

  // --- arms ---
  const mixK = s.prevPose ? s.poseMix : 1;
  const from = POSES[s.prevPose ?? s.pose];
  const to = POSES[s.pose];
  const wv = (s.pose === 'wave' ? clamp01(s.poseMix) : 0) + (s.prevPose === 'wave' ? 1 - clamp01(s.poseMix) : 0);
  const poke = (s.pose === 'point-down' ? clamp01(s.poseMix) : 0) + (s.prevPose === 'point-down' ? 1 - clamp01(s.poseMix) : 0);
  const arm = (side: 'L' | 'R'): ArmP => {
    const a = mixArm(from[side], to[side], mixK);
    const ph = side === 'L' ? 0 : 1.9;
    const dr = calm * 1;
    const rest = side === 'L' ? 1 : 1;
    void rest;
    const out: ArmP = {
      ...a,
      x: a.x + Math.sin(s.t * 1.7 + ph) * 3 * dr,
      y: a.y + Math.cos(s.t * 1.3 + ph) * 3.5 * dr + s.breathe * 1.5,
      hand: { ...a.hand, rot: a.hand.rot },
    };
    if (side === 'L') {
      out.hand = { ...out.hand, rot: out.hand.rot + Math.sin(s.t * 9) * 13 * wv * calm };
      out.x += Math.sin(s.t * 6) * 3 * wv * calm;
      out.y += Math.sin(s.t * 5.2) * 5 * poke * calm;
    }
    return out;
  };
  const aL = arm('L');
  const aR = arm('R');

  const armPath = (S: { x: number; y: number }, a: ArmP, wob: number) => {
    const dx = a.x - S.x;
    const dy = a.y - S.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len;
    const ny = dx / len;
    const c1x = S.x + dx * 0.32 + nx * a.b;
    const c1y = S.y + dy * 0.32 + ny * a.b;
    const c2x = S.x + dx * 0.7 + nx * (a.b * 0.45 + wob);
    const c2y = S.y + dy * 0.7 + ny * (a.b * 0.45 + wob);
    return `M${S.x} ${S.y} C${c1x.toFixed(1)} ${c1y.toFixed(1)} ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${a.x.toFixed(1)} ${a.y.toFixed(1)}`;
  };
  const AW = 29;
  const Arm: React.FC<{ S: { x: number; y: number }; a: ArmP; side: 1 | -1; wob: number }> = ({ S, a, side, wob }) => (
    <g>
      <path d={armPath(S, a, wob)} fill="none" stroke={swLine} strokeWidth={AW + OL * 2} strokeLinecap="round" />
      <path d={armPath(S, a, wob)} fill="none" stroke={sweater} strokeWidth={AW} strokeLinecap="round" />
      <circle cx={S.x} cy={S.y} r={AW / 2 + OL + 3} fill={sweater} />
      <InkHand x={a.x} y={a.y} hand={a.hand} side={side} fill={skin} stroke={line} ow={5} />
    </g>
  );

  // --- head / face ---
  const hx = 300 + s.gaze.x * 0.25;
  const dip = (1 - s.bounce) * 8;
  const hy = 278 + s.nod * 7 + dip + s.breathe * 1.2;
  const headRot = s.sway * 0.7 + s.nod * 1.5;

  const fx = FACES[s.expression];
  const smileAmt = clamp01(s.smile);
  const smirk = clamp01(s.smirk);
  const closeL = clamp01(s.blink);
  const closeR = clamp01(Math.max(s.blink, s.wink));
  const arcL = fx.arc;
  const arcR = Math.max(fx.arc, clamp01(s.wink) * 0.9);

  const eye = (sx: -1 | 1) => {
    const close = sx === -1 ? closeL : closeR;
    const arcA = sx === -1 ? arcL : arcR;
    const big = fx.big;
    const rx = 10 * (1 + (big - 1) * 0.6);
    const ry0 = 13.5 * big * (1 - 0.1 * smileAmt);
    const ry = Math.max(1.5, ry0 * (1 - close * 0.96) * (1 - arcA));
    const cx = sx * 33 + s.gaze.x * 0.55;
    const cy = -2 + s.gaze.y * 0.5;
    const lidPx = fx.lid * ry * 2;
    const clipId = `${uid}e${sx}`;
    return (
      <g key={sx}>
        <clipPath id={clipId}><rect x={cx - 20} y={cy - ry + lidPx} width={40} height={ry * 2 + 4} /></clipPath>
        <g clipPath={`url(#${clipId})`} opacity={1 - arcA * 0.0}>
          <ellipse cx={cx} cy={cy} rx={rx} ry={ry} fill={line} stroke={line} strokeWidth={ry < 3 ? 4 : 0} />
          {ry > 5 && <circle cx={cx - 2.8 + s.gaze.x * 0.15} cy={cy - 3.6} r={3.3 * Math.min(1, ry / 11)} fill={pal.card} />}
        </g>
        {lidPx > 0.5 && <line x1={cx - rx - 1} y1={cy - ry + lidPx} x2={cx + rx + 1} y2={cy - ry + lidPx - sx * -1.5} stroke={line} strokeWidth={5.5} strokeLinecap="round" />}
        {arcA > 0.02 && (
          <path d={`M${cx - 10} ${cy + 4} Q${cx} ${cy - 11} ${cx + 10} ${cy + 4}`} fill="none" stroke={line} strokeWidth={6.5} strokeLinecap="round" opacity={clamp01(arcA * 1.4)} />
        )}
      </g>
    );
  };

  const brow = (sx: -1 | 1) => {
    const base = sx === -1 ? fx.browL : fx.browR;
    const up = base + s.brow * 8 + (sx === 1 ? smirk * 7 : smirk * 1);
    const cx = sx * 33 + s.gaze.x * 0.4;
    const y = -31 - up + s.gaze.y * 0.3;
    const t = fx.tilt * sx * -1; // outer end higher when tilt > 0
    return (
      <path key={sx} d={`M${cx - 12} ${y + 3 + t * 0.5} Q${cx} ${y - 5} ${cx + 12} ${y + 3 - t * 0.5}`} fill="none" stroke={line} strokeWidth={6.5} strokeLinecap="round" />
    );
  };

  // --- mouth ---
  const eff = (m: keyof typeof MOUTHS) => (m === 'X' ? REST_MOUTH[s.expression] : m);
  const mouth = mixMouth(MOUTHS[eff(s.mouthA)], MOUTHS[eff(s.mouthB)], clamp01(s.mouthMix));
  const lift = fx.lift + smileAmt * 5 + smirk * 3;
  const liftR = lift + fx.liftSkew + smirk * 5;
  const liftL = lift - fx.liftSkew * 0.3 - smirk * 1;
  const mxShift = smirk * 3 + s.gaze.x * 0.4;

  return (
    <g transform={rootT}>
      {/* neck + body */}
      <g transform={`translate(0 ${s.breathe * 1.5})`}>
        <rect x={279} y={340} width={42} height={80} rx={10} fill={skin} stroke={line} strokeWidth={OL} />
        <path
          d="M204 800 L216 466 C218 424 234 398 262 390 C276 386 282 408 300 408 C318 408 324 386 338 390 C366 398 382 424 384 466 L396 800 Z"
          fill={sweater}
          stroke={swLine}
          strokeWidth={OL}
          strokeLinejoin="round"
        />
        <path d="M268 392 C276 420 324 420 332 392" fill="none" stroke={swLine} strokeWidth={OL} strokeLinecap="round" />
      </g>

      {/* head */}
      <g transform={`rotate(${headRot} 300 356)`}>
        <g transform={`translate(${hx - 300} ${hy - 278})`}>
          <g transform="translate(300 278)">
            {/* tufts behind the head */}
            <path d="M-4 -68 C-22 -104 8 -128 46 -116 C30 -108 26 -92 22 -68 Z" fill={line} stroke={line} strokeWidth={5} strokeLinejoin="round" />
            <path d="M-28 -66 C-44 -92 -28 -108 -8 -106 C-12 -96 -12 -84 -12 -66 Z" fill={line} stroke={line} strokeWidth={5} strokeLinejoin="round" />
            {/* ears */}
            <circle cx={-82} cy={6} r={15} fill={skin} stroke={line} strokeWidth={OL} />
            <circle cx={82} cy={6} r={15} fill={skin} stroke={line} strokeWidth={OL} />
            <rect x={-82} y={-75} width={164} height={150} rx={74} ry={68} fill={skin} stroke={line} strokeWidth={OL} />
            {/* cheeks */}
            <ellipse cx={-52} cy={22} rx={11} ry={7} fill={pal.accent} opacity={night ? 0.55 : 0.35} />
            <ellipse cx={52} cy={22} rx={11} ry={7} fill={pal.accent} opacity={night ? 0.55 : 0.35} />
            {eye(-1)}
            {eye(1)}
            {brow(-1)}
            {brow(1)}
            <g transform={`translate(${mxShift} 38) scale(1.3)`}>
              <Mouth id={`${uid}m`} m={mouth} liftL={liftL} liftR={liftR} inner={line} tongue={pal.accent} teeth="#FFFFFF" stroke={line} sw={4.6} />
            </g>
          </g>
        </g>
      </g>

      {/* arms and gloves over everything */}
      <Arm S={SL} a={aL} side={1} wob={Math.sin(s.t * 2.1) * 5 * calm} />
      <Arm S={SR} a={aR} side={-1} wob={Math.sin(s.t * 2.1 + 2) * 5 * calm} />
    </g>
  );
};

export const LOOK: LookDef = { Figure, shadow: false, label: 'ink' };
