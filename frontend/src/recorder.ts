/** Microphone recording for server speech recognition: finds where someone starts and stops talking and returns WAV clips. */

const RATE = 16_000; // what the speech model expects
const BLOCK_MS = 20;
const PRE_ROLL = 15; // blocks kept from before speech was noticed, so the first sound isn't clipped (300 ms)
const START_BLOCKS = 4; // this many loud blocks in a row count as speech; a single clatter doesn't
const MIN_VOICED = 8; // shorter sounds are thrown away (160 ms)
const MAX_BLOCKS = 750; // 15 s
const SHORT_PAUSE_MS = 600; // ends a short phrase. Any less and "Chef, how hot…" is cut after "Chef"
const LONG_PAUSE_MS = 800; // ends a longer one
const QUIETEST = 0.004; // below this is silence, whatever the background

/**
 * Compares loudness with the background, which it keeps relearning, so a steady fan or hob doesn't count as speech.
 * Feed it one block at a time. It returns a finished utterance, or null.
 */
export class SpeechDetector {
  active = false;
  private floor = 0;
  private loud = 0;
  private quiet = 0;
  private voiced = 0;
  private blocks: Float32Array[] = [];

  push(block: Float32Array): Float32Array | null {
    let sum = 0;
    for (const sample of block) sum += sample * sample;
    const level = Math.sqrt(sum / block.length);
    this.floor ||= level;
    // Follow the background down quickly and up slowly. While someone talks, barely move.
    this.floor += (level - this.floor) * (level < this.floor ? 0.2 : this.active ? 0.0005 : 0.01);
    const isLoud = level > Math.max(QUIETEST, this.floor * (this.active ? 1.8 : 2.8));

    this.blocks.push(block);
    if (!this.active) {
      this.loud = isLoud ? this.loud + 1 : 0;
      if (this.loud >= START_BLOCKS) {
        this.active = true;
        this.voiced = this.loud;
        this.quiet = 0;
      } else if (this.blocks.length > PRE_ROLL) this.blocks.shift();
      return null;
    }
    this.quiet = isLoud ? 0 : this.quiet + 1;
    if (isLoud) this.voiced += 1;
    const pause = this.voiced * BLOCK_MS < 900 ? SHORT_PAUSE_MS : LONG_PAUSE_MS;
    const full = this.blocks.length >= MAX_BLOCKS;
    if (this.quiet * BLOCK_MS < pause && !full) return null;
    if (full) this.floor = level; // 15 seconds without a break is a new background noise, not a question
    const heard = this.voiced >= MIN_VOICED ? join(this.blocks) : null;
    this.reset();
    return heard;
  }

  /** Forget the current sound but keep what was learned about the background. */
  reset() {
    this.active = false;
    this.loud = this.quiet = this.voiced = 0;
    this.blocks = [];
  }
}

function join(blocks: Float32Array[]): Float32Array {
  const all = new Float32Array(blocks.reduce((n, b) => n + b.length, 0));
  let at = 0;
  for (const block of blocks) {
    all.set(block, at);
    at += block.length;
  }
  return all;
}

/** Averages neighbouring samples, which is enough for speech and avoids the harshness of simply dropping them. */
export function resample(samples: Float32Array, from: number, to = RATE): Float32Array {
  if (from === to) return samples;
  const step = from / to;
  const out = new Float32Array(Math.floor(samples.length / step));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * step);
    const end = Math.max(start + 1, Math.min(samples.length, Math.floor((i + 1) * step)));
    let sum = 0;
    for (let j = start; j < end; j++) sum += samples[j];
    out[i] = sum / (end - start);
  }
  return out;
}

export function encodeWav(samples: Float32Array, rate = RATE): ArrayBuffer {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const word = (at: number, text: string) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  word(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  word(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 32767, true));
  return view.buffer as ArrayBuffer;
}

export interface Microphone {
  /** Ignore sound while Gusteau is talking, without giving up the microphone. */
  pause(paused: boolean): void;
  stop(): void;
}

/** Opens the microphone. Rejects if permission is refused or there isn't one. */
export async function openMicrophone(onClip: (wav: ArrayBuffer) => void, onTalking: (talking: boolean) => void): Promise<Microphone> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const context = new AudioContext();
  const stop = () => {
    stream.getTracks().forEach((track) => track.stop());
    if (context.state !== "closed") void context.close();
  };
  try {
    await context.audioWorklet.addModule("/recorder-worklet.js");
    await context.resume();
  } catch (error) {
    stop();
    throw error;
  }
  const node = new AudioWorkletNode(context, "recorder", { numberOfOutputs: 0, channelCount: 1, channelCountMode: "explicit" });
  context.createMediaStreamSource(stream).connect(node);
  const detector = new SpeechDetector();
  let paused = false;
  let talking = false;
  node.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
    if (paused) return;
    const clip = detector.push(data);
    if (detector.active !== talking) {
      talking = detector.active;
      onTalking(talking);
    }
    if (clip) onClip(encodeWav(resample(clip, context.sampleRate)));
  };
  return {
    pause(next) {
      paused = next;
      detector.reset();
      if (talking) onTalking(false);
      talking = false;
    },
    stop,
  };
}
