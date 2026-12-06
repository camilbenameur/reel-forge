// One cartoon glove, drawn in its own frame: origin at the middle of the wrist, fingers towards -y.
// Flat style: white fill, thick ink outline. All silhouettes are drawn in two passes (ink, then white) so that
// touching parts merge into one clean outline; curled fingers and a tucked thumb are then redrawn on top with their
// own outline so that they read as separate shapes lying on the palm.
import React from 'react';

type P2 = [number, number];

export interface GloveGeom {
  curl: [number, number, number, number]; // index, middle, ring, pinky: 0 straight .. 1 curled onto the palm
  spread: number;  // degrees of fan between neighbouring fingers (x 0.8)
  th1: number;     // thumb: angle of its first segment, degrees clockwise from "up" (+ out, - across the palm)
  th2: number;     // angle of its second segment
  thLen: number;   // thumb length factor
  thR: number;     // thumb thickness factor
  fl: number;      // index length factor (foreshortening when pointing at the viewer)
  fr: number;      // index thickness factor
  ring: number;    // 0..1 fingertip ring of a foreshortened index
}

export interface GloveColors {
  fill: string;   // glove
  ink: string;    // outline and inner lines
  accent: string; // sparks
}

const rad = (d: number) => (d * Math.PI) / 180;
const dir = (a: number): P2 => [Math.sin(rad(a)), -Math.cos(rad(a))];
const add = (p: P2, d: P2, l: number): P2 => [p[0] + d[0] * l, p[1] + d[1] * l];
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const pathOf = (pts: P2[]) => pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(2)} ${p[1].toFixed(2)}`).join(' ');

// knuckle position, radius and the two segment lengths of each finger
const FINGERS = [
  { kx: -30, ky: -88, r: 11, l1: 31, l2: 28 },
  { kx: -10, ky: -92, r: 11.5, l1: 36, l2: 30 },
  { kx: 10.5, ky: -91, r: 11, l1: 32, l2: 27 },
  { kx: 29.5, ky: -85, r: 9.6, l1: 25, l2: 21 },
];
const THUMB = { b: [33, -36] as P2, r: 12.5, l1: 28, l2: 25 };

const fingerPts = (i: number, c: number, spread: number, fl: number): P2[] => {
  const f = FINGERS[i];
  const cc = clamp(c, 0, 1.05);
  const a0 = (i - 1.5) * spread * 0.8;
  const k: P2 = [f.kx, f.ky];
  const bend = 175 * Math.pow(cc, 1.5);
  const len1 = (f.l1 * (1 - Math.pow(cc, 1.3)) + 4 * cc) * fl;
  const len2 = f.l2 * (1 + 0.2 * cc) * (i === 0 ? fl : 1);
  const m = add(k, dir(a0), len1);
  return [k, m, add(m, dir(a0 - bend), len2)];
};

const thumbPts = (g: GloveGeom): P2[] => {
  const m = add(THUMB.b, dir(g.th1), THUMB.l1 * g.thLen);
  return [THUMB.b, m, add(m, dir(g.th2), THUMB.l2 * g.thLen)];
};

const PALM =
  'M-28 -10 C-41 -36 -45 -66 -41 -91 L41 -91 C45 -66 41 -36 29 -10 Z';

export const GloveHand: React.FC<{ g: GloveGeom; c: GloveColors; ol: number; sw: number }> = ({ g, c, ol, sw }) => {
  const fingers = [0, 1, 2, 3].map((i) => {
    const pts = fingerPts(i, g.curl[i], g.spread, i === 0 ? g.fl : 1);
    const r = FINGERS[i].r * (i === 0 ? g.fr : 1);
    return { pts, r, d: pathOf(pts), curl: clamp(g.curl[i], 0, 1) };
  });
  const th = thumbPts(g);
  const thD = pathOf(th);
  const thOver = clamp((-g.th1 - 25) / 35, 0, 1);
  const avgCurl = (fingers[0].curl + fingers[1].curl + fingers[2].curl + fingers[3].curl) / 4;

  const silhouette = (pass: 'ink' | 'fill') => {
    const col = pass === 'ink' ? c.ink : c.fill;
    const extra = pass === 'ink' ? 2 * ol : 0;
    return (
      <g stroke={col} fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d={thD} strokeWidth={2 * THUMB.r * g.thR + extra} />
        {[3, 2, 1, 0].map((i) => (
          <path key={i} d={fingers[i].d} strokeWidth={2 * fingers[i].r + extra} />
        ))}
        <path d={PALM} fill={col} strokeWidth={pass === 'ink' ? 2 * ol : 1} />
      </g>
    );
  };

  // inner lines between neighbouring straight fingers
  const gaps = [0, 1, 2].map((i) => {
    const a = fingers[i].pts;
    const b = fingers[i + 1].pts;
    const w = clamp((0.42 - Math.max(fingers[i].curl, fingers[i + 1].curl)) / 0.2, 0, 1);
    const len = 0.55 * Math.min(FINGERS[i].l1 + FINGERS[i].l2, FINGERS[i + 1].l1 + FINGERS[i + 1].l2) * (i === 0 ? g.fl : 1);
    // boundary between the two segments-1 centre lines
    const da = [a[1][0] - a[0][0], a[1][1] - a[0][1]];
    const db = [b[1][0] - b[0][0], b[1][1] - b[0][1]];
    const la = Math.hypot(da[0], da[1]) || 1;
    const lb = Math.hypot(db[0], db[1]) || 1;
    const s = Math.min(len, la, lb);
    const p0: P2 = [(a[0][0] + b[0][0]) / 2, (a[0][1] + b[0][1]) / 2];
    const p1: P2 = [
      (a[0][0] + (da[0] / la) * s + b[0][0] + (db[0] / lb) * s) / 2,
      (a[0][1] + (da[1] / la) * s + b[0][1] + (db[1] / lb) * s) / 2,
    ];
    return { d: pathOf([p0, p1]), w };
  });

  const tip = fingers[0].pts[2];

  return (
    <g>
      {silhouette('ink')}
      {silhouette('fill')}
      {/* back-of-hand stitching */}
      <g stroke={c.ink} strokeWidth={sw} strokeLinecap="round" fill="none" opacity={clamp(1 - avgCurl * 1.4, 0, 1)}>
        <path d="M-17 -64 L-16 -48" />
        <path d="M0 -66 L0 -48" />
        <path d="M17 -64 L16 -48" />
      </g>
      <g stroke={c.ink} strokeWidth={sw} strokeLinecap="round" fill="none">
        {gaps.map((gp, i) => (
          <path key={i} d={gp.d} opacity={gp.w} />
        ))}
      </g>
      {/* curled fingers lie on the palm: own outline */}
      {[3, 2, 1, 0].map((i) => {
        const o = clamp((fingers[i].curl - 0.5) / 0.12, 0, 1);
        if (o <= 0.01) return null;
        return (
          <g key={i} opacity={o} stroke="none" fill="none" strokeLinecap="round" strokeLinejoin="round">
            <path d={fingers[i].d} stroke={c.ink} strokeWidth={2 * fingers[i].r + 2 * ol} />
            <path d={fingers[i].d} stroke={c.fill} strokeWidth={2 * fingers[i].r} />
          </g>
        );
      })}
      {/* thumb across the palm */}
      {thOver > 0.01 && (
        <g opacity={thOver} fill="none" strokeLinecap="round" strokeLinejoin="round">
          <path d={thD} stroke={c.ink} strokeWidth={2 * THUMB.r * g.thR + 2 * ol} />
          <path d={thD} stroke={c.fill} strokeWidth={2 * THUMB.r * g.thR} />
        </g>
      )}
      {/* fingertip ring of the foreshortened index */}
      {g.ring > 0.01 && (
        <circle cx={tip[0]} cy={tip[1]} r={FINGERS[0].r * g.fr * 0.55} fill="none" stroke={c.ink} strokeWidth={sw} opacity={g.ring} />
      )}
      {/* puffy cuff */}
      <g>
        <rect x={-37} y={-24} width={74} height={36} rx={14} fill={c.ink} stroke={c.ink} strokeWidth={2 * ol} />
        <rect x={-37} y={-24} width={74} height={36} rx={14} fill={c.fill} />
        <path d="M-33 -12 Q0 -6 33 -12" fill="none" stroke={c.ink} strokeWidth={sw} strokeLinecap="round" />
        <path d="M-34 -2 Q0 4 34 -2" fill="none" stroke={c.ink} strokeWidth={sw} strokeLinecap="round" />
      </g>
    </g>
  );
};
