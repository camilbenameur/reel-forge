// Mono label at the top left ("// 03 — the stack") and counter at the top right
// ("API KEYS 2", value in the accent color). On a section change: typing effect + small spring.
import React from 'react';
import { spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { SPRINGS } from './motion';
import { FONTS, LAYOUT, type Palette } from './theme';
import type { Section, SceneSpec } from './types';

// Scenes that draw their own n/N progress: the top-right counter would duplicate it, so it is hidden while they are on screen.
const SELF_COUNTING = new Set(['step-grid', 'checklist', 'timeline-steps']);
const LABEL_SIZE = 35;
const START_CHARS = 7; // a label that replaces another starts with a few characters already typed (no blank label on the cut)

export const SectionLabel: React.FC<{ sections: Section[]; pal: Palette; scenes?: SceneSpec[] }> = ({ sections, pal, scenes = [] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  let idx = -1;
  sections.forEach((s, i) => {
    if (Math.round(s.start * fps) <= frame) idx = i;
  });
  if (idx < 0) return null;

  const sec = sections[idx];
  const prev = idx > 0 ? sections[idx - 1] : undefined;
  const at = Math.round(sec.start * fps);
  const text = `// ${sec.label}`;
  const initial = at <= 0 ? text.length : START_CHARS; // frame 0: first label fully typed
  const typeIn = (str: string, cps: number, delay = 0) =>
    str.slice(0, Math.min(str.length, initial + Math.max(0, Math.floor(((frame - at - delay) / fps) * cps))));
  const shown = at <= 0 ? text : typeIn(text, 48);
  const typing = shown.length < text.length;
  const caret = at <= 0 ? '' : typing || Math.floor((frame - at) / 8) % 2 === 0 ? (frame - at < fps * 1.2 ? '▍' : '') : '';

  const secEnd = idx + 1 < sections.length ? Math.round(sections[idx + 1].start * fps) : Infinity;
  const selfCounting = scenes.some(
    (sc) => SELF_COUNTING.has(sc.type) && Math.round(sc.start * fps) <= frame && frame < Math.round(sc.end * fps) && Math.round(sc.start * fps) < secEnd,
  );
  const counter = selfCounting ? undefined : sec.counter;
  let counterNode: React.ReactNode = null;
  if (counter) {
    const labelText = counter.label.toUpperCase();
    const labelShown = at <= 0 ? labelText : typeIn(labelText, 40, 2);
    const changed = !prev?.counter || prev.counter.value !== counter.value;
    const p = changed
      ? (at <= 0 ? 1 : spring({ frame: frame - (at + 2), fps, config: SPRINGS.pop }))
      : 1;
    const valueShown = true;
    counterNode = (
      <div
        style={{
          position: 'absolute',
          right: 80,
          top: LAYOUT.sectionLabelY,
          display: 'flex',
          alignItems: 'baseline',
          gap: 14,
          fontFamily: FONTS.mono,
          fontSize: LABEL_SIZE - 2,
          letterSpacing: '0.06em',
          color: pal.ink,
          whiteSpace: 'pre',
        }}
      >
        <span style={{ opacity: 0.75 }}>{labelShown}</span>
        {valueShown && (
          <span
            style={{
              display: 'inline-block',
              color: pal.accent,
              fontWeight: 800,
              fontSize: 42,
              transform: `scale(${0.6 + 0.4 * p})`,
              transformOrigin: 'right center',
              opacity: Math.min(1, p * 2.5),
            }}
          >
            {counter.value}
          </span>
        )}
      </div>
    );
  }

  return (
    <>
      <div
        style={{
          position: 'absolute',
          left: 80,
          top: LAYOUT.sectionLabelY,
          fontFamily: FONTS.mono,
          fontSize: LABEL_SIZE,
          fontWeight: 500,
          letterSpacing: '0.02em',
          color: pal.ink,
          whiteSpace: 'pre',
        }}
      >
        {shown}
        <span style={{ color: pal.accent }}>{caret}</span>
      </div>
      {counterNode}
    </>
  );
};
