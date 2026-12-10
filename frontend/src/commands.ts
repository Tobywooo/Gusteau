/** Voice commands handled in the browser, so moving between steps is instant and works even if the assistant is down. */
export type Command = { type: "next" } | { type: "back" } | { type: "repeat" } | { type: "quiet" } | { type: "step"; step: number };

const NUMBERS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
// Speech recognition rarely spells "Gusteau", so accept what it usually hears. "Chef" works best.
const WAKE = /^(?:(?:hey|ok|okay|hi|excuse me|yo)[ ,]+)?(?:chef|gusteau|gusto|gustaf|gustav|gustavo|gousteau|cousteau|goosto|gus)\b[ ,.!?]*/i;

const clean = (text: string) =>
  text
    .toLowerCase()
    .replace(/[.,!?]/g, "")
    .replace(/\s+/g, " ")
    .trim();

/** Removes a leading "Chef," and says whether it was there. */
export function stripWake(text: string): { woke: boolean; text: string } {
  const trimmed = text.trim();
  const rest = trimmed.replace(WAKE, "");
  return { woke: rest !== trimmed, text: rest };
}

/** Matches whole phrases only: "next" is a command, "what comes next week" is not. */
export function parseCommand(spoken: string): Command | null {
  const text = clean(stripWake(spoken).text)
    .replace(/^(?:ok|okay|alright|right|and|please|now)\s+/, "")
    .replace(/\s+(?:please|now|chef)$/, "");
  if (/^(?:next|next step|next one|go next|go on|continue|move on|next slide|go to the next step)$/.test(text)) return { type: "next" };
  if (/^(?:back|go back|previous|previous step|last step|step back|go back a step|back one)$/.test(text)) return { type: "back" };
  if (/^(?:repeat|repeat that|repeat the step|say that again|read it again|read that again|again|read the step|read it)$/.test(text))
    return { type: "repeat" };
  if (/^(?:stop|quiet|be quiet|stop talking|shush|hush|shut up|silence|enough)$/.test(text)) return { type: "quiet" };
  const step = text.match(/^(?:go to |show |show me |jump to |skip to )?step (?:number )?(\d{1,2}|[a-z]+)$/);
  if (step) {
    const number = /^\d/.test(step[1]) ? Number(step[1]) : NUMBERS.indexOf(step[1]);
    if (number >= 0) return { type: "step", step: number };
  }
  return null;
}
