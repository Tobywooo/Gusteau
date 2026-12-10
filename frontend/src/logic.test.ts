import { describe, expect, it } from "vitest";
import { parseEvents } from "./api";
import { parseCommand, soundsLikeRequest, stripWake } from "./commands";
import { clock, duration, minutes, speakable, takeSentences } from "./format";

describe("voice commands", () => {
  it.each([
    ["Next.", "next"], ["okay next please", "next"], ["Chef, next step", "next"], ["go back", "back"],
    ["Repeat that", "repeat"], ["stop talking", "quiet"],
  ])("%s", (said, type) => expect(parseCommand(said)?.type).toBe(type));

  it("reads step numbers", () => {
    expect(parseCommand("go to step 5")).toEqual({ type: "step", step: 5 });
    expect(parseCommand("step three")).toEqual({ type: "step", step: 3 });
  });

  it.each(["what do I do next with the onions", "how do I know it's done", "stop the timer", "step on it"])(
    "leaves questions alone: %s", (said) => expect(parseCommand(said)).toBeNull(),
  );

  it("finds the wake word only at the start", () => {
    expect(stripWake("Hey chef, how hot?")).toEqual({ woke: true, text: "how hot?" });
    expect(stripWake("ask the chef")).toEqual({ woke: false, text: "ask the chef" });
  });
});

describe("hands-free requests", () => {
  it.each(["How do I know when it's done?", "um, what heat should this be on", "Set a timer for ten minutes", "double it", "I don\u2019t have any butter",
    "okay so can I use oil instead", "my sauce is too thin", "find me something with lamb"])("answers: %s", (said) => expect(soundsLikeRequest(said)).toBe(true));

  it.each(["dinner's nearly ready everyone", "pass me the salt", "yeah that was great", "what", "the kids are home"])(
    "ignores: %s", (said) => expect(soundsLikeRequest(said)).toBe(false),
  );
});

describe("event stream", () => {
  it("keeps half-received events", () => {
    const first = parseEvents('data: {"type":"text","text":"Hi"}\n\ndata: {"type":"te');
    expect(first.events).toEqual([{ type: "text", text: "Hi" }]);
    expect(parseEvents(first.rest + 'xt","text":"!"}\n\n').events).toEqual([{ type: "text", text: "!" }]);
  });
});

describe("formatting", () => {
  it("formats times", () => {
    expect(clock(65_000)).toBe("1:05");
    expect(clock(3_725_000)).toBe("1:02:05");
    expect(clock(-5)).toBe("0:00");
    expect(minutes(90)).toBe("1 hr 30 min");
    expect(minutes(1440)).toBe("1 day");
    expect(duration(30)).toBe("30 sec");
    expect(duration(5400)).toBe("1 hr 30 min");
  });

  it("splits sentences without breaking decimals", () => {
    expect(takeSentences("Use 1.5 cups. Then st")).toEqual({ sentences: ["Use 1.5 cups."], rest: "Then st" });
    expect(takeSentences("It is 1.")).toEqual({ sentences: [], rest: "It is 1." });
  });

  it("reads measurements aloud", () => {
    expect(speakable("Bake at 350°F for 20–25 minutes")).toBe("Bake at 350 degrees Fahrenheit for 20 to 25 minutes");
    expect(speakable("1½ tsp salt")).toBe("1 and a half teaspoons salt");
  });
});
