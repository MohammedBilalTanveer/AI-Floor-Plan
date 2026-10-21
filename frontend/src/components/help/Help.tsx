// Contextual help: small "i" buttons open a panel that slides in from the right with a plain-language
// explanation of the feature (what it is, why it exists, examples). Topics are plain data, so any page can
// provide its own through <HelpProvider>.
import { ArrowLeft, BookOpen, Info, Lightbulb, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

export type HelpBlock =
  | { kind: "p"; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "example"; text: string }
  | { kind: "tip"; text: string };

export interface HelpTopic {
  id: string;
  group: string;
  title: string;
  /** one-sentence answer to "what is this?" */
  summary: string;
  /** why the feature exists */
  why: string;
  blocks: HelpBlock[];
  related?: string[];
}

interface HelpApi {
  open: (topicId?: string) => void;
  has: (topicId: string) => boolean;
  title: (topicId: string) => string | undefined;
}

const HelpCtx = createContext<HelpApi | null>(null);
export const useHelp = () => useContext(HelpCtx);

/** **bold** markup inside help strings */
function rich(text: string): ReactNode {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") ? <strong key={i} className="font-semibold text-ink">{part.slice(2, -2)}</strong> : part);
}

export function HelpProvider({ topics, groups, children }: {
  topics: Record<string, HelpTopic>; groups: { title: string; topics: string[] }[]; children: ReactNode;
}) {
  // history of opened topics; null = the topic index
  const [stack, setStack] = useState<(string | null)[]>([]);
  const isOpen = stack.length > 0;
  const current = stack[stack.length - 1] ?? null;
  const returnFocus = useRef<HTMLElement | null>(null);

  const api = useMemo<HelpApi>(() => ({
    open: (topicId) => {
      returnFocus.current = document.activeElement as HTMLElement | null;
      setStack([topicId && topics[topicId] ? topicId : null]);
    },
    has: (id) => !!topics[id],
    title: (id) => topics[id]?.title,
  }), [topics]);

  const close = useCallback(() => {
    setStack([]);
    returnFocus.current?.focus?.();
  }, []);

  return (
    <HelpCtx.Provider value={api}>
      {children}
      {isOpen && (
        <HelpPanel
          topic={current ? topics[current] : null}
          topics={topics}
          groups={groups}
          canGoBack={stack.length > 1}
          onBack={() => setStack((s) => s.slice(0, -1))}
          onOpen={(id) => setStack((s) => [...s, id])}
          onClose={close}
        />
      )}
    </HelpCtx.Provider>
  );
}

/** The round "i" button placed next to a label or heading. Renders nothing outside a HelpProvider. */
export function InfoButton({ topic, className }: { topic: string; className?: string }) {
  const help = useHelp();
  if (!help?.has(topic)) return null;
  return (
    <button type="button" onClick={() => help.open(topic)} aria-label={`Explain: ${help.title(topic)}`} title="What is this?"
      aria-haspopup="dialog"
      className={cx("inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-muted",
        "transition-colors hover:border-accent hover:bg-accent-soft hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent",
        className)}>
      <Info className="h-3 w-3" strokeWidth={2.5} aria-hidden />
    </button>
  );
}

function HelpPanel({ topic, topics, groups, canGoBack, onBack, onOpen, onClose }: {
  topic: HelpTopic | null; topics: Record<string, HelpTopic>; groups: { title: string; topics: string[] }[];
  canGoBack: boolean; onBack: () => void; onOpen: (id: string) => void; onClose: () => void;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [onClose]);

  // new topic: start at the top and move focus into the panel
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
    panel.current?.focus({ preventScroll: true });
  }, [topic]);

  return (
    <div className="fixed inset-0 z-50">
      <div className="absolute inset-0 bg-ink/25 backdrop-blur-[1px] motion-safe:animate-fade-in" onClick={onClose} aria-hidden />
      <aside ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="help-title"
        className="absolute inset-y-0 right-0 flex w-full max-w-[440px] flex-col border-l border-line bg-surface shadow-pop outline-none motion-safe:animate-slide-in-right">
        <header className="flex items-center gap-2 border-b border-line px-4 py-3">
          {canGoBack ? (
            <button type="button" onClick={onBack} className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Back">
              <ArrowLeft className="h-4 w-4" />
            </button>
          ) : (
            <span className="grid h-7 w-7 place-items-center rounded-full bg-accent-soft text-accent" aria-hidden><Info className="h-4 w-4" /></span>
          )}
          <p className="min-w-0 flex-1 truncate text-xs font-medium uppercase tracking-wide text-muted">{topic ? topic.group : "Help"}</p>
          <button type="button" onClick={onClose} className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Close help">
            <X className="h-4 w-4" />
          </button>
        </header>

        <div ref={body} className="flex-1 overflow-y-auto px-5 py-5">
          {topic ? <TopicView topic={topic} topics={topics} onOpen={onOpen} /> : <IndexView topics={topics} groups={groups} onOpen={onOpen} />}
        </div>

        {topic && (
          <footer className="border-t border-line px-5 py-3">
            <button type="button" onClick={() => onOpen(INDEX)}
              className="inline-flex items-center gap-2 text-sm font-medium text-accent hover:underline">
              <BookOpen className="h-4 w-4" aria-hidden /> All help topics
            </button>
          </footer>
        )}
      </aside>
    </div>
  );
}

const INDEX = "__index__";

function TopicView({ topic, topics, onOpen }: { topic: HelpTopic; topics: Record<string, HelpTopic>; onOpen: (id: string) => void }) {
  return (
    <article>
      <h2 id="help-title" className="font-display text-2xl leading-tight tracking-tight text-ink">{topic.title}</h2>
      <p className="mt-2 text-[15px] leading-relaxed text-ink">{rich(topic.summary)}</p>

      <section className="mt-5 rounded-lg border border-accent/20 bg-accent-soft/60 p-3.5">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-accent-ink">Why this exists</h3>
        <p className="mt-1 text-sm leading-relaxed text-ink">{rich(topic.why)}</p>
      </section>

      <div className="mt-5 space-y-4 text-sm leading-relaxed text-muted">
        {topic.blocks.map((b, i) => <Block key={i} block={b} />)}
      </div>

      {topic.related && topic.related.length > 0 && (
        <section className="mt-7">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">Related</h3>
          <div className="mt-2 flex flex-wrap gap-2">
            {topic.related.filter((id) => topics[id]).map((id) => (
              <button key={id} type="button" onClick={() => onOpen(id)}
                className="rounded-full border border-line px-3 py-1 text-xs font-medium text-ink hover:border-accent hover:bg-accent-soft hover:text-accent-ink">
                {topics[id].title}
              </button>
            ))}
          </div>
        </section>
      )}
    </article>
  );
}

function Block({ block }: { block: HelpBlock }) {
  switch (block.kind) {
    case "p":
      return <p>{rich(block.text)}</p>;
    case "list":
      return (
        <ul className="space-y-1.5">
          {block.items.map((item, i) => (
            <li key={i} className="flex gap-2.5"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden /><span>{rich(item)}</span></li>
          ))}
        </ul>
      );
    case "table":
      return (
        <div className="overflow-x-auto rounded-lg border border-line">
          <table className="w-full text-left text-[13px]">
            <thead className="bg-sunken text-xs text-muted">
              <tr>{block.head.map((h, i) => <th key={i} scope="col" className="px-3 py-2 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-line">
              {block.rows.map((row, i) => (
                <tr key={i}>{row.map((cell, j) => (
                  j === 0 ? <th key={j} scope="row" className="px-3 py-2 font-medium text-ink">{rich(cell)}</th>
                    : <td key={j} className="px-3 py-2">{rich(cell)}</td>
                ))}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "example":
      return (
        <div className="rounded-lg border border-line bg-sunken/60 p-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">Example</p>
          <p className="mt-1 text-ink">{rich(block.text)}</p>
        </div>
      );
    case "tip":
      return (
        <div className="flex gap-2.5 rounded-lg border border-warn/25 bg-warn/5 p-3">
          <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
          <p className="text-ink">{rich(block.text)}</p>
        </div>
      );
  }
}

function IndexView({ topics, groups, onOpen }: { topics: Record<string, HelpTopic>; groups: { title: string; topics: string[] }[]; onOpen: (id: string) => void }) {
  return (
    <div>
      <h2 id="help-title" className="font-display text-2xl tracking-tight text-ink">Help topics</h2>
      <p className="mt-1 text-sm text-muted">Simple explanations of every step and setting. Tip: the <Info className="inline h-3.5 w-3.5 align-[-2px]" aria-label="i" /> buttons open the right topic directly.</p>
      <div className="mt-5 space-y-5">
        {groups.map((g) => (
          <section key={g.title}>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">{g.title}</h3>
            <ul className="mt-1.5 divide-y divide-line rounded-lg border border-line">
              {g.topics.filter((id) => topics[id]).map((id) => (
                <li key={id}>
                  <button type="button" onClick={() => onOpen(id)} className="block w-full px-3 py-2.5 text-left hover:bg-sunken">
                    <span className="block text-sm font-medium text-ink">{topics[id].title}</span>
                    <span className="mt-0.5 block text-xs leading-snug text-muted">{topics[id].summary}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}
