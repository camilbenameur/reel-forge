// Look "ink": mouth shapes (parametric, so two shapes blend into one path) and the eyes.
import React from 'react';
import type { MouthShape } from '../../core/types';

export interface MouthP {
  a: number;  // half width
  u: number;  // opening above the lip line
  d: number;  // opening below
  th: number; // height of the upper teeth band
  tc: number; // tongue centre (y)
  tr: number; // tongue radius (0 = none)
}

export const MOUTHS: Record<MouthShape, MouthP> = {
  A: { a: 16, u: 0, d: 0, th: 0, tc: 0, tr: 0 },
  B: { a: 17, u: 3, d: 5, th: 4.5, tc: 0, tr: 0 },
  C: { a: 18, u: 4, d: 12, th: 4.5, tc: 12, tr: 5 },
  D: { a: 17, u: 6, d: 21, th: 6, tc: 21, tr: 11 },
  E: { a: 12, u: 9, d: 11, th: 0, tc: 13, tr: 5 },
  F: { a: 7.5, u: 7, d: 7, th: 0, tc: 0, tr: 0 },
  G: { a: 17, u: 3, d: 7, th: 8.5, tc: 0, tr: 0 },
  H: { a: 15, u: 5, d: 11, th: 3.5, tc: 2, tr: 7 },
  X: { a: 14, u: 0, d: 0, th: 0, tc: 0, tr: 0 },
};

export const mixMouth = (p: MouthP, q: MouthP, k: number): MouthP => ({
  a: p.a + (q.a - p.a) * k,
  u: p.u + (q.u - p.u) * k,
  d: p.d + (q.d - p.d) * k,
  th: p.th + (q.th - p.th) * k,
  tc: p.tc + (q.tc - p.tc) * k,
  tr: p.tr + (q.tr - p.tr) * k,
});

export const Mouth: React.FC<{
  id: string;
  m: MouthP;
  liftL: number;
  liftR: number;
  inner: string;
  tongue: string;
  teeth: string;
  stroke: string;
  sw: number;
}> = ({ id, m, liftL, liftR, inner, tongue, teeth, stroke, sw }) => {
  const open = m.u + m.d;
  const k = Math.max(0, 1 - open / 16); // lifted corners fade as the mouth rounds out
  const cl = { x: -m.a, y: -liftL * k };
  const cr = { x: m.a, y: -liftR * k };
  const T = { x: 0, y: -m.u };
  const B = { x: 0, y: m.d };
  const h = m.a * 0.56;
  const f = (n: number) => n.toFixed(2);
  const d =
    `M${f(cl.x)} ${f(cl.y)} C${f(cl.x)} ${f(cl.y + (T.y - cl.y) * 0.56)} ${f(T.x - h)} ${f(T.y)} ${f(T.x)} ${f(T.y)} ` +
    `C${f(T.x + h)} ${f(T.y)} ${f(cr.x)} ${f(cr.y + (T.y - cr.y) * 0.56)} ${f(cr.x)} ${f(cr.y)} ` +
    `C${f(cr.x)} ${f(cr.y + (B.y - cr.y) * 0.56)} ${f(B.x + h)} ${f(B.y)} ${f(B.x)} ${f(B.y)} ` +
    `C${f(B.x - h)} ${f(B.y)} ${f(cl.x)} ${f(cl.y + (B.y - cl.y) * 0.56)} ${f(cl.x)} ${f(cl.y)} Z`;
  return (
    <g>
      <clipPath id={id}><path d={d} /></clipPath>
      <path d={d} fill={inner} />
      <g clipPath={`url(#${id})`}>
        {m.tr > 0.4 && <ellipse cx={0} cy={m.tc} rx={m.a * 0.62} ry={m.tr} fill={tongue} />}
        {m.th > 0.4 && <rect x={-m.a} y={-m.u - 1} width={m.a * 2} height={m.th + 1} fill={teeth} />}
        {m.th > 0.4 && <line x1={-m.a * 0.7} y1={-m.u + m.th} x2={m.a * 0.7} y2={-m.u + m.th} stroke={stroke} strokeWidth={2.2} opacity={0.5} />}
      </g>
      <path d={d} fill="none" stroke={stroke} strokeWidth={sw} strokeLinejoin="round" strokeLinecap="round" />
    </g>
  );
};
