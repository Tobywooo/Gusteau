import { useState } from "react";
import { minutes } from "../format";
import type { Recipe } from "../types";
import type { Kitchen } from "../useKitchen";
import { IngredientChecklist } from "./Ingredients";

export function Overview({ kitchen, recipe }: { kitchen: Kitchen; recipe: Recipe }) {
  const { scale, setScale, startCooking } = kitchen;
  const [checked, setChecked] = useState<Set<number>>(new Set());
  const toggle = (i: number) => setChecked((now) => {
    const next = new Set(now);
    if (!next.delete(i)) next.add(i);
    return next;
  });
  const people = recipe.servings ? Math.round(recipe.servings * scale) : null;
  const facts = [recipe.cuisine, recipe.course, minutes(recipe.total_minutes) || "Time not listed", `${recipe.steps.length} steps`].filter(Boolean);

  return (
    <article className="page overview">
      <div className={recipe.image ? "overview-head with-photo" : "overview-head"}>
        <div>
          <h1 className="headline">{recipe.title}</h1>
          <p className="lead">{recipe.summary}</p>
          <p className="facts">{facts.join(" · ")}</p>
          <button className="button big" onClick={() => startCooking(recipe.id)}>Start cooking</button>
        </div>
        {recipe.image && (
          <figure>
            <img src={recipe.image.url} alt={recipe.title} />
            <figcaption>Photo: <a href={recipe.image.source_url} target="_blank" rel="noreferrer">{recipe.image.author}</a>, {recipe.image.licence}</figcaption>
          </figure>
        )}
      </div>

      <div className="columns">
        <section>
          <div className="section-head">
            <h2>Ingredients</h2>
            <div className="stepper" role="group" aria-label="Amount to make">
              {recipe.servings && people ? (
                <>
                  <button onClick={() => setScale(Math.max(1, people - 1) / recipe.servings!)} disabled={people <= 1} aria-label="Fewer servings">−</button>
                  <output>{people} {people === 1 ? "serving" : "servings"}</output>
                  <button onClick={() => setScale(Math.min(100, people + 1) / recipe.servings!)} aria-label="More servings">+</button>
                </>
              ) : (
                [0.5, 1, 2].map((f) => <button key={f} className={Math.abs(scale - f) < 0.01 ? "on" : ""} aria-pressed={Math.abs(scale - f) < 0.01} onClick={() => setScale(f)}>×{f === 0.5 ? "½" : f}</button>)
              )}
            </div>
          </div>
          <IngredientChecklist recipe={recipe} checked={checked} toggle={toggle} />
        </section>
        <section>
          {recipe.allergens.length > 0 && (
            <div className="allergens">
              <h2>May contain</h2>
              <p><strong>{recipe.allergens.join(", ")}</strong></p>
              <p>Detected automatically from the ingredient list, so it can miss things. Check your labels.</p>
            </div>
          )}
          {recipe.cautions.length > 0 && (
            <div className="allergens cautions">
              <h2>Food safety</h2>
              <ul className="plain">{recipe.cautions.map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
          {recipe.equipment.length > 0 && <><h2>Equipment</h2><ul className="plain">{recipe.equipment.map((e) => <li key={e}>{e}</li>)}</ul></>}
          <h2>Steps</h2>
          <ol className="plain steps">{recipe.steps.map((s) => <li key={s.n}>{s.text}</li>)}</ol>
          {recipe.notes.length > 0 && <><h2>Notes</h2><ul className="plain">{recipe.notes.map((n) => <li key={n}>{n}</li>)}</ul></>}
        </section>
      </div>
      <p className="source">
        From <a href={recipe.source_url} target="_blank" rel="noreferrer">{recipe.title}</a> on {recipe.source_name}, by {recipe.author}, <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">{recipe.licence}</a>. Split into steps and reformatted.
      </p>
    </article>
  );
}
