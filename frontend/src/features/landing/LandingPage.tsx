import {
  ArrowRight, Building2, Check, Compass, FileDown, Footprints, History, Layers, ListChecks, Lock, Ruler, ShieldCheck,
  Smartphone, Sofa, TriangleAlert,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Footer } from "../../components/layout/AppShell";
import { Badge, buttonCls } from "../../components/ui";

/** Screenshots and the tour video, captured from the running app (public/showcase). */
const SHOT = (name: string) => `/showcase/${name}.webp`;

/** The hero's plan: one of the app's own SVG exports (30 × 40 ft, road to the north), turned so the road is on the
 *  right and the sheet's margins trimmed; north still points to the road on its compass. */
const HERO_PLAN = "/showcase/hero-plan.svg";

const HIGHLIGHTS = ["Every floor dimensioned and checked", "Vastu graded room by room", "Walk through and furnish it in 3D"];

const NUMBERS = [
  { value: "G+5", label: "houses, and apartment buildings up to G+39" },
  { value: "6", label: "ways to see it in 3D, from a top view to a walking character" },
  { value: "13", label: "design themes and 106 finishes for walls, floors and more" },
  { value: "6", label: "export formats: PDF, SVG, DXF, JSON, GLB and a photo" },
];

const STEPS = [
  { n: "01", title: "Describe", text: "Type your brief in plain words, or fill a one-page form: plot, facing, floors, rooms, parking, basement and Vastu." },
  { n: "02", title: "Compare", text: "Get several valid layouts, each checked for sizes, doors, stairs and reachability, with a score you can read." },
  { n: "03", title: "Refine", text: "Rename or swap rooms and move a wall; every edit is checked again and saved as a new version you can go back to." },
  { n: "04", title: "Design in 3D", text: "Walk through the house, then choose a theme, change any finish and move the furniture, room by room." },
  { n: "05", title: "Export", text: "Download the exact version on screen: a scaled PDF sheet with its report, SVG, layered DXF for CAD, or a 3D model." },
];

const SHOWCASE: { eyebrow: string; title: string; text: string; points: string[]; img: string; alt: string; video?: string }[] = [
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
  {
    eyebrow: "3D design workspace",
    title: "Give the house a look, then make it yours",
    text: "Pick one of 13 coordinated themes for the whole house, then change any finish: paint, tiles, marble, granite, wood, stone, metal, glass or fabric. Apply it to the building, one floor, one room or a single object.",
    points: ["Preview a theme or finish before you apply it; nothing changes until you do", "Interior: walls, floors, ceilings, kitchen, bathrooms, pooja room and stairs", "Exterior: facade, roof, site, doors and windows"],
    img: "09-3d-themes", alt: "The 3D workspace with the Themes tab open beside the house seen from outside",
  },
  {
    eyebrow: "Click anything to change it",
    title: "Select a wall, a door or a sofa and edit it in place",
    text: "Cut the house open and click any wall, floor, door, window, stair or piece of furniture, or find it in the room list. Its finishes, size and position are right there.",
    points: ["Move, turn, swap, remove or add furniture, checked against the room", "Drag a room, an inside wall, a door or a window; the change is re-checked before it is kept", "Undo and redo, and your design saves itself beside the plan"],
    img: "10-3d-edit", alt: "The house cut open with the living-room sofa selected and its fabric choices in the side panel",
  },
  {
    eyebrow: "Realistic, inside and out",
    title: "See the rooms as they could look",
    text: "Switch to the Realistic presentation for polished floors, soft shadows and each room's own light, step inside any room, or take a path-traced photo of the view you like.",
    points: ["Interior, cutaway, top view, street view and a walkthrough at eye level", "Character mode: a person walks the house, its stairs and its lift", "Day light by the hour, with the lights coming on in the evening"],
    img: "11-3d-interior", alt: "Inside the living room in the Realistic presentation, with the Interior finishes panel open",
  },
];

const FEATURES = [
  { Icon: Building2, title: "Many kinds of homes", text: "Independent houses up to G+5, duplex and triplex, stilt houses, twin homes (alike or each with its own rooms), a flat on each floor, and apartment buildings up to G+39." },
  { Icon: Layers, title: "Real plots", text: "Setbacks, corner plots with two roads, L-shaped and trapezoid plots, narrow plots, and a lift or a basement for storage or parking." },
  { Icon: Footprints, title: "Stairs that work", text: "Riser and tread checked, the same stair position on every floor, and every doorway opening onto the landing at the stair's foot." },
  { Icon: Sofa, title: "Furniture that fits", text: "Bed, sofa, dining table, kitchen counter, desk and bathroom fixtures are fitted clear of door swings before a plan is shown." },
  { Icon: ShieldCheck, title: "Hard checks first", text: "Sizes, overlaps, doors, windows, reachability and stair alignment are verified independently of the solver." },
  { Icon: Ruler, title: "Real dimensions", text: "A millimetre model sized by a constraint solver; every label and dimension line is computed from the geometry." },
  { Icon: Compass, title: "AI-guided Vastu placement", text: "Ask for a Vastu zone strategy, review it, and compare the plan it gives with normal generation, credited only when it is really better." },
  { Icon: ListChecks, title: "When it cannot fit", text: "No plan is forced: you get the reason in plain words and tested one-click changes that do work." },
  { Icon: History, title: "Edits you can undo", text: "Rename or swap rooms and move a shared wall in 3-inch steps; each edit is validated and kept as a version." },
  { Icon: FileDown, title: "One model, every format", text: "Viewer, 3D, SVG, PDF (A4 to A2, to scale) and layered DXF all come from the same plan version, so exports match what you reviewed." },
  { Icon: Lock, title: "Saved to your account", text: "Projects, plan versions and 3D designs stay private to you; pick up where you left off on any device." },
  { Icon: Smartphone, title: "Works on a phone", text: "The plan, the 3D view and the design panel fit a phone screen, with a touch joystick for the walkthrough." },
];

function Shot({ name, alt }: { name: string; alt: string }) {
  return (
    <img src={SHOT(name)} alt={alt} loading="lazy" decoding="async" width={1600} height={1000}
      className="h-auto w-full rounded-xl border border-line bg-surface shadow-card" />
  );
}

function Bullet() {
  return <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-muted/60" aria-hidden />;
}

function BrowserFrame({ children, caption }: { children: ReactNode; caption: string }) {
  return (
    <figure className="card overflow-hidden p-0">
      <figcaption className="truncate border-b border-line bg-sunken/60 px-4 py-2 text-xs text-muted">{caption}</figcaption>
      {children}
    </figure>
  );
}

export function LandingPage() {
  return (
    <div>
      {/* hero */}
      <section>
        {/* one screen on a desktop: the hero fills the window below the header, never more */}
        <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 pb-12 pt-10 sm:px-6 lg:min-h-[calc(100svh-4rem)] lg:grid-cols-[1.05fr_1fr] lg:gap-16 lg:py-8">
          <div>
            <p className="eyebrow">Concept floor plans for Indian homes</p>
            <h1 className="mt-4 font-display text-4xl leading-[1.08] tracking-tight text-ink sm:text-5xl lg:text-[clamp(2.4rem,4.6vh,3.2rem)]">
              Describe your home. Get plans you can walk through.
            </h1>
            <p className="mt-5 max-w-xl text-lead text-muted">
              Planwright turns your plot and room list into dimensioned floor plans for every floor, checks them, explains
              them, shows Vastu openly and builds them in 3D for you to walk through and furnish, ready to discuss with
              your architect.
            </p>
            <ul className="mt-6 flex flex-wrap gap-x-5 gap-y-2 text-sm text-ink">
              {HIGHLIGHTS.map((t) => (
                <li key={t} className="flex items-center gap-2">
                  <Check className="h-4 w-4 shrink-0 text-accent" aria-hidden />{t}
                </li>
              ))}
            </ul>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/new" className={buttonCls("primary", "lg")}>Create a plan <ArrowRight className="h-4 w-4" /></Link>
              <Link to="/demo" className={buttonCls("secondary", "lg")}>Open the demo plan</Link>
            </div>
            <a href="#how" className="mt-4 inline-block text-sm text-muted underline-offset-4 hover:text-ink hover:underline">
              See how it works
            </a>
          </div>
          <figure className="card relative overflow-hidden p-3 sm:p-4">
            <div className="flex items-center justify-between gap-3 px-1 pb-2">
              <div className="min-w-0">
                <p className="text-label font-medium text-ink">Ground floor · 30 × 40 ft · north-facing 2BHK</p>
                <p className="text-xs text-muted">A plan exported from Planwright, road on the right</p>
              </div>
              <Badge>Generated plan</Badge>
            </div>
            <div className="mx-auto aspect-[1.376] max-h-[58svh] max-w-full overflow-hidden rounded-lg border border-line bg-white">
              <img src={HERO_PLAN} width={1376} height={1000} decoding="async" fetchPriority="high"
                alt="Ground-floor plan of a 30 by 40 ft north-facing house: living room, kitchen, master bedroom with bath, second bedroom, common bath, staircase, stair lobby and passage, with every dimension marked"
                className="h-full w-full object-contain" />
            </div>
            <figcaption className="px-1 pt-3 text-2xs text-muted">
              Concept plan from the planning engine: dimensions, doors, windows, stairs and furniture all drawn from one
              model. Not a validated design for any real site.
            </figcaption>
          </figure>
        </div>
      </section>

      {/* at a glance */}
      <section aria-label="Planwright at a glance" className="border-t border-line">
        <dl className="mx-auto grid max-w-7xl grid-cols-2 gap-x-6 gap-y-6 px-4 py-8 sm:px-6 lg:grid-cols-4">
          {NUMBERS.map(({ value, label }) => (
            <div key={label} className="flex flex-col-reverse justify-end gap-1">
              <dt className="text-sm leading-snug text-muted">{label}</dt>
              <dd className="font-display text-3xl tracking-tight text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      {/* how it works */}
      <section id="how" className="border-y border-line bg-surface">
        <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-20">
          <p className="eyebrow">How it works</p>
          <h2 className="mt-3 max-w-3xl font-display text-3xl tracking-tight">Describe → Compare → Refine → Design in 3D → Export</h2>
          <ol className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-5">
            {STEPS.map(({ n, title, text }) => (
              <li key={n} className="border-t border-line pt-5">
                <span className="text-xs tabular-nums text-muted">{n}</span>
                <h3 className="mt-2 font-medium">{title}</h3>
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
                <p className="mt-3 max-w-xl text-md text-muted">{s.text}</p>
                <ul className="mt-5 space-y-2 text-sm">
                  {s.points.map((p) => (
                    <li key={p} className="flex gap-3">
                      <Bullet />
                      <span>{p}</span>
                    </li>
                  ))}
                </ul>
              </div>
              {s.video ? (
                <BrowserFrame caption="3D view, full screen">
                  <video className="block h-auto w-full bg-sunken" src={`/showcase/${s.video}.webm`} poster={SHOT(s.img)}
                    autoPlay muted loop playsInline preload="metadata" aria-label={s.alt} />
                </BrowserFrame>
              ) : <Shot name={s.img} alt={s.alt} />}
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
              <Icon className="mt-0.5 h-[18px] w-[18px] shrink-0 text-muted" strokeWidth={1.5} aria-hidden />
              <div>
                <h3 className="font-medium">{title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted">{text}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* limits */}
      <section id="limits" className="mx-auto max-w-7xl px-4 pb-20 sm:px-6">
        <div className="grid gap-8 rounded-2xl border border-line bg-surface p-6 sm:p-10 lg:grid-cols-[1fr_1.2fr] lg:gap-12">
          <div>
            <p className="eyebrow">Honest limits</p>
            <h2 className="mt-3 font-display text-3xl tracking-tight">A concept plan, not a permit set</h2>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              Planwright helps you explore layouts quickly and talk to professionals with clearer requirements. It does not
              replace them.
            </p>
          </div>
          <ul className="grid gap-x-8 text-sm sm:grid-cols-2">
            {[
              "Plot sides aligned to north, south, east and west",
              "Rectangular rooms; basement cars come down a car lift (no ramp drawn)",
              "No structural design, MEP or fire engineering",
              "Local bye-laws and setbacks are not verified for you",
              "Vastu is a user-selected preference; interpretations vary",
              "Room sizes and furniture checks are design defaults, not regulations",
            ].map((t) => (
              <li key={t} className="flex gap-3 border-t border-line py-3">
                <Bullet />
                <span>{t}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="mt-12 flex flex-col items-center gap-4 text-center">
          <h2 className="font-display text-2xl">Try it on your own plot</h2>
          <div className="flex flex-wrap justify-center gap-3">
            <Link to="/new" className={buttonCls("primary", "lg")}>Start with your plot <ArrowRight className="h-4 w-4" /></Link>
            <Link to="/demo" className={buttonCls("secondary", "lg")}>Open the demo plan</Link>
          </div>
          <p className="flex items-center gap-2 text-xs text-muted">
            <TriangleAlert className="h-3.5 w-3.5 text-warn" aria-hidden />
            Concept designs only. Have a qualified architect or engineer review any plan before construction.
          </p>
        </div>
      </section>
      <Footer />
    </div>
  );
}
