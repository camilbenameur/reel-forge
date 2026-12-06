// Scene "big-number": giant counting number, suffix, caption and a small arrow.
import React from 'react';
import { Easing, interpolate } from 'remotion';
import { FONTS } from '../../core/theme';
import type { SceneDefinition } from '../contract';
import { Frame, fade, fmtNum, float, useScene } from './kit';

interface Props {
  value: number;
  start?: number;
  decimals?: number;
  prefix?: string;
  suffix?: string;           // "K", "%", "M"...
  caption: string;
  note?: string;              // optional handwritten note (e.g. "a record"), off unless given
  arrow?: 'up' | 'down' | 'none';
  countDuration?: number;     // seconds
  cue?: string;               // the number appears and starts counting
  cueCaption?: string;
  teaser?: string;            // shown dimmed (instead of the number) until the cue, default "?"
}

const BigNumber: SceneDefinition<Props>['Component'] = ({ props, ctx }) => {
  const s = useScene(ctx);
  const t0 = s.cl(s.at(props.cue ?? 'enter', 0), 60);
  const tLeg = s.cl(s.at(props.cueCaption ?? 'caption', t0 + 40), 30);
  const dur = Math.max(6, Math.min(Math.round((props.countDuration ?? 1.4) * s.fps), s.dur - 20 - t0));
  const dep0 = props.start ?? 0;
  const decs = props.decimals ?? 0;
  // small integer values: a count would flash 0 -> 1 -> 2, so the final value pops instead
  const popOnly = decs === 0 && Math.abs(props.value - dep0) <= 12;
  const sincePop = s.frame - t0;
  const shake = popOnly && sincePop >= 0 ? Math.sin(sincePop * 2.3) * 9 * Math.exp(-sincePop / 6) : 0;
  const k = popOnly ? 1 : interpolate(s.frame, [t0, t0 + dur], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.exp) });
  const dep = props.start ?? 0;
  const v = dep + (props.value - dep) * k;
  const dec = props.decimals ?? 0;
  const teasing = t0 > 2 && s.frame < t0;
  const text = teasing ? (props.teaser ?? '?') : fmtNum(v, dec);
  const final = fmtNum(props.value, dec);
  const pPop = s.spr(t0, 'pop');
  // the number is already legible on the first frame (hard theme cut): it idles at 85 % before its cue
  const pEff = t0 > 2 ? 0.85 + 0.15 * pPop : pPop;
  // landing: 1 -> 1.15 -> 1 in 6 frames exactly on the cue
  const land = t0 > 2 && s.frame >= t0 && s.frame < t0 + 6 ? 1 + 0.15 * Math.sin(((s.frame - t0 + 1) / 6) * Math.PI) : 1;
  const popScale = (t0 > 2 ? 1 : popOnly ? 0.45 + 0.55 * pEff : 0.7 + 0.3 * pEff) * land;
  // suspense loop on the '?' teaser (deterministic): slow pulse + small wobble, gone on the cue
  const pulse = teasing ? 1 + 0.045 * Math.sin(s.frame / 7) : 1;
  const wobbleR = teasing ? 2.4 * Math.sin(s.frame / 11) : 0;
  const wobbleX = teasing ? 5 * Math.sin(s.frame / 5.5) : 0;
  const pLeg = s.spr(tLeg);
  const pArrow = s.spr(tLeg + 4, 'pop');
  const maxDigits = Math.max(final.length, 1);
  const sufW = props.suffix ? props.suffix.length * 0.26 + 0.35 : 0;
  const fs = Math.min(400, 900 / (maxDigits * 0.5 + sufW + (props.prefix ? 0.5 : 0)));
  const numTop = 24;
  const capTop = numTop + fs * 1.0 + 56;
  const up = (props.arrow ?? 'up') === 'up';
  const arrow = props.arrow !== 'none';
  const bounce = Math.sin(s.frame / 6) * 7;
  const settle = !popOnly && s.frame > t0 + dur ? 1 + 0.03 * Math.exp(-(s.frame - t0 - dur) / 6) * Math.cos((s.frame - t0 - dur) * 0.8) : 1;
  return (
    <Frame>
      <div style={{ position: 'absolute', left: 0, right: 0, top: numTop, textAlign: 'center', opacity: fade(pEff) * (teasing ? 0.78 + 0.14 * Math.sin(s.frame / 9) : 1), transform: `translate(${shake + wobbleX}px, ${(t0 > 2 ? 0 : (1 - pEff) * 60) + float(s, 6)}px) rotate(${wobbleR}deg) scale(${popScale * settle * pulse})` }}>
        <div style={{ display: 'inline-flex', alignItems: 'baseline', justifyContent: 'center', color: s.p.ink, lineHeight: 1 }}>
          {props.prefix ? <span style={{ fontFamily: FONTS.serif, fontStyle: 'italic', fontSize: fs * 0.4, color: s.p.accent, marginRight: 8 }}>{props.prefix}</span> : null}
          {Array.from(text).map((ch, i) => {
            const isDigit = /\d/.test(ch);
            return (
              <span key={i} style={{ fontFamily: FONTS.display, fontSize: fs, display: 'inline-block', minWidth: isDigit ? fs * 0.5 : undefined, textAlign: 'center' }}>
                {ch === ' ' ? <span style={{ display: 'inline-block', width: fs * 0.16 }} /> : ch}
              </span>
            );
          })}
          {props.suffix ? <span style={{ fontFamily: FONTS.serif, fontStyle: 'italic', fontSize: fs * 0.52, color: s.p.accent, marginLeft: 12 }}>{props.suffix}</span> : null}
        </div>
        <div style={{ margin: '10px auto 0', width: 560 * s.prog(t0 + 6, 18), height: 14, borderRadius: 7, background: s.p.accent }} />
      </div>
      <div style={{ position: 'absolute', left: 0, right: 0, top: capTop, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 28, padding: '0 40px', opacity: fade(pLeg), transform: `translateY(${(1 - pLeg) * 30}px)` }}>
        {arrow ? (
          <div style={{ width: 104, height: 104, borderRadius: 26, background: up ? s.p.success : s.p.accent, display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${0.3 + 0.7 * pArrow}) translateY(${(up ? -1 : 1) * bounce * 0.6}px)`, boxShadow: `0 10px 20px ${s.p.shadow}` }}>
            <svg width="58" height="58" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" style={{ transform: up ? undefined : 'rotate(180deg)' }}>
              <path d="M12 20 V5 M5 12 L12 5 L19 12" />
            </svg>
          </div>
        ) : null}
        <div style={{ fontFamily: FONTS.sans, fontWeight: 700, fontSize: 62, letterSpacing: -1, color: s.p.ink, maxWidth: 680, lineHeight: 1.08, textWrap: 'balance' as any }}>{props.caption}</div>
      </div>
      {/* small rising bars, low in the background; kept left of x = 560 (scene space) and above y = 1230 in the frame (bottom: 94) so they never touch the mascot's hair */}
      <div style={{ position: 'absolute', left: 30, width: 520, bottom: 94, height: 62, display: 'flex', alignItems: 'flex-end', gap: 8, opacity: fade(pLeg) * 0.9 }}>
        {Array.from({ length: 14 }, (_, i) => {
          const wave = Math.sin(s.frame / 7 - i * 0.7) * 9 + Math.sin(s.frame / 23 + i * 1.3) * 6;
          const h = Math.min(62, Math.max(8, ((14 + i * 4.6 + (i % 3) * 5) * (0.4 + 0.6 * s.prog(tLeg + i * 2, 16)) + wave) * 0.64));
          return <div key={i} style={{ flex: 1, height: h, borderRadius: 8, background: i === 13 ? s.p.accent : s.night ? 'rgba(244,242,238,0.22)' : 'rgba(10,10,10,0.14)' }} />;
        })}
      </div>
      {props.note ? (
        <div style={{ position: 'absolute', left: 60, top: numTop + fs * 1.0 + 8, fontFamily: FONTS.serif, fontStyle: 'italic', fontSize: 50, color: s.p.accent, opacity: fade(pLeg), transform: `rotate(-4deg) translateY(${float(s, 4, 2.4)}px)` }}>
          {props.note} ↘
        </div>
      ) : null}
    </Frame>
  );
};

export const bigNumber: SceneDefinition<Props> = {
  type: 'big-number',
  description:
    "Giant Anton number that counts up to its value, with an italic serif suffix, a caption and a small rising or falling arrow. Use it for a striking statistic, a measured result, a view or follower count.",
  exampleProps: {
    value: 2396686,
    suffix: 'views',
    caption: 'on a single reel',
    arrow: 'up',
    countDuration: 1.4,
  },
  cues: ['enter', 'caption'],
  Component: BigNumber,
};
