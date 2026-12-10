import { useEffect, useRef, useState } from "react";
import { clock } from "../format";
import type { Kitchen } from "../useKitchen";
import { Icon } from "./Icon";

function beep(audio: AudioContext) {
  [0, 0.22, 0.44].forEach((delay) => {
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.frequency.value = 880;
    volume.gain.setValueAtTime(0.25, audio.currentTime + delay);
    volume.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + delay + 0.18);
    tone.connect(volume).connect(audio.destination);
    tone.start(audio.currentTime + delay);
    tone.stop(audio.currentTime + delay + 0.2);
  });
}

/** Running timers. They keep going on every page, and a finished one rings until it is dismissed. */
export function Timers({ kitchen }: { kitchen: Kitchen }) {
  const { timers, removeTimer, voice, speech } = kitchen;
  const [now, setNow] = useState(() => Date.now());
  const audio = useRef<AudioContext | null>(null);
  const announced = useRef(new Set<string>());
  const { say } = speech;

  useEffect(() => {
    if (!timers.length) return;
    const tick = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(tick);
  }, [timers.length]);

  const finished = timers.filter((t) => t.ends_at <= now);
  const ringing = finished.length > 0;
  useEffect(() => {
    if (!ringing) return;
    audio.current ??= new AudioContext();
    const context = audio.current;
    void context.resume();
    beep(context);
    const ring = window.setInterval(() => beep(context), 2500);
    return () => window.clearInterval(ring);
  }, [ringing]);

  useEffect(() => {
    for (const timer of finished) {
      if (announced.current.has(timer.id)) continue;
      announced.current.add(timer.id);
      if (voice) say(`Chef, the ${timer.label} timer is done.`);
    }
  });

  if (!timers.length) return null;
  return (
    <ul className="timers" aria-label="Timers">
      {timers.map((timer) => {
        const left = timer.ends_at - now;
        const done = left <= 0;
        return (
          <li key={timer.id} className={done ? "timer timer-done" : "timer"}>
            <Icon name="clock" size={20} />
            <span className="timer-label">{timer.label}</span>
            <span className="timer-left" role={done ? "alert" : undefined}>{done ? "Done" : clock(left)}</span>
            <button onClick={() => removeTimer(timer.id)} aria-label={done ? `Stop the ${timer.label} alarm` : `Cancel the ${timer.label} timer`}>
              {done ? "Stop" : <Icon name="close" size={18} />}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
