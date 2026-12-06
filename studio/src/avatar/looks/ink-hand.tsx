// Look "ink": the cartoon glove. One parametric hand: a round palm, four fingers (extension 0 curled .. 1 straight) and a
// thumb. Every gesture (point, thumb, open palm, fist, relaxed) is a point in that parameter space, so a transition
// between two gestures is a plain interpolation of numbers, never a swap of shapes.
import React from 'react';

export interface HandP {
  rot: number;                         // degrees, 0 = fingers up, clockwise
  ext: [number, number, number, number]; // finger extension, from the thumb side (index) to the little finger
  th: number;                          // thumb extension 0..1
  thAng: number;                       // thumb angle away from the palm axis, degrees
  spread: number;                      // 0 fingers together .. 1 fanned
  size: number;
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
const FINGER_LEN = [27, 31, 29, 22];
const FINGER_X = [15, 5, -5, -15];
const FINGER_Y = [-10, -14, -14, -10];

export const InkHand: React.FC<{
  x: number;
  y: number;
  hand: HandP;
  side: 1 | -1;      // +1: thumb on the +x side of the hand (left arm on screen), -1: mirrored
  fill: string;
  stroke: string;
  ow?: number;       // visible outline width
}> = ({ x, y, hand, side, fill, stroke, ow = 5 }) => {
  const fw = 11; // finger fill width
  const parts: { x1: number; y1: number; x2: number; y2: number; w: number }[] = [];
  const dirs: { bx: number; by: number; tx: number; ty: number; e: number; len: number; dx: number; dy: number }[] = [];
  for (let i = 0; i < 4; i++) {
    const e = clamp01(hand.ext[i]);
    const ang = side * hand.spread * (1.5 - i) * 0.17;
    const dx = Math.sin(ang);
    const dy = -Math.cos(ang);
    const bx = side * FINGER_X[i];
    const by = FINGER_Y[i];
    const len = 4 + (FINGER_LEN[i] - 4) * e;
    parts.push({ x1: bx, y1: by, x2: bx + dx * len, y2: by + dy * len, w: fw });
    dirs.push({ bx, by, tx: bx + dx * len, ty: by + dy * len, e, len, dx, dy });
  }
  // thumb
  const te = clamp01(hand.th);
  const ta = (side * hand.thAng * Math.PI) / 180;
  const tl = 3 + 29 * te;
  const tbx = side * (16 - te * (hand.thAng < 20 ? 6 : 0));
  const tby = hand.thAng < 20 ? -6 : -1;
  parts.push({ x1: tbx, y1: tby, x2: tbx + Math.sin(ta) * tl, y2: tby - Math.cos(ta) * tl, w: 13 });

  const lines: React.ReactNode[] = [];
  for (let i = 0; i < 3; i++) {
    const a = dirs[i];
    const b = dirs[i + 1];
    const k = Math.min(a.e, b.e);
    if (k < 0.5) continue;
    const mx = (a.bx + b.bx) / 2;
    const my = (a.by + b.by) / 2;
    const L = Math.min(a.len, b.len) - 6;
    lines.push(
      <line key={i} x1={mx} y1={my - 2} x2={mx + (a.dx + b.dx) * 0.5 * L} y2={my + (a.dy + b.dy) * 0.5 * L} stroke={stroke} strokeWidth={3} strokeLinecap="round" opacity={k} />,
    );
  }

  return (
    <g transform={`translate(${x} ${y}) rotate(${hand.rot}) scale(${hand.size})`}>
      <g stroke={stroke} strokeLinecap="round" strokeLinejoin="round" fill="none">
        {parts.map((p, i) => <line key={i} x1={p.x1} y1={p.y1} x2={p.x2} y2={p.y2} strokeWidth={p.w + ow * 2} />)}
        <circle cx={0} cy={0} r={22 + ow} fill={stroke} stroke="none" />
      </g>
      <g stroke={fill} strokeLinecap="round" fill="none">
        {parts.map((p, i) => <line key={i} x1={p.x1} y1={p.y1} x2={p.x2} y2={p.y2} strokeWidth={p.w} />)}
        <circle cx={0} cy={0} r={22} fill={fill} stroke="none" />
      </g>
      {lines}
    </g>
  );
};
