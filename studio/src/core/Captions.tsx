// Word-by-word captions: one page at a time (1 to 3 lines). A word that has started = full ink, an
// upcoming word = contrasted grey, a keyword = Instrument Serif italic in the accent color, slightly larger.
// Line breaking is computed by hand (canvas measurement) to guarantee at most 3 lines within
// LAYOUT.captions.width, shrinking the font size if needed, and to never split a non-breaking
// space (French typography).
import React from 'react';
import { Easing, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { FONTS, LAYOUT, type Palette } from './theme';
import type { CaptionPage, Language, Word } from './types';

const SANS_WEIGHT = 600;
const BASE_FONT = 70;             // 68 to 72 px like the reference (LAYOUT.captions.fontSize is the fallback)
const LETTER_SPACING_EM = -0.012; // slightly negative letter spacing
const EMPHASIS_SCALE = 1.15;      // keywords (serif italic) read lighter than the sans text: larger + faux-bold
const POP_PEAK = 0.09;            // keyword pop: extra scale at the peak, reserved as right margin so it never overlaps the next word
const EMPHASIS_STROKE_EM = 0.014; // thin same-colour stroke (faux-bold) on keywords
const MIN_FONT = 36;
const PAGE_IN_FRAMES = 3;
const KEYWORD_POP_FRAMES = 8;
const NBSP = /[  ]/;

// --- Text measurement -------------------------------------------------------------------------

let ctx: CanvasRenderingContext2D | null | undefined;
const cache = new Map<string, number>();

const measureBase = (text: string, emphasis: boolean): number => {
  const key = `${emphasis ? 'e' : 's'}|${text}`;
  const hit = cache.get(key);
  if (hit !== undefined) return hit;
  if (ctx === undefined) {
    ctx = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');
  }
  let w: number;
  if (!ctx) {
    w = text.length * 100 * (emphasis ? 0.42 : 0.52);
  } else {
    ctx.font = emphasis
      ? `italic 400 100px "Instrument Serif"`
      : `${SANS_WEIGHT} 100px "Inter Tight"`;
    w = ctx.measureText(text).width;
  }
  // Do not cache until the fonts are loaded (fallback measurement otherwise).
  if (typeof document === 'undefined' || document.fonts.status === 'loaded') cache.set(key, w);
  return w;
};

// Width at 1 px of font size (emphasis: enlarged).
const wordWidth = (w: Word) =>
  (measureBase(w.text, w.emphasis) / 100 + (w.emphasis ? 0 : w.text.length * LETTER_SPACING_EM)) *
  (w.emphasis ? EMPHASIS_SCALE * (1 + POP_PEAK) : 1);
const spaceWidth = () => measureBase(' ', false) / 100;

// --- Line breaking --------------------------------------------------------------------------

// A word must not be separated from the previous one ("word" + "?"), nor from an opening quote or
// parenthesis, nor from a trailing non-breaking space.
// A short function word (the, a, of, to, de, le, que, je...) stays glued to the next word: never a line
// break between the two. The list depends on the reel language.
const SMALL_WORDS: Record<Language, Set<string>> = {
  en: new Set(
    ('a an the of to in on at by for and or but nor so yet as if is it its be am are was i me my we us our you your he him his ' +
      'she her they them their this that these those with from into onto than then not no do does did can will').split(' '),
  ),
  fr: new Set(
    ('le la les un une des de du d l à a au aux en et ou ni mais donc or car que qu ce cet cette ces mon ton son ma ta sa mes tes ' +
      'ses je tu il elle on nous vous ils elles me te se ne n y si sur dans par pour avec sans sous c j m s t').split(' '),
  ),
};
const isSmall = (w: Word, language: Language): boolean => {
  if (w.emphasis || /[,;:.!?…]$/.test(w.text)) return false;
  const bare = w.text.toLowerCase().replace(/[’']$/, '').replace(/^.*[’']/, '');
  return SMALL_WORDS[language].has(bare) && w.text.length <= 5;
};
const glued = (prev: Word, cur: Word, language: Language): boolean =>
  isSmall(prev, language) ||
  /^[?!:;»%€)\]…]/.test(cur.text) ||
  /[«(\[]$/.test(prev.text) ||
  NBSP.test(prev.text.slice(-1)) ||
  NBSP.test(cur.text.charAt(0));

interface Layout {
  fontSize: number;
  lines: number[][]; // local indices into `words`
}

// Rebalance the greedy result: same number of lines, units kept in order, minimising the sum of squared slack
// (no orphan on the last line). Returns null when no feasible split exists.
const rebalance = (
  units: number[][],
  unitW: (u: number[]) => number,
  size: number,
  n: number,
  width: number,
): number[][] | null => {
  const sp = spaceWidth() * size;
  const m = units.length;
  const w = units.map((u) => unitW(u) * size);
  const lineW = (a: number, b: number) => {
    let t = 0;
    for (let i = a; i < b; i++) t += w[i];
    return t + sp * (b - a - 1);
  };
  const INF = 1e18;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(INF));
  const from: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(-1));
  dp[0][0] = 0;
  for (let k = 1; k <= n; k++) {
    for (let j = k; j <= m; j++) {
      for (let i = k - 1; i < j; i++) {
        if (dp[k - 1][i] >= INF) continue;
        const lw = lineW(i, j);
        if (lw > width) continue;
        const slack = width - lw;
        // The last line is not penalised for being short as such, but a single short word is: weight it normally.
        const cost = dp[k - 1][i] + slack * slack;
        if (cost < dp[k][j]) {
          dp[k][j] = cost;
          from[k][j] = i;
        }
      }
    }
  }
  if (dp[n][m] >= INF) return null;
  const cuts: number[] = [];
  let j = m;
  for (let k = n; k >= 1; k--) {
    const i = from[k][j];
    cuts.unshift(i);
    j = i;
  }
  cuts.push(m);
  const out: number[][] = [];
  for (let k = 0; k < n; k++) out.push(units.slice(cuts[k], cuts[k + 1]).flat());
  return out;
};

const layoutWords = (words: Word[], language: Language): Layout => {
  const { width, maxLines } = LAYOUT.captions;
  const base = BASE_FONT;
  // Group into unbreakable units.
  const units: number[][] = [];
  words.forEach((w, i) => {
    if (i > 0 && glued(words[i - 1], w, language)) units[units.length - 1].push(i);
    else units.push([i]);
  });
  const unitW = (u: number[]) =>
    u.reduce((s, i) => s + wordWidth(words[i]), 0) + spaceWidth() * (u.length - 1);

  let best: Layout = { fontSize: MIN_FONT, lines: [words.map((_, i) => i)] };
  for (let size = base; size >= MIN_FONT; size -= 2) {
    const sp = spaceWidth() * size;
    const lines: number[][] = [];
    let cur: number[] = [];
    let curW = 0;
    let ok = true;
    for (const u of units) {
      const w = unitW(u) * size;
      if (w > width) ok = false;
      if (cur.length && curW + sp + w > width) {
        lines.push(cur);
        cur = [];
        curW = 0;
      }
      curW += (cur.length ? sp : 0) + w;
      cur = cur.concat(u);
    }
    if (cur.length) lines.push(cur);
    best = { fontSize: size, lines: lines.length > 1 && ok ? rebalance(units, unitW, size, lines.length, width) ?? lines : lines };
    if (ok && lines.length <= maxLines) return best;
  }
  return best;
};

// --- Component -------------------------------------------------------------------------------

// Frame at which a page becomes the current one (same rule as the page selection: start <= t).
const switchFrame = (p: CaptionPage, fps: number) => Math.ceil(p.start * fps - 1e-6);

interface PageViewProps {
  page: CaptionPage;
  isFirst: boolean;
  words: Word[];
  pal: Palette;
  language: Language;
  opacity: number;   // crossfade / hold fade
  rise: number;      // 0 to 1 entrance progress (translateY)
}

const PageView: React.FC<PageViewProps> = ({ page, isFirst, words, pal, language, opacity, rise }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pageWords = page.words.map((i) => words[i]).filter(Boolean);
  if (!pageWords.length) return null;
  const layout = layoutWords(pageWords, language);

  const { lineHeight, x, y, width } = LAYOUT.captions;
  const size = layout.fontSize;

  return (
    <div
      style={{
        position: 'absolute',
        left: x,
        top: y,
        width,
        opacity,
        transform: `translateY(${(1 - rise) * 16}px)`,
        fontFamily: FONTS.sans,
        fontWeight: SANS_WEIGHT,
        fontSize: size,
        lineHeight,
        letterSpacing: `${LETTER_SPACING_EM}em`,
      }}
    >
      {layout.lines.map((line, li) => (
        <div key={li} style={{ display: 'flex', whiteSpace: 'pre', height: size * lineHeight }}>
          {line.map((wi, k) => {
            const w = pageWords[wi];
            let wf = Math.round(w.start * fps);
            // First page: the opening words are already in ink on frame 0 (cover frame / thumbnail).
            if (isFirst && wf <= 8) wf = Math.min(wf, -2);
            // "Upcoming" to "said" transition over 2 frames from the start of the word; the whole page is visible from its first frame.
            const said = interpolate(frame, [wf, wf + 2], [0, 1], {
              extrapolateLeft: 'clamp',
              extrapolateRight: 'clamp',
            });
            const color = w.emphasis ? mix(pal.muted, pal.accent, said) : mix(pal.muted, pal.ink, said);
            // keyword pop: 1 -> 1 + POP_PEAK -> 1 over KEYWORD_POP_FRAMES from the start of the word
            const kf = frame - wf;
            const pop = w.emphasis && kf >= 0 && kf < KEYWORD_POP_FRAMES ? 1 + POP_PEAK * Math.sin((kf / KEYWORD_POP_FRAMES) * Math.PI) : 1;
            const kwSize = size * EMPHASIS_SCALE;
            // Keywords grow to the right from their left edge: reserve the peak growth as extra right margin.
            const extra = w.emphasis ? (measureBase(w.text, true) / 100) * kwSize * POP_PEAK : 0;
            const gap = (k < line.length - 1 ? spaceWidth() * size : 0) + extra;
            return (
              <span
                key={wi}
                style={{
                  display: 'inline-block',
                  marginRight: gap,
                  transform: `scale(${pop})`,
                  transformOrigin: 'left bottom',
                  color,
                  ...(w.emphasis
                    ? {
                        fontFamily: FONTS.serif,
                        fontStyle: 'italic',
                        fontWeight: 400,
                        letterSpacing: 0,
                        fontSize: kwSize,
                        lineHeight: `${size * lineHeight}px`,
                        WebkitTextStroke: `${(kwSize * EMPHASIS_STROKE_EM).toFixed(2)}px currentColor`,
                      }
                    : {}),
                }}
              >
                {w.text}
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

export const Captions: React.FC<{
  pages: CaptionPage[];
  words: Word[];
  pal: Palette;
  language?: Language;
}> = ({ pages, words, pal, language = 'en' }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  // Current page: the last one started, held 0.25 s after its end (no visual gap).
  let pageIdx = -1;
  pages.forEach((p, i) => {
    if (p.start <= t + 1e-6) pageIdx = i;
  });
  if (pageIdx < 0) return null;
  const page = pages[pageIdx];
  if (t > page.end + 0.25) return null;

  const holdEnd = (p: CaptionPage) => Math.round((p.end + 0.25) * fps);
  const holdOut = (p: CaptionPage) =>
    interpolate(frame, [holdEnd(p) - 2, holdEnd(p)], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  // Page entrance: a 3-frame rise + fade that STARTS ON the switch frame, already at ~70% opacity (eased), so the
  // caption band is never empty. The old page is NOT kept for a crossfade: two pages drawn in the same place read as
  // ghosted, overprinted text, which is worse than a clean cut.
  const sf = switchFrame(page, fps);
  const first = pageIdx === 0 && sf <= 0; // on screen from frame 0: the first frame is the thumbnail and the hook
  const k = frame - sf; // 0 on the switch frame
  const pin = first
    ? 1
    : interpolate(k, [-1, PAGE_IN_FRAMES - 1], [0, 1], {
        extrapolateLeft: 'clamp',
        extrapolateRight: 'clamp',
        easing: Easing.out(Easing.cubic),
      });

  return (
    <PageView
      key={`p${pageIdx}`}
      page={page}
      isFirst={pageIdx === 0}
      words={words}
      pal={pal}
      language={language}
      opacity={holdOut(page) * pin}
      rise={pin}
    />
  );
};

// Linear mix of two CSS colors through color-mix (recent Chromium), no manual computation.
const mix = (a: string, b: string, p: number): string =>
  p <= 0 ? a : p >= 1 ? b : `color-mix(in srgb, ${b} ${(p * 100).toFixed(1)}%, ${a})`;
