// The original figure, wrapped as a look.
import React from 'react';
import { Figure as HumanFigure } from '../Avatar';
import type { LookDef, LookProps } from './types';

const Figure: React.FC<LookProps> = ({ state }) => <HumanFigure state={state} />;

export const HUMAN_LOOK: LookDef = { Figure, shadow: true, label: 'human' };
