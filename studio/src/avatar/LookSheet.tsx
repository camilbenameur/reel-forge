// Comparison sheet of one mascot design (1800x1100, props {look}). Every cell is the 520x630 mascot box at its
// on-screen scale (0.82), top row on the paper theme, bottom row on the night theme.
// Frame 0: poses. Frame 1: expressions and mouth shapes (neutral pose).
import React from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';
import { FONTS, PALETTES } from '../core/theme';
import type { AvatarTrack, Expression, MouthShape, Pose, Theme } from '../core/types';
import { FIGURE_BOX } from './Avatar';
import { computeState, type FigureState } from './anim';
import { lookOf } from './looks';

interface CellSpec {
  pose: Pose;
  expression: Expression;
  mouth: MouthShape;
  label: string;
  patch?: Partial<FigureState>;
}

const POSE_CELLS: CellSpec[] = [
  { pose: 'neutral', expression: 'neutral', mouth: 'D', label: 'neutral · talking (D)' },
  { pose: 'point-scene', expression: 'smile', mouth: 'C', label: 'point-scene' },
  { pose: 'thumbs-up', expression: 'smile', mouth: 'X', label: 'thumbs-up' },
  { pose: 'facepalm', expression: 'skeptical', mouth: 'X', label: 'facepalm' },
  { pose: 'celebrate', expression: 'laugh', mouth: 'D', label: 'celebrate' },
  { pose: 'point-up', expression: 'surprised', mouth: 'E', label: 'point-up' },
  { pose: 'thinking', expression: 'neutral', mouth: 'X', label: 'thinking' },
  { pose: 'point-down', expression: 'smile', mouth: 'B', label: 'point-down' },
];
const FACE_CELLS: CellSpec[] = [
  { pose: 'neutral', expression: 'neutral', mouth: 'X', label: 'neutral · rest (X)' },
  { pose: 'neutral', expression: 'smile', mouth: 'X', label: 'smile' },
  { pose: 'neutral', expression: 'surprised', mouth: 'E', label: 'surprised (E)' },
  { pose: 'neutral', expression: 'skeptical', mouth: 'X', label: 'skeptical' },
  { pose: 'neutral', expression: 'laugh', mouth: 'D', label: 'laugh (D)' },
  { pose: 'neutral', expression: 'wink', mouth: 'B', label: 'wink (B)', patch: { wink: 1 } },
  { pose: 'neutral', expression: 'neutral', mouth: 'F', label: 'talking (F) · blink', patch: { blink: 1 } },
  { pose: 'arms-open', expression: 'smile', mouth: 'A', label: 'arms-open (A)' },
];

const CELL_W = 450;
const CELL_H = 550;
const SCALE = 0.82;

const stateFor = (c: CellSpec): FigureState => {
  const track: AvatarTrack = { visible: true, poses: [{ t: 0, pose: c.pose, expression: c.expression }], mouth: [{ t: 0, shape: c.mouth }], seed: 7 };
  return { ...computeState(track, [], 0, 30, { still: true }), ...c.patch };
};

const Cell: React.FC<{ c: CellSpec; i: number; look: string }> = ({ c, i, look }) => {
  const theme: Theme = i < 4 ? 'paper' : 'night';
  const pal = PALETTES[theme];
  const def = lookOf(look);
  const x = (i % 4) * CELL_W;
  const y = Math.floor(i / 4) * CELL_H;
  return (
    <div style={{ position: 'absolute', left: x, top: y, width: CELL_W, height: CELL_H, background: pal.bg, overflow: 'hidden' }}>
      <svg
        width={FIGURE_BOX.width}
        height={FIGURE_BOX.height}
        viewBox={`0 0 ${FIGURE_BOX.width} ${FIGURE_BOX.height}`}
        style={{
          position: 'absolute',
          left: (CELL_W - FIGURE_BOX.width * SCALE) / 2,
          top: 30,
          overflow: 'visible',
          transform: `scale(${SCALE})`,
          transformOrigin: '0 0',
          filter: def.shadow ? `drop-shadow(0 10px 16px ${pal.shadow})` : undefined,
        }}
      >
        <def.Figure state={stateFor(c)} pal={pal} theme={theme} />
      </svg>
      <div style={{ position: 'absolute', left: 14, top: 10, font: `500 18px ${FONTS.mono}`, color: pal.muted }}>{c.label}</div>
      <div style={{ position: 'absolute', inset: 0, border: `1px solid ${pal.dot}` }} />
    </div>
  );
};

export const LookSheet: React.FC<{ look: string }> = ({ look }) => {
  const frame = useCurrentFrame();
  const cells = frame === 0 ? POSE_CELLS : FACE_CELLS;
  return (
    <AbsoluteFill style={{ background: '#777' }}>
      {cells.map((c, i) => (
        <Cell key={i} c={c} i={i} look={look} />
      ))}
    </AbsoluteFill>
  );
};
