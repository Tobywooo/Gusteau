import { useEffect, useRef, useState } from "react";
import { api, type Facets, type Filters } from "../api";
import { minutes } from "../format";
import type { RecipeSummary } from "../types";
import type { Kitchen } from "../useKitchen";
import { Icon } from "./Icon";

const EMPTY: Filters = { q: "", cuisine: "", course: "", max_minutes: "" };
const PAGE = 24;

export function Home({ kitchen }: { kitchen: Kitchen }) {
  const { resume, startCooking, setResume } = kitchen;
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [found, setFound] = useState<RecipeSummary[] | null>(null);
  const [more, setMore] = useState(false);
  const [problem, setProblem] = useState("");
  const [attempt, setAttempt] = useState(0);
  const latest = useRef(0);

  useEffect(() => {
    api.facets().then(setFacets, () => undefined);
  }, [attempt]);

  useEffect(() => {
    const controller = new AbortController();
    const ticket = ++latest.current;
    const wait = window.setTimeout(() => {
      api.search(filters, 0, controller.signal).then(
        (rows) => {
          if (ticket !== latest.current) return;
          setFound(rows);
          setMore(rows.length === PAGE);
          setProblem("");
        },
        (error: Error) => ticket === latest.current && !controller.signal.aborted && setProblem(error.message),
      );
    }, filters.q ? 350 : 0);
    return () => {
      window.clearTimeout(wait);
      controller.abort();
    };
  }, [filters, attempt]);

  const loadMore = () => {
    const ticket = latest.current;
    api.search(filters, found?.length ?? 0).then(
      (rows) => {
        if (ticket !== latest.current) return; // the search changed while this was loading
        setFound((now) => [...(now ?? []), ...rows.filter((r) => !now?.some((n) => n.id === r.id))]);
        setMore(rows.length === PAGE);
      },
      (error: Error) => setProblem(error.message),
    );
  };

  const set = (change: Partial<Filters>) => setFilters((now) => ({ ...now, ...change }));
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="page">
      {resume && (
        <section className="resume">
          <p>You were on step {Math.min(resume.step, resume.recipe.steps.length)} of <strong>{resume.recipe.title}</strong>.</p>
          <button className="button" onClick={() => startCooking(resume.recipe.id, resume.step, resume.scale)}>Keep cooking</button>
          <button className="text-button" onClick={() => setResume(null)}>Not now</button>
        </section>
      )}
      <h1 className="headline">What are we cooking?</h1>
      <div className="search">
        <label className="search-box">
          <Icon name="search" />
          <input type="search" value={filters.q} onChange={(e) => set({ q: e.target.value })} placeholder="A dish, or what’s in your fridge" aria-label="Search recipes" />
        </label>
        <select value={filters.cuisine} onChange={(e) => set({ cuisine: e.target.value })} aria-label="Cuisine">
          <option value="">Cuisine</option>
          {facets?.cuisine.map((f) => <option key={f.value} value={f.value}>{f.value} ({f.count})</option>)}
        </select>
        <select value={filters.course} onChange={(e) => set({ course: e.target.value })} aria-label="Type of dish">
          <option value="">Dish</option>
          {facets?.course.map((f) => <option key={f.value} value={f.value}>{f.value} ({f.count})</option>)}
        </select>
        <select value={filters.max_minutes} onChange={(e) => set({ max_minutes: e.target.value })} aria-label="Time">
          <option value="">Time</option>
          {[["20", "20 min or less"], ["30", "30 min or less"], ["60", "1 hour or less"], ["120", "2 hours or less"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}
        </select>
      </div>
      {filters.max_minutes && <p className="hint">Only recipes that list a time are shown.</p>}
      {problem ? (
        <div className="notice"><p>{problem}</p><button className="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button></div>
      ) : !found ? (
        <p className="notice">Opening the cookbook…</p>
      ) : found.length === 0 ? (
        <div className="notice"><p>No recipes match that.</p>{filtered && <button className="button" onClick={() => setFilters(EMPTY)}>Clear search</button>}</div>
      ) : (
        <>
          <ul className="cards">
            {found.map((r) => (
              <li key={r.id}>
                <a className="card" href={`#/recipe/${r.id}`}>
                  {r.image_url ? <img src={r.image_url} alt="" loading="lazy" /> : <span className="card-blank" aria-hidden="true">{r.title.replace(/[^\p{L}]/gu, "").charAt(0)}</span>}
                  <span className="card-title">{r.title}</span>
                  <span className="card-facts">{[r.cuisine, minutes(r.total_minutes), `${r.step_count} steps`].filter(Boolean).join(" · ")}</span>
                </a>
              </li>
            ))}
          </ul>
          {more && <button className="button secondary" onClick={loadMore}>Show more</button>}
        </>
      )}
    </div>
  );
}
