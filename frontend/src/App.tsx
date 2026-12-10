import { Chat } from "./components/Chat";
import { Cook } from "./components/Cook";
import { Home } from "./components/Home";
import { Icon } from "./components/Icon";
import { Overview } from "./components/Overview";
import { Timers } from "./components/Timers";
import { Voice } from "./components/Voice";
import { go, useKitchen } from "./useKitchen";

export function App() {
  const kitchen = useKitchen();
  const { route, recipe, problem, chatOpen, setChatOpen } = kitchen;
  const cooking = route.page === "cook";
  return (
    <div className={`app ${route.page}${chatOpen ? " with-chat" : ""}`}>
      <header className="top">
        {cooking && recipe ? (
          <>
            <button className="icon-button" onClick={() => go(`/recipe/${recipe.id}`)} aria-label="Leave cooking and show the recipe"><Icon name="close" /></button>
            <h1 className="top-title">{recipe.title}</h1>
          </>
        ) : (
          <a className="brand" href="#/"><img src="/icon.svg" alt="" width={36} height={36} />Gusteau</a>
        )}
        <Timers kitchen={kitchen} />
        <button className={chatOpen ? "pill on" : "pill"} aria-expanded={chatOpen} onClick={() => setChatOpen(!chatOpen)}>
          <Icon name="chat" size={20} /><span>Ask</span>
        </button>
      </header>
      <main>
        {route.page === "home" && <Home kitchen={kitchen} />}
        {route.page !== "home" && problem && (
          <div className="notice"><p>{problem}</p><a className="button" href="#/">Back to recipes</a></div>
        )}
        {route.page !== "home" && !recipe && !problem && <p className="notice">Opening the recipe…</p>}
        {route.page === "recipe" && recipe && <Overview key={recipe.id} kitchen={kitchen} recipe={recipe} />}
        {cooking && recipe && <Cook kitchen={kitchen} recipe={recipe} />}
      </main>
      {chatOpen && <Chat kitchen={kitchen} />}
      {!cooking && <footer className="dock"><Voice kitchen={kitchen} /></footer>}
    </div>
  );
}
