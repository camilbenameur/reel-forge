// Look "screen": a small retro computer presents. The head is a monitor with a flat offset layer behind it (like the
// scene cards), the face is drawn on the dark screen in accent glyphs and the mouth is an equalizer row. The body is a
// slim hoodie, the arms are noodles ending in mittens. Flat colors only, thick outlines, no gradients.
import React from 'react';
import type { Expression, MouthShape, Pose } from '../../core/types';
import type { Palette } from '../../core/theme';
import type { LookDef, LookProps } from './types';
import { Mitten, type HandSpec } from './screen-hand';

type P = [number, number];

// ---- geometry --------------------------------------------------------------------------------------------------
const SH_L: P = [243, 424];
const SH_R: P = [357, 424];
const L1 = 118;
const L2 = 112;
const SW = 8; // outline width everywhere

interface ArmSpec {
  w: P;        // wrist target
  p: number;   // elbow side and amount (-1..1): along the normal of shoulder -> wrist
  bow?: number; // extra elbow bulge in px, for arms that are almost straight
  hand: HandSpec;
}
interface PoseSpec {
  L: ArmSpec;
  R: ArmSpec;
  front?: number; // 1: the arm is drawn in front of the head (hand on the face), per side
  frontSide?: 'L' | 'R';
}

const H0: HandSpec = { rot: 0, open: 0.3, idx: 0, tl: 14, tA: -35, size: 1, flip: 1 };
const hand = (o: Partial<HandSpec>, flip: 1 | -1 = 1): HandSpec => ({ ...H0, ...o, flip });

const REST_L: ArmSpec = { w: [214, 598], p: 0.3, bow: 4, hand: hand({ rot: 172 }, 1) };
const REST_R: ArmSpec = { w: [386, 598], p: -0.3, bow: 4, hand: hand({ rot: 188 }, -1) };

const POSES: Record<Pose, PoseSpec> = {
  neutral: { L: REST_L, R: REST_R },
  'point-up': {
    L: { w: [146, 338], p: -0.7, hand: hand({ rot: -6, open: 0, idx: 1, tl: 8, tA: -20, size: 1.05 }) },
    R: REST_R,
  },
  'point-scene': {
    L: { w: [112, 392], p: -0.7, hand: hand({ rot: -52, open: 0, idx: 1, tl: 8, tA: -20, size: 1.1 }) },
    R: REST_R,
  },
  wave: {
    L: { w: [132, 322], p: -0.8, hand: hand({ rot: 8, open: 1, idx: 0, tl: 24, tA: -52, size: 1.1 }) },
    R: REST_R,
  },
  'thumbs-up': {
    L: { w: [126, 380], p: -0.7, hand: hand({ rot: -8, open: 0, idx: 0, tl: 34, tA: -6, size: 1.1 }) },
    R: REST_R,
  },
  thinking: {
    L: REST_L,
    R: { w: [374, 396], p: 0.8, hand: hand({ rot: 10, open: 0, idx: 0, tl: 12, tA: -40, size: 1 }, -1) },
    front: 1,
    frontSide: 'R',
  },
  facepalm: {
    L: { w: [194, 204], p: -0.9, bow: 22, hand: hand({ rot: 14, open: 0.6, idx: 0, tl: 14, tA: 20, size: 1 }) },
    R: REST_R,
    front: 1,
    frontSide: 'L',
  },
  'arms-open': {
    L: { w: [128, 506], p: -0.35, hand: hand({ rot: -62, open: 1, idx: 0, tl: 22, tA: -40, size: 1.15 }) },
    R: { w: [472, 506], p: 0.35, hand: hand({ rot: 62, open: 1, idx: 0, tl: 22, tA: -40, size: 1.15 }, -1) },
  },
  celebrate: {
    L: { w: [118, 318], p: -0.8, hand: hand({ rot: 10, open: 0, idx: 0, tl: 14, tA: -30, size: 1.2 }) },
    R: { w: [482, 318], p: 0.8, hand: hand({ rot: -10, open: 0, idx: 0, tl: 14, tA: -30, size: 1.2 }, -1) },
  },
  'point-down': {
    L: { w: [150, 508], p: -0.45, hand: hand({ rot: 168, open: 0, idx: 1, tl: 8, tA: -20, size: 1.1 }) },
    R: REST_R,
  },
  'point-self': {
    L: REST_L,
    R: { w: [336, 512], p: -0.8, hand: hand({ rot: -84, open: 0, idx: 1, tl: 8, tA: -20, size: 1.05 }, -1) },
  },
};

const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

const lerpHand = (a: HandSpec, b: HandSpec, k: number): HandSpec => ({
  rot: lerp(a.rot, b.rot, k),
  open: lerp(a.open, b.open, k),
  idx: lerp(a.idx, b.idx, k),
  tl: lerp(a.tl, b.tl, k),
  tA: lerp(a.tA, b.tA, k),
  size: lerp(a.size, b.size, k),
  flip: b.flip,
});

interface ArmRender {
  s: P;
  e: P;
  w: P;
  hand: HandSpec;
}

// Two-bone arm with a soft elbow: the wrist target is lerped, the elbow sits on the normal of shoulder -> wrist by
// (p * (geometric height + bow)). The segments may stretch a little in a transition: they are noodles.
const solveArm = (s: P, a: ArmSpec, b: ArmSpec, k: number, drift: P, handRotDrift: number): ArmRender => {
  let w: P = [lerp(a.w[0], b.w[0], k) + drift[0], lerp(a.w[1], b.w[1], k) + drift[1]];
  const reach = L1 + L2 - 6;
  let dx = w[0] - s[0];
  let dy = w[1] - s[1];
  let d = Math.hypot(dx, dy) || 1;
  if (d > reach) {
    w = [s[0] + (dx / d) * reach, s[1] + (dy / d) * reach];
    dx = w[0] - s[0];
    dy = w[1] - s[1];
    d = reach;
  }
  const m = (L1 + L2) / 2;
  const h = Math.min(86, Math.sqrt(Math.max(0, m * m - (d / 2) * (d / 2))));
  const p = lerp(a.p, b.p, k);
  const bow = lerp(a.bow ?? 0, b.bow ?? 0, k);
  const off = p * (h + bow);
  const nx = -dy / d;
  const ny = dx / d;
  const e: P = [s[0] + dx / 2 + nx * off, s[1] + dy / 2 + ny * off];
  const hd = lerpHand(a.hand, b.hand, k);
  hd.rot += handRotDrift;
  return { s, e, w, hand: hd };
};

// ---- colors ------------------------------------------------------------------------------------------------------
interface Cols {
  body: string;
  bodyDark: string;
  line: string;
  detail: string;
  mitt: string;
  mittLine: string;
  bezel: string;
  side: string;
  screen: string;
  screenLine: string;
  glyph: string;
}
const colors = (pal: Palette, night: boolean): Cols => ({
  body: pal.accent,
  bodyDark: pal.accentDark,
  line: pal.line,
  detail: night ? pal.bg : pal.ink,
  mitt: night ? pal.ink : pal.card,
  mittLine: night ? pal.bg : pal.line,
  bezel: night ? '#1E1E1E' : pal.card,
  side: night ? '#2F2F2F' : '#DAD6CE',
  screen: night ? '#000000' : '#111111',
  screenLine: pal.line,
  glyph: pal.accent,
});

// ---- face --------------------------------------------------------------------------------------------------------
const SCR = { x: 192, y: 158, w: 216, h: 164 };
const EYE_Y = 214;
const EYE_DX = 52;
const MOUTH_Y = 282;
const BARS = 7;
const BAR_GAP = 24;

// per mouth shape: bar heights (symmetric around the mouth line) and bar width
const MOUTH: Record<MouthShape, { h: number[]; w: number }> = {
  X: { h: [5, 5, 5, 5, 5, 5, 5], w: 12 },
  A: { h: [5, 5, 5, 5, 5, 5, 5], w: 25 }, // closed: one continuous line
  B: { h: [8, 16, 22, 26, 22, 16, 8], w: 13 },
  C: { h: [14, 28, 38, 42, 38, 28, 14], w: 14 },
  D: { h: [26, 38, 46, 50, 46, 38, 26], w: 15 },
  E: { h: [4, 12, 30, 46, 30, 12, 4], w: 13 },
  F: { h: [3, 4, 18, 30, 18, 4, 3], w: 12 },
  G: { h: [12, 12, 12, 12, 12, 12, 12], w: 18 },
  H: { h: [8, 22, 30, 10, 30, 22, 8], w: 13 },
};

const expressionCurve = (e: Expression): number => (e === 'smile' ? 0.8 : e === 'laugh' ? 1 : e === 'wink' ? 0.7 : 0);

const Mouth: React.FC<{ s: LookProps['state']; glyph: string }> = ({ s, glyph }) => {
  const A = MOUTH[s.mouthA];
  const B = MOUTH[s.mouthB];
  const mix = clamp01(s.mouthMix);
  const curve = Math.max(expressionCurve(s.expression), s.smile * 0.7);
  const skew = s.smirk * 1.0 + (s.expression === 'skeptical' ? -0.9 : 0);
  const openBoost = s.expression === 'laugh' ? 1.25 : s.expression === 'surprised' ? 1.1 : 1;
  const bars: React.ReactNode[] = [];
  const openness = (lerp(A.h[3], B.h[3], mix) - 5) / 45;
  for (let i = 0; i < BARS; i++) {
    const c = i - 3;
    let h = lerp(A.h[i], B.h[i], mix) * (1 + (openBoost - 1) * clamp01(openness * 1.5 + 0.3));
    // equalizer shimmer: only when the mouth is open, deterministic
    h *= 1 + 0.07 * Math.sin(s.t * 17 + i * 1.9) * clamp01(openness * 2);
    h = Math.max(5, h);
    const w = lerp(A.w, B.w, mix);
    const cx = 300 + c * BAR_GAP + s.gaze.x * 0.25;
    const cy = MOUTH_Y - curve * 1.25 * c * c + skew * c * -2.6 + s.gaze.y * 0.25;
    bars.push(<rect key={i} x={cx - w / 2} y={cy - h / 2} width={w} height={h} rx={Math.min(w, h) / 2 > 6 ? 6 : Math.min(w, h) / 2} fill={glyph} />);
  }
  return <g>{bars}</g>;
};

const GLYPH_W = 13;

const Eye: React.FC<{ x: number; kind: Expression | 'cross'; blink: number; lift: number; look: P; right: boolean; glyph: string; fp: number }> = ({ x, kind, blink, lift, look, right, glyph, fp }) => {
  const cx = x + look[0];
  const cy = EYE_Y + look[1] - lift;
  const dir = right ? -1 : 1; // for > <: left eye points right
  const lid = clamp01(blink);
  // normal pill
  const sk = kind === 'skeptical';
  const pillH = lerp(sk && !right ? 11 : sk ? 34 : 40, 6, lid);
  const pillW = sk && !right ? 28 : 20;
  const norm = (
    <rect x={cx - pillW / 2} y={cy - pillH / 2 + 0} width={pillW} height={pillH} rx={Math.min(pillW, pillH) / 2} fill={glyph} />
  );
  let shape: React.ReactNode = norm;
  if (kind === 'smile' || kind === 'laugh') {
    const big = kind === 'laugh' ? 1.15 : 1;
    const y0 = cy + 10 * big;
    const half = 17 * big;
    shape = (
      <path
        d={`M ${cx - half} ${y0} L ${cx} ${y0 - 22 * big * (1 - lid * 0.7)} L ${cx + half} ${y0}`}
        fill="none"
        stroke={glyph}
        strokeWidth={GLYPH_W + (kind === 'laugh' ? 2 : 0)}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    );
  } else if (kind === 'surprised') {
    const r = 17 * (1 - lid * 0.7);
    shape = <circle cx={cx} cy={cy} r={Math.max(3, r)} fill="none" stroke={glyph} strokeWidth={10} />;
  }
  const cross = (
    <path
      d={`M ${cx - dir * 14} ${cy - 17} L ${cx + dir * 12} ${cy} L ${cx - dir * 14} ${cy + 17}`}
      fill="none"
      stroke={glyph}
      strokeWidth={GLYPH_W}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  );
  return (
    <g>
      <g opacity={1 - fp}>{shape}</g>
      {fp > 0.01 && <g opacity={fp}>{cross}</g>}
    </g>
  );
};

const FaceScreen: React.FC<{ s: LookProps['state']; c: Cols; night: boolean; facepalm: number }> = ({ s, c, night, facepalm }) => {
  const winkAmt = clamp01(s.wink);
  const lidBase = clamp01(s.blink);
  const lift = s.brow * 5 + (s.expression === 'surprised' ? 6 : 0);
  const gx = clamp01(1 - Math.abs(s.gaze.x) / 40) * s.gaze.x * 1.1;
  const gy = s.gaze.y * 1.1;
  const look: P = [gx, gy];
  const lidR = Math.max(lidBase, winkAmt);
  const lidL = lidBase;
  const eyeKind = s.expression === 'wink' ? 'neutral' : s.expression;
  const fp = facepalm;
  const brows = s.brow + (s.smirk > 0 ? s.smirk * 0.8 : 0) + (s.expression === 'surprised' ? 1 : 0) + (s.expression === 'skeptical' ? 0.6 : 0);
  const browY = EYE_Y - 40 - brows * 8;
  return (
    <g>
      <rect x={SCR.x} y={SCR.y} width={SCR.w} height={SCR.h} rx={20} fill={c.screen} />
      <g clipPath="url(#screen-clip)">
        <Eye x={300 - EYE_DX} kind={eyeKind} blink={lidL} lift={lift} look={look} right={false} glyph={c.glyph} fp={fp} />
        <Eye x={300 + EYE_DX} kind={eyeKind} blink={lidR} lift={lift} look={look} right={true} glyph={c.glyph} fp={fp} />
        {/* eyebrow bars appear on emphasis, surprise, smirk, doubt */}
        <g opacity={clamp01(brows) * (1 - fp)} stroke={c.glyph} strokeWidth={8} strokeLinecap="round">
          <line x1={300 - EYE_DX - 14} y1={browY + (s.expression === 'skeptical' ? 6 : 0)} x2={300 - EYE_DX + 14} y2={browY + (s.expression === 'skeptical' ? 6 : 0)} />
          <line x1={300 + EYE_DX - 14} y1={browY - (s.expression === 'skeptical' ? 8 : 0)} x2={300 + EYE_DX + 14} y2={browY - (s.expression === 'skeptical' ? 8 : 0)} />
        </g>
        <Mouth s={s} glyph={c.glyph} />
        {/* scanlines: flat dark lines across the glass */}
        <g stroke={c.screen} strokeWidth={2} opacity={0.22}>
          {Array.from({ length: 21 }, (_, i) => (
            <line key={i} x1={SCR.x} x2={SCR.x + SCR.w} y1={SCR.y + 6 + i * 8} y2={SCR.y + 6 + i * 8} />
          ))}
        </g>
        {/* flat glare: two slanted bars */}
        <g fill={night ? '#FFFFFF' : '#FFFFFF'} opacity={0.07}>
          <path d={`M ${SCR.x + 14} ${SCR.y} L ${SCR.x + 62} ${SCR.y} L ${SCR.x + 26} ${SCR.y + SCR.h} L ${SCR.x - 22} ${SCR.y + SCR.h} Z`} />
          <path d={`M ${SCR.x + 72} ${SCR.y} L ${SCR.x + 88} ${SCR.y} L ${SCR.x + 52} ${SCR.y + SCR.h} L ${SCR.x + 36} ${SCR.y + SCR.h} Z`} />
        </g>
      </g>
      <rect x={SCR.x} y={SCR.y} width={SCR.w} height={SCR.h} rx={20} fill="none" stroke={c.line} strokeWidth={night ? 4 : 5} />
    </g>
  );
};

// ---- monitor head -----------------------------------------------------------------------------------------------
const MON = { x: 172, y: 138, w: 256, h: 218, r: 32 };
const SIDE_DX = 22;
const SIDE_DY = -14;

const Monitor: React.FC<{ s: LookProps['state']; c: Cols; night: boolean; facepalm: number; accent: string }> = ({ s, c, night, facepalm, accent }) => (
  <g strokeLinejoin="round" strokeLinecap="round">
    {/* offset layer behind, like the stacked layer behind the scene cards */}
    <rect x={MON.x + SIDE_DX} y={MON.y + SIDE_DY} width={MON.w} height={MON.h} rx={MON.r} fill={c.side} stroke={c.line} strokeWidth={SW} />
    <rect x={MON.x} y={MON.y} width={MON.w} height={MON.h} rx={MON.r} fill={c.bezel} stroke={c.line} strokeWidth={SW} />
    <FaceScreen s={s} c={c} night={night} facepalm={facepalm} />
    {/* chin: speaker slits and power LED */}
    <g stroke={c.line} strokeWidth={4} opacity={0.55}>
      <line x1={204} x2={204} y1={334} y2={344} />
      <line x1={216} x2={216} y1={334} y2={344} />
      <line x1={228} x2={228} y1={334} y2={344} />
    </g>
    <circle cx={398} cy={339} r={6} fill={accent} stroke={c.line} strokeWidth={3} />
  </g>
);

// ---- body ----------------------------------------------------------------------------------------------------------
const Torso: React.FC<{ c: Cols }> = ({ c }) => (
  <g strokeLinejoin="round" strokeLinecap="round">
    {/* monitor stand: short neck */}
    <rect x={278} y={348} width={44} height={78} rx={8} fill={c.side} stroke={c.line} strokeWidth={SW} />
    {/* hoodie */}
    <path
      d="M 206,760 L 212,478 C 214,440 238,418 276,410 L 324,410 C 362,418 386,440 388,478 L 394,760 Z"
      fill={c.body}
      stroke={c.line}
      strokeWidth={SW}
    />
    {/* hood collar wrapping the stand */}
    <path d="M 252,418 C 262,444 338,444 348,418 C 340,398 260,398 252,418 Z" fill={c.bodyDark} stroke={c.line} strokeWidth={SW} />
    <path d="M 270,428 L 270,432 M 330,428 L 330,432" stroke={c.line} strokeWidth={SW} />
    {/* drawstrings */}
    <g stroke={c.mitt} strokeWidth={5}>
      <path d="M 282,436 L 280,486" />
      <path d="M 318,436 L 320,486" />
    </g>
    <g fill={c.mitt} stroke={c.detail} strokeWidth={3}>
      <circle cx={280} cy={490} r={5} />
      <circle cx={320} cy={490} r={5} />
    </g>
    {/* kangaroo pocket */}
    <path d="M 244,590 L 356,590 L 368,660 L 232,660 Z" fill="none" stroke={c.detail} strokeWidth={5} opacity={0.85} />
  </g>
);

const Arm: React.FC<{ a: ArmRender; c: Cols }> = ({ a, c }) => {
  const [sx, sy] = a.s;
  const [ex, ey] = a.e;
  const [wx, wy] = a.w;
  // curve that passes through the elbow
  const qx = 2 * ex - (sx + wx) / 2;
  const qy = 2 * ey - (sy + wy) / 2;
  const d = `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${wx.toFixed(1)} ${wy.toFixed(1)}`;
  // cuff: last 20 px of the arm, tangent from the control point
  const tx = wx - qx;
  const ty = wy - qy;
  const tl = Math.hypot(tx, ty) || 1;
  const cuff0: P = [wx - (tx / tl) * 20, wy - (ty / tl) * 20];
  return (
    <g strokeLinecap="round" strokeLinejoin="round" fill="none">
      <path d={d} stroke={c.line} strokeWidth={26 + SW} />
      <path d={d} stroke={c.body} strokeWidth={26} />
      <path d={`M ${cuff0[0].toFixed(1)} ${cuff0[1].toFixed(1)} L ${wx.toFixed(1)} ${wy.toFixed(1)}`} stroke={c.bodyDark} strokeWidth={26} strokeLinecap="butt" />
      <path
        d={`M ${(cuff0[0] - (ty / tl) * 13).toFixed(1)} ${(cuff0[1] + (tx / tl) * 13).toFixed(1)} L ${(cuff0[0] + (ty / tl) * 13).toFixed(1)} ${(cuff0[1] - (tx / tl) * 13).toFixed(1)}`}
        stroke={c.line}
        strokeWidth={5}
        strokeLinecap="butt"
      />
      <g transform={`translate(${wx.toFixed(1)} ${wy.toFixed(1)})`}>
        <Mitten h={a.hand} fill={c.mitt} line={c.mittLine} sw={SW - 1} />
      </g>
    </g>
  );
};

// ---- figure --------------------------------------------------------------------------------------------------------
const Figure: React.FC<LookProps> = ({ state: s, pal, theme }) => {
  const night = theme === 'night';
  const c = colors(pal, night);
  const cur = POSES[s.pose];
  const prv = s.prevPose && s.poseMix < 1 ? POSES[s.prevPose] : cur;
  const k = prv === cur ? 1 : s.poseMix;
  const dr = (ph: number, amp: number): P => [
    amp * s.calm * Math.sin((2 * Math.PI * s.t) / 5.3 + ph),
    amp * 0.8 * s.calm * Math.sin((2 * Math.PI * s.t) / 4.1 + ph * 1.7 + 1),
  ];
  const amountOf = (p: Pose) => (s.pose === p ? clamp01(k) : 0) + (prv !== cur && s.prevPose === p ? 1 - clamp01(k) : 0);
  const wave = s.calm * 10 * Math.sin(2 * Math.PI * 1.7 * s.t) * amountOf('wave');
  const shake = s.calm * 6 * Math.sin(2 * Math.PI * 3.1 * s.t) * amountOf('celebrate');
  const wob = (ph: number) => s.calm * 3 * Math.sin((2 * Math.PI * s.t) / 3.7 + ph);
  const armL = solveArm(SH_L, prv.L, cur.L, k, dr(0, 3), wob(0) + wave + shake);
  const armR = solveArm(SH_R, prv.R, cur.R, k, dr(2.1, 3), wob(2) - wave - shake);
  // the arm is in front of the head when its dominant pose has the hand on the face
  const dom = k < 0.5 ? prv : cur;
  const frontL = !!dom.front && dom.frontSide === 'L';
  const frontR = !!dom.front && dom.frontSide === 'R';
  const facepalm = amountOf('facepalm');

  // head motion: nod, sway, dip on pose change, breathing float
  const dip = (1 - s.bounce) * 12;
  const headDy = s.nod * 9 + dip + s.breathe * 2.2;
  const headRot = s.sway * 0.8 + s.nod * 1.6 + (s.expression === 'laugh' ? 1.8 * Math.sin(s.t * 22) * s.calm : 0);
  const sq = 1 - s.bounce;
  const figTf =
    `translate(0 ${((1 - s.slide) * 720).toFixed(1)}) ` +
    `rotate(${s.sway * 0.4} 300 720) ` +
    `translate(300 720) scale(${(1 + sq * 0.025).toFixed(4)} ${(1 - sq * 0.03 + s.breathe * 0.006).toFixed(4)}) translate(-300 -720)`;
  const headTf = `translate(0 ${headDy.toFixed(1)}) rotate(${headRot.toFixed(2)} 300 400)`;

  return (
    <g transform={figTf}>
      <defs>
        <clipPath id="screen-clip">
          <rect x={SCR.x} y={SCR.y} width={SCR.w} height={SCR.h} rx={20} />
        </clipPath>
      </defs>
      <Torso c={c} />
      {!frontL && <Arm a={armL} c={c} />}
      {!frontR && <Arm a={armR} c={c} />}
      <g transform={headTf}>
        <g transform="translate(300 360) scale(0.93) translate(-300 -360)"><Monitor s={s} c={c} night={night} facepalm={facepalm} accent={pal.accent} /></g>
      </g>
      {frontL && <Arm a={armL} c={c} />}
      {frontR && <Arm a={armR} c={c} />}
    </g>
  );
};

export const LOOK: LookDef = { Figure, shadow: false, label: 'screen' };
