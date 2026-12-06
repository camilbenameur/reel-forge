// Likeness check (1500x1000 still): a large head close-up and three poses at their on-screen size, on the paper
// background. Compare it side by side with a photo of the person the mascot is drawn from.
import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { PALETTES } from '../core/theme';
import type { AvatarTrack, Expression, MouthShape, Pose } from '../core/types';
import { FIGURE_BOX, Figure } from './Avatar';
import { computeState } from './anim';

const pal = PALETTES.paper;

const still = (pose: Pose, expression: Expression, mouth: MouthShape) => {
  const track: AvatarTrack = { visible: true, poses: [{ t: 0, pose, expression }], mouth: [{ t: 0, shape: mouth }], seed: 7 };
  return computeState(track, [], 0, 30, { still: true });
};

const Fig: React.FC<{ x: number; y: number; w: number; h: number; view: string; pose: Pose; expression: Expression; mouth: MouthShape }> = ({
  x,
  y,
  w,
  h,
  view,
  pose,
  expression,
  mouth,
}) => (
  <svg
    width={w}
    height={h}
    viewBox={view}
    style={{ position: 'absolute', left: x, top: y, overflow: 'hidden', filter: `drop-shadow(0 10px 16px ${pal.shadow})` }}
  >
    <Figure state={still(pose, expression, mouth)} />
  </svg>
);

export const AvatarLook: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  void fps;
  const mouths: MouthShape[] = ['X', 'D', 'B'];
  const m = mouths[frame % mouths.length];
  const { width: W, height: H } = FIGURE_BOX;
  return (
    <AbsoluteFill style={{ background: pal.bg }}>
      {/* head close-up, the face fills the cell like a passport photo */}
      <Fig x={0} y={0} w={620} h={620} view="120 -20 360 360" pose="neutral" expression="neutral" mouth={m} />
      {/* the three most used poses at on-screen scale (0.92) */}
      <Fig x={620} y={20} w={W * 0.92} h={H * 0.92} view={`0 0 ${W} ${H}`} pose="neutral" expression="smile" mouth="X" />
      <Fig x={0} y={600} w={W * 0.72} h={H * 0.72} view={`-120 0 ${W + 120} ${H}`} pose="point-scene" expression="smile" mouth="C" />
      <Fig x={460} y={600} w={W * 0.72} h={H * 0.72} view={`0 0 ${W} ${H}`} pose="facepalm" expression="skeptical" mouth="X" />
      <Fig x={900} y={600} w={W * 0.72} h={H * 0.72} view={`0 0 ${W} ${H}`} pose="thinking" expression="neutral" mouth="X" />
    </AbsoluteFill>
  );
};
