import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, downloadExport } from "../../lib/api";
import type { Capabilities, FloorPlan } from "../../lib/types";
import { Alert, Badge, Button, cx, Dialog, Field, Segmented, Toggle, useToast } from "../../components/ui";

const FALLBACK_FORMATS: Capabilities["export_formats"] = [
  { format: "pdf", label: "PDF sheet + report", status: "stable", pages: ["A4", "A3", "A2"] },
  { format: "svg", label: "SVG drawing", status: "stable" },
  { format: "dxf", label: "DXF (CAD)", status: "beta" },
  { format: "json", label: "Canonical plan JSON", status: "stable" },
];

export function ExportDialog({ open, onClose, planId, version, floors }: {
  open: boolean; onClose: () => void; planId: string; version: number; floors: FloorPlan[];
}) {
  const toast = useToast();
  const [formats, setFormats] = useState(FALLBACK_FORMATS);
  const [fmt, setFmt] = useState("pdf");
  const [scope, setScope] = useState<string>("all");
  const [page, setPage] = useState("A3");
  const [opts, setOpts] = useState({ dimensions: true, labels: true, north_arrow: true, setbacks: true, report: true });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    api.capabilities().then((c) => setFormats(c.export_formats)).catch(() => undefined);
  }, [open]);

  const current = formats.find((f) => f.format === fmt);
  const go = async () => {
    setBusy(true);
    setErr(null);
    try {
      const params: Record<string, string | number | boolean> = { version, ...opts };
      if (scope !== "all") params.levels = scope;
      if (fmt === "pdf") params.page = page;
      const name = await downloadExport(api.exportUrl(planId, fmt, params));
      toast({ tone: "ok", text: `Downloaded ${name}` });
      onClose();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} title="Export plan" width="max-w-xl"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button icon={<Download className="h-4 w-4" />} loading={busy} onClick={go}>Download v{version}</Button></>}>
      <div className="space-y-5">
        <p className="text-sm text-muted">Exports the exact version shown (v{version}) from the canonical plan model.</p>
        <Field label="Format">
          <div className="grid gap-2 sm:grid-cols-2">
            {formats.map((f) => (
              <button key={f.format} type="button" onClick={() => setFmt(f.format)} aria-pressed={fmt === f.format}
                className={cx("rounded-lg border p-3 text-left text-sm", fmt === f.format ? "border-accent bg-accent-soft" : "border-line hover:border-[#cfccc4]")}>
                <span className="flex items-center justify-between font-medium">{f.label} {f.status === "beta" && <Badge tone="warn">beta</Badge>}</span>
                <span className="text-xs uppercase text-muted">.{f.format}</span>
              </button>
            ))}
          </div>
          {current?.note && <p className="mt-2 text-xs text-warn">{current.note}</p>}
        </Field>
        {fmt !== "json" && (
          <Field label="Floors">
            <Segmented ariaLabel="Floors" value={scope} onChange={setScope}
              options={[{ value: "all", label: "All floors" }, ...floors.map((f) => ({ value: String(f.level), label: f.name }))]} />
          </Field>
        )}
        {fmt === "pdf" && (
          <Field label="Page size" hint="A standard scale (e.g. 1:100) is chosen to fit the page.">
            <Segmented ariaLabel="Page size" value={page} onChange={setPage}
              options={(current?.pages ?? ["A4", "A3", "A2"]).map((p) => ({ value: p, label: p }))} />
          </Field>
        )}
        {fmt !== "json" && (
          <div className="space-y-3 rounded-lg border border-line p-4">
            <Toggle label="Dimensions" checked={opts.dimensions} onChange={(v) => setOpts({ ...opts, dimensions: v })} />
            <Toggle label="Room labels" checked={opts.labels} onChange={(v) => setOpts({ ...opts, labels: v })} />
            <Toggle label="Compass (N/E/S/W)" checked={opts.north_arrow} onChange={(v) => setOpts({ ...opts, north_arrow: v })} />
            <Toggle label="Setback lines" checked={opts.setbacks} onChange={(v) => setOpts({ ...opts, setbacks: v })} />
            {fmt === "pdf" && <Toggle label="Validation & Vastu report pages" checked={opts.report} onChange={(v) => setOpts({ ...opts, report: v })} />}
          </div>
        )}
        {err && <Alert tone="bad" title="Export failed">{err}</Alert>}
      </div>
    </Dialog>
  );
}
