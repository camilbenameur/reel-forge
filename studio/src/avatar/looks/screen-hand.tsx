// Mitten hand of the "screen" look. Local coordinates: origin at the wrist, the fingers point up (-y).
// One continuously parametrised shape: palm, optional index finger, thumb, so every gesture blends into the others.
import React from 'react';

export interface HandSpec {
  rot: number;   // degrees, clockwise from "fingers up"
  open: number;  // 0 fist .. 1 open palm (bigger mitten, finger nubs)
  idx: number;   // 0 hidden .. 1 index finger extended
  tl: number;    // thumb length
  tA: number;    // thumb angle, degrees from up (negative: away from the palm)
  size: number;
  flip: 1 | -1;  // -1 mirrors the hand (thumb on the other side)
}

export const Mitten: React.FC<{ h: HandSpec; fill: string; line: string; sw: number }> = ({ h, fill, line, sw }) => {
  const o = h.open;
  const rx = 19 + 4 * o;
  const ry = 21 + 7 * o;
  const cy = -(20 + 6 * o);
  const fingW = 13;
  // thumb: base on the side of the palm
  const bx = -14;
  const by = cy + 6;
  const ta = (h.tA * Math.PI) / 180;
  const tx = bx + h.tl * Math.sin(ta);
  const ty = by - h.tl * Math.cos(ta);
  // index finger from the top of the palm
  const ix = -4;
  const iy0 = cy - ry + 12;
  const iy1 = iy0 - h.idx * 40;
  // finger nubs of an open palm (three short capsules fanned out of the top)
  const nubs = [-1, 0, 1].map((n) => {
    const a = (n * 22 * Math.PI) / 180;
    const x0 = n * 9;
    const y0 = cy - ry + 10;
    const l = 14 * o;
    return { x0, y0, x1: x0 + l * Math.sin(a), y1: y0 - l * Math.cos(a) };
  });
  const sc = h.size;
  const showNubs = o > 0.05;
  const shapes = (stroke: string, extra: number, fillShapes: string) => (
    <>
      <ellipse cx={0} cy={cy} rx={rx} ry={ry} fill={fillShapes} stroke={stroke} strokeWidth={extra} />
      <line x1={bx} y1={by} x2={tx} y2={ty} stroke={stroke} strokeWidth={fingW + extra} strokeLinecap="round" />
      {h.idx > 0.02 && <line x1={ix} y1={iy0} x2={ix} y2={iy1} stroke={stroke} strokeWidth={fingW - 1 + extra} strokeLinecap="round" />}
      {showNubs && nubs.map((n, i) => <line key={i} x1={n.x0} y1={n.y0} x2={n.x1} y2={n.y1} stroke={stroke} strokeWidth={11 + extra} strokeLinecap="round" />)}
    </>
  );
  return (
    <g transform={`rotate(${h.rot.toFixed(1)}) scale(${h.flip * sc} ${sc})`} strokeLinecap="round" strokeLinejoin="round">
      {shapes(line, sw * 2, line)}
      {shapes(fill, 0, fill)}
      {/* knuckle crease on a fist */}
      <path d={`M ${-rx * 0.45} ${cy - ry * 0.35} L ${rx * 0.45} ${cy - ry * 0.35}`} stroke={line} strokeWidth={3} opacity={(1 - o) * (1 - h.idx) * 0.0} fill="none" />
    </g>
  );
};
