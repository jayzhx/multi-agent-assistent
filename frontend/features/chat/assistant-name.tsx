export function AssistantName({ running = false }: { running?: boolean }) {
  return <span className={`message-author assistant-name${running ? " is-running" : ""}`}>
    <span className="sr-only">出行助手</span>
    <span className="assistant-name-letters" aria-hidden="true">
      {Array.from("出行助手").map((character, index) => <span className="assistant-name-letter" key={character}
        style={{ animationDelay: `${index * 120}ms` }}>{character}</span>)}
    </span>
  </span>;
}
