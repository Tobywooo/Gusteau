import { describe, expect, it } from "vitest";
import { encodeWav, resample, SpeechDetector } from "./recorder";

const tone = (level: number) => Float32Array.from({ length: 320 }, (_, i) => Math.sin(i / 3) * level * Math.SQRT2);
/** Plays [level, milliseconds] pairs and returns the length of each utterance found, in milliseconds. */
function play(...parts: [number, number][]) {
  const detector = new SpeechDetector();
  const found: number[] = [];
  for (const [level, ms] of parts)
    for (let t = 0; t < ms; t += 20) {
      const clip = detector.push(tone(level));
      if (clip) found.push(clip.length / 16);
    }
  return found;
}

describe("speech detector", () => {
  it("finds a short word and keeps its beginning", () => {
    const [length] = play([0.002, 1000], [0.1, 400], [0.002, 1000]);
    expect(length).toBeGreaterThan(400 + 200);
    expect(length).toBeLessThan(400 + 300 + 650); // speech, lead-in and the closing pause
  });
  it("keeps a question with a pause in one piece", () => expect(play([0.002, 1000], [0.1, 1200], [0.002, 600], [0.1, 800], [0.002, 1200])).toHaveLength(1));
  it("doesn't cut off after \"Chef,\"", () => expect(play([0.002, 1000], [0.1, 300], [0.002, 520], [0.1, 1500], [0.002, 1200])).toHaveLength(1));
  it("separates two commands", () => expect(play([0.002, 1000], [0.1, 400], [0.002, 1500], [0.1, 400], [0.002, 1500])).toHaveLength(2));
  it("ignores silence and a single clatter", () => expect(play([0.002, 3000], [0.5, 40], [0.002, 2000])).toEqual([]));
  it("hears speech over a steady fan", () => expect(play([0.02, 3000], [0.12, 600], [0.02, 1200])).toHaveLength(1));
  it("gets used to a fan that is switched on", () => {
    expect(play([0.002, 1000], [0.03, 30_000]).length).toBeLessThanOrEqual(1);
    expect(play([0.002, 1000], [0.03, 30_000], [0.2, 600], [0.03, 1200]).length).toBeGreaterThanOrEqual(1);
  });
});

describe("audio", () => {
  it("resamples to 16 kHz", () => {
    expect(resample(new Float32Array(48_000).fill(0.5), 48_000)).toHaveLength(16_000);
    expect(resample(new Float32Array(44_100).fill(0.5), 44_100)[8000]).toBeCloseTo(0.5);
  });
  it("writes a valid WAV header", () => {
    const wav = new DataView(encodeWav(Float32Array.from([0, 1, -1, 2])));
    expect(String.fromCharCode(...new Uint8Array(wav.buffer, 0, 4))).toBe("RIFF");
    expect(wav.getUint32(24, true)).toBe(16_000);
    expect([wav.byteLength, wav.getInt16(46, true), wav.getInt16(50, true)]).toEqual([52, 32767, 32767]);
  });
});
