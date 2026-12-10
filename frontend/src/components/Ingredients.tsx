import type { Ingredient, Recipe } from "../types";

/** Notes like "240 g" repeat the original amount, so they are dropped once the recipe is scaled. */
function noteFor(item: Ingredient, scaled: boolean) {
  if (!item.note) return "";
  return scaled ? item.note.split("; ").filter((n) => !/\d/.test(n)).join("; ") : item.note;
}

export function IngredientText({ item, scaled }: { item: Ingredient; scaled: boolean }) {
  if (!item.amount) return <span>{item.raw}</span>;
  const note = noteFor(item, scaled);
  return <span><strong>{item.amount}</strong> {item.item}{note && <small>, {note}</small>}</span>;
}

export function IngredientChecklist({ recipe, checked, toggle }: { recipe: Recipe; checked: Set<number>; toggle: (i: number) => void }) {
  const scaled = Math.abs(recipe.scale - 1) > 0.01;
  return (
    <ul className="checklist">
      {recipe.ingredients.map((item, i) => (
        <li key={i}>
          {item.section && item.section !== recipe.ingredients[i - 1]?.section && <h3>{item.section}</h3>}
          <label className={checked.has(i) ? "ticked" : ""}>
            <input type="checkbox" checked={checked.has(i)} onChange={() => toggle(i)} />
            <IngredientText item={item} scaled={scaled} />
          </label>
        </li>
      ))}
    </ul>
  );
}
