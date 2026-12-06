// Hand-coded SVG head. Local frame: origin at the center of the face, y pointing down.
// Layers (back to front): back hair, ears, face, temple fade, eyes,
// nose, glasses, beard, mouth, mustache, front hair, eyebrows.
import React, { useId } from 'react';
import { random } from 'remotion';
import type { Expression, MouthShape } from '../core/types';
import { Mouth } from './mouth';
import type { AvatarStyle } from './style';

// Oval face, widest at the cheekbones (y ~ -10), jaw tapering to a narrow rounded chin: drawn from the reference photo.
export const FACE_PATH =
  'M 0,-158 C 64,-158 104,-120 107,-58 C 110,-8 108,40 101,78 C 97,116 86,148 58,168 C 38,181 -38,181 -58,168 C -86,148 -97,116 -101,78 C -108,40 -110,-8 -107,-58 C -104,-120 -64,-158 0,-158 Z';

// ---- expressions: eyebrows and eyelids --------------------------------------------------------
interface Brow {
  lift: number; // px upwards
  tilt: number; // >0: inner end lowered (skeptical, focused)
}
interface ExprFace {
  browL: Brow; // L and R: on screen
  browR: Brow;
  lidTopL: number;
  lidTopR: number;
  lidBotL: number;
  lidBotR: number;
  wide: number;
}
const Z: Brow = { lift: 0, tilt: 0 };
const EXPR_FACE: Record<Expression, ExprFace> = {
  neutral: { browL: Z, browR: Z, lidTopL: 0, lidTopR: 0, lidBotL: 0, lidBotR: 0, wide: 0 },
  smile: { browL: { lift: 2, tilt: -1 }, browR: { lift: 2, tilt: -1 }, lidTopL: 0, lidTopR: 0, lidBotL: 0.3, lidBotR: 0.3, wide: 0 },
  surprised: { browL: { lift: 15, tilt: -3 }, browR: { lift: 15, tilt: -3 }, lidTopL: 0, lidTopR: 0, lidBotL: 0, lidBotR: 0, wide: 1 },
  skeptical: { browL: { lift: 14, tilt: -2 }, browR: { lift: -3, tilt: 6 }, lidTopL: 0, lidTopR: 0.32, lidBotL: 0, lidBotR: 0.15, wide: 0 },
  laugh: { browL: { lift: 5, tilt: -2 }, browR: { lift: 5, tilt: -2 }, lidTopL: 0.12, lidTopR: 0.12, lidBotL: 0.8, lidBotR: 0.8, wide: 0 },
  // the closed right eyelid comes from the `wink` input (one-shot profile in anim.ts), not from the expression
  'wink': { browL: { lift: 5, tilt: -1 }, browR: { lift: -4, tilt: 2 }, lidTopL: 0, lidTopR: 0, lidBotL: 0.15, lidBotR: 0.3, wide: 0 },
};

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

// ---- eyebrow: thin and slightly arched (peak over the outer third), tapering outwards, close to the glasses ----------------------------
const browPath = (side: 1 | -1, lift: number, tilt: number): string => {
  const x = (v: number) => side * v;
  const x0 = x(16), y0 = -50 - lift + tilt;
  const xc = x(62), yc = -70 - lift;
  const x2 = x(96), y2 = -52 - lift - tilt * 0.6;
  const t0 = 6, t2 = 3.2;
  return (
    `M ${x0},${y0 - t0 / 2} Q ${xc},${yc - 3} ${x2},${y2 - t2 / 2} ` +
    `L ${x2},${y2 + t2 / 2} Q ${xc},${yc + 3} ${x0},${y0 + t0 / 2} Z`
  );
};

// ---- eye ---------------------------------------------------------------------------------------
const Eye: React.FC<{
  side: 1 | -1;
  s: AvatarStyle;
  gaze: { x: number; y: number };
  lidTop: number;
  lidBot: number;
  wide: number;
}> = ({ side, s, gaze, lidTop, lidBot, wide }) => {
  const id = useId().replace(/[^a-zA-Z0-9]/g, '_');
  const topC = -21 - 9 * wide;
  const botC = 16 + 6 * wide;
  const cTop = topC + (11 - topC) * lidTop; // arc of the upper eyelid (open to closed)
  const cBot = botC + (-2 - botC) * lidBot;
  const almond = `M -25,1 Q 0,${topC} 25,1 Q 0,${botC} -25,1 Z`;
  const gx = clamp(gaze.x, -8, 8) * (side === -1 ? 1 : 1);
  const gy = clamp(gaze.y, -4, 4);
  const closedness = clamp(lidTop, 0, 1);
  return (
    <g transform={`translate(${side * 54} -12)`}>
      <clipPath id={`e${id}`}>
        <path d={almond} />
      </clipPath>
      <g clipPath={`url(#e${id})`}>
        <rect x={-34} y={-30} width={68} height={60} fill={s.eyeWhite} />
        <path d="M -30,-8 L 30,-8 L 30,16 L -30,16 Z" fill="#EEEAE4" opacity={0.0} />
        <g transform={`translate(${gx} ${gy})`}>
          <circle cx={0} cy={0} r={11.5} fill={s.irisLight} />
          <circle cx={0} cy={-1} r={10} fill={s.iris} />
          <circle cx={0} cy={0} r={5.4 + wide * 1.1} fill={s.pupil} />
          <circle cx={3.6} cy={-4.4} r={2.8} fill="#FFFFFF" />
          <circle cx={-3} cy={3.2} r={1.3} fill="#FFFFFF" opacity={0.8} />
        </g>
        {/* skin-colored eyelids: they "eat" the eye from top to bottom and bottom to top */}
        <path d={`M -34,-48 L 34,-48 L 34,1 L 29,1 Q 0,${cTop} -29,1 L -34,1 Z`} fill={s.skin} />
        <path d={`M -34,40 L 34,40 L 34,1 L 29,1 Q 0,${cBot} -29,1 L -34,1 Z`} fill={s.skin} />
        {/* shadow of the eyelid on the eyeball */}
        <path d={`M -29,1 Q 0,${cTop + 7} 29,1 Q 0,${cTop + 3} -29,1 Z`} fill="#000" opacity={0.12} />
      </g>
      {/* upper lash and eyelid crease */}
      <path
        d={`M -27,2 Q 0,${cTop - 1} 27,2`}
        fill="none"
        stroke={s.brow}
        strokeWidth={closedness > 0.6 ? 3.6 : 4.4}
        strokeLinecap="round"
      />
      <path d={`M ${side * 28 - side * 2},${-1} l ${side * 5},${-3}`} stroke={s.brow} strokeWidth={3} strokeLinecap="round" opacity={0.0} />
      <path
        d={`M -21,${-8 - 3 * wide + cTop * 0.18} Q 0,${cTop - 10 - wide * 3} 23,${-7 - 3 * wide}`}
        fill="none"
        stroke={s.skinLine}
        strokeWidth={2.4}
        strokeLinecap="round"
        opacity={closedness > 0.7 ? 0.0 : 0.55}
      />
      {/* bag under the eye when smiling */}
      <path
        d={`M -22,${12 + (cBot < 8 ? -2 : 0)} Q 0,${20 + cBot * 0.2} 22,${12}`}
        fill="none"
        stroke={s.skinShade}
        strokeWidth={2.5}
        strokeLinecap="round"
        opacity={0.5 + lidBot * 0.4}
      />
    </g>
  );
};

// ---- glasses: thin frame, hexagonal lenses -------------------------------------------------
// Rounded hexagon, widest at the outer top corner (local: +x = outer side).
const LENS = 'M -40,-33 L 26,-37 Q 31,-37 34,-34 L 49,-15 Q 52,-11 51,-6 L 37,29 Q 35,34 30,35 L -24,37 Q -29,37 -32,33 L -48,4 Q -50,0 -49,-5 L -44,-29 Q -43,-33 -40,-33 Z';
const Glasses: React.FC<{ s: AvatarStyle }> = ({ s }) => (
  <g strokeLinejoin="round" strokeLinecap="round" fill="none">
    {[-1, 1].map((side) => (
      <g key={side} transform={`translate(${side * 54} -12) scale(${side * 0.85} 0.97)`}>
        <path d={LENS} fill={s.lens} />
        <path d="M -30,-26 L -16,-29 L -33,22 L -42,18 Z" fill="#FFFFFF" opacity={0.12} stroke="none" />
        <path d="M -8,-31 L -1,-32 L -17,30 L -22,28 Z" fill="#FFFFFF" opacity={0.07} stroke="none" />
        <path d={LENS} stroke={s.glasses} strokeWidth={1.9} />
        <path d="M -38,-31 L 25,-35 L 47,-14" stroke={s.glassesLight} strokeWidth={1} opacity={0.5} />
      </g>
    ))}
    {/* bridge, nose pads and temples */}
    <path d="M -11,-24 Q 0,-30 11,-24" stroke={s.glasses} strokeWidth={1.9} />
    <path d="M -9,-14 q 2,8 1,13 M 9,-14 q -2,8 -1,13" stroke={s.glasses} strokeWidth={1.1} opacity={0.7} />
    <path d="M -98,-30 L -122,-25 M 98,-30 L 122,-25" stroke={s.glasses} strokeWidth={1.9} />
  </g>
);

// ---- nose ----------------------------------------------------------------------------------------
const Nose: React.FC<{ s: AvatarStyle }> = ({ s }) => (
  <g fill="none" strokeLinecap="round" strokeLinejoin="round">
    {/* flat shadow on the right side of the bridge, down to the tip */}
    <path d="M 7,-20 C 9,10 16,36 25,54 C 20,64 12,68 4,68 C 6,40 6,10 7,-20 Z" fill={s.skinShade} opacity={0.6} stroke="none" />
    {/* long straight bridge line on the left */}
    <path d="M -8,-14 C -9,14 -12,36 -17,52" stroke={s.skinLine} strokeWidth={2.2} opacity={0.4} />
    {/* narrow tip and nostril wings */}
    <path d="M -25,58 C -22,68 -9,71 0,69 C 9,71 22,68 25,58" stroke={s.skinLine} strokeWidth={3} opacity={0.9} />
    <path d="M -25,58 C -30,52 -28,44 -20,41 M 25,58 C 30,52 28,44 20,41" stroke={s.skinLine} strokeWidth={2.4} opacity={0.7} />
    <ellipse cx={-10} cy={65} rx={5} ry={2.3} fill="#7E5038" stroke="none" />
    <ellipse cx={10} cy={65} rx={5} ry={2.3} fill="#7E5038" stroke="none" />
    <ellipse cx={-2} cy={40} rx={3.6} ry={12} fill="#F5D2B0" opacity={0.35} stroke="none" />
  </g>
);

// ---- ear ------------------------------------------------------------------------------------
const Ear: React.FC<{ side: 1 | -1; s: AvatarStyle }> = ({ side, s }) => (
  // high (top at brow level, lobe at nose-tip level) and slightly protruding, tilted outward at the top
  <g transform={`translate(${side * 109} -6) rotate(${side * 9})`}>
    <ellipse cx={side * 7} cy={0} rx={22} ry={46} fill={s.skin} stroke={s.skinLine} strokeWidth={2.5} />
    <path d={`M ${side * 7},-26 C ${side * 21},-18 ${side * 21},16 ${side * 7},26`} fill="none" stroke={s.skinShade} strokeWidth={4.5} strokeLinecap="round" />
    <ellipse cx={side * 5} cy={8} rx={7} ry={13} fill={s.skinShade} opacity={0.6} />
  </g>
);

// ---- hair: high airy curls on top, sides shaved in a fade ------------------
interface Curl {
  x: number;
  y: number;
  r: number;
}

const rnd = (k: string, i: number) => random(`${k}-${i}`);

// One continuous curly mass shaped like a rounded rectangle, widest at the top (a little wider than the face at the
// temples): back part behind the face, front part over the forehead with a scalloped hairline.
const HAIRLINE = -108;
const bump = (x: number, y: number, r: number): Curl => ({ x, y, r });
const buildCurls = (): { back: Curl[]; front: Curl[] } => {
  // top: 8 large curls at irregular heights (peak toward the screen right), filled in by smaller ones; the bumps
  // overlap each other and the base mass so it stays one continuous silhouette
  const back: Curl[] = [
    bump(-98, -176, 19), bump(-82, -198, 25), bump(-54, -206, 21), bump(-28, -214, 27), bump(-2, -204, 22),
    bump(24, -222, 28), bump(54, -236, 26), bump(82, -214, 23), bump(102, -192, 20),
    bump(-66, -178, 14), bump(-12, -190, 15), bump(40, -198, 13), bump(70, -188, 16),
    // loose strays, each overlapping the mass
    bump(-104, -214, 12), bump(38, -244, 13), bump(108, -226, 13), bump(40, -222, 19), bump(8, -212, 18), bump(28, -234, 15), bump(60, -216, 18),
  ];
  // flanks (both sides, down to the temples)
  for (let j = 0; j < 4; j++) {
    for (const sd of [-1, 1]) {
      back.push(bump(sd * (112 + (rnd(`fx${sd}`, j) - 0.5) * 6), -176 + j * 22, 14 + rnd(`fr${sd}`, j) * 6));
    }
  }
  // scalloped lower front edge: hairline a little above the brows (lifted ~10 px), curls slightly overlapping the forehead
  const front: Curl[] = [];
  const n = 12;
  for (let i = 0; i < n; i++) {
    const x = -102 + (i * 204) / (n - 1);
    const edge = HAIRLINE - 0.0024 * x * x;
    front.push(bump(x + (rnd('qx', i) - 0.5) * 5, edge - 4 + (rnd('qy', i) - 0.5) * 10 + (i % 2) * 5, 13 + rnd('qr', i) * 6));
  }
  return { back, front };
};
const CURLS = buildCurls();

const CurlArc: React.FC<{ c: Curl; color: string }> = ({ c, color }) => (
  <path
    d={`M ${c.x - c.r * 0.55},${c.y + c.r * 0.15} A ${c.r * 0.62} ${c.r * 0.62} 0 0 1 ${c.x + c.r * 0.2},${c.y - c.r * 0.55}`}
    fill="none"
    stroke={color}
    strokeWidth={3}
    strokeLinecap="round"
    opacity={0.8}
  />
);

const BackHair: React.FC<{ s: AvatarStyle }> = ({ s }) => (
  <g>
    <rect x={-112} y={-206} width={224} height={106} rx={46} fill={s.hair} />
    {CURLS.back.map((c, i) => (
      <circle key={i} cx={c.x} cy={c.y} r={c.r} fill={s.hair} />
    ))}
    {CURLS.back.map((c, i) => (i % 2 === 0 ? <CurlArc key={`a${i}`} c={c} color={s.hairLight} /> : null))}
  </g>
);

// Front part, drawn over the forehead: solid body down to a scalloped hairline (no skin between curls and mass).
const FrontHair: React.FC<{ s: AvatarStyle }> = ({ s }) => {
  const pts = CURLS.front;
  const edge = (x: number) => HAIRLINE - 0.0024 * x * x;
  const body = `M -100,-170 L 100,-170 L 106,${edge(104)} ${pts.map((c) => `L ${c.x.toFixed(1)},${(c.y - 2).toFixed(1)}`).reverse().join(' ')} L -106,${edge(-104)} Z`;
  return (
    <g>
      <path d={body} fill={s.hair} />
      {pts.map((c, i) => (
        <circle key={i} cx={c.x} cy={c.y} r={c.r} fill={s.hair} />
      ))}
      {pts.map((c, i) => (i % 2 === 1 ? <CurlArc key={`a${i}`} c={c} color={s.hairLight} /> : null))}
      <path
        d="M -80,-170 C -60,-186 -30,-186 -12,-170 M 14,-176 C 34,-190 64,-184 78,-166 M -92,-132 C -80,-150 -60,-156 -40,-148"
        fill="none"
        stroke={s.hairLight}
        strokeWidth={3}
        strokeLinecap="round"
        opacity={0.7}
      />
    </g>
  );
};

// Clean fade: shaved skin from the temples to above the ear, getting lighter towards the bottom.
const Fade: React.FC<{ s: AvatarStyle }> = ({ s }) => {
  const id = useId().replace(/[^a-zA-Z0-9]/g, '_');
  return (
    <g>
      <defs>
        <linearGradient id={`fd${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={s.hair} stopOpacity={1} />
          <stop offset="0.45" stopColor={s.hairFade} stopOpacity={0.9} />
          <stop offset="1" stopColor={s.hairFade} stopOpacity={0.3} />
        </linearGradient>
      </defs>
      <clipPath id={`fc${id}`}>
        <path d={FACE_PATH} />
      </clipPath>
      <g clipPath={`url(#fc${id})`}>
        {[-1, 1].map((side) => (
          <path
            key={side}
            transform={`scale(${side} 1)`}
            d="M 120,-156 L 72,-156 C 74,-116 82,-60 94,-12 L 120,-8 Z"
            fill={`url(#fd${id})`}
          />
        ))}
      </g>
    </g>
  );
};

// ---- short beard and mustache ------------------------------------------------------------------
// From the photo: thin sideburns, sparse stubble on the lower cheeks (below a line from the ear to the mouth corners),
// a denser but short band along the jaw and on the chin, a thin mustache. The face shape stays readable through it.
const MOUTH_HOLE = 'M -44,109 A 44 15 0 1 0 44,109 A 44 15 0 1 0 -44,109 Z';
const STUBBLE_SHAPE =
  'M -130,-14 L -105,-14 C -101,22 -80,66 -54,94 C -30,90 30,90 54,94 C 80,66 101,22 105,-14 L 130,-14 L 130,240 L -130,240 Z ' +
  MOUTH_HOLE;
const DENSE_SHAPE =
  // neat jaw band: thin along the cheeks, wider under the lip and on the chin, inner edge passing the mouth corners
  'M -130,34 L -104,34 C -103,50 -100,66 -90,84 C -80,102 -68,114 -52,122 C -30,132 30,132 52,122 C 68,114 80,102 90,84 C 100,66 103,50 104,34 L 130,34 L 130,240 L -130,240 Z';

const Beard: React.FC<{ s: AvatarStyle }> = ({ s }) => {
  const id = useId().replace(/[^a-zA-Z0-9]/g, '_');
  // stubble texture: deterministic dots, denser towards the jaw
  const dots = React.useMemo(
    () =>
      Array.from({ length: 360 }, (_, i) => {
        const side = i % 2 === 0 ? -1 : 1;
        const y = -30 + random(`st-y-${i}`) * 220;
        return {
          x: side * random(`st-x-${i}`) * 104,
          y,
          r: 0.55 + random(`st-r-${i}`) * 0.7,
        };
      }),
    [],
  );
  return (
    <g>
      <clipPath id={`bf${id}`}>
        {/* the beard overflows the jaw by a few pixels at the chin (short volume) */}
        <path d={FACE_PATH} transform="translate(0 4) scale(1.03 1.02)" />
      </clipPath>
      <clipPath id={`bs${id}`}>
        <path d={STUBBLE_SHAPE} clipRule="evenodd" />
      </clipPath>
      <g clipPath={`url(#bf${id})`}>
        <path d={STUBBLE_SHAPE} fill={s.beard} fillRule="evenodd" opacity={0.22} />
        <path d={DENSE_SHAPE} fill={s.beard} opacity={0.7} />
        <g clipPath={`url(#bs${id})`}>
          {dots.map((d, i) => (
            <circle key={i} cx={d.x} cy={d.y} r={d.r} fill={s.beard} opacity={0.6} />
          ))}
        </g>
        {/* defined upper cheek line, from the sideburn to the moustache corner */}
        <path d="M -105,-14 C -101,22 -80,66 -54,94 M 105,-14 C 101,22 80,66 54,94" stroke={s.beard} strokeWidth={1.6} fill="none" opacity={0.3} />
        {/* soul patch under the lower lip */}
        <path d="M -11,128 C -7,135 7,135 11,128 C 6,140 -6,140 -11,128 Z" fill={s.beard} opacity={0.7} />
      </g>
    </g>
  );
};

// Thin mustache right above the lip, its ends dropping slightly towards the mouth corners.
const Moustache: React.FC<{ s: AvatarStyle }> = ({ s }) => (
  <g>
    <path
      d="M 0,77 C -14,74 -36,75 -54,84 C -60,89 -57,95 -51,92 C -36,85 -18,84 -3,85.5 L 0,85 L 3,85.5 C 18,84 36,85 51,92 C 57,95 60,89 54,84 C 36,75 14,74 0,77 Z"
      fill={s.beard}
      stroke={s.beard}
      strokeWidth={1}
      strokeLinejoin="round"
      opacity={0.78}
    />
  </g>
);

// Mouth line height (local frame): just under the nose base, as on the photo.
const MOUTH_Y = 107;

// ---- assembly ---------------------------------------------------------------------------------
export interface HeadProps {
  s: AvatarStyle;
  expression: Expression;
  mouthA: MouthShape;
  mouthB: MouthShape;
  mouthMix: number;
  blink: number;
  gaze: { x: number; y: number };
  brow: number;
  smile?: number;
  smirk?: number;
  wink?: number;
}

export const Head: React.FC<HeadProps> = ({ s, expression, mouthA, mouthB, mouthMix, blink, gaze, brow, smile = 0, smirk = 0, wink = 0 }) => {
  const id = useId().replace(/[^a-zA-Z0-9]/g, '_');
  const ef = EXPR_FACE[expression];
  const lid = (base: number) => base + (1 - base) * blink;
  const browLift = (b: Brow) => clamp(b.lift + brow * 9 + smirk * 7, -8, 28);
  return (
    <g>
      <BackHair s={s} />
      <Ear side={-1} s={s} />
      <Ear side={1} s={s} />
      {/* face + flat shadows */}
      <clipPath id={`f${id}`}>
        <path d={FACE_PATH} />
      </clipPath>
      <path d={FACE_PATH} fill={s.skin} />
      <g clipPath={`url(#f${id})`}>
        <path d="M 56,-160 C 100,-90 100,40 52,196 L 160,196 L 160,-160 Z" fill={s.skinShade} opacity={0.5} />
        <ellipse cx={0} cy={-148} rx={110} ry={16} fill={s.skinShade} opacity={0.55} />
        <ellipse cx={-64} cy={40} rx={22} ry={14} fill={s.blush} opacity={0.07} />
        <ellipse cx={64} cy={40} rx={22} ry={14} fill={s.blush} opacity={0.07} />
      </g>
      <path d={FACE_PATH} fill="none" stroke={s.skinLine} strokeWidth={2.5} opacity={0.55} />
      <Fade s={s} />
      <Eye side={-1} s={s} gaze={gaze} lidTop={lid(ef.lidTopL)} lidBot={ef.lidBotL} wide={ef.wide} />
      <Eye side={1} s={s} gaze={gaze} lidTop={Math.max(wink, lid(ef.lidTopR))} lidBot={Math.max(ef.lidBotR, wink * 0.3)} wide={ef.wide} />
      <Nose s={s} />
      <Glasses s={s} />
      <Beard s={s} />
      <Mouth a={mouthA} b={mouthB} mix={mouthMix} expression={expression} s={s} smile={smile} smirk={smirk} cy={MOUTH_Y} wScale={1.18} />
      <Moustache s={s} />
      <FrontHair s={s} />
      <path
        d={browPath(-1, browLift(ef.browL), ef.browL.tilt)}
        fill={s.brow}
        stroke={s.brow}
        strokeWidth={1.6}
        strokeLinejoin="round"
      />
      <path
        d={browPath(1, browLift(ef.browR), ef.browR.tilt)}
        fill={s.brow}
        stroke={s.brow}
        strokeWidth={1.6}
        strokeLinejoin="round"
      />
    </g>
  );
};
