// Plain-language help for every step and setting of the plan wizard, shown in the side panel opened by the
// "i" buttons. Numbers match the planning engine's defaults (backend/app/domain/catalog.py).
import type { HelpBlock, HelpTopic } from "../../components/help/Help";

const t = (topic: HelpTopic) => topic;
const p = (text: string): HelpBlock => ({ kind: "p", text });
const list = (items: string[]): HelpBlock => ({ kind: "list", items });
const table = (head: string[], rows: string[][]): HelpBlock => ({ kind: "table", head, rows });
const example = (text: string): HelpBlock => ({ kind: "example", text });
const tip = (text: string): HelpBlock => ({ kind: "tip", text });

export const HELP_GROUPS: { title: string; topics: string[] }[] = [
  { title: "Getting started", topics: ["overview", "describe"] },
  { title: "1 · Plot", topics: ["step-plot", "units", "plot-size", "facing", "road-sides", "stated-area", "setbacks", "plot-shape", "project-name"] },
  { title: "2 · Building", topics: ["step-building", "floors", "parking", "parking-if-fits", "building-type"] },
  { title: "3 · Rooms", topics: ["step-rooms", "room-types", "presets", "room-count", "attached-bath", "master", "optional-room", "target-area", "priority"] },
  { title: "4 · Preferences", topics: ["step-preferences", "vastu", "vastu-strength", "ventilation", "circulation", "privacy"] },
  { title: "5 · Review", topics: ["step-review", "labels", "after-generate"] },
];

export const HELP_TOPICS: Record<string, HelpTopic> = {
  // ------------------------------------------------------------------ getting started
  overview: t({
    id: "overview", group: "Getting started", title: "How this form works",
    summary: "Five short steps describe your plot and the home you want. Then the planner draws several floor plans for you.",
    why: "A floor plan depends on a few key facts — plot size, which side the road is on, how many floors and which rooms. Asking for them step by step makes sure nothing important is missed or guessed.",
    blocks: [
      list([
        "**Plot** — the land: size, units and where the road is.",
        "**Building** — how many floors and whether you want car parking.",
        "**Rooms** — which rooms you want on each floor.",
        "**Preferences** — optional wishes such as Vastu, daylight and privacy.",
        "**Review** — the server checks everything before anything is drawn.",
      ]),
      p("The planner never makes up missing measurements. If something essential is missing, it asks you instead."),
      tip("Your answers are saved in this browser as you go, so you can leave and come back."),
    ],
    related: ["describe", "step-plot"],
  }),
  describe: t({
    id: "describe", group: "Getting started", title: "Describe it in your own words",
    summary: "Type your requirements as a sentence and the form fills itself in.",
    why: "Many people already know what they want in one line (“30×40 east-facing 2BHK with parking”). This saves typing — but you still check every value before generating.",
    blocks: [
      p("An AI reads your sentence and fills the matching fields. It only **reads**; it never draws the plan and never invents numbers you didn't write."),
      list([
        "Values it filled are marked **from your description**.",
        "Fields the AI missed but the offline parser found are marked **filled by offline parser — check**.",
        "If the sentence disagrees with what you already typed, you choose which one to keep.",
      ]),
      example("“30x40 ft east facing G+1, 3BHK, parking if possible, Vastu”"),
    ],
    related: ["labels", "overview"],
  }),

  // ------------------------------------------------------------------ plot
  "step-plot": t({
    id: "step-plot", group: "1 · Plot", title: "Step 1 — Your plot",
    summary: "Tell us the size of the land and which side the road is on.",
    why: "Everything is built inside your plot. Its size limits how big rooms can be, and the road side decides where the main door, living room and parking go.",
    blocks: [
      list(["Choose **feet** or **metres**.", "Enter the **frontage** (along the road) and the **depth** (away from the road).", "Pick the **road side** (plot facing).", "Add **setbacks** if you know them."]),
      tip("Not sure about something optional? Skip it — the review step tells you what was assumed."),
    ],
    related: ["units", "plot-size", "facing", "setbacks"],
  }),
  units: t({
    id: "units", group: "1 · Plot", title: "Feet or metres?",
    summary: "Pick the unit your plot documents use. Every number you enter on this form uses the same unit.",
    why: "The same number means very different sizes: 30 feet is about 9 metres, but 30 metres is almost 100 feet. Choosing the unit first stops a plot from accidentally becoming ten times bigger in area.",
    blocks: [
      table(["", "Feet (ft)", "Metres (m)"], [
        ["1 unit equals", "0.3048 m (about 30 cm)", "3.281 ft (about 3 ft 3 in)"],
        ["Area", "1 ft² = 0.093 m²", "1 m² = 10.76 ft²"],
        ["Common plots", "30 × 40 ft = 1,200 ft²", "9 × 12 m = 108 m²"],
        ["Drawing accuracy", "to the nearest inch", "to the nearest 5 cm"],
        ["Typical use", "Most Indian site plans and layouts", "Engineering drawings, many other countries"],
      ]),
      example("A 30 × 40 ft plot is 1,200 ft², which is about 111.5 m² (roughly 9.1 × 12.2 m)."),
      p("Inside, the planner works in millimetres, so both choices give equally exact plans. Drawings and exports show sizes in the unit you picked."),
      tip("Documents in square yards (gaj), cents or guntas? Convert to feet first: 1 sq yard = 9 ft², 1 cent = 435.6 ft², 1 gunta = 1,089 ft²."),
    ],
    related: ["plot-size", "stated-area", "target-area"],
  }),
  "plot-size": t({
    id: "plot-size", group: "1 · Plot", title: "Frontage and depth",
    summary: "Frontage is the side that touches the road. Depth is how far the plot goes back from the road.",
    why: "The planner arranges a house from the road inwards — entrance, living and parking at the front, bedrooms further back. It needs to know which side is which, not just the two numbers.",
    blocks: [
      example("In a “30 × 40” plot, 30 is usually the frontage (along the road) and 40 the depth."),
      list([
        "Measure the frontage along the road edge.",
        "Measure the depth straight back from the road to the rear boundary.",
        "The plot area is calculated for you below the fields.",
      ]),
      tip("Narrow plots (20 ft frontage or less) fit fewer rooms per floor — consider adding a floor instead."),
    ],
    related: ["units", "facing", "setbacks"],
  }),
  facing: t({
    id: "facing", group: "1 · Plot", title: "Road side / plot facing",
    summary: "The side of the plot where the road is. An “east-facing” plot has its road on the east.",
    why: "The main door, the living room and the parking are placed on the road side, and windows, Vastu zones and the north arrow on the drawing all depend on this direction.",
    blocks: [
      list([
        "Stand on the road looking at your plot — the direction behind you is the facing.",
        "Compass directions are taken as true north/east/south/west.",
        "If the road is on two sides (corner plot), choose the side for the main entrance here.",
      ]),
      tip("Unsure? Check your sale deed or approved layout — it usually states the facing."),
    ],
    related: ["road-sides", "vastu", "plot-size"],
  }),
  "road-sides": t({
    id: "road-sides", group: "1 · Plot", title: "Other road sides (corner plots)",
    summary: "Tick any extra sides that also touch a road.",
    why: "Corner plots are recorded so the plan's report is accurate. Right now the entrance and parking are still planned on the main facing side.",
    blocks: [p("Leave this empty if the road is only on one side — that's the usual case.")],
    related: ["facing"],
  }),
  "stated-area": t({
    id: "stated-area", group: "1 · Plot", title: "Stated plot area",
    summary: "The area written on your documents, if you have it.",
    why: "It's a safety check. If the area on paper doesn't match frontage × depth, one of the numbers is probably a typo — the review step will point it out before anything is drawn.",
    blocks: [
      example("You enter 30 × 40 ft (= 1,200 ft²) but the deed says 1,500 ft². The planner asks you which is right instead of guessing."),
      p("Optional — leave it empty if you don't have it."),
    ],
    related: ["plot-size", "units"],
  }),
  setbacks: t({
    id: "setbacks", group: "1 · Plot", title: "Setbacks",
    summary: "The open space you must leave between your building and each boundary, as required by local building rules.",
    why: "Local authorities (municipality, development authority) require open margins for light, air, fire access and privacy. The house can only be built inside what remains, so setbacks shrink the buildable area.",
    blocks: [
      list([
        "**Front** — from the road boundary (usually the largest).",
        "**Rear** — from the back boundary.",
        "**Left / right** — as seen standing on the road, facing the plot.",
      ]),
      example("A 30 × 40 ft plot with 5 ft front and 3 ft on the other sides leaves a 24 × 32 ft area to build on."),
      p("Don't know them yet? Leave the switch off. The whole plot is then used as a **provisional footprint**, clearly flagged, and you confirm that in the review step."),
      tip("Setbacks vary by city and plot size. Ask your architect or check the local building bye-laws before construction."),
    ],
    related: ["step-review", "plot-size"],
  }),
  "plot-shape": t({
    id: "plot-shape", group: "1 · Plot", title: "Plot shape",
    summary: "This version plans rectangular plots only.",
    why: "Rectangular plots are by far the most common and let the planner guarantee exact, gap-free layouts. Irregular plots are on the roadmap.",
    blocks: [p("If your plot is slightly irregular, use the largest rectangle that fits inside it.")],
  }),
  "project-name": t({
    id: "project-name", group: "1 · Plot", title: "Project name",
    summary: "A name to find this plan later on your projects page.",
    why: "You may try several versions of the same house. A clear name keeps them apart.",
    blocks: [p("Optional. If left empty it's named from the plot, e.g. “30×40 ft east-facing house”.")],
  }),

  // ------------------------------------------------------------------ building
  "step-building": t({
    id: "step-building", group: "2 · Building", title: "Step 2 — The building",
    summary: "Choose how many floors and whether you want a car parking space.",
    why: "More floors give more room on a small plot but need a staircase on every floor, and parking takes a large part of the ground floor. Both change what fits.",
    blocks: [list(["**Floors** — ground only, G+1 or G+2.", "**Parking** — one car space on the road side of the ground floor."])],
    related: ["floors", "parking"],
  }),
  floors: t({
    id: "floors", group: "2 · Building", title: "Number of floors",
    summary: "“G” is the ground floor. “G + 1” means ground plus one upper floor; “G + 2” adds two upper floors.",
    why: "On smaller plots, going up is how you fit more bedrooms. The planner designs every floor and makes sure the staircase lines up on all of them.",
    blocks: [
      table(["Option", "Floors", "Good for"], [
        ["Ground only", "1", "Bungalows, 1–3BHK on larger plots"],
        ["G + 1", "2", "Duplex homes, bedrooms upstairs"],
        ["G + 2", "3", "Small plots that need more rooms"],
      ]),
      p("With more than one floor, a **staircase** (two flights with a landing) is added automatically at the same spot on every floor. It needs roughly the space of a small room."),
      tip("You choose the rooms for each upper floor in the Rooms step."),
    ],
    related: ["step-rooms", "room-types"],
  }),
  parking: t({
    id: "parking", group: "2 · Building", title: "Car parking",
    summary: "Adds one covered car space on the ground floor, on the road side.",
    why: "Parking has to touch the road so a car can drive in, and it needs a fixed minimum size — so the planner has to reserve it before arranging the rooms.",
    blocks: [
      p("One car needs about **2.7 × 5.0 m (9 × 16.5 ft)**, about 13.5–15 m² (145–160 ft²) — similar to a large bedroom."),
      tip("On plots narrower than about 25 ft, parking leaves little frontage for the living room. Try “only if it fits”."),
    ],
    related: ["parking-if-fits", "floors"],
  }),
  "parking-if-fits": t({
    id: "parking-if-fits", group: "2 · Building", title: "Parking “only if it fits”",
    summary: "On: parking is dropped if the plot is too tight. Off: parking is required.",
    why: "Sometimes parking and all your rooms can't fit together. This tells the planner which matters more to you.",
    blocks: [
      list([
        "**On (recommended)** — if parking doesn't fit, you still get plans, and the report says parking was left out and why.",
        "**Off** — parking must be included; if it can't fit, you get a clear report of what to change instead of a plan.",
      ]),
    ],
    related: ["parking", "optional-room"],
  }),
  "building-type": t({
    id: "building-type", group: "2 · Building", title: "Building type",
    summary: "This version designs independent residential houses.",
    why: "House rules (room sizes, staircases, privacy) differ from shops or apartment blocks, so the planner is tuned for homes.",
    blocks: [p("Commercial buildings, apartment blocks and stilt (all-parking) ground floors aren't supported yet.")],
  }),

  // ------------------------------------------------------------------ rooms
  "step-rooms": t({
    id: "step-rooms", group: "3 · Rooms", title: "Step 3 — Rooms per floor",
    summary: "List the rooms you want on each floor. Use a quick-start preset or add rooms one by one.",
    why: "The planner arranges exactly the rooms you ask for — no more, no less — plus small connecting spaces (lobby, passage) only when they're needed to reach every room.",
    blocks: [
      list([
        "Switch floors with the tabs at the top (only shown for G+1 and G+2).",
        "Every floor needs at least one room.",
        "Tick **Attached bath** on a bedroom for an en-suite; add a separate **Bathroom** for a common one.",
        "Sizes are optional — sensible defaults are used.",
      ]),
      tip("Asking for too much on a small plot? Mark less important rooms as Optional."),
    ],
    related: ["room-types", "presets", "attached-bath", "optional-room"],
  }),
  "room-types": t({
    id: "room-types", group: "3 · Rooms", title: "Room types",
    summary: "What each room is for, and the size the planner aims for when you don't give one.",
    why: "Each room type has its own rules — how small it may be, which rooms it should open into and whether it needs a window — so the planner needs to know what each room is.",
    blocks: [
      table(["Room", "What it is", "Usual size"], [
        ["Living room", "Main sitting room near the entrance", "16 m² (172 ft²)"],
        ["Dining", "Eating area, next to the kitchen", "10 m² (108 ft²)"],
        ["Kitchen", "Cooking; placed beside dining", "8 m² (86 ft²)"],
        ["Bedroom", "Sleeping room; master is larger", "11.5 m² (124 ft²)"],
        ["Bathroom", "Common toilet + bath", "3.6 m² (39 ft²)"],
        ["Pooja", "Small prayer room", "2.5 m² (27 ft²)"],
        ["Study", "Home office / reading room", "9 m² (97 ft²)"],
        ["Utility", "Washing machine and wash area", "3 m² (32 ft²)"],
        ["Store", "Storage room", "3 m² (32 ft²)"],
        ["Family lounge", "Upstairs sitting area", "12 m² (129 ft²)"],
      ]),
      p("Added automatically when needed: **staircase**, **lobby** and **passage** (to reach every room) and an **open terrace** for leftover space upstairs. These are labelled “inferred”."),
    ],
    related: ["target-area", "master", "presets"],
  }),
  presets: t({
    id: "presets", group: "3 · Rooms", title: "Quick-start presets",
    summary: "One click fills the floor with a common set of rooms, like 2BHK or 3BHK.",
    why: "Most homes follow a few standard patterns. Starting from one is faster than adding every room, and you can still change anything after.",
    blocks: [
      p("“BHK” means **B**edrooms, **H**all (living room) and **K**itchen — a 2BHK has 2 bedrooms, a living room and a kitchen."),
      tip("A preset replaces the rooms on the current floor only."),
    ],
    related: ["room-types", "room-count"],
  }),
  "room-count": t({
    id: "room-count", group: "3 · Rooms", title: "Room count",
    summary: "Use − and + to ask for more than one of the same room (up to 8).",
    why: "Two bedrooms with the same settings are easier as one line with a count of 2.",
    blocks: [p("If rooms of the same type need different settings (for example only one with an attached bath), add them as separate lines.")],
  }),
  "attached-bath": t({
    id: "attached-bath", group: "3 · Rooms", title: "Attached bath (en-suite)",
    summary: "Adds a private bathroom that opens only from this bedroom.",
    why: "An attached bath must sit right next to its bedroom with a door between them, so the planner keeps them together as a pair.",
    blocks: [
      p("A **common bathroom** (opened from the passage or living area) is a separate “Bathroom” room — add it in the list."),
      example("3BHK with 2 attached baths + 1 common bathroom = tick Attached bath on two bedrooms and add one Bathroom."),
    ],
    related: ["master", "room-types"],
  }),
  master: t({
    id: "master", group: "3 · Rooms", title: "Master bedroom",
    summary: "Marks the main (largest) bedroom. Only one bedroom can be the master.",
    why: "The master bedroom gets more space, and with Vastu on it prefers the south-west zone.",
    blocks: [p("It aims for about **13.5 m² (145 ft²)** and is never smaller than 10.5 m² (113 ft²). Other bedrooms can go down to 7.5 m² (81 ft²) if space is tight.")],
    related: ["attached-bath", "vastu"],
  }),
  "optional-room": t({
    id: "optional-room", group: "3 · Rooms", title: "Optional rooms",
    summary: "An optional room may be left out if it doesn't fit. Required rooms are never dropped.",
    why: "On tight plots, “nice to have” rooms (study, store, pooja) can make a plan impossible. Marking them optional means you still get plans instead of an error — and the report tells you what was left out.",
    blocks: [tip("Make essential rooms required and extras optional to get the most plans.")],
    related: ["parking-if-fits", "priority"],
  }),
  "target-area": t({
    id: "target-area", group: "3 · Rooms", title: "Target area",
    summary: "The size you would like for this room. Leave it empty to use the usual size.",
    why: "Everyone's idea of a “big” bedroom differs. A target lets the planner size rooms your way, while minimum sizes still keep every room usable.",
    blocks: [
      list([
        "It's a **target**, not a promise — rooms must also fit the plot together.",
        "Rooms are never made smaller than a safe minimum (for example a bedroom keeps at least 2.7 m / 9 ft on its short side).",
        "Entered in the unit you chose in step 1 (ft² or m²).",
      ]),
      example("Enter 150 ft² for a bedroom of about 12 × 12.5 ft."),
    ],
    related: ["room-types", "priority", "units"],
  }),
  priority: t({
    id: "priority", group: "3 · Rooms", title: "Priority",
    summary: "When space is short, high-priority rooms keep closest to their target size.",
    why: "Plots are rarely big enough for every room's ideal size. Priority tells the planner whose size to protect first.",
    blocks: [
      table(["Priority", "Effect"], [
        ["High", "Protected most — about 1.6× the weight"],
        ["Medium", "Normal"],
        ["Low", "Shrinks first (down to its minimum)"],
      ]),
    ],
    related: ["target-area", "optional-room"],
  }),

  // ------------------------------------------------------------------ preferences
  "step-preferences": t({
    id: "step-preferences", group: "4 · Preferences", title: "Step 4 — Design preferences",
    summary: "Optional wishes that decide which valid plans are shown first.",
    why: "Many different plans can all be correct. Preferences don't change the rules — they rank the correct plans so the ones you'll like most come first.",
    blocks: [p("Every plan still meets all size, access and staircase rules, whatever you choose here.")],
    related: ["vastu", "ventilation", "privacy"],
  }),
  vastu: t({
    id: "vastu", group: "4 · Preferences", title: "Vastu preferences",
    summary: "Prefers traditional Vastu directions for rooms, such as kitchen in the south-east and master bedroom in the south-west.",
    why: "Many families in India want their home to follow Vastu Shastra. The planner can take it into account — without ever breaking a safety or size rule for it.",
    blocks: [
      p("The plot is divided into a **3 × 3 grid** of directions (north-east, east, south-east, …). Rooms score higher when they sit in their preferred zone."),
      table(["Room", "Preferred zone", "Also fine"], [
        ["Main entrance", "North, east, north-east", "North-west, south-east"],
        ["Pooja", "North-east", "North, east"],
        ["Kitchen", "South-east", "North-west"],
        ["Master bedroom", "South-west", "South, west"],
        ["Other bedrooms", "South, west, north-west", "North, east"],
        ["Living room", "North, east, north-east", "North-west"],
        ["Bathrooms", "North-west, west", "South, south-east, north"],
        ["Staircase", "South, west, south-west", "South-east, north-west"],
      ]),
      tip("Vastu traditions vary. Treat the result as guidance and confirm with your own Vastu advisor."),
    ],
    related: ["vastu-strength", "facing"],
  }),
  "vastu-strength": t({
    id: "vastu-strength", group: "4 · Preferences", title: "Vastu strength",
    summary: "How much Vastu affects which plans are shown first.",
    why: "Some families treat Vastu as essential, others as a bonus. Strength lets you balance it against size and daylight.",
    blocks: [list(["**Low** — a small bonus.", "**Balanced** — weighed equally with other preferences.", "**High** — strongly favours Vastu-matching plans."])],
    related: ["vastu"],
  }),
  ventilation: t({
    id: "ventilation", group: "4 · Preferences", title: "Daylight & ventilation",
    summary: "Favours rooms with windows on outside walls — ideally on two sides for cross-ventilation.",
    why: "Rooms with windows on two walls get more light and fresh air, and stay cooler.",
    blocks: [list(["**High** — strongly prefer bright, airy rooms.", "**Low** — fine with fewer windows if it saves space."])],
  }),
  circulation: t({
    id: "circulation", group: "4 · Preferences", title: "Circulation efficiency",
    summary: "Favours plans with less corridor and shorter walks between rooms.",
    why: "Every square foot of corridor is space you pay for but can't live in. Efficient plans give more area to the rooms themselves.",
    blocks: [p("**High** prefers compact layouts; **Low** allows more passage space if other things improve.")],
  }),
  privacy: t({
    id: "privacy", group: "4 · Preferences", title: "Privacy",
    summary: "Favours bedrooms that don't open straight into the living room.",
    why: "Guests sit in the living room. Bedrooms reached through a lobby or passage stay private.",
    blocks: [p("**High** keeps bedrooms away from the living room where possible.")],
  }),

  // ------------------------------------------------------------------ review
  "step-review": t({
    id: "step-review", group: "5 · Review", title: "Step 5 — Review & generate",
    summary: "The server checks your answers before anything is drawn.",
    why: "Catching a missing or conflicting value now is much better than getting a wrong plan later.",
    blocks: [
      list([
        "**Ready to generate** — everything is complete and consistent.",
        "**A few things need your answer** — confirm an assumption (for example using the whole plot when setbacks are unknown).",
        "**Some inputs can't work** — something is impossible as entered; the message says what to change.",
      ]),
      p("Use **Edit** on any section to jump back to that step."),
    ],
    related: ["after-generate", "setbacks", "labels"],
  }),
  labels: t({
    id: "labels", group: "5 · Review", title: "What the coloured labels mean",
    summary: "Labels show where a value came from, so nothing is hidden.",
    why: "You should always know which values you typed and which were filled in for you.",
    blocks: [
      table(["Label", "Meaning"], [
        ["from your description", "Read by the AI from the sentence you typed"],
        ["filled by offline parser — check", "Found by the backup reader; please double-check"],
        ["inferred", "Added by the planner (e.g. a passage) — not asked for"],
        ["assumed / confirmed", "An assumption the planner needs your OK for"],
      ]),
    ],
    related: ["describe", "step-review"],
  }),
  "after-generate": t({
    id: "after-generate", group: "5 · Review", title: "What happens when you press Generate",
    summary: "The planner tries hundreds of room arrangements and shows the best few.",
    why: "There's no single right plan. Seeing several good options side by side helps you choose.",
    blocks: [
      list([
        "It usually takes **5–60 seconds** (bigger and multi-floor houses take longer).",
        "You get up to **6 options**, each checked for room sizes, doors, access and staircase alignment.",
        "If nothing fits, you get a clear report of what to change instead.",
      ]),
      tip("Plans are concept designs. Always have an architect or engineer review them before construction."),
    ],
    related: ["step-review"],
  }),
};
