// Contract between the animation state and an alternative mascot design ("look").
// A look draws itself in the local 520x630 box of the mascot (same box as the human figure, see FIGURE_BOX):
// the box is placed bottom-right of the 1080x1920 frame, scaled 0.82, and its lower part may overflow the frame.
// The scene cards sit above and to the left of the box, the caption block is above the scenes.
import type React from 'react';
import type { Palette } from '../../core/theme';
import type { Pose, Theme } from '../../core/types';
import type { FigureState } from '../anim';

export interface LookProps {
  state: FigureState; // everything that moves: pose + prevPose/poseMix, expression, mouth A/B/mix, blink, gaze, breathe...
  pal: Palette;       // colors of the current theme (paper: ink on cream, accent red-orange; night: light ink on black, accent yellow)
  theme: Theme;
}

export interface LookDef {
  Figure: React.FC<LookProps>;
  shadow: boolean; // true: the soft drop shadow of the canvas is applied under the drawing
  label: string;   // short name shown on comparison sheets
  place?: { dx: number; dy: number }; // screen-pixel offset of the whole mascot from LAYOUT.avatar (default 0, 0)
  isBigMove?: (from: Pose, to: Pose) => boolean; // pose changes that take the slower spring (default: the human rig's test)
}
