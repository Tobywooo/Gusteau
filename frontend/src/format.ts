export function clock(ms: number): string {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const [h, m, s] = [Math.floor(total / 3600), Math.floor((total % 3600) / 60), total % 60];
  const two = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

export function minutes(total: number | null): string {
  if (!total) return "";
  if (total >= 1440) return `${Math.round(total / 144) / 10} days`.replace(/^1 days/, "1 day");
  const [h, m] = [Math.floor(total / 60), total % 60];
  return [h && `${h} hr`, m && `${m} min`].filter(Boolean).join(" ");
}

export function duration(seconds: number): string {
  return seconds < 60 ? `${seconds} sec` : seconds % 60 && seconds < 3600 ? `${Math.floor(seconds / 60)} min ${seconds % 60} sec` : minutes(Math.round(seconds / 60));
}

/** Takes the complete sentences off the front of streamed text so each can be spoken while the rest arrives. */
export function takeSentences(text: string): { sentences: string[]; rest: string } {
  const sentences: string[] = [];
  let rest = text;
  for (;;) {
    // Needs trailing whitespace, so "1.5 cups" and a half-received sentence aren't cut.
    const match = rest.match(/^([\s\S]{2,}?[.!?])["')]?\s+/);
    if (!match) return { sentences, rest };
    sentences.push(match[0].trim());
    rest = rest.slice(match[0].length);
  }
}

/** Makes recipe text sound right when read aloud. */
export function speakable(text: string): string {
  const fractions: Record<string, string> = {
    "¼": "a quarter", "½": "a half", "¾": "three quarters", "⅓": "a third", "⅔": "two thirds", "⅛": "an eighth",
  };
  return text
    .replace(/(\d)\s*([¼½¾⅓⅔⅛])/g, (_, n, f) => `${n} and ${fractions[f]}`)
    .replace(/[¼½¾⅓⅔⅛]/g, (f) => fractions[f])
    .replace(/(\d)\s*[–—-]\s*(\d)/g, "$1 to $2")
    .replace(/°\s*F\b/g, " degrees Fahrenheit")
    .replace(/°\s*C\b/g, " degrees Celsius")
    .replace(/\btbsp\b/gi, "tablespoons")
    .replace(/\btsp\b/gi, "teaspoons")
    .replace(/\blbs?\b/gi, "pounds")
    .replace(/\boz\b/gi, "ounces")
    .replace(/[*_#]/g, "");
}
