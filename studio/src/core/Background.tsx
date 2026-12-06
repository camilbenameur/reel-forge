// Background: theme color (paper <-> night fade), slowly drifting dot grid, very light grain.
import React from 'react';
import { AbsoluteFill, interpolateColors, useCurrentFrame } from 'remotion';
import { PALETTES } from './theme';

const GRAIN_SVG =
  "<svg xmlns='http://www.w3.org/2000/svg' width='256' height='256'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.9 0'/></filter><rect width='100%' height='100%' filter='url(#n)'/></svg>";
const GRAIN_URL = `url("data:image/svg+xml;utf8,${encodeURIComponent(GRAIN_SVG)}")`;

const DOT_STEP = 40;

// The grain is black alpha noise: multiplied over paper it darkens the page by its mean alpha (measured: 242,240,236 on
// a 245,243,239 target, i.e. x0.9878). The paper base is brightened by the inverse so the rendered paper decodes to
// #F5F3EF; over night, black grain in `screen` mode adds nothing. The grain stays very light.
const GRAIN_MEAN_DARKENING = 0.0122;
const compensate = (hex: string) =>
  '#' +
  [1, 3, 5]
    .map((i) =>
      Math.min(255, Math.round(parseInt(hex.slice(i, i + 2), 16) / (1 - GRAIN_MEAN_DARKENING)))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('');
const PAPER_BASE = compensate(PALETTES.paper.bg);

// `night`: 0 = paper, 1 = night (intermediate value during the animated switch).
export const Background: React.FC<{ night: number }> = ({ night }) => {
  const frame = useCurrentFrame();
  const bg = interpolateColors(night, [0, 1], [PAPER_BASE, PALETTES.night.bg]);
  const dot = interpolateColors(night, [0, 1], [PALETTES.paper.dot, PALETTES.night.dot]);

  // Slow drift of the grid (about 4.5 px/s in x, 3 px/s in y), periodic on the step.
  const ox = (frame * 0.15) % DOT_STEP;
  const oy = (frame * 0.1) % DOT_STEP;

  // Static paper grain: a grain that jumped every 2 frames cost bitrate (the whole frame changes) for no visible gain,
  // and Instagram's re-encode turns it into blotches. Kept very light, and the paper base is compensated (PAPER_BASE) so the rendered paper stays #F5F3EF.
  const gx = 0;
  const gy = 0;

  return (
    <AbsoluteFill style={{ backgroundColor: bg }}>
      <AbsoluteFill
        style={{
          backgroundImage: `radial-gradient(circle, ${dot} 2.2px, transparent 2.8px)`,
          backgroundSize: `${DOT_STEP}px ${DOT_STEP}px`,
          backgroundPosition: `${ox}px ${oy}px`,
        }}
      />
      <AbsoluteFill
        style={{
          backgroundImage: GRAIN_URL,
          backgroundSize: '256px 256px',
          backgroundPosition: `${gx}px ${gy}px`,
          opacity: 0.025,
          mixBlendMode: night > 0.5 ? 'screen' : 'multiply',
        }}
      />
    </AbsoluteFill>
  );
};
