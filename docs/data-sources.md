# Data sources

| Source | Used for | Licence |
|---|---|---|
| [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents), through a Hugging Face copy of its recipe pages | 3,756 recipes | CC BY-SA 4.0 |
| Wikibooks live category pages | Cuisine labels | CC BY-SA 4.0 |
| Wikimedia Commons | 699 recipe photos, linked rather than copied | Each photo's own; only openly licensed ones are used |
| `Cooking techniques.xlsx` | 48 technique cards | Supplied by the project author |
| USDA FSIS safe temperatures and handling advice | Safety rules in the assistant's prompt | US government work |

Every recipe page shows its source link, author credit and licence, and says that it was reformatted. Photos show their
author and licence.

## Import

`scripts/import_wikibooks.py` reads 3,895 pages, splits them into ingredients and steps, detects timers, techniques and
likely allergens, and saves them. It rejects 139 pages that have fewer than 2 ingredients or 2 steps.

| Recipes with | Count |
|---|---|
| A timer in at least one step | 2,556 |
| A total time | 1,218 |
| A serving count | 1,148 |
| A cuisine label | 945 |
| A photo | 699 |

## Not used

**TheMealDB:** 69 of its 88 French and British recipes cite BBC sites as their source, so the right to reuse them is
unclear.

## Quality

These are community recipes and haven't been tested. Some are missing oven temperatures, amounts or safety advice. The app
adds automatic notes for poultry, ground meat, raw fish, curing, canning, dried kidney beans and wild mushrooms.
