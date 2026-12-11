import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { speakable } from "./format";
import { type Microphone, openMicrophone } from "./recorder";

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
  network: "This browser can’t reach its speech service. Open Gusteau in Chrome or Edge, or turn off any VPN or ad blocker. You can still type.",
};

export type Listening = "off" | "once" | "handsfree";

const canRecord = typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof AudioWorkletNode !== "undefined";
const ONCE_WAIT_MS = 8000; // after a tap, how long to wait for someone to start talking

/**
 * Speech in and out. With `serverSpeech`, recordings go to Gusteau's own speech model. Otherwise, or if that model stops
 * answering, the browser's speech service is used. The microphone pauses while Gusteau talks so he doesn't hear himself.
 */
export function useSpeech(serverSpeech: boolean, onHeard: (text: string, mode: Listening) => void) {
  const [mode, setMode] = useState<Listening>("off");
  const [speaking, setSpeaking] = useState(false);
  const [interim, setInterim] = useState("");
  const [problem, setProblem] = useState("");
  const [serverDown, setServerDown] = useState(false);
  const useServer = serverSpeech && !serverDown && canRecord;
  const queued = useRef(0);
  const isSpeaking = useRef(false);
  const microphone = useRef<Microphone | null>(null);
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
    isSpeaking.current = speaking;
    microphone.current?.pause(speaking);
  }, [speaking]);

  useEffect(() => {
    if (mode === "off" || !useServer) return;
    let active = true;
    let failures = 0;
    let giveUp = 0;
    let queue = Promise.resolve(); // clips are answered in the order they were spoken

    const transcribe = async (wav: ArrayBuffer) => {
      if (active) setInterim("One moment…");
      try {
        const { text } = await api.transcribe(wav);
        failures = 0;
        setProblem("");
        if (text && active) heard.current(text, mode); // not if they switched it off meanwhile
      } catch {
        failures += 1;
        // Twice in a row isn't a blip. The browser's service may still work, and if not, typing does.
        const stopped = failures >= 2 || mode === "once";
        setProblem(stopped && !Recogniser ? "Gusteau can’t hear right now. You can still type." : "I missed that. Please say it again.");
        if (stopped && Recogniser) setServerDown(true);
        else if (stopped) setMode("off");
      } finally {
        setInterim("");
      }
    };

    openMicrophone(
      (wav) => {
        if (mode === "once") {
          window.clearTimeout(giveUp);
          microphone.current?.pause(true); // one question per tap
          queue = queue.then(() => transcribe(wav)).then(() => setMode((now) => (active && now === "once" ? "off" : now)));
        } else queue = queue.then(() => transcribe(wav));
      },
      (talking) => {
        if (talking) window.clearTimeout(giveUp);
        setInterim(talking ? "Listening…" : "");
      },
    ).then(
      (opened) => {
        if (!active) return opened.stop(); // switched off while the permission prompt was open
        microphone.current = opened;
        opened.pause(isSpeaking.current);
        if (mode === "once") giveUp = window.setTimeout(() => setMode("off"), ONCE_WAIT_MS);
      },
      (error: DOMException) => {
        if (!active) return;
        setProblem(PROBLEMS[error.name === "NotFoundError" ? "audio-capture" : "not-allowed"]);
        setMode("off");
      },
    );
    return () => {
      active = false;
      window.clearTimeout(giveUp);
      microphone.current?.stop();
      microphone.current = null;
      setInterim("");
    };
  }, [mode, useServer]);

  useEffect(() => {
    if (mode === "off" || speaking || useServer || !Recogniser) return;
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
      // A short dropout shouldn't end hands-free, so try again a few times first (onend restarts it).
      if (event.error === "network" && mode === "handsfree" && failures < 3) failures += 1;
      else if (PROBLEMS[event.error]) {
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
  }, [mode, speaking, useServer]);

  useEffect(() => () => window.speechSynthesis?.cancel(), []);

  const listen = useCallback((next: Listening) => {
    const able = useServer || Recogniser;
    setProblem(able ? "" : "This browser can't listen. Use Chrome, Edge or Safari, or type your question.");
    if (able) setMode(next);
  }, [useServer]);

  return { mode, listen, speaking, say, hush, interim, problem, clearProblem: () => setProblem("") };
}
