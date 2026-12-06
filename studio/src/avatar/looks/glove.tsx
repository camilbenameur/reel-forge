// Look "glove": no face, the presenter is a big white cartoon glove on an accent-colored sleeve that enters from the
// bottom-right. Every pose is a parameter set (position, tilt, finger curls, thumb) that is blended between the previous
// and the current pose; the lip sync drives a small flex of the fingers and a bob of the hand.
import React from 'react';
import type { MouthShape, Pose } from '../../core/types';
import type { FigureState } from '../anim';
import type { LookDef, LookProps } from './types';
import { GloveHand, type GloveGeom } from './glove-hand';

interface PP {
  x: number; y: number; rot: number; sc: number;       // wrist position in the box, tilt (deg), size
  c0: number; c1: number; c2: number; c3: number;      // finger curls
  sp: number;                                          // finger fan
  t1: number; t2: number; tl: number; tr: number;       // thumb
  fl: number; fr: number; ring: number;                // foreshortened index
  wave: number; bob: number; shake: number; tap: number; pump: number; // idle motion amplitudes
  talk: number;                                        // how much the fingers flex with the voice
  h2: number; x2: number; y2: number; r2: number;      // second glove (0 = absent)
  dots: number; lines: number; rays: number;           // accessories: thought dots, shake marks, "me" rays
}

const base: PP = {
  x: 405, y: 585, rot: -6, sc: 1.5,
  c0: 0, c1: 0, c2: 0, c3: 0, sp: 0, t1: 50, t2: 32, tl: 1, tr: 1, fl: 1, fr: 1, ring: 0,
  wave: 0, bob: 5, shake: 0, tap: 0, pump: 0, talk: 1,
  h2: 0, x2: 105, y2: 585, r2: 6, dots: 0, lines: 0, rays: 0,
};
const TUCK = { t1: -78, t2: -125 };
const mk = (o: Partial<PP>): PP => ({ ...base, ...o });

const POSES: Record<Pose, PP> = {
  neutral: mk({ x: 410, y: 530, c0: 0.05, c1: 0.09, c2: 0.14, c3: 0.2, sp: 7 }),
  'point-up': mk({ x: 415, y: 540, rot: 5, c1: 1, c2: 1, c3: 1, ...TUCK, bob: 3, talk: 0.15 }),
  'point-scene': mk({ x: 445, y: 545, rot: -40, sc: 1.55, c1: 1, c2: 1, c3: 1, ...TUCK, bob: 3, talk: 0.15 }),
  'thumbs-up': mk({ x: 405, y: 545, rot: -3, sc: 1.5, c0: 1, c1: 1, c2: 1, c3: 1, t1: 26, t2: 12, tl: 1.25, tr: 1.3, bob: 4, talk: 0.15 }),
  wave: mk({ x: 400, y: 540, rot: 0, c0: 0.02, c1: 0.02, c2: 0.04, c3: 0.06, sp: 10, t1: 58, t2: 40, wave: 13, bob: 2 }),
  facepalm: mk({ x: 425, y: 420, rot: -125, c0: 0.28, c1: 0.2, c2: 0.22, c3: 0.3, sp: 20, t1: 40, t2: 25, shake: 1, lines: 1, bob: 1, talk: 0.8 }),
  thinking: mk({ x: 425, y: 420, rot: 14, c0: 0.02, c1: 1, c2: 1, c3: 1, ...TUCK, tap: 1.6, dots: 1, bob: 2, talk: 0.3 }),
  'arms-open': mk({ x: 395, y: 540, rot: 20, c0: 0.06, c1: 0.06, c2: 0.08, c3: 0.1, sp: 14, t1: 55, t2: 40, h2: 1, x2: 165, y2: 540, r2: -20, bob: 4 }),
  celebrate: mk({ x: 430, y: 450, rot: 12, c0: 1, c1: 1, c2: 1, c3: 1, ...TUCK, pump: 1, h2: 1, x2: 150, y2: 450, r2: -12, bob: 2, talk: 0.15 }),
  'point-down': mk({ x: 330, y: 250, rot: -172, sc: 1.4, c1: 1, c2: 1, c3: 1, ...TUCK, bob: 3, talk: 0.15 }),
  'point-self': mk({ x: 370, y: 570, rot: -4, sc: 1.75, c1: 1, c2: 1, c3: 1, ...TUCK, fl: 0.35, fr: 1.55, ring: 1, rays: 1, bob: 3, talk: 0.15 }),
};

// mouth shape -> flex of the hand: per-finger curl delta, fan delta, thumb delta, rise of the hand
interface Flex { d: [number, number, number, number]; sp: number; th: number; up: number }
const FLEX: Record<MouthShape, Flex> = {
  X: { d: [0, 0, 0, 0], sp: 0, th: 0, up: 0 },
  A: { d: [0.16, 0.16, 0.16, 0.16], sp: -4, th: -8, up: -2 },
  B: { d: [0.06, 0.06, 0.08, 0.1], sp: 3, th: 0, up: 1 },
  C: { d: [0, 0, 0.02, 0.04], sp: 9, th: 6, up: 3 },
  D: { d: [-0.08, -0.08, -0.06, -0.04], sp: 17, th: 14, up: 7 },
  E: { d: [0.16, 0.2, 0.22, 0.24], sp: 2, th: -6, up: 3 },
  F: { d: [0.3, 0.34, 0.34, 0.3], sp: -6, th: -14, up: 2 },
  G: { d: [0, 0, 0.35, 0.45], sp: 2, th: 4, up: 1 },
  H: { d: [-0.05, 0.2, 0.2, 0.2], sp: 6, th: 8, up: 3 },
};

const lerp = (a: number, b: number, m: number) => a + (b - a) * m;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const TAU = Math.PI * 2;
const dirv = (deg: number): [number, number] => [Math.sin((deg * Math.PI) / 180), -Math.cos((deg * Math.PI) / 180)];

const blendPose = (s: FigureState): PP => {
  const a = POSES[s.prevPose ?? s.pose];
  const b = POSES[s.pose];
  const m = s.prevPose ? s.poseMix : 1;
  const out = { ...b };
  for (const k of Object.keys(b) as (keyof PP)[]) out[k] = lerp(a[k], b[k], m);
  return out;
};

interface HandDraw {
  geom: GloveGeom;
  x: number; y: number; rot: number; sx: number; sy: number;
  wave: number; // 0..1 visibility of marks
  sparks: number;
}

const A_MAIN: [number, number] = [540, 810];
const A_SECOND: [number, number] = [-20, 810];
const SLEEVE_W = 76;
const OL = 8;   // outline, local units
const SW = 5.5; // inner line, local units

const Sleeve: React.FC<{ from: [number, number]; to: [number, number]; rot: number; pal: LookProps['pal']; ink: string }> = ({ from, to, rot, pal, ink }) => {
  const dist = Math.hypot(to[0] - from[0], to[1] - from[1]);
  const back = dirv(rot + 180);
  const k = Math.min(0.4 * dist, 130);
  const c1: [number, number] = [from[0] + (to[0] - from[0]) * 0.05, from[1] - 0.45 * (from[1] - to[1])];
  const c2: [number, number] = [to[0] + back[0] * k, to[1] + back[1] * k];
  const d = `M${from[0]} ${from[1]} C${c1[0]} ${c1[1]} ${c2[0]} ${c2[1]} ${to[0]} ${to[1]}`;
  // a fold crease near the cuff: point and normal at t = 0.9 of the curve
  const t = 0.88;
  const u = 1 - t;
  const px = u * u * u * from[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * to[0];
  const py = u * u * u * from[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * to[1];
  const tx = 3 * u * u * (c1[0] - from[0]) + 6 * u * t * (c2[0] - c1[0]) + 3 * t * t * (to[0] - c2[0]);
  const ty = 3 * u * u * (c1[1] - from[1]) + 6 * u * t * (c2[1] - c1[1]) + 3 * t * t * (to[1] - c2[1]);
  const tl = Math.hypot(tx, ty) || 1;
  const nx = -ty / tl;
  const ny = tx / tl;
  const w = SLEEVE_W / 2;
  const crease = (off: number, a: number, b: number) =>
    `M${px - (tx / tl) * off + nx * a} ${py - (ty / tl) * off + ny * a} Q${px - (tx / tl) * (off - 7) + nx * ((a + b) / 2)} ${py - (ty / tl) * (off - 7) + ny * ((a + b) / 2)} ${px - (tx / tl) * off + nx * b} ${py - (ty / tl) * off + ny * b}`;
  return (
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} stroke={ink} strokeWidth={SLEEVE_W + 2 * OL} />
      <path d={d} stroke={pal.accent} strokeWidth={SLEEVE_W} />
      <path d={crease(0, w - 30, w - 4)} stroke={ink} strokeWidth={SW} />
    </g>
  );
};

const Marks: React.FC<{ ink: string; accent: string; lines: number; sparks: number; rays: number; tip: [number, number]; sw: number }> = ({ ink, accent, lines, sparks, rays, tip, sw }) => (
  <g fill="none" strokeLinecap="round">
    {lines > 0.02 && (
      <g stroke={ink} strokeWidth={sw} opacity={clamp(lines, 0, 1)}>
        <path d="M-62 -112 Q-74 -92 -64 -72" />
        <path d="M-72 -122 Q-90 -92 -76 -62" />
        <path d="M62 -112 Q74 -92 64 -72" />
        <path d="M72 -122 Q90 -92 76 -62" />
      </g>
    )}
    {sparks > 0.02 && (
      <g stroke={accent} strokeWidth={sw * 1.25} opacity={clamp(sparks, 0, 1)}>
        {[-42, 0, 42].map((a) => {
          const d = dirv(a);
          return <path key={a} d={`M${d[0] * 24} ${-168 + d[1] * 24} L${d[0] * 42} ${-168 + d[1] * 42}`} />;
        })}
      </g>
    )}
    {rays > 0.02 && (
      <g stroke={accent} strokeWidth={sw * 1.3} opacity={clamp(rays, 0, 1)}>
        {[-100, -55, -10, 35].map((a) => {
          const d = dirv(a);
          return <path key={a} d={`M${tip[0] + d[0] * 30} ${tip[1] + d[1] * 30} L${tip[0] + d[0] * 46} ${tip[1] + d[1] * 46}`} />;
        })}
      </g>
    )}
  </g>
);

const Figure: React.FC<LookProps> = ({ state: s, pal, theme }) => {
  // night: a dark glove with a light outline, like the night cards (a black outline would vanish on the black background)
  const ink = theme === 'night' ? pal.line : '#0A0A0A';
  const fill = theme === 'night' ? pal.card : '#FFFFFF';
  const colors = { fill, ink, accent: pal.accent };
  const P = blendPose(s);
  const t = s.t;
  const calm = s.calm;
  const w = clamp(s.mouthMix, 0, 1);
  const fa = FLEX[s.mouthA];
  const fb = FLEX[s.mouthB];
  const flex: Flex = {
    d: [0, 1, 2, 3].map((i) => lerp(fa.d[i], fb.d[i], w)) as Flex['d'],
    sp: lerp(fa.sp, fb.sp, w),
    th: lerp(fa.th, fb.th, w),
    up: lerp(fa.up, fb.up, w),
  };

  const ex = s.expression;
  const surprised = ex === 'surprised' ? 1 : 0;
  const skeptical = ex === 'skeptical' ? 1 : 0;
  const laugh = ex === 'laugh' ? 1 : 0;
  const smile = Math.max(ex === 'smile' ? 1 : 0, s.smile);
  const wink = clamp(s.wink, 0, 1);

  const sq = 1 - clamp(s.bounce, 0, 1.2);
  const sx = 1 + 0.1 * sq;
  const sy = 1 - 0.12 * sq;

  const build = (phase: number, mirror: boolean): HandDraw & { tip: [number, number] } => {
    const wob = Math.sin(TAU * 0.5 * t + phase);
    let rot = P.rot * (mirror ? 1 : 1);
    rot += s.sway * 1.8 * calm + P.wave * Math.sin(TAU * 1.9 * t + phase) * calm;
    rot += skeptical * (9 + 5 * Math.sin(TAU * 0.3 * t)) + laugh * 3.5 * Math.sin(TAU * 7 * t) - 12 * wink;
    rot += P.tap * 3 * Math.sin(TAU * 2.6 * t);
    let x = P.x + P.shake * 2.6 * Math.sin(TAU * 8 * t + phase) * calm + s.gaze.x * 0.5;
    let y = P.y + (s.breathe * 3 + P.bob * wob) * calm + s.nod * 8 - s.brow * 5 - smile * 2;
    y -= P.pump * 16 * (0.5 - 0.5 * Math.cos(TAU * 2.4 * t + phase)) * calm;
    y += laugh * 4 * Math.abs(Math.sin(TAU * 3.5 * t));
    y -= flex.up * (0.4 + 0.5 * P.talk + 0.35) * 0.9;
    const tw = P.talk;
    const curls = [P.c0, P.c1, P.c2, P.c3].map((c, i) => {
      let v = c + flex.d[i] * tw * (1 - clamp(c, 0, 1));
      if (i === 0) v += P.tap * 0.32 * (0.5 - 0.5 * Math.cos(TAU * 2.6 * t));
      if (c < 0.5) v -= surprised * 0.5 * v;
      v += skeptical * 0.12 * (1 - clamp(c, 0, 1));
      if (i >= 1) v += wink * 0.3 * (1 - clamp(c, 0, 1));
      return clamp(v, -0.05, 1.05);
    }) as GloveGeom['curl'];
    const open = 1 - clamp((P.c1 + P.c2) / 2, 0, 1);
    const spread = P.sp + flex.sp * tw + surprised * 13 * open + smile * 2.5 * open + s.brow * 4 * open + laugh * 3 * open;
    const th1 = P.t1 + flex.th * tw * (P.t1 > 0 ? 1 : 0.2) - wink * 18 * (P.t1 > 0 ? 1 : 0) + surprised * 8 * (P.t1 > 0 ? 1 : 0);
    const geom: GloveGeom = { curl: curls, spread, th1, th2: P.t2, thLen: P.tl, thR: P.tr, fl: P.fl, fr: P.fr, ring: P.ring };
    const sc = P.sc * 1.22 * (1 + 0.012 * flex.up + surprised * 0.05);
    return {
      geom, x, y, rot, sx: sc * sx, sy: sc * sy, wave: 0, sparks: wink,
      tip: [-30, -88 - 59 * P.fl],
    };
  };

  const main = build(0, false);
  const hasSecond = P.h2 > 0.02;
  const second = hasSecond ? build(Math.PI, true) : null;
  const k2 = 1 - clamp(P.h2, 0, 1);

  const second2 = second && {
    ...second,
    x: lerp(P.x2, P.x2 - 70, k2) + (second.x - P.x),
    y: lerp(P.y2, P.y2 + 380, k2) + (second.y - P.y),
    rot: P.r2 + (second.rot - P.rot) * -1,
  };

  const hand = (h: HandDraw & { tip: [number, number] }, mirror: boolean, key: string) => (
    <g key={key} transform={`translate(${h.x} ${h.y}) rotate(${h.rot}) scale(${mirror ? -h.sx : h.sx} ${h.sy})`}>
      <GloveHand g={h.geom} c={colors} ol={OL / h.sy} sw={SW / h.sy} />
      <Marks ink={pal.line} accent={pal.accent} lines={P.lines} sparks={h.sparks} rays={P.rays} tip={h.tip} sw={SW / h.sy} />
    </g>
  );

  const wristOf = (h: HandDraw): [number, number] => {
    const d = dirv(h.rot);
    return [h.x - d[0] * 6 * h.sy, h.y - d[1] * 6 * h.sy];
  };

  // thought dots, rising next to the hand
  const dots = P.dots > 0.02 && (
    <g stroke={ink} strokeWidth={6} fill={pal.accent} opacity={clamp(P.dots, 0, 1)}>
      {[0, 1, 2].map((i) => {
        const ph = (t * 0.8 + i * 0.22) % 1;
        const pulse = 0.82 + 0.18 * Math.sin(TAU * ph);
        return <circle key={i} cx={P.x - 120 - i * 38} cy={P.y - 290 - i * 42} r={(9 + i * 5) * pulse} />;
      })}
    </g>
  );

  return (
    <g transform={`translate(0 ${(1 - clamp(s.slide, 0, 1)) * 720})`}>
      {second2 && (
        <g>
          <Sleeve from={A_SECOND} to={wristOf(second2)} rot={second2.rot} pal={pal} ink={ink} />
          {hand(second2, true, 'h2')}
        </g>
      )}
      <Sleeve from={A_MAIN} to={wristOf(main)} rot={main.rot} pal={pal} ink={ink} />
      {hand(main, false, 'h1')}
      {dots}
    </g>
  );
};

export const LOOK: LookDef = { Figure, shadow: false, label: 'glove' };
