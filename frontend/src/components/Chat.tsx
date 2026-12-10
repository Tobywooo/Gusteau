import { type FormEvent, useEffect, useRef, useState } from "react";
import { minutes } from "../format";
import { go, type Kitchen } from "../useKitchen";
import { Icon } from "./Icon";

const IDEAS = {
  home: ["Find me a French chicken dish", "What can I make with leeks and potatoes?", "A quick dessert under 30 minutes"],
  recipe: ["What can I prepare ahead?", "Double the recipe", "I don't have butter. What can I use?"],
  cook: ["How do I know this is done?", "Set a timer for this step", "What heat should the pan be on?"],
};

export function Chat({ kitchen }: { kitchen: Kitchen }) {
  const { messages, busy, ask, chatOpen, setChatOpen, route } = kitchen;
  const [draft, setDraft] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const last = messages[messages.length - 1];

  useEffect(() => {
    log.current?.scrollTo(0, log.current.scrollHeight);
  }, [messages.length, last?.content, last?.results, chatOpen]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void ask(draft);
    setDraft("");
  };

  return (
    <aside className="chat" aria-label="Conversation with Gusteau">
      <header>
        <h2>Ask Gusteau</h2>
        <button className="icon-button chat-size" onClick={() => setChatOpen(false)} aria-label="Make the conversation smaller"><Icon name="close" /></button>
      </header>
      <div className="chat-log" aria-live="polite" ref={log}>
        {messages.length === 0 && <p className="chat-empty">Ask about a technique, a swap, a timer or what to cook. Everything said aloud shows up here too.</p>}
        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role}${message.failed ? " failed" : ""}`}>
            {message.content ? <p>{message.content}</p> : !message.results?.length && <p className="thinking">One moment…</p>}
            {!!message.results?.length && (
              <ul className="chat-results">
                {message.results.map((r) => (
                  <li key={r.id}>
                    <button onClick={() => { setChatOpen(false); go(`/recipe/${r.id}`); }}>
                      {r.image_url && <img src={r.image_url} alt="" loading="lazy" />}
                      <span>{r.title}<small>{[r.cuisine, minutes(r.total_minutes)].filter(Boolean).join(" · ")}</small></span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
      {!busy && messages.length < 2 && (
        <div className="ideas">
          {IDEAS[route.page].map((idea) => <button key={idea} onClick={() => void ask(idea)}>{idea}</button>)}
        </div>
      )}
      <form onSubmit={submit}>
        {!chatOpen && <button type="button" className="icon-button chat-size" onClick={() => setChatOpen(true)} aria-label="Show the whole conversation"><Icon name="expand" /></button>}
        <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Type a question" aria-label="Question" maxLength={1000} />
        <button className="icon-button solid" aria-label="Send" disabled={!draft.trim()}><Icon name="send" /></button>
      </form>
    </aside>
  );
}
