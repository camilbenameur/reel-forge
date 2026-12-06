// Look "orb": no character. A voice puck in the accent color pulses with the speech (equalizer bars driven by the
// mouth shapes), and each gesture becomes a small pictogram card that pops next to it, drawn like the reel's cards.
import React from 'react';
import { FONTS } from '../../core/theme';
import type { Expression, MouthShape, Pose } from '../../core/types';
import type { LookDef, LookProps } from './types';

const INK_ON_ACCENT = '#0A0A0A'; // both accents (red-orange, yellow) are light enough for black marks
const STROKE = 8;

// Mouth shape -> openness (0 closed .. 1 wide) and roundness (narrow centre bars for rounded vowels).
const OPEN: Record<MouthShape, number> = { A: 0, B: 0.28, C: 0.6, D: 1, E: 0.72, F: 0.45, G: 0.22, H: 0.5, X: 0 };
const ROUND: Record<MouthShape, number> = { A: 0, B: 0, C: 0.1, D: 0, E: 0.6, F: 1, G: 0, H: 0.2, X: 0 };

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const easeOutBack = (k: number) => {
  const c = 1.9;
  const u = k - 1;
  return 1 + (c + 1) * u * u * u + c * u * u;
};

// Orb centre and radius in the local 520x630 box.
const CX = 340;
const CY = 470;
const R = 92;

// ---- pictograms (drawn in a 120x120 square centred on 0,0) -------------------------------------------------
type Icon = (ink: string, accent: string, card: string) => React.ReactNode;

const arrow = (angleDeg: number): Icon => (ink) => (
  <g transform={`rotate(${angleDeg})`}>
    <path d="M -38,0 L 34,0" stroke={ink} strokeWidth={STROKE + 2} strokeLinecap="round" fill="none" />
    <path d="M 8,-26 L 36,0 L 8,26" stroke={ink} strokeWidth={STROKE + 2} strokeLinecap="round" strokeLinejoin="round" fill="none" />
  </g>
);

const bulb: Icon = (ink, accent) => (
  <g transform="translate(0 -6)">
    <path d="M -18,22 C -18,8 -32,2 -32,-16 A 32 32 0 1 1 32,-16 C 32,2 18,8 18,22 Z" fill={accent} stroke={ink} strokeWidth={STROKE} strokeLinejoin="round" />
    <path d="M -16,34 L 16,34 M -11,46 L 11,46" stroke={ink} strokeWidth={STROKE} strokeLinecap="round" />
    <path d="M -9,-20 A 11 11 0 0 1 4,-31" stroke={ink} strokeWidth={5} strokeLinecap="round" fill="none" opacity={0.55} />
  </g>
);

const thumb: Icon = (ink, accent) => (
  <g transform="translate(2 4)">
    <rect x={-30} y={-6} width={52} height={46} rx={12} fill={accent} stroke={ink} strokeWidth={STROKE} strokeLinejoin="round" />
    <path d="M -14,-6 L -14,-38 A 11 11 0 0 1 8,-38 L 8,-6" fill={accent} stroke={ink} strokeWidth={STROKE} strokeLinejoin="round" />
    <path d="M -30,10 L 22,10 M -30,25 L 22,25" stroke={ink} strokeWidth={5} strokeLinecap="round" opacity={0.7} />
    <rect x={-44} y={-4} width={14} height={44} rx={4} fill={ink} />
  </g>
);

const textIcon = (txt: string, size = 64): Icon => (ink) => (
  <text
    x={0}
    y={size * 0.36}
    textAnchor="middle"
    fontFamily={FONTS.display}
    fontSize={size}
    fill={ink}
    letterSpacing={1}
  >
    {txt}
  </text>
);

const dots: Icon = (ink) => (
  <g>
    {[-28, 0, 28].map((x) => (
      <circle key={x} cx={x} cy={4} r={9} fill={ink} />
    ))}
  </g>
);

const ICONS: Partial<Record<Pose, Icon>> = {
  'point-scene': arrow(-135),
  'point-up': bulb,
  'point-down': arrow(90),
  'point-self': arrow(45),
  'thumbs-up': thumb,
  wave: textIcon('HI!'),
  thinking: dots,
  facepalm: textIcon('?!', 72),
};

// The card that carries a pictogram: same language as the scene cards (white face, ink outline, offset layer).
const IconCard: React.FC<{ pose: Pose; k: number; pal: LookProps['pal']; tilt: number }> = ({ pose, k, pal, tilt }) => {
  const icon = ICONS[pose];
  if (!icon || k <= 0.001) return null;
  const s = easeOutBack(clamp01(k));
  const W = 150;
  // the card sits up-left of the orb, toward the scene; the speech tail points at the orb
  return (
    <g transform={`translate(176 300) rotate(${tilt * (1 - clamp01(k)) + tilt * 0.3}) scale(${Math.max(0, s)})`} opacity={clamp01(k * 1.6)}>
      <rect x={-W / 2 + 9} y={-W / 2 + 9} width={W} height={W} rx={22} fill={pal.card} stroke={pal.line} strokeWidth={STROKE - 2} />
      <rect x={-W / 2} y={-W / 2} width={W} height={W} rx={22} fill={pal.card} stroke={pal.line} strokeWidth={STROKE - 2} />
      <path d={`M ${W / 2 - 34},${W / 2 - 3} L ${W / 2 + 14},${W / 2 + 34} L ${W / 2 - 4},${W / 2 - 24}`} fill={pal.card} stroke={pal.line} strokeWidth={STROKE - 2} strokeLinejoin="round" />
      <rect x={W / 2 - 40} y={W / 2 - 22} width={34} height={14} fill={pal.card} />
      {icon(pal.cardInk, pal.accent, pal.card)}
    </g>
  );
};

// Confetti burst / sparkles drawn around the orb for the two "big" poses.
const Burst: React.FC<{ pose: Pose; k: number; pal: LookProps['pal']; t: number }> = ({ pose, k, pal, t }) => {
  if (k <= 0.001 || (pose !== 'celebrate' && pose !== 'arms-open')) return null;
  const n = pose === 'celebrate' ? 10 : 5;
  const reach = R + 40 + 34 * clamp01(k);
  return (
    <g opacity={clamp01(k * 1.5)}>
      {Array.from({ length: n }, (_, i) => {
        const a = (-200 + (220 / (n - 1)) * i) * (Math.PI / 180);
        const wob = Math.sin(t * 6 + i * 1.7) * 4;
        const x = CX + Math.cos(a) * (reach + wob);
        const y = CY + Math.sin(a) * (reach + wob);
        if (pose === 'arms-open') {
          const r = 13 + (i % 2) * 6;
          return (
            <path
              key={i}
              d={`M ${x},${y - r} Q ${x},${y} ${x + r},${y} Q ${x},${y} ${x},${y + r} Q ${x},${y} ${x - r},${y} Q ${x},${y} ${x},${y - r} Z`}
              fill={i % 2 ? pal.accent : pal.ink}
            />
          );
        }
        const x2 = CX + Math.cos(a) * (reach - 26);
        const y2 = CY + Math.sin(a) * (reach - 26);
        return i % 2 ? (
          <path key={i} d={`M ${x2},${y2} L ${x},${y}`} stroke={pal.ink} strokeWidth={STROKE} strokeLinecap="round" />
        ) : (
          <rect key={i} x={x - 8} y={y - 8} width={16} height={16} rx={3} fill={pal.accent} transform={`rotate(${i * 37 + t * 90} ${x} ${y})`} />
        );
      })}
    </g>
  );
};

const exprShape = (e: Expression, t: number) => {
  switch (e) {
    case 'surprised':
      return { sx: 1.07, sy: 1.07, rot: 0 };
    case 'skeptical':
      return { sx: 1.05, sy: 0.94, rot: -7 };
    case 'laugh':
      return { sx: 1, sy: 1, rot: Math.sin(t * 22) * 4 };
    case 'smile':
      return { sx: 1.02, sy: 1.02, rot: 0 };
    default:
      return { sx: 1, sy: 1, rot: 0 };
  }
};

const Figure: React.FC<LookProps> = ({ state: st, pal, theme }) => {
  const offset = theme === 'night' ? '#000000' : pal.ink; // the offset layer stays a dark shadow on both themes
  const open = lerp(OPEN[st.mouthA], OPEN[st.mouthB], st.mouthMix);
  const round = lerp(ROUND[st.mouthA], ROUND[st.mouthB], st.mouthMix);

  // body motion: squash on pose change, breathing, emphasis nod, expression attitude
  const ex = exprShape(st.expression, st.t);
  const squash = 1 - st.bounce;
  const sx = ex.sx * (1 + 0.07 * squash) * (1 + 0.012 * st.breathe * st.calm) * (1 + 0.03 * open);
  const sy = ex.sy * (1 - 0.09 * squash) * (1 + 0.012 * st.breathe * st.calm) * (1 + 0.05 * open) * (1 + 0.04 * st.brow);
  const rot = ex.rot + st.sway * 0.6 + st.nod * 5;
  const dy = (1 - st.slide) * 720 + st.nod * 6;

  // equalizer: 5 bars, centre-heavy for rounded vowels, a little organic jitter while speaking
  const bars = [-2, -1, 0, 1, 2].map((i) => {
    const centre = 1 - Math.abs(i) / 2.4;
    const shape = lerp(0.55 + 0.45 * centre, centre * centre, round);
    const jitter = open > 0.05 ? 0.12 * Math.sin(st.t * 17 + i * 2.1) : 0;
    const h = 12 + 92 * open * clamp01(shape + jitter);
    return { x: i * 26, h };
  });

  // pictogram cards: the previous one shrinks away in the first half of the move, the new one pops with overshoot
  const k = st.poseMix;
  const same = !st.prevPose || st.prevPose === st.pose;
  const inK = same ? 1 : clamp01((k - 0.2) / 0.8) * (k > 1 ? k : 1);
  const outK = same ? 0 : clamp01(1 - k * 2.2);

  return (
    <g transform={`translate(0 ${dy})`}>
      {/* speech rings */}
      {[1, 2].map((r) => (
        <circle
          key={r}
          cx={CX}
          cy={CY}
          r={R + r * (10 + 16 * open)}
          fill="none"
          stroke={pal.accent}
          strokeWidth={r === 1 ? 5 : 3}
          opacity={(0.5 / r) * clamp01(open * 1.6)}
        />
      ))}
      <Burst pose={st.pose} k={inK} pal={pal} t={st.t} />
      {!same && <Burst pose={st.prevPose as Pose} k={outK} pal={pal} t={st.t} />}

      <g transform={`translate(${CX} ${CY}) rotate(${rot}) scale(${sx} ${sy})`}>
        {/* offset layer like the scene cards, then the orb */}
        <circle cx={7} cy={8} r={R} fill={offset} />
        <circle cx={0} cy={0} r={R} fill={pal.accent} stroke={pal.line} strokeWidth={STROKE} />
        {bars.map((b) => (
          <rect key={b.x} x={b.x - 8} y={-b.h / 2} width={16} height={b.h} rx={8} fill={INK_ON_ACCENT} />
        ))}
        {/* a short blink of the bars on blinks keeps the puck alive during silences */}
        {st.blink > 0.5 && open < 0.05 ? <rect x={-60} y={-3} width={120} height={6} rx={3} fill={INK_ON_ACCENT} opacity={0.35} /> : null}
      </g>

      {!same && <IconCard pose={st.prevPose as Pose} k={outK} pal={pal} tilt={-6} />}
      <IconCard pose={st.pose} k={inK} pal={pal} tilt={-6} />
    </g>
  );
};

export const LOOK: LookDef = { Figure, shadow: false, label: 'orb' };
