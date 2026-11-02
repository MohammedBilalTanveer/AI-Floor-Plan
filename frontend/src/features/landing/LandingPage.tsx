import {
  ArrowRight, Box, Building2, FileDown, Footprints, Layers, ListChecks, MessageSquareText, Ruler, ShieldCheck,
  Sofa, SquareStack, TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import demo from "../../fixtures/demo.json";
import { PlanThumb } from "../../components/floor-plan/PlanViewer";
import { Footer } from "../../components/layout/AppShell";
import { Badge, buttonCls } from "../../components/ui";

/** Screenshots and the tour video, captured from the running app (public/showcase). */
const SHOT = (name: string) => `/showcase/${name}.webp`;

const STEPS = [
  { n: "01", title: "Describe", Icon: MessageSquareText, text: "Type your brief in plain words, or fill a one-page form: plot, facing, floors, rooms, parking, basement and Vastu." },
  { n: "02", title: "Compare", Icon: SquareStack, text: "Get several valid layouts, each checked for sizes, doors, stairs and reachability, with a score you can read." },
  { n: "03", title: "Explore in 3D", Icon: Box, text: "Orbit the house, cut it open floor by floor, or walk through it room by room and up the stairs." },
  { n: "04", title: "Export", Icon: FileDown, text: "Download the exact version on screen: a scaled PDF sheet with its report, SVG, layered DXF for CAD, or a 3D model." },
];

const SHOWCASE: { eyebrow: string; title: string; text: string; points: string[]; img: string; alt: string; extra?: string; video?: string }[] = [
  {
    eyebrow: "Plain-language brief",
    title: "Write it the way you would say it",
    text: "Describe the plot and the rooms you need. The brief is read into a structured form you can check and change; nothing critical is guessed, and every assumption is shown.",
    points: ["Plot size, road side and setbacks", "Rooms per floor, attached baths, pooja, lounge", "Parking, lift, basement and Vastu in the same sentence"],
    img: "01-describe", alt: "The plan form filled from a plain-language description of a two-floor house",
  },
  {
    eyebrow: "Options, honestly compared",
    title: "Several valid plans, each with its trade-offs",
    text: "Hundreds of arrangements are sized by a constraint solver; only plans that pass every hard check are shown. Each card says where it is strong and what it gives up.",
    points: ["Clearly different layouts, not near-copies", "A short connector, a corridor or no passage at all, compared on the whole house", "Better layouts that break Vastu shown apart, never mixed in"],
    img: "03-results", alt: "The results page with several floor plan options and their scores",
  },
  {
    eyebrow: "Vastu, stated openly",
    title: "Exactly which placements are met, partly met or not",
    text: "Zones are measured over the house itself, from true north, by how much of each room lies in them. The main door is graded by its entrance segment (pada), and every miss is listed in words.",
    points: ["Flexible, Balanced or Strict mode", "Why a room missed its zone, and which rooms compete for a corner", "The Brahmasthan measured, not guessed"],
    img: "06-vastu", alt: "The Vastu tab listing each placement as met, partly met or not met",
  },
  {
    eyebrow: "Every decision explained",
    title: "Why this layout, in numbers",
    text: "Each option carries a short trace built from its own measurements: where the door is and why, how far the stairs are, what each passage serves, and whether a layout with less passage was tried.",
    points: ["Entrance to stairs: doorways and walking distance", "Each passage: size, purpose and the rooms it serves", "Where the area goes: rooms, circulation, stairs and lift"],
    img: "07-why", alt: "The score panel with the 'Why this layout' explanation",
  },
  {
    eyebrow: "3D, from the same plan",
    title: "Walk through your home before it is built",
    text: "The 3D model is built from the same plan as the drawings: walls, doors, windows, stairs, furniture and the street around it. Orbit outside, cut it open, or walk in at eye level.",
    points: ["Exterior, top, interior and cutaway views", "First-person walkthrough: take the stairs or the lift", "Day light by the hour, photos and a GLB model to download"],
    img: "08-3d-exterior-full", alt: "3D tour of a generated house: around the outside, cut open floor by floor, and inside its rooms",
    video: "tour3d",
  },
];

const FEATURES = [
  { Icon: Building2, title: "Many kinds of homes", text: "Independent houses up to G+5, duplex and triplex, stilt houses, twin homes, a flat on each floor, and apartment concepts." },
  { Icon: Layers, title: "Real plots", text: "Setbacks, corner plots with two roads, L-shaped and trapezoid plots, and a lift or a basement where you want one." },
  { Icon: Footprints, title: "Stairs that work", text: "Riser and tread checked, the same stair position on every floor, and every doorway opening onto the landing at the stair's foot." },
  { Icon: Sofa, title: "Furniture that fits", text: "Bed, sofa, dining table, kitchen counter, desk and bathroom fixtures are fitted clear of door swings before a plan is shown." },
  { Icon: ShieldCheck, title: "Hard checks first", text: "Sizes, overlaps, doors, windows, reachability and stair alignment are verified independently of the solver." },
  { Icon: Ruler, title: "Real dimensions", text: "A millimetre model sized by a constraint solver; every label and dimension line is computed from the geometry." },
  { Icon: ListChecks, title: "When it cannot fit", text: "No plan is forced: you get the reason in plain words and tested one-click changes that do work." },
  { Icon: FileDown, title: "One model, every format", text: "Viewer, 3D, SVG, PDF and DXF all come from the same plan version, so exports match what you reviewed." },
];

function Shot({ name, alt, className }: { name: string; alt: string; className?: string }) {
  return (
    <img src={SHOT(name)} alt={alt} loading="lazy" decoding="async" width={1600} height={1000}
      className={`h-auto w-full rounded-lg border border-line bg-surface shadow-sm ${className ?? ""}`} />
  );
}

function BrowserFrame({ children, caption }: { children: ReactNode; caption: string }) {
  return (
    <figure className="card overflow-hidden p-0">
      <div className="flex items-center gap-1.5 border-b border-line bg-sunken/70 px-3 py-2" aria-hidden>
        <span className="h-2.5 w-2.5 rounded-full bg-[#E5484D]/70" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#F5A524]/70" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#30A46C]/70" />
        <span className="ml-3 truncate text-[11px] text-muted">planwright · {caption}</span>
      </div>
      {children}
    </figure>
  );
}

export function LandingPage() {
  return (
    <div>
      {/* hero */}
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,rgb(228_226_220/.55)_1px,transparent_1px),linear-gradient(to_bottom,rgb(228_226_220/.55)_1px,transparent_1px)] bg-[size:28px_28px] [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_75%)]" />
        {/* one screen on a desktop: the hero fills the window below the header, never more */}
        <div className="relative mx-auto grid max-w-7xl items-center gap-10 px-4 pb-12 pt-10 sm:px-6 lg:min-h-[calc(100svh-4.5rem)] lg:grid-cols-[1.05fr_1fr] lg:py-8">
          <div>
            <p className="eyebrow">Concept floor plans for Indian homes</p>
            <h1 className="mt-4 font-display text-4xl leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-[clamp(2.4rem,4.6vh,3.2rem)]">
              Describe your home. Get plans you can walk through.
            </h1>
            <p className="mt-5 max-w-xl text-[17px] leading-relaxed text-muted">
              Planwright turns your plot and room list into dimensioned floor plans for every floor, checks them, explains
              them, shows Vastu openly, and builds them in 3D — ready to discuss with your architect.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/new" className={buttonCls("primary", "lg")}>Create a plan <ArrowRight className="h-4 w-4" /></Link>
              <a href="#how" className={buttonCls("secondary", "lg")}>See how it works</a>
            </div>
            <ul className="mt-7 flex flex-wrap gap-x-5 gap-y-2 text-[13px] text-muted">
              {["2D plans for every floor", "3D walkthrough", "Vastu met / partly / not met", "PDF · DXF · SVG · GLB"].map((t) => (
                <li key={t} className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden />{t}</li>
              ))}
            </ul>
          </div>
          <figure className="card relative overflow-hidden p-3 sm:p-4">
            <div className="flex items-center justify-between px-1 pb-2">
              <div>
                <p className="text-[13px] font-semibold">Ground floor · 30 × 40 ft · east-facing</p>
                <p className="text-xs text-muted">Generated by the deterministic engine</p>
              </div>
              <Badge tone="accent">Demo plan</Badge>
            </div>
            <div className="mx-auto aspect-[1.18] max-h-[58svh] max-w-full rounded-lg border border-line bg-[#FCFBF8] p-2">
              <PlanThumb svg={demo.hero_svg} className="h-full w-full" />
            </div>
            <figcaption className="px-1 pt-2 text-[11px] text-muted">{demo.note}</figcaption>
          </figure>
        </div>
      </section>

      {/* how it works */}
      <section id="how" className="border-y border-line bg-surface">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-20">
          <p className="eyebrow">How it works</p>
          <h2 className="mt-3 max-w-2xl font-display text-3xl tracking-tight">Describe → Compare → Explore in 3D → Export</h2>
          <ol className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map(({ n, title, Icon, text }) => (
              <li key={n} className="relative rounded-xl border border-line bg-canvas p-5">
                <div className="flex items-center justify-between">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent-soft text-accent"><Icon className="h-[18px] w-[18px]" /></span>
                  <span className="font-display text-sm text-muted">{n}</span>
                </div>
                <h3 className="mt-4 font-semibold">{title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* showcase */}
      <section id="features" className="border-t border-line">
        {SHOWCASE.map((s, i) => (
          <div key={s.title} className={i % 2 ? "bg-surface" : ""}>
            <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-16 sm:px-6 lg:grid-cols-2 lg:py-20">
              <div className={i % 2 ? "lg:order-2" : ""}>
                <p className="eyebrow">{s.eyebrow}</p>
                <h2 className="mt-3 font-display text-3xl tracking-tight">{s.title}</h2>
                <p className="mt-3 text-[15px] leading-relaxed text-muted">{s.text}</p>
                <ul className="mt-5 space-y-2 text-sm">
                  {s.points.map((p) => (
                    <li key={p} className="flex gap-2.5">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden />
                      <span>{p}</span>
                    </li>
                  ))}
                </ul>
              </div>
              {s.video ? (
                <BrowserFrame caption="3D view · full screen">
                  <video className="block h-auto w-full bg-[#DDE3E6]" src={`/showcase/${s.video}.webm`} poster={SHOT(s.img)}
                    autoPlay muted loop playsInline preload="metadata" aria-label={s.alt} />
                </BrowserFrame>
              ) : <div className="relative">
                <Shot name={s.img} alt={s.alt} />
                {s.extra && (
                  <Shot name={s.extra} alt="" className="absolute -bottom-6 right-4 hidden w-[46%] shadow-lg ring-4 ring-canvas sm:block" />
                )}
              </div>}
            </div>
          </div>
        ))}
      </section>

      {/* everything else */}
      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-20">
        <p className="eyebrow">What else it handles</p>
        <h2 className="mt-3 max-w-2xl font-display text-3xl tracking-tight">Built for real plots and real families</h2>
        <div className="mt-10 grid gap-x-10 gap-y-9 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map(({ Icon, title, text }) => (
            <div key={title} className="flex gap-4">
              <Icon className="mt-0.5 h-5 w-5 shrink-0 text-accent" aria-hidden />
              <div>
                <h3 className="font-semibold">{title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted">{text}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* limits */}
      <section id="limits" className="mx-auto max-w-7xl px-4 pb-20 sm:px-6">
        <div className="grid gap-8 rounded-2xl border border-line bg-surface p-6 sm:p-10 lg:grid-cols-[1fr_1.2fr]">
          <div>
            <p className="eyebrow">Honest limits</p>
            <h2 className="mt-3 font-display text-3xl tracking-tight">A concept plan, not a permit set</h2>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              Planwright helps you explore layouts quickly and talk to professionals with clearer requirements. It does not
              replace them.
            </p>
          </div>
          <ul className="grid gap-3 text-sm sm:grid-cols-2">
            {[
              "Plot sides aligned to north, south, east and west",
              "Rectangular rooms; basement cars come down a car lift (no ramp drawn)",
              "No structural design, MEP or fire engineering",
              "Local bye-laws and setbacks are not verified for you",
              "Vastu is a user-selected preference; interpretations vary",
              "Room sizes and furniture checks are design defaults, not regulations",
            ].map((t) => (
              <li key={t} className="flex gap-2.5 rounded-lg bg-sunken/70 px-3.5 py-3">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden />
                <span>{t}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="mt-12 flex flex-col items-center gap-4 text-center">
          <h2 className="font-display text-2xl">Ready to see your home?</h2>
          <div className="flex flex-wrap justify-center gap-3">
            <Link to="/new" className={buttonCls("primary", "lg")}>Start with your plot <ArrowRight className="h-4 w-4" /></Link>
            <Link to="/demo" className={buttonCls("secondary", "lg")}>Open the demo plan</Link>
          </div>
          <p className="flex items-center gap-2 text-xs text-muted">
            <TriangleAlert className="h-3.5 w-3.5 text-warn" aria-hidden />
            Concept designs only — always reviewed by a qualified architect or engineer before construction.
          </p>
        </div>
      </section>
      <Footer />
    </div>
  );
}
