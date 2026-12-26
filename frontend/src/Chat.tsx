import { Fragment, useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { streamAnswer } from "./api";
import { termLabel } from "./labels";
import Markdown from "./Markdown";
import type { Answer, AskRequest, ChatMessage, Citation, Major } from "./types";

const MAX_QUESTION = 1000;
const MAX_ANSWER_SENT = 12000;
const MAX_EXCHANGES_SENT = 10;
const THINKING = "Thinking…";
const STAGES = new Map([
  ["lookup", "Looking that up…"],
  ["plan", "Building your plan…"],
  ["course", "Checking course details…"],
  ["search", "Searching UW sources…"],
  ["write", "Writing your answer…"],
]);

/** One student message and what came back for it. */
interface Exchange {
  id: number;
  request: AskRequest;
  /** Text streamed so far. Kept once the answer is in, to tell that it was streamed. */
  partial?: string;
  answer?: Answer;
  error?: string;
}

// Counted in code points, as the server counts them.
const length = (s: string) => Array.from(s).length;

/** Too tall to sit at the top of the window with its answer showing below it. */
const isTall = (question: Element) => question.getBoundingClientRect().height > window.innerHeight / 3;

function historyOf(exchanges: Exchange[]): ChatMessage[] {
  return exchanges
    .flatMap((x) => (x.answer ? [{ question: x.request.question, answer: x.answer.answer }] : []))
    .slice(-MAX_EXCHANGES_SENT)
    .flatMap(({ question, answer }): ChatMessage[] => [
      { role: "user", content: question },
      { role: "assistant", content: Array.from(answer).slice(0, MAX_ANSWER_SENT).join("") },
    ]);
}

function Sources({ citations }: { citations: Citation[] }) {
  const uid = useId();
  return (
    <div className="sources">
      <p id={uid}>Sources</p>
      <ul aria-labelledby={uid}>
        {citations.map((c) => {
          const label = `[${c.n}] ${c.title.replace(/\b(AU|WI|SP|SU)\d{4}\b/g, termLabel)}`;
          return (
            <li key={c.n}>
              {c.source && /^https?:\/\//i.test(c.source) ? (
                <a href={c.source} target="_blank" rel="noopener noreferrer">
                  {label}
                </a>
              ) : (
                label
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** The advisor's message: the text so far while it arrives, then the answer. */
function Reply(props: { answer?: Answer; partial?: string; fill: boolean; advising: Major["advising"] }) {
  const { answer, partial = "", fill, advising } = props;
  const body = (
    <>
      <Markdown text={answer ? answer.answer : partial} />
      {answer && answer.citations.length > 0 && <Sources citations={answer.citations} />}
    </>
  );
  return (
    <li className="msg advisor" aria-busy={answer ? undefined : true} data-fill={fill || undefined} data-scroll>
      <div className="advisor-card">
        {answer?.status === "refused" &&
        answer.refusal_reason !== "off_topic" &&
        answer.refusal_reason !== "other_major" ? (
          <div className="handoff">
            <p className="handoff-title">Best for a human adviser</p>
            {body}
            <p className="handoff-link">
              <a href={advising.url} target="_blank" rel="noopener noreferrer">
                {advising.label}
              </a>
            </p>
          </div>
        ) : (
          body
        )}
      </div>
    </li>
  );
}

interface Props {
  hidden: boolean;
  major: Major;
  /** Called once there is something that switching majors would clear. */
  onUsed: () => void;
  /** Opens the Plan section. */
  onPlan: () => void;
}

export default function Chat({ hidden, major, onUsed, onPlan }: Props) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [status, setStatus] = useState(THINKING);
  const inFlight = useRef(false);
  const abort = useRef<AbortController | null>(null);
  /** Bumped by "New chat" so that a late reply is dropped. */
  const conversation = useRef(0);
  // Switching majors unmounts the chat: stop an answer that is still arriving.
  useEffect(
    () => () => {
      conversation.current++;
      abort.current?.abort();
    },
    [],
  );
  const nextId = useRef(0);
  const sectionRef = useRef<HTMLElement>(null);
  const uid = useId();

  const size = length(draft.trim());
  const tooLong = size > MAX_QUESTION;
  const canSend = !waiting && size > 0 && !tooLong;
  const last = exchanges[exchanges.length - 1];

  /** Set when something arrived while the section was hidden and couldn't be scrolled to. */
  const missed = useRef(false);
  /** The streamed exchange whose first text has been dealt with. */
  const streamedId = useRef<number | null>(null);

  function scrollToNewest() {
    const items = sectionRef.current?.querySelectorAll<HTMLElement>("[data-scroll]");
    const newest = items?.[items.length - 1];
    // A reply with room to stream can be taller than the window, so "nearest" may align its top. The
    // margin makes that show the question too.
    const question = newest?.hasAttribute("data-fill") ? newest.previousElementSibling : null;
    if (newest && question && !isTall(question)) {
      const above = newest.getBoundingClientRect().top - question.getBoundingClientRect().top;
      newest.style.scrollMarginTop = `${above}px`;
    }
    newest?.scrollIntoView?.({ block: "nearest" });
  }

  /** Puts the question at the top, unless it is so tall that the answer wouldn't show below it. */
  function scrollToStreamStart() {
    const items = sectionRef.current?.querySelectorAll<HTMLElement>("[data-scroll]");
    if (!items || items.length < 2) return;
    const [question, reply] = [items[items.length - 2], items[items.length - 1]];
    (isTall(question) ? reply : question).scrollIntoView?.({ block: "start" });
  }

  useEffect(() => {
    // A streamed reply scrolls to its start once, then stays put while it grows.
    const streamed = !!last?.partial && !last.error;
    const first = streamed && streamedId.current !== last.id;
    streamedId.current = streamed ? last.id : null;
    if (hidden) {
      if (!streamed || first || last.answer) missed.current = true;
    } else if (!streamed) scrollToNewest();
    else if (first) scrollToStreamStart();
  }, [exchanges, waiting]);

  // A passive effect, so it runs after App's layout effect has restored the position.
  useEffect(() => {
    if (hidden || !missed.current) return;
    missed.current = false;
    scrollToNewest();
  }, [hidden]);

  async function run(exchange: Exchange) {
    const current = conversation.current;
    inFlight.current = true;
    setWaiting(true);
    setStatus(THINKING);
    const controller = new AbortController();
    abort.current = controller;
    const update = (change: (x: Exchange) => Exchange) =>
      setExchanges((list) => list.map((x) => (x.id === exchange.id ? change(x) : x)));
    const outcome = await streamAnswer(exchange.request, controller.signal, {
      onStatus: (stage) => {
        const text = STAGES.get(stage);
        if (text && conversation.current === current) setStatus(text);
      },
      onDelta: (text) => {
        if (conversation.current === current) update((x) => ({ ...x, partial: (x.partial ?? "") + text }));
      },
    });
    if (conversation.current !== current) return;
    inFlight.current = false;
    setWaiting(false);
    // An error replaces whatever had arrived.
    update((x) =>
      outcome.kind === "answer" ? { ...x, answer: outcome.answer } : { ...exchange, error: outcome.message },
    );
  }

  /** Returns whether the message was sent. */
  function send(text: string): boolean {
    const question = text.trim();
    if (inFlight.current || !question || length(question) > MAX_QUESTION) return false;
    const history = historyOf(exchanges);
    const exchange: Exchange = {
      id: nextId.current++,
      request: history.length > 0 ? { major: major.id, question, history } : { major: major.id, question },
    };
    onUsed();
    setExchanges((list) => [...list, exchange]);
    void run(exchange);
    return true;
  }

  function retry(failed: Exchange) {
    if (inFlight.current) return;
    const exchange: Exchange = { id: failed.id, request: failed.request };
    setExchanges((list) => list.map((x) => (x.id === exchange.id ? exchange : x)));
    void run(exchange);
  }

  function newChat() {
    conversation.current++;
    abort.current?.abort();
    inFlight.current = false;
    setWaiting(false);
    setExchanges([]);
    setDraft("");
  }

  function submitDraft() {
    if (send(draft)) setDraft("");
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    submitDraft();
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key !== "Enter" || e.shiftKey) return;
    // keyCode 229: Safari ends composition before the keydown that confirms it.
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    submitDraft();
  }

  return (
    <section ref={sectionRef} aria-label="Chat" className="chat" hidden={hidden}>
      {exchanges.length === 0 ? (
        <div className="welcome">
          <h2>{`Ask about your ${major.short} degree`}</h2>
          <p>Get help with courses, prerequisites, degree plans and applying to the major.</p>
          <p className="help-line">
            I can make mistakes. Check important decisions with an adviser. Don't share private details like your student number.
          </p>
          <div className="examples">
            {major.examples.map((text) => (
              <button key={text} type="button" className="example" onClick={() => send(text)}>
                <span>{text}</span>
              </button>
            ))}
          </div>
          <button type="button" className="secondary to-plan" onClick={onPlan}>
            Build a plan step by step
          </button>
        </div>
      ) : (
        <button type="button" className="secondary new-chat" onClick={newChat}>
          New chat
        </button>
      )}

      <div role="log" aria-label="Conversation">
        <ol className="messages">
          {exchanges.map((x) => (
            <Fragment key={x.id}>
              <li className="msg student" data-scroll>
                {x.request.question}
              </li>
              {(x.answer || x.partial) && (
                // Only the newest reply, if it streamed, keeps room below it.
                <Reply
                  answer={x.answer}
                  partial={x.partial}
                  fill={x === last && !!x.partial}
                  advising={major.advising}
                />
              )}
            </Fragment>
          ))}
        </ol>
      </div>

      {waiting && !last?.partial && (
        <p role="status" className="thinking" data-scroll>
          {status}
        </p>
      )}
      {last?.error && (
        <div className="alert chat-error" data-scroll>
          <p role="alert">{last.error}</p>
          <button type="button" className="secondary" onClick={() => retry(last)}>
            Try again
          </button>
        </div>
      )}

      <form className="composer" onSubmit={onSubmit}>
        <label className="sr-only" htmlFor={`${uid}-message`}>
          Message
        </label>
        <textarea
          id={`${uid}-message`}
          rows={2}
          placeholder="Ask about courses or your plan"
          value={draft}
          aria-invalid={tooLong ? true : undefined}
          aria-describedby={tooLong ? `${uid}-long` : undefined}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button type="submit" className="primary" disabled={!canSend}>
          Send
        </button>
        {tooLong && (
          <p id={`${uid}-long`} className="field-error">
            Messages can be up to 1000 characters.
          </p>
        )}
      </form>
    </section>
  );
}
