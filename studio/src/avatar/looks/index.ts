// Registry of the mascot designs. "card" is the default; "human" is the original figure; the others are alternative
// art directions kept for comparison.
import { HUMAN_LOOK } from './human';
import { LOOK as blob } from './blob';
import { LOOK as card } from './card';
import { LOOK as glove } from './glove';
import { LOOK as ink } from './ink';
import { LOOK as orb } from './orb';
import { LOOK as screen } from './screen';
import type { LookDef } from './types';

export const LOOKS: Record<string, LookDef> = { human: HUMAN_LOOK, ink, card, blob, screen, glove, orb };
export type LookName = keyof typeof LOOKS;
// The mascot used when the timeline names none.
export const DEFAULT_LOOK = 'card';
export const lookOf = (name: string | undefined): LookDef => LOOKS[name ?? DEFAULT_LOOK] ?? LOOKS[DEFAULT_LOOK];
