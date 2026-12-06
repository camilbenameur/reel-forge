// Main composition: reads a Timeline and stacks background, labels, captions, scenes,
// mascot and audio.
import React, { useMemo } from 'react';
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { Avatar } from '../avatar/Avatar';
import { Background } from './Background';
import { Captions } from './Captions';
import { SceneHost } from './SceneHost';
import { SectionLabel } from './SectionLabel';
import { blendPalette, nightAt, sceneFrames, themeEvents, themeOfNight } from './themeTimeline';
import type { Timeline } from './types';

export const Reel: React.FC<Timeline> = (timeline) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames: total } = useVideoConfig();

  const events = useMemo(
    () => themeEvents(timeline.theme, timeline.scenes, fps),
    [timeline.theme, timeline.scenes, fps],
  );
  const night = nightAt(events, frame);
  const theme = themeOfNight(night);
  const pal = blendPalette(night);

  const scenes = useMemo(
    () => [...timeline.scenes].sort((a, b) => a.start - b.start),
    [timeline.scenes],
  );

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <Background night={night} />

      {scenes.map((spec, i) => {
        const { from, duration } = sceneFrames(spec, fps);
        const last = i === scenes.length - 1;
        // Hard theme cut (paper <-> night) right after / before this scene: no exit fade before it, and the scene after
        // it enters already mostly visible (no empty first frame).
        const baseT = timeline.theme;
        const myT = spec.theme ?? baseT;
        const nextS = scenes[i + 1];
        const prevS = scenes[i - 1];
        const cutOut = !!nextS && (nextS.theme ?? baseT) !== myT && sceneFrames(nextS, fps).from <= from + duration + 1;
        const cutIn = !!prevS && (prevS.theme ?? baseT) !== myT && sceneFrames(prevS, fps).from + sceneFrames(prevS, fps).duration >= from - 1;
        // A scene is mounted exactly until the start of the next one (its exit runs inside its own duration, so two
        // cards are never on screen together). The last one holds until the very end (tail included).
        const hold = last ? Math.max(duration, total - from) : duration;
        return (
          <Sequence key={spec.id} from={from} durationInFrames={Math.max(hold, 1)} layout="none">
            <SceneHost
              spec={spec}
              fromFrame={from}
              durationInFrames={duration}
              theme={spec.theme ?? timeline.theme}
              isLast={last}
              hardCutOut={cutOut}
              hardCutIn={cutIn}
              words={timeline.words}
            />
          </Sequence>
        );
      })}

      <SectionLabel sections={timeline.sections} pal={pal} scenes={scenes} />
      <Captions pages={timeline.captions} words={timeline.words} pal={pal} language={timeline.language} />

      {timeline.avatar?.visible && <Avatar track={timeline.avatar} words={timeline.words} theme={theme} />}

      {timeline.audio ? <Audio src={staticFile(timeline.audio)} /> : null}
    </AbsoluteFill>
  );
};
