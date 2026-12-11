import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, chat } from "./api";
import { parseCommand, soundsLikeRequest, stripWake } from "./commands";
import { takeSentences } from "./format";
import type { Action, Message, Recipe, Session, Timer } from "./types";
import { type Listening, useSpeech } from "./useSpeech";

const SESSION_KEY = "gusteau.session";
const FOLLOW_UP_MS = 12_000; // after an answer, hands-free accepts a follow-up without "Chef"
const uid = () => Math.random().toString(36).slice(2, 10);

export type Route = { page: "home" } | { page: "recipe" | "cook"; id: string };

export function readRoute(): Route {
  const [, page, id] = window.location.hash.split("/");
  return (page === "recipe" || page === "cook") && /^[0-9a-f]{32}$/.test(id ?? "") ? { page, id } : { page: "home" };
}

export const go = (path: string) => {
  window.location.hash = path;
};

/** Everything that is live while cooking. Buttons, voice commands and the assistant all change it through `apply`. */
export function useKitchen() {
  const [route, setRoute] = useState<Route>(readRoute);
  const [recipe, setRecipe] = useState<Recipe | null>(null);
  const [problem, setProblem] = useState("");
  const [step, setStep] = useState(0);
  const [scale, setScale] = useState(1);
  const [timers, setTimers] = useState<Timer[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [voice, setVoice] = useState(false);
  const [serverSpeech, setServerSpeech] = useState(false);
  const [resume, setResume] = useState<{ recipe: Recipe; step: number; scale: number } | null>(null);
  const [chatOpen, setChatOpen] = useState(false); // expanded to full screen; only phones have this, elsewhere it is always in full view
  const [notice, setNotice] = useState(""); // short feedback about what hands-free just heard

  const session = useRef<Promise<string> | null>(null);
  const request = useRef<AbortController | null>(null);
  const followUpUntil = useRef(0);
  const answering = useRef(false); // the speech playing now is an answer, not a recipe step
  const openId = useRef(route.page === "home" ? "" : route.id);
  const live = useRef({ route, recipe, step, scale, timers, voice });
  useEffect(() => {
    live.current = { route, recipe, step, scale, timers, voice };
  });

  // ------------------------------------------------------------- session

  const sessionId = useCallback((): Promise<string> => {
    session.current ??= api.createSession().then(
      (created) => {
        localStorage.setItem(SESSION_KEY, created.id);
        return created.id;
      },
      (error) => {
        session.current = null; // try again next time
        throw error;
      },
    );
    return session.current;
  }, []);

  useEffect(() => {
    void api.wake().then((health) => setServerSpeech(!!health?.speech)); // also starts Azure, which sleeps when idle
    const saved = localStorage.getItem(SESSION_KEY);
    if (!saved) return;
    const restored = api.session(saved);
    // Wait for the saved session before using it, so a reload can't overwrite the cook's place with step 0.
    session.current = restored.then(() => saved, () => saved);
    restored
      .then(async (old: Session) => {
        const pending = old.timers.filter((t) => t.ends_at > Date.now());
        setTimers((now) => (now.length ? now : pending));
        const at = readRoute();
        const reloaded = at.page === "cook" && at.id === old.recipe_id && live.current.step === 0;
        if (reloaded) {
          setStep(old.step);
          setScale(old.scale);
        }
        const earlier = await api.messages(saved);
        setMessages((now) => (now.length ? now : earlier));
        if (old.recipe_id && old.step > 0 && !reloaded) {
          const found = await api.recipe(old.recipe_id, old.scale);
          setResume({ recipe: found, step: old.step, scale: old.scale });
        }
      })
      .catch((error) => {
        if (error instanceof ApiError && (error.status === 404 || error.status === 400)) {
          localStorage.removeItem(SESSION_KEY);
          session.current = null;
        }
      });
  }, []);

  const recipeId = recipe?.id ?? "";
  useEffect(() => {
    if (route.page !== "cook" || !recipeId) return;
    const wait = window.setTimeout(() => {
      sessionId()
        .then((id) => api.saveSession(id, { recipe_id: recipeId, step, scale, timers }))
        .catch(() => undefined); // progress also lives in this tab, so a failed save isn't worth interrupting for
    }, 800);
    return () => window.clearTimeout(wait);
  }, [route.page, recipeId, step, scale, timers, sessionId]);

  // -------------------------------------------------------------- routing

  useEffect(() => {
    const changed = () => {
      const next = readRoute();
      // Another recipe starts fresh. Keeping the last one's scale would show the wrong amounts.
      if (next.page !== "home" && next.id !== openId.current) {
        openId.current = next.id;
        setStep(0);
        setScale(1);
      }
      setRoute(next);
      document.querySelector("main")?.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);

  const wantedId = route.page === "home" ? "" : route.id;
  useEffect(() => {
    if (!wantedId) return;
    let current = true;
    const switching = live.current.recipe?.id !== wantedId;
    if (switching) {
      setRecipe(null);
      setProblem("");
    }
    api.recipe(wantedId, scale).then(
      (found) => current && setRecipe(found),
      (error: Error) => current && switching && setProblem(error.message),
    );
    return () => {
      current = false;
    };
  }, [wantedId, scale]);

  // -------------------------------------------------------------- actions

  const speech = useSpeech(serverSpeech, (text, mode) => hear(text, mode));
  const { say, hush, speaking } = speech;

  useEffect(() => {
    // The microphone is off while Gusteau talks, so time for a follow-up starts when he finishes.
    if (!speaking && answering.current) followUpUntil.current = Date.now() + FOLLOW_UP_MS;
  }, [speaking]);

  useEffect(() => {
    if (!notice) return;
    const clear = window.setTimeout(() => setNotice(""), 6000);
    return () => window.clearTimeout(clear);
  }, [notice]);

  const readStep = useCallback(
    (n: number) => {
      const current = live.current.recipe;
      if (!current) return;
      answering.current = false;
      hush();
      say(n === 0 ? "Let's get everything ready. Gather and measure your ingredients." : `Step ${n}. ${current.steps[n - 1]?.text ?? ""}`);
    },
    [say, hush],
  );

  const showStep = useCallback(
    (n: number) => {
      const { recipe: current, voice: aloud } = live.current;
      if (!current) return;
      const target = Math.min(Math.max(0, n), current.steps.length + 1); // one past the end is the "done" slide
      setStep(target);
      if (!aloud) return;
      if (target > current.steps.length) {
        hush();
        say("That's the last step. Beautiful work, chef. Enjoy your meal!");
      } else readStep(target);
    },
    [readStep, say, hush],
  );

  const addTimer = useCallback((label: string, seconds: number) => {
    setTimers((now) => {
      const taken = now.some((t) => t.label === label);
      return [...now, { id: uid(), label: taken ? `${label} ${now.length + 1}` : label, ends_at: Date.now() + seconds * 1000 }];
    });
  }, []);
  const removeTimer = useCallback((id: string) => setTimers((now) => now.filter((t) => t.id !== id)), []);

  const apply = useCallback(
    (action: Action) => {
      switch (action.type) {
        case "goto_step":
          if (live.current.route.page !== "cook" && live.current.recipe) go(`/cook/${live.current.recipe.id}`);
          showStep(action.step);
          break;
        case "open_recipe":
          setChatOpen(false);
          go(`/recipe/${action.recipe_id}`);
          break;
        case "start_timer":
          addTimer(action.label, action.seconds);
          break;
        case "cancel_timer":
          setTimers((now) => {
            const match = now.find((t) => t.label === action.label);
            return now.filter((t) => t !== match);
          });
          break;
        case "set_scale":
          setScale(action.scale);
          break;
        case "show_results":
          setChatOpen(true);
          break;
      }
    },
    [showStep, addTimer],
  );

  const ask = useCallback(
    async (question: string) => {
      const text = question.trim();
      if (!text) return;
      request.current?.abort();
      const controller = new AbortController();
      request.current = controller;
      hush();
      answering.current = true;
      followUpUntil.current = 0; // until he answers, only "Chef" or a clear question can replace this one
      setNotice("");
      setBusy(true);
      const replyId = uid();
      const update = (change: (m: Message) => Message) => setMessages((all) => all.map((m) => (m.id === replyId ? change(m) : m)));
      setMessages((all) => [...all.map((m) => (m.role === "assistant" && !m.content && !m.results ? { ...m, content: "Stopped." } : m)),
        { id: uid(), role: "user", content: text }, { id: replyId, role: "assistant", content: "" }]);

      const now = live.current;
      const open = now.route.page === "home" ? null : now.recipe;
      let unspoken = "";
      let moved = false;
      try {
        const events = chat(
          await sessionId(),
          {
            question: text,
            recipe_id: open?.id,
            step: open ? Math.min(now.step, open.steps.length) : 0,
            scale: now.scale,
            timers: now.timers.map((t) => ({ label: t.label, remaining: Math.max(0, Math.round((t.ends_at - Date.now()) / 1000)) })),
          },
          controller.signal,
        );
        for await (const event of events) {
          if (controller.signal.aborted) return;
          if (event.type === "text") {
            update((m) => ({ ...m, content: m.content + event.text }));
            unspoken += event.text;
            const { sentences, rest } = takeSentences(unspoken);
            unspoken = rest;
            if (live.current.voice) sentences.forEach(say);
          } else if (event.type === "action") {
            const { action } = event;
            if (action.type === "show_results") update((m) => ({ ...m, results: action.results }));
            if (action.type === "goto_step") {
              moved = true;
              unspoken = ""; // the step itself is read aloud instead of "moving on"
            }
            apply(action);
          } else if (event.type === "error") {
            update((m) => ({ ...m, content: event.error, failed: true }));
            if (live.current.voice) say(event.error);
            unspoken = "";
          }
        }
        if (live.current.voice) say(unspoken);
        update((m) => (m.content || m.results ? m : { ...m, content: moved ? `Step ${live.current.step}.` : "Done." }));
      } catch (error) {
        if (controller.signal.aborted) return;
        const message = error instanceof Error ? error.message : "Something went wrong.";
        update((m) => ({ ...m, content: message, failed: true }));
        if (live.current.voice) say(message);
      } finally {
        if (request.current === controller) {
          request.current = null;
          setBusy(false);
        }
        followUpUntil.current = Date.now() + FOLLOW_UP_MS;
      }
    },
    [apply, say, hush, sessionId],
  );

  const hear = (text: string, mode: Listening) => {
    const command = parseCommand(text);
    const { route: where, step: at } = live.current;
    setNotice("");
    if (command?.type === "quiet") {
      setTimers((now) => now.filter((t) => t.ends_at > Date.now())); // "stop" also silences a ringing timer
      return hush();
    }
    if (command && where.page === "cook") {
      if (command.type === "next") return showStep(at + 1);
      if (command.type === "back") return showStep(at - 1);
      if (command.type === "repeat") return readStep(at);
      return showStep(command.step);
    }
    const { woke, text: question } = stripWake(text);
    const forGusteau = mode === "once" || woke || Date.now() < followUpUntil.current || soundsLikeRequest(question);
    if (!forGusteau) return setNotice(`Heard “${text}”. Say “Chef” first if that was for me.`);
    if (question.trim()) {
      void ask(question);
    } else {
      // Just "Chef": answer on screen, not aloud, because speaking would switch the microphone off as the question starts.
      followUpUntil.current = Date.now() + FOLLOW_UP_MS;
      setNotice("Yes, chef? I’m listening.");
    }
  };

  const listen = useCallback(
    (mode: Listening) => {
      hush();
      if (mode !== "off") setVoice(true);
      speech.listen(mode);
    },
    [hush, speech],
  );

  const startCooking = useCallback((id: string, at = 0, atScale?: number) => {
    openId.current = id;
    setStep(at);
    if (atScale) setScale(atScale);
    setResume(null);
    go(`/cook/${id}`);
  }, []);

  const toggleVoice = useCallback(() => {
    if (live.current.voice) hush();
    setVoice((on) => !on);
  }, [hush]);

  return useMemo(
    () => ({
      route, recipe, problem, step, scale, timers, messages, busy, voice, resume, chatOpen, notice, speech,
      setScale, setChatOpen, setResume, showStep, readStep, addTimer, removeTimer, ask, listen, startCooking, toggleVoice,
    }),
    [route, recipe, problem, step, scale, timers, messages, busy, voice, resume, chatOpen, notice, speech,
      showStep, readStep, addTimer, removeTimer, ask, listen, startCooking, toggleVoice],
  );
}

export type Kitchen = ReturnType<typeof useKitchen>;
