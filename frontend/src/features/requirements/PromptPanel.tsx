import { Sparkles, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError } from "../../lib/api";
import type { FieldConflict, ParseResponse, RequirementsInput } from "../../lib/types";
import { Alert, Badge, Button, cx } from "../../components/ui";
import { InfoButton } from "../../components/help/Help";

const EXAMPLE =
  "I have a 30 ft × 40 ft rectangular plot. The road is on the east side and the plot is east-facing. I want a two-floor house. " +
  "The ground floor should have a 2BHK, living room, kitchen, two bathrooms, staircase, and parking if feasible. " +
  "The first floor should have a family lounge and two bedrooms with attached bathrooms. Consider Vastu.";

function show(v: unknown): string {
  if (Array.isArray(v)) {
    if (v.length && typeof v[0] === "object") return (v as any[]).map((r) => `${r.count ?? 1}× ${r.type}`).join(", ");
    return v.join(", ");
  }
  if (v && typeof v === "object") return Object.entries(v).map(([k, x]) => `${k} ${x}`).join(", ");
  return String(v);
}

/** Natural-language brief → structured requirements. Conflicts with form values are shown, never silently applied. */
export function PromptPanel({ req, onApply }: {
  req: RequirementsInput;
  onApply: (merged: RequirementsInput, resolved: Record<string, "form" | "prompt">, conflicts: FieldConflict[]) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ParseResponse | null>(null);
  const [choice, setChoice] = useState<Record<string, "form" | "prompt">>({});
  const [external, setExternal] = useState<string | null>(null);

  useEffect(() => {
    // tell the user up front when their text will be sent to a hosted provider
    api.capabilities()
      .then((c) => setExternal(c.llm.chain?.find((p) => p.available && p.external) ? "OpenAI" : null))
      .catch(() => setExternal(null));
  }, []);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.parse(text, req);
      setResult(r);
      setChoice({});
      if (!r.conflicts.length) onApply(r.merged, {}, []);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not read the description.");
    } finally {
      setBusy(false);
    }
  };

  const unresolved = result?.conflicts.filter((c) => !choice[c.field]) ?? [];

  return (
    <div className="card p-4">
      <div className="flex items-center gap-2">
        <Sparkles className="h-4 w-4 text-accent" aria-hidden />
        <h3 className="flex items-center gap-1.5 text-sm font-semibold">Describe it in your own words <InfoButton topic="describe" /></h3>
      </div>
      <p className="mt-1 text-xs text-muted">
        Extracted values fill empty fields and are labelled. If they disagree with what you entered, you choose.
      </p>
      {external && (
        <p className="mt-1 text-xs text-muted">
          Your description is sent to {external} only to read the requirements; plans are generated on this server.
        </p>
      )}
      <textarea
        className="input mt-3 h-36 resize-y py-2.5 leading-relaxed"
        maxLength={4000}
        placeholder={EXAMPLE}
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-label="Describe your house"
      />
      <div className="mt-2 flex items-center justify-between gap-2">
        <button className="text-xs font-medium text-accent hover:underline" onClick={() => setText(EXAMPLE)} type="button">Use example</button>
        <Button size="sm" icon={<Wand2 className="h-3.5 w-3.5" />} loading={busy} disabled={text.trim().length < 3} onClick={run}>
          Extract requirements
        </Button>
      </div>
      {error && <div className="mt-3"><Alert tone="bad" title="Extraction failed">{error}</Alert></div>}
      {result && (
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Badge tone={result.llm_status === "used" ? "accent" : "neutral"}>
              {result.llm_status !== "used" ? "Offline parser" : `${result.provider === "openai" ? "OpenAI" : "Local AI"} · ${result.model}`}
            </Badge>
            {result.extracted_fields.length} field(s) found
            {result.filled_fields?.length > 0 && <Badge tone="warn">{result.filled_fields.length} filled by offline parser</Badge>}
          </div>
          {result.notes.length > 0 && (
            <ul className="space-y-1 text-xs text-muted">
              {result.notes.map((n) => <li key={n}>• {n}</li>)}
            </ul>
          )}
          {result.conflicts.length > 0 && (
            <div className="rounded-lg border border-warn/30 bg-warn/5 p-3">
              <p className="text-[13px] font-semibold text-warn">Your description disagrees with the form</p>
              <ul className="mt-2 space-y-3">
                {result.conflicts.map((c) => (
                  <li key={c.field} className="text-[13px]">
                    <p className="font-medium text-ink">{c.field}</p>
                    <div className="mt-1 grid gap-1.5 sm:grid-cols-2">
                      {(["form", "prompt"] as const).map((k) => (
                        <button key={k} type="button" onClick={() => setChoice((x) => ({ ...x, [c.field]: k }))}
                          className={cx("rounded-md border px-2.5 py-1.5 text-left text-xs",
                            choice[c.field] === k ? "border-accent bg-accent-soft" : "border-line bg-surface hover:border-[#cfccc4]")}>
                          <span className="block font-medium">{k === "form" ? "Keep form value" : "Use description"}</span>
                          <span className="text-muted">{show(k === "form" ? c.form_value : c.prompt_value)}</span>
                        </button>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
              <Button size="sm" className="mt-3" disabled={unresolved.length > 0}
                onClick={() => { onApply(result.merged, choice, result.conflicts); setResult({ ...result, conflicts: [] }); }}>
                Apply choices
              </Button>
            </div>
          )}
          {result.conflicts.length === 0 && <Alert tone="ok" title="Applied to the form">Review each step; labelled values came from your description.</Alert>}
        </div>
      )}
    </div>
  );
}
