import { useEffect, useState } from "react";
import { api } from "../api";
import { duration } from "../format";
import type { Recipe, Technique } from "../types";
import { go, type Kitchen } from "../useKitchen";
import { Icon } from "./Icon";
import { IngredientChecklist, IngredientText } from "./Ingredients";
import { Voice } from "./Voice";

function useWakeLock() {
  useEffect(() => {
    let lock: WakeLockSentinel | undefined;
    let active = true;
    const acquire = async () => {
      if (document.visibilityState !== "visible") return;
      const got = await navigator.wakeLock?.request("screen").catch(() => undefined);
      if (active) lock = got;
      else void got?.release();
    };
    void acquire();
    document.addEventListener("visibilitychange", acquire); // the browser drops the lock when the tab is hidden
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", acquire);
      void lock?.release();
    };
  }, []);
}

const known = new Map<string, Technique>();

function TechniqueTip({ slug }: { slug: string }) {
  const [info, setInfo] = useState<Technique | null>(known.get(slug) ?? null);
  useEffect(() => {
    if (known.has(slug)) return;
    let current = true;
    api.technique(slug).then((t) => {
      known.set(slug, t);
      if (current) setInfo(t);
    }, () => undefined);
    return () => {
      current = false;
    };
  }, [slug]);
  if (!info) return null;
  return (
    <details className="tip">
      <summary>{info.name}</summary>
      <p>{info.how_it_works}</p>
      <p><strong>Heat:</strong> {info.heat}</p>
      <p><strong>Tip:</strong> {info.tip}</p>
    </details>
  );
}

export function Cook({ kitchen, recipe }: { kitchen: Kitchen; recipe: Recipe }) {
  const { step, showStep, readStep, addTimer } = kitchen;
  const [ready, setReady] = useState<Set<number>>(new Set());
  useWakeLock();
  const total = recipe.steps.length;
  const finished = step > total;
  const current = step > 0 && !finished ? recipe.steps[step - 1] : null;
  const scaled = Math.abs(recipe.scale - 1) > 0.01;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement) return;
      if (event.key === "ArrowRight") showStep(step + 1);
      if (event.key === "ArrowLeft") showStep(step - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, showStep]);

  const length = current?.text.length ?? 0;
  const size = length < 90 ? "short" : length < 200 ? "medium" : "long";

  return (
    <div className="cook-screen">
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={Math.min(step, total)} aria-label="Recipe progress">
        {recipe.steps.map((s) => <button key={s.n} className={s.n < step ? "past" : s.n === step ? "now" : ""} onClick={() => showStep(s.n)} aria-label={`Go to step ${s.n}`} tabIndex={-1} />)}
      </div>

      <section className="slide" key={step} aria-live="polite">
        {step === 0 && (
          <div className="slide-prep">
            <h2 className="slide-count">Get ready</h2>
            <p className="lead">Measure everything and tick it off before you turn on the heat.</p>
            {recipe.cautions.map((c) => <p key={c} className="caution">{c}</p>)}
            <IngredientChecklist recipe={recipe} checked={ready} toggle={(i) => setReady((now) => {
              const next = new Set(now);
              if (!next.delete(i)) next.add(i);
              return next;
            })} />
            {recipe.equipment.length > 0 && <p><strong>Equipment:</strong> {recipe.equipment.join(", ")}</p>}
          </div>
        )}
        {current && (
          <div className="slide-step">
            <h2 className="slide-count">Step {step} of {total}{current.section && <span>{current.section}</span>}</h2>
            <p className={`instruction ${size}`}>{current.text}</p>
            <div className="slide-actions">
              {current.timers.map((t, i) => (
                <button key={i} className="button heat" onClick={() => addTimer(t.label, t.seconds)}>
                  <Icon name="clock" size={22} />{t.label} {duration(t.seconds)}{t.max_seconds && <small>(up to {duration(t.max_seconds)})</small>}
                </button>
              ))}
              <button className="pill" onClick={() => readStep(step)}><Icon name="repeat" size={20} /><span>Read this step</span></button>
            </div>
            {current.techniques.length > 0 && <div className="tips">{current.techniques.map((slug) => <TechniqueTip key={slug} slug={slug} />)}</div>}
          </div>
        )}
        {finished && (
          <div className="slide-done">
            <h2 className="instruction short">Bon appétit!</h2>
            <p className="lead">That’s {recipe.title}, finished. Refrigerate leftovers within 2 hours.</p>
            <button className="button" onClick={() => go("/")}>Cook something else</button>
          </div>
        )}
        {current && current.ingredients.length > 0 && (
          <aside className="strip" aria-label="Ingredients for this step">
            <h3>For this step</h3>
            <ul>{current.ingredients.map((i) => <li key={i}><IngredientText item={recipe.ingredients[i]} scaled={scaled} /></li>)}</ul>
            <p>Full recipe amounts. Use what the step asks for.</p>
            {scaled && <p className="scaled">Scaled ×{Number(recipe.scale.toFixed(2))}. Amounts written in the step are for the original recipe.</p>}
          </aside>
        )}
      </section>

      <nav className="controls" aria-label="Steps">
        <button className="move" onClick={() => showStep(step - 1)} disabled={step === 0}><Icon name="back" size={32} /><span>Back</span></button>
        <Voice kitchen={kitchen} />
        <button className="move forward" onClick={() => showStep(step + 1)} disabled={finished}><span>{step === 0 ? "Start" : step === total ? "Finish" : "Next"}</span><Icon name="next" size={32} /></button>
      </nav>
    </div>
  );
}
