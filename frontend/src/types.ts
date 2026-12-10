export interface RecipeSummary {
  id: string;
  title: string;
  summary: string;
  cuisine: string;
  course: string;
  total_minutes: number | null;
  servings: number | null;
  step_count: number;
  image_url: string;
}

export interface Ingredient {
  raw: string;
  qty: number | null;
  unit: string | null;
  item: string;
  note: string;
  section: string;
  amount: string;
}

export interface StepTimer {
  label: string;
  seconds: number;
  max_seconds?: number;
}

export interface Step {
  n: number;
  section: string;
  text: string;
  timers: StepTimer[];
  techniques: string[];
  ingredients: number[];
}

export interface Recipe {
  id: string;
  title: string;
  summary: string;
  cuisine: string;
  course: string;
  servings: number | null;
  scaled_servings: number | null;
  scale: number;
  yield_text: string;
  total_minutes: number | null;
  image: { url: string; source_url: string; licence: string; author: string } | null;
  source_name: string;
  source_url: string;
  author: string;
  licence: string;
  intro: string;
  ingredients: Ingredient[];
  steps: Step[];
  equipment: string[];
  notes: string[];
  allergens: string[];
  cautions: string[];
}

export interface Technique {
  slug: string;
  name: string;
  how_it_works: string;
  heat: string;
  equipment: string;
  tip: string;
}

export interface Timer {
  id: string;
  label: string;
  ends_at: number; // ms since epoch
}

export interface ResultRef {
  id: string;
  title: string;
  cuisine: string;
  total_minutes: number | null;
  image_url: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  results?: ResultRef[];
  failed?: boolean;
}

export type Action =
  | { type: "goto_step"; step: number }
  | { type: "open_recipe"; recipe_id: string; title: string }
  | { type: "start_timer"; label: string; seconds: number }
  | { type: "cancel_timer"; label: string }
  | { type: "set_scale"; scale: number }
  | { type: "show_results"; results: ResultRef[] };

export type ChatEvent =
  | { type: "text"; text: string }
  | { type: "action"; action: Action }
  | { type: "done"; text: string }
  | { type: "error"; error: string };

export interface Session {
  id: string;
  recipe_id: string;
  step: number;
  scale: number;
  timers: Timer[];
}
