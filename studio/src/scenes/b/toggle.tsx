// Scene "toggle": settings whose switches flip, one of them highlighted with a stamp.
import React from 'react';
import { FONTS } from '../../core/theme';
import type { SceneDefinition } from '../contract';
import { Mono, SceneRoot, cardStyle, prog, useKit } from './kit';

export type ToggleIcon = 'bell' | 'bolt' | 'save' | 'scissors' | 'clock' | 'eye' | 'mic';
const FALLBACK_ICONS: ToggleIcon[] = ['bell', 'bolt', 'save'];

const IconShape: React.FC<{ kind: ToggleIcon; fill: string }> = ({ kind, fill }) => {
  switch (kind) {
    case 'bell': return <><path d="M20 6 C12 6 9 12 9 18 V25 L5 30 H35 L31 25 V18 C31 12 28 6 20 6 Z" /><path d="M16 34 a4 4 0 0 0 8 0" /></>;
    case 'bolt': return <path d="M23 4 L8 23 H19 L16 36 L32 16 H21 Z" fill={fill} />;
    case 'save': return <><path d="M7 7 H27 L33 13 V33 H7 Z" /><path d="M13 7 V16 H25 V7" /><rect x={12} y={23} width={16} height={10} /></>;
    case 'scissors': return <><circle cx={10} cy={30} r={5} /><circle cx={10} cy={10} r={5} /><path d="M14 13 L34 32 M14 27 L34 8" /></>;
    case 'clock': return <><circle cx={20} cy={20} r={15} /><path d="M20 10 V20 L27 24" /></>;
    case 'eye': return <><path d="M3 20 C9 10 31 10 37 20 C31 30 9 30 3 20 Z" /><circle cx={20} cy={20} r={5} fill={fill} /></>;
    case 'mic': return <><rect x={14} y={4} width={12} height={20} rx={6} /><path d="M9 18 C9 30 31 30 31 18 M20 29 V36" /></>;
  }
};

interface ToggleProps {
  title: string;
  // rows with a `cue` flip from OFF to ON on that word; rows without a cue never move (they stay `active` ?? OFF)
  rows: { label: string; hint?: string; cue?: string; focus?: boolean; active?: boolean; icon?: ToggleIcon }[];
  stamp?: string;   // "ENABLED"
  beatRow?: number; // row (index) pulsed by the late beat; default = the row with the latest cue
}

const ToggleScene: SceneDefinition<ToggleProps>['Component'] = ({ props, ctx }) => {
  const k = useKit(ctx);
  const { frame, p } = k;
  // one ON colour everywhere
  const ON = p.accent;
  const OFF = k.night ? '#3A3834' : '#D5D1CA';
  const ink70 = `${p.cardInk}B3`;
  const cardU = Math.min(1, k.sp(k.cue('card', 0), 'soft'));
  const lines = props.rows;
  const hasCue = (l: ToggleProps['rows'][number]) => !!l.cue && ctx.cue(l.cue, -1) >= 0;
  // last scripted moment: after it the scene gets a slow late beat so nothing stays dead still
  const idxF = Math.max(0, lines.findIndex((l) => l.focus));
  const cueTimes = lines.map((l, i) => (hasCue(l) ? k.cue(l.cue, 24 + i * 22) : 0));
  const stampAt = k.cue('stamp', k.cue(lines[idxF]?.cue, 24 + idxF * 22) + 8);
  const tLast = Math.max(0, stampAt, ...cueTimes);
  const late = Math.max(0, frame - (tLast + 24));
  // late beat: optional cue `beat` starts a visible pulse (row flash + ring) repeating every second; without the cue it starts 24 frames after the last cue
  const beatCue = ctx.cue('beat', -1) >= 0 ? k.cue('beat', 0) : -1;
  const beatStart = beatCue >= 0 ? beatCue : tLast + 24;
  const BEAT = 30;
  const sinceBeat = frame - beatStart;
  const beatPh = sinceBeat >= 0 ? (sinceBeat % BEAT) / BEAT : 1;
  const lastCued = cueTimes.reduce((bi, t, i) => (t > cueTimes[bi] ? i : bi), idxF);
  const beatIdx = props.beatRow ?? (cueTimes.some((t) => t > 0) ? lastCued : idxF);
  const breathe = late > 0 ? 1 + 0.012 * Math.sin(late / 20) * Math.min(1, late / 30) : 1;
  const rowH = 160;
  return (
    <SceneRoot>
      <div style={{ position: 'absolute', left: 10, top: 36, width: 940, ...cardStyle(k, { padding: '24px 34px 14px' }), opacity: 0.92 + 0.08 * Math.min(1, cardU / 0.4), transform: `translateY(${(1 - cardU) * 30}px) scale(${breathe})` }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
          <div style={{ fontFamily: FONTS.display, fontSize: 66, textTransform: 'uppercase' }}>{props.title}</div>
          <div style={{ display: 'flex', gap: 8 }}>{[0, 1, 2].map((i) => <div key={i} style={{ width: 10, height: 10, borderRadius: 5, background: p.muted }} />)}</div>
        </div>
        {lines.map((l, i) => {
          const cued = hasCue(l);
          const at = k.cue(l.cue, 24 + i * 22);
          // cued rows flip OFF -> ON on their word; uncued rows keep their initial state (OFF unless `active`)
          const on = cued ? (l.active === false ? 0 : prog(frame, at - 2, at + 7)) : l.active ? 1 : 0;
          const pop = cued ? k.sp(at, 'pop') : 0;
          const big = !!l.focus;
          const tw = big ? 220 : 160;
          const th = big ? 120 : 86;
          const kn = th - 14;
          const bump = Math.max(0, Math.min(1, pop) - 0) && Math.max(0, pop - 1);
          return (
            <div
              key={i}
              style={{
                height: big ? rowH + 30 : rowH - 20, display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderTop: `2px ${i ? 'dashed' : 'solid'} ${p.line}22`, position: 'relative',
                background: big ? `${p.accent}${k.night ? '22' : '14'}` : 'transparent', margin: big ? '0 -34px' : 0, padding: big ? '0 34px' : 0,
              }}
            >
              {i === beatIdx && sinceBeat >= 0 && on > 0.5 && (
                <div style={{ position: 'absolute', top: 0, bottom: 0, left: big ? 0 : -34, right: big ? 0 : -34, background: p.accent, opacity: 0.3 * (1 - beatPh) ** 2, pointerEvents: 'none' }} />
              )}
              <div style={{ display: 'flex', alignItems: 'center', gap: 22, position: 'relative' }}>
                <div style={{ width: big ? 92 : 76, height: big ? 92 : 76, borderRadius: 22, background: big ? p.accent : (k.night ? '#2A2926' : '#EFECE6'), border: `3px solid ${k.border}`, display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none', transform: `rotate(${k.dr(3, 3, i)}deg)` }}>
                  <svg width={big ? 54 : 44} height={big ? 54 : 44} viewBox="0 0 40 40" fill="none" stroke={big ? k.onAccent : p.cardInk} strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round">
                    <IconShape kind={l.icon ?? FALLBACK_ICONS[i % 3]} fill={big ? k.onAccent : p.accent} />
                  </svg>
                </div>
                <div>
                  <div style={{ fontFamily: FONTS.sans, fontWeight: 800, fontSize: big ? 58 : 48, letterSpacing: -0.5, lineHeight: 1.05 }}>{l.label}</div>
                  {l.hint && <Mono k={k} size={32} color={ink70} style={{ marginTop: 4 }}>{l.hint}</Mono>}
                </div>
              </div>
              <div style={{ position: 'relative' }}>
                <div style={{ width: tw, height: th, borderRadius: th / 2, background: on > 0.5 ? ON : OFF, border: `3px solid ${k.border}`, position: 'relative', transition: 'none' }}>
                  <div
                    style={{
                      position: 'absolute', top: 4, left: 4 + (tw - kn - 14) * on, width: kn, height: kn, borderRadius: kn / 2, background: '#fff', border: `3px solid ${k.night ? '#0A0A0A' : '#0A0A0A'}`,
                      boxShadow: '0 6px 10px rgba(0,0,0,.28)', transform: `scaleX(${1 + 0.25 * Math.sin(on * Math.PI)}) scale(${1 + 0.1 * bump})`,
                    }}
                  />
                </div>
                {big && on > 0 && cued && (
                  <div style={{ position: 'absolute', left: -20, top: -24, width: tw + 40, height: th + 48, borderRadius: (th + 48) / 2, border: `5px solid ${p.accent}`, opacity: 1 - prog(frame, at, at + 16), transform: `scale(${1 + 0.25 * prog(frame, at, at + 16)})` }} />
                )}
                {i === beatIdx && sinceBeat >= 0 && on > 0.5 && (
                  <div style={{ position: 'absolute', left: -14, top: -14, width: tw + 28, height: th + 28, borderRadius: (th + 28) / 2, border: `6px solid ${ON}`, opacity: 0.95 * (1 - beatPh), transform: `scale(${1 + 0.35 * beatPh})` }} />
                )}
              </div>
            </div>
          );
        })}
      </div>
      {props.stamp && (() => {
        const sc = k.sp(stampAt, 'pop');
        // sits in the header band, between the title and the menu dots: covers neither
        return (
          <div
            style={{
              position: 'absolute', right: 130, top: 20, border: `6px solid ${ON}`, color: ON, fontFamily: FONTS.display, fontSize: 64, padding: '2px 22px 6px', borderRadius: 12, letterSpacing: 3,
              transform: `rotate(-8deg) scale(${Math.min(1.2, 0.4 + 0.6 * sc) + (sc < 1 ? (1 - sc) * 0.6 : 0)})`, opacity: Math.min(1, sc * 3), background: `${p.card}F2`,
            }}
          >
            {props.stamp}
          </div>
        );
      })()}
    </SceneRoot>
  );
};

export const toggleScene: SceneDefinition<ToggleProps> = {
  type: 'toggle',
  description: "Settings card whose switches flip to orange/green, one of them enlarged with an \"ENABLED\" stamp: turn on an option, a mode, a hidden trick.",
  exampleProps: {
    title: 'Settings',
    rows: [
      { label: 'Notifications', hint: 'all the time' },
      { label: 'Agent mode', hint: 'the right setting', focus: true },
      { label: 'Auto-save', hint: 'every 5 min' },
    ],
    stamp: 'ENABLED',
  },
  cues: ['card', 'stamp', 'beat'],
  Component: ToggleScene,
};
