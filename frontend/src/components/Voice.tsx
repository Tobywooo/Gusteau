import type { Kitchen } from "../useKitchen";
import { Icon } from "./Icon";

/** The talk button plus the hands-free and read-aloud switches. */
export function Voice({ kitchen }: { kitchen: Kitchen }) {
  const { speech, listen, voice, toggleVoice, route } = kitchen;
  const { mode, speaking, hush, interim, problem, clearProblem } = speech;
  const status = speaking ? "Speaking. Tap to stop." : mode === "handsfree" ? interim || (route.page === "cook" ? "Say “next”, or “Chef, …” to ask" : "Say “Chef, …” to ask") : mode === "once" ? interim || "Listening…" : "";
  return (
    <div className="voice">
      {(status || problem) && (
        <p className={problem ? "voice-status voice-problem" : mode === "handsfree" && !interim && !speaking ? "voice-status voice-hint" : "voice-status"} role="status">
          {problem || status}
          {problem && <button onClick={clearProblem} aria-label="Dismiss"><Icon name="close" size={18} /></button>}
        </p>
      )}
      <div className="voice-row">
        <button className={voice ? "pill on" : "pill"} aria-pressed={voice} onClick={toggleVoice}>
          <Icon name={voice ? "sound" : "mute"} size={20} /><span>Read aloud</span>
        </button>
        <button className={`talk ${speaking ? "speaking" : mode !== "off" ? "listening" : ""}`}
          onClick={() => (speaking ? hush() : listen(mode === "off" ? "once" : "off"))}
          aria-label={speaking ? "Stop speaking" : mode === "off" ? "Talk to Gusteau" : "Stop listening"}>
          <Icon name={speaking ? "close" : "mic"} size={34} />
        </button>
        <button className={mode === "handsfree" ? "pill on" : "pill"} aria-pressed={mode === "handsfree"}
          onClick={() => listen(mode === "handsfree" ? "off" : "handsfree")}>
          <Icon name="mic" size={20} /><span>Hands-free</span>
        </button>
      </div>
    </div>
  );
}
