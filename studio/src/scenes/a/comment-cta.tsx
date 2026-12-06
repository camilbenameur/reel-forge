// Scene "comment-cta": comment box where the keyword is typed letter by letter, then a click on Post.
import React from 'react';
import { Easing, interpolate } from 'remotion';
import { FONTS } from '../../core/theme';
import { typed } from '../../core/motion';
import type { SceneDefinition } from '../contract';
import { Cursor, Frame, Ripple, cardStyle, fade, float, useScene } from './kit';

interface ExistingComment {
  author: string;
  text: string;
}

interface Props {
  word: string;              // the keyword to comment, e.g. "SKILL"
  placeholder?: string;
  button?: string;          // "Post"
  hint?: string;              // handwritten note above the input, default "one word only ↓"
  username?: string;          // author of the posted comment
  title?: string;           // "Comments"
  total?: string;           // "1,204"
  existing?: ExistingComment[];
  cue?: string;             // box entrance
  cueWord?: string;          // word before the keyword (e.g. "Comment"): typing starts ~8 frames after it
  cueType?: string;          // optional: exact start of typing (default cue 'type'); wins over cueWord
  cueClick?: string;         // click on Post
}

const Avatar: React.FC<{ letter: string; size?: number; bg: string; fg: string }> = ({ letter, size = 64, bg, fg }) => (
  <div style={{ width: size, height: size, borderRadius: size / 2, background: bg, color: fg, fontFamily: FONTS.display, fontSize: size * 0.5, lineHeight: `${size}px`, textAlign: 'center', flex: 'none' }}>
    {letter.toUpperCase()}
  </div>
);

// "1,204" -> "1,205" (the comment total ticks up when the comment is posted)
const bumpTotal = (t: string) => {
  const m = t.match(/^(\D*)([\d.,\s]+)(\D*)$/);
  if (!m) return t;
  const digits = m[2].replace(/\D/g, '');
  const sep = m[2].replace(/\d/g, '').charAt(0);
  const next = String(Number(digits) + 1);
  return m[1] + (sep ? next.replace(/\B(?=(\d{3})+(?!\d))/g, sep) : next) + m[3];
};

const CommentCta: SceneDefinition<Props>['Component'] = ({ props, ctx }) => {
  const s = useScene(ctx);
  const t0 = s.cl(s.at(props.cue ?? 'enter', 0), 40);
  // typing starts on the keyword itself: cue 'type' if present, else 8 frames after 'word' (the word before the keyword)
  const hasType = ctx.cue(props.cueType ?? 'type', -1) >= 0;
  // the keyword is typed from 4 frames before its spoken start (cue 'type'), at ~11 letters/s: it ends with the spoken word.
  // The margin only keeps the click and the new row in the scene; it never pulls a cue that fits.
  const tWord = s.at(props.cueWord ?? 'word', t0 + 14);
  const tTypeRaw = hasType ? s.at(props.cueType ?? 'type') - 4 : tWord + 8;
  const cps = 11;
  const typeFrames = Math.ceil((props.word.length / cps) * s.fps);
  const tType = Math.max(0, Math.min(tTypeRaw, s.dur - 36 - typeFrames));
  const typeEnd = tType + typeFrames;
  const tFocus = Math.min(ctx.cue(props.cueWord ?? 'word', -1) >= 0 ? tWord : tType - 8, tType);
  const tClick = Math.min(Math.max(s.at(props.cueClick ?? 'click', typeEnd + 14), typeEnd + 3), s.dur - 30);
  // idle window before typing: the existing comment is liked (heart pop + count tick)
  const tLike = Math.max(t0 + 20, Math.min(tType - 26, tType - 10));
  const p = s.spr(t0, 'soft');
  const posted = s.frame >= tClick;
  const focused = s.frame >= tFocus;
  // the typed text stays until the new row is in (no empty flash at the click)
  const rowIn = s.spr(tClick + 2, 'soft');
  const txt = posted && rowIn > 0.5 ? '' : typed(s.frame, s.fps, tType, props.word, cps);
  const caret = !posted && focused && Math.floor(s.frame / 8) % 2 === 0;
  const likePop = s.spr(tLike, 'pop');
  const likeCount = 12 + (s.frame >= tLike ? 1 : 0);
  const hasText = txt.length > 0 || (posted && rowIn <= 0.5);
  const totalTicked = posted && rowIn > 0.2;
  const existing = props.existing ?? [];
  const n = existing.length;
  const pPost = rowIn; // the list shift and the new row share the same spring
  const press = Math.max(0, 1 - Math.abs(s.frame - tClick) / 4);

  // card height follows its content (header + comments + one slot for the new one + input)
  const LIST_TOP = 172; // padding under the header divider
  const ROW = 108;
  const CARD_W = 920;
  const CARD_H = Math.min(660, Math.max(520, 340 + ROW * (n + 1)));
  const CARD_TOP = 36; // common card top shared with the other central scenes
  const inputTop = CARD_H - 30 - 130;

  // cursor: enters inside the card, glides over the input while typing, then to the Post button
  const btn = { x: 785, y: CARD_H - 30 - 65 };
  const P0 = { x: 840, y: 250 };
  const P1 = { x: 470, y: inputTop + 70 };
  const tIn = Math.max(0, Math.min(t0 + 16, tType - 24));
  const k1 = interpolate(s.frame, [tIn, tIn + 34], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic) });
  const k2 = interpolate(s.frame, [tClick - 24, tClick], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.inOut(Easing.cubic) });
  const arc1 = Math.sin(k1 * Math.PI) * 50;
  const arc2 = Math.sin(k2 * Math.PI) * -30;
  const ax = P0.x + (P1.x - P0.x) * k1 - arc1 * 0.3;
  const ay = P0.y + (P1.y - P0.y) * k1 + arc1;
  const cx = ax + (btn.x - ax) * k2 + arc2;
  const cy = ay + (btn.y - ay) * k2;
  const curScale = 1 - 0.18 * press;
  const curOpacity = Math.max(0, Math.min(1, (s.frame - tIn) / 8));

  const listShift = pPost * ROW;
  return (
    <Frame>
      <div style={{ position: 'absolute', left: 20, top: CARD_TOP, width: CARD_W, height: CARD_H, opacity: fade(p), transform: `translateY(${(1 - p) * 30 + float(s, 4)}px) scale(${0.94 + 0.06 * p})` }}>
        {[{ r: 3, x: 16, y: 24 }, { r: -2.4, x: -12, y: 34 }].map((c, i) => (
          <div key={i} style={cardStyle(s, { position: 'absolute', inset: 0, transform: `translate(${c.x}px, ${c.y}px) rotate(${c.r}deg)`, opacity: 0.7 * fade(p), background: s.night ? '#1d1d1d' : '#FBFAF7' })} />
        ))}
        <div style={cardStyle(s, { position: 'absolute', inset: 0, overflow: 'hidden' })}>
          <div style={{ padding: '26px 36px 0', display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', borderBottom: `2px solid ${s.night ? 'rgba(244,242,238,0.15)' : 'rgba(10,10,10,0.12)'}`, paddingBottom: 18 }}>
            <div style={{ fontFamily: FONTS.display, fontSize: 66, textTransform: 'uppercase', color: s.p.cardInk }}>{props.title ?? 'Comments'}</div>
            <div style={{ fontFamily: FONTS.mono, fontWeight: 700, fontSize: 36, color: s.p.muted }}>{props.total ? (totalTicked ? bumpTotal(props.total) : props.total) : ''}</div>
          </div>
          {/* comment list (the new one is inserted at the top) */}
          <div style={{ position: 'absolute', left: 22, right: 22, top: LIST_TOP, height: ROW * (n + 1), overflow: 'hidden' }}>
           <div style={{ position: 'absolute', left: 14, right: 14, top: 0 }}>
            {posted ? (
              <div style={{ position: 'absolute', left: 0, right: 0, top: 0, display: 'flex', gap: 18, alignItems: 'center', opacity: Math.min(1, pPost / 0.5), transform: `translateY(${(1 - pPost) * -ROW}px)`, background: s.night ? 'rgba(254,237,102,0.10)' : 'rgba(255,74,32,0.08)', borderRadius: 20, padding: '10px 14px', marginLeft: -12, marginRight: -12, height: ROW, boxSizing: 'border-box' }}>
                <Avatar letter={(props.username ?? 'me')[0]} bg={s.p.accent} fg={s.night ? '#0A0A0A' : '#fff'} size={80} />
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: FONTS.sans, fontWeight: 800, fontSize: 32, color: s.p.cardInk }}>
                    {props.username ?? 'me'} <span style={{ color: `${s.p.cardInk}B3`, fontWeight: 600 }}>· just now</span>
                  </div>
                  <div style={{ fontFamily: FONTS.sans, fontWeight: 800, fontSize: 44, letterSpacing: 1, color: s.p.accent }}>{props.word}</div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontFamily: FONTS.mono, fontWeight: 700, fontSize: 32, color: s.p.accent }}>
                  <svg width="38" height="38" viewBox="0 0 24 24" fill={s.p.accent} style={{ transform: `scale(${0.6 + 0.4 * s.spr(tClick + 14, 'pop')})` }}>
                    <path d="M12 21 C5 15.5 2.5 12 2.5 8.6 C2.5 5.8 4.6 3.8 7.2 3.8 C9.2 3.8 11 5 12 6.8 C13 5 14.8 3.8 16.8 3.8 C19.4 3.8 21.5 5.8 21.5 8.6 C21.5 12 19 15.5 12 21 Z" />
                  </svg>
                  1
                </div>
              </div>
            ) : null}
            {existing.map((c, i) => (
              <div key={i} style={{ display: 'flex', gap: 18, alignItems: 'center', height: ROW, transform: `translateY(${listShift}px)`, opacity: 0.9 }}>
                <Avatar letter={c.author[0]} bg={s.night ? '#333' : '#E9E4D8'} fg={s.night ? '#ddd' : '#0A0A0A'} size={80} />
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: FONTS.sans, fontWeight: 800, fontSize: 32, color: s.p.cardInk }}>{c.author}</div>
                  <div style={{ fontFamily: FONTS.sans, fontWeight: 500, fontSize: 38, color: `${s.p.cardInk}B3` }}>{c.text}</div>
                </div>
                {i === 0 ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontFamily: FONTS.mono, fontWeight: 700, fontSize: 32, color: `${s.p.cardInk}B3` }}>
                    <svg width="38" height="38" viewBox="0 0 24 24" fill={s.frame >= tLike ? s.p.accent : 'none'} stroke={s.frame >= tLike ? s.p.accent : `${s.p.cardInk}B3`} strokeWidth={2} style={{ transform: `scale(${s.frame >= tLike ? 0.7 + 0.3 * likePop : 1})` }}>
                      <path d="M12 21 C5 15.5 2.5 12 2.5 8.6 C2.5 5.8 4.6 3.8 7.2 3.8 C9.2 3.8 11 5 12 6.8 C13 5 14.8 3.8 16.8 3.8 C19.4 3.8 21.5 5.8 21.5 8.6 C21.5 12 19 15.5 12 21 Z" />
                    </svg>
                    {likeCount}
                  </div>
                ) : null}
              </div>
            ))}
           </div>
          </div>
          <div style={{ position: 'absolute', left: 40, top: LIST_TOP + ROW * n + 14, fontFamily: FONTS.serif, fontStyle: 'italic', fontSize: 48, color: s.p.accent, opacity: posted ? 0 : fade(s.spr(t0 + 16)), transform: `rotate(-3deg) translateY(${float(s, 3, 2.2)}px)` }}>
            {props.hint ?? 'one word only ↓'}
          </div>
          {/* input area */}
          <div style={{ position: 'absolute', left: 36, right: 36, bottom: 30, height: 130, borderRadius: 30, border: `3px solid ${hasText || focused ? s.p.accent : s.edge}`, display: 'flex', alignItems: 'center', gap: 20, padding: '0 22px', background: s.night ? 'rgba(255,255,255,0.05)' : '#FBFAF7' }}>
            <Avatar letter={(props.username ?? 'me')[0]} bg={s.night ? s.p.accent : '#0A0A0A'} fg={s.night ? '#0A0A0A' : '#FEED66'} size={84} />
            <div style={{ flex: 1, fontFamily: FONTS.sans, fontWeight: 800, fontSize: 64, letterSpacing: 2, color: s.p.cardInk, whiteSpace: 'nowrap' }}>
              {hasText || caret ? (
                <>
                  {txt}
                  {caret ? <span style={{ display: 'inline-block', width: 5, height: 64, background: s.p.accent, marginLeft: 3, verticalAlign: -8 }} /> : null}
                </>
              ) : null}
              {!hasText && !caret ? <span style={{ color: s.p.muted, fontWeight: 500, fontSize: 40, letterSpacing: 0 }}>{props.placeholder ?? 'Add a comment…'}</span> : null}
              {!hasText && caret ? <span style={{ color: s.p.muted, fontWeight: 500, fontSize: 40, letterSpacing: 0, marginLeft: 12 }}>{props.placeholder ?? 'Add a comment…'}</span> : null}
            </div>
            <div
              style={{
                padding: '0 30px',
                height: 82,
                borderRadius: 24,
                background: hasText ? s.p.accent : s.night ? '#2A2A2A' : '#E7E3DA',
                color: hasText ? (s.night ? '#0A0A0A' : '#fff') : s.p.muted,
                fontFamily: FONTS.sans,
                fontWeight: 800,
                fontSize: 38,
                display: 'flex',
                alignItems: 'center',
                transform: `scale(${1 - 0.1 * press})`,
              }}
            >
              {props.button ?? 'Post'}
            </div>
          </div>
          <Ripple x={btn.x} y={btn.y} t={s.frame - tClick} color={s.p.accent} size={120} />
          <div style={{ opacity: curOpacity }}>
            <Cursor x={cx} y={cy + float(s, 2, 2)} scale={curScale} />
          </div>
        </div>
      </div>
    </Frame>
  );
};

export const commentCta: SceneDefinition<Props> = {
  type: 'comment-cta',
  description:
    "Comment box where the call-to-action keyword is typed letter by letter, then the cursor clicks Post and the comment appears. Use it for the end of the reel: \"comment SKILL to get the link\".",
  exampleProps: {
    word: 'SKILL',
    placeholder: 'Add a comment…',
    button: 'Post',
    hint: 'one word only ↓',
    username: 'your.account',
    title: 'Comments',
    total: '1,204',
    existing: [
      { author: 'julie.m', text: 'I want the same one!' },
      { author: 'thomas', text: 'How do you do that?' },
    ],
  },
  cues: ['enter', 'word', 'type', 'click'],
  Component: CommentCta,
};
