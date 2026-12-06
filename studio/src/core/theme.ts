// Style tokens. Colors sampled from captures of the reference format
// (background #F5F3EF, accent #FF4A20, black #0A0A0A, yellow of the night variant #FEED66).
import type { Theme } from './types';

export interface Palette {
  bg: string;        // background
  dot: string;       // grid dots
  ink: string;       // main text
  muted: string;     // upcoming text (words not yet said), secondary captions
  accent: string;    // keywords, stamps, badges
  accentDark: string;
  card: string;      // card / window background
  cardInk: string;
  line: string;      // thin strokes, borders
  shadow: string;    // card drop shadow
  success: string;
}

export const PALETTES: Record<Theme, Palette> = {
  paper: {
    bg: '#F5F3EF',
    dot: 'rgba(10,10,10,0.10)',
    ink: '#0A0A0A',
    muted: '#6E6A64',
    accent: '#FF4A20',
    accentDark: '#C9361A',
    card: '#FFFFFF',
    cardInk: '#0A0A0A',
    line: '#0A0A0A',
    shadow: 'rgba(10,10,10,0.18)',
    success: '#0A0A0A', // no green in the paper theme (reference: red-orange and black),
  },
  night: {
    bg: '#0A0A0A',
    dot: 'rgba(255,255,255,0.08)',
    ink: '#F4F2EE',
    muted: '#8C8983',
    accent: '#FEED66',
    accentDark: '#D9C53F',
    card: '#151515',
    cardInk: '#F4F2EE',
    line: '#F4F2EE',
    shadow: 'rgba(0,0,0,0.6)',
    success: '#57D68D',
  },
};

// Families declared by core/fonts.tsx (OFL files in public/fonts).
// Every stack falls back on a BUNDLED font (Inter Tight) before any system font: a render machine without system fonts
// (the ARM render VM has none) otherwise draws tofu boxes for glyphs a display font lacks (arrows, check marks...).
export const FONTS = {
  sans: '"Inter Tight", system-ui, sans-serif',                         // captions, interface text
  serif: '"Instrument Serif", "Inter Tight", Georgia, serif',          // keywords, in italics
  display: '"Anton", "Bebas Neue", "Inter Tight", Impact, sans-serif', // condensed uppercase titles
  mono: '"JetBrains Mono", "Inter Tight", Consolas, monospace',        // labels such as "// 03 — the stack"
} as const;

export const CANVAS = { width: 1080, height: 1920 } as const;

// Layout zones (pixels on 1080x1920). The mascot occupies the bottom-right corner.
export const LAYOUT = {
  sectionLabelY: 220,                                   // mono label and counter (below the Instagram header zone, above the captions)
  captions: { x: 80, y: 300, width: 900, maxLines: 3, fontSize: 64, lineHeight: 1.12 },
  scene: { x: 60, y: 560, width: 960, height: 760 },
  avatar: { x: 465, y: 1262, width: 520, height: 630 }, // bottom-right anchor, overflows the frame at the bottom
  safeRight: 140,                                       // vertical buttons of the platform UI
  safeBottom: 380,                                      // caption and bar of the platform UI
} as const;

export const palette = (theme: Theme): Palette => PALETTES[theme];
