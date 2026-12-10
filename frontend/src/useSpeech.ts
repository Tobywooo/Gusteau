import { useCallback, useEffect, useRef, useState } from "react";
import { speakable } from "./format";

interface RecognitionResult {
  isFinal: boolean;
  0: { transcript: string };
}
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { resultIndex: number; results: ArrayLike<RecognitionResult> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  abort(): void;
}
type RecognitionClass = new () => Recognition;
const Recogniser: RecognitionClass | undefined =
  typeof window === "undefined"
    ? undefined
    : ((window as unknown as Record<string, RecognitionClass>).SpeechRecognition ??
      (window as unknown as Record<string, RecognitionClass>).webkitSpeechRecognition);

const PROBLEMS: Record<string, string> = {
  "not-allowed": "The microphone is blocked. Allow it in your browser's site settings.",
  "service-not-allowed": "This browser doesn't allow speech recognition here. Try Chrome or Edge.",
  "audio-capture": "No microphone was found.",
  network: "Speech recognition needs an internet connection.",
};

export type Listening = "off" | "once" | "handsfree";

/**
 * Speech in and out using the browser's own engines. The microphone pauses while Gusteau talks so he doesn't hear himself.
 */
export function useSpeech(onHeard: (text: string, mode: Listening) => void) {
  const [mode, setMode] = useState<Listening>("off");
  const [speaking, setSpeaking] = useState(false);
  const [interim, setInterim] = useState("");
  const [problem, setProblem] = useState("");
  const queued = useRef(0);
  const heard = useRef(onHeard);
  useEffect(() => {
    heard.current = onHeard;
  });

  const hush = useCallback(() => {
    queued.current = 0;
    window.speechSynthesis?.cancel();
    setSpeaking(false);
  }, []);

  const say = useCallback((text: string) => {
    const synth = window.speechSynthesis;
    if (!synth || !text.trim()) return;
    const utterance = new SpeechSynthesisUtterance(speakable(text));
    const voices = synth.getVoices().filter((v) => v.lang.startsWith("en"));
    utterance.voice = voices.find((v) => /natural|google|premium|enhanced/i.test(v.name)) ?? voices[0] ?? null;
    utterance.lang = utterance.voice?.lang ?? "en-US";
    queued.current += 1;
    setSpeaking(true);
    const finished = () => {
      queued.current = Math.max(0, queued.current - 1);
      if (!queued.current) setSpeaking(false);
    };
    utterance.onend = finished;
    utterance.onerror = finished;
    synth.speak(utterance);
  }, []);

  useEffect(() => {
    if (mode === "off" || speaking || !Recogniser) return;
    let active = true;
    let failures = 0;
    const recogniser = new Recogniser();
    recogniser.lang = navigator.language.startsWith("en") ? navigator.language : "en-US";
    recogniser.continuous = mode === "handsfree";
    recogniser.interimResults = true;
    recogniser.onresult = (event) => {
      failures = 0;
      let partial = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (!result.isFinal) partial += result[0].transcript;
        else if (result[0].transcript.trim()) heard.current(result[0].transcript.trim(), mode);
      }
      setInterim(partial);
    };
    recogniser.onerror = (event) => {
      if (PROBLEMS[event.error]) {
        setProblem(PROBLEMS[event.error]);
        setMode("off");
      } else if (event.error !== "no-speech" && event.error !== "aborted") failures += 1;
    };
    recogniser.onend = () => {
      setInterim("");
      if (!active) return;
      if (mode === "once") setMode("off");
      // Browsers end long sessions on their own, so hands-free starts a new one, backing off if it keeps failing.
      else window.setTimeout(() => active && start(), Math.min(5000, 250 * 2 ** failures));
    };
    const start = () => {
      try {
        recogniser.start();
      } catch {
        /* already started */
      }
    };
    start();
    return () => {
      active = false;
      recogniser.abort();
    };
  }, [mode, speaking]);

  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  const listen = useCallback((next: Listening) => {
    setProblem(Recogniser ? "" : "This browser can't listen. Use Chrome, Edge or Safari, or type your question.");
    if (Recogniser) setMode(next);
  }, []);

  return { mode, listen, speaking, say, hush, interim, problem, clearProblem: () => setProblem("") };
}
