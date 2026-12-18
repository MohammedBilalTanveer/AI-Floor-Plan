# 3D live view — implementation notes

The 3D view is built in the browser from the **canonical plan** (`BuildingPlan`), the same object the 2D
sheets, the validator and every export use. It is never built from a drawing, an image or a guess: every
size and position comes from the plan's rooms, walls, openings, stairs and the heights in `wall_spec`.

## Data flow

```
BuildingPlan (revision N, millimetres)
  └─ build.ts       plan → parts (axis-aligned boxes in scene metres, with layer, material key, name, room)
       ├─ stairs.ts       dog-leg flights, landing, stepped glass balustrade; the slab opening above
       ├─ furniture.ts    furniture, fittings and cars (indicative, never part of the plan)
       └─ rects.ts        rectangle arithmetic (slabs with wells, wall junctions, parapet outlines)
  └─ mesh.ts        parts → one merged mesh per storey × layer × material (metre UVs, pickable faces);
                    rounded boxes, cylinders and leafy blobs fill their part's box
  └─ assets.ts      furniture models, photo-scanned textures and sky HDRIs (lazy, cached, with fallbacks)
  └─ materials.ts   semantic material keys → physically based materials dressed with the scans
  └─ Scene.tsx      sky and its light, meshes, furniture models, highlight, labels, cameras, walkthrough
  └─ Live3DView.tsx toolbar, status ("3D · version N · matches the plan"), fallbacks, GLB export
```

The 3D view has a page of its own (`features/editor/Plan3DPage.tsx`, `/plans/:id/3d`, the demo at `/demo/3d`),
loaded only when it is opened (`App.tsx`); that page is the **design workspace** (below).
The 2D plan page (`WorkspacePage.tsx`) stays a 2D page with a **View in 3D** button; the link carries the
version, floor and selected room (`planLinks.ts`), and the 3D page's **2D plan** button goes back with the floor
and room chosen there. The 3D status line names the revision it shows; while a new revision is being built the
previous model stays on screen marked "updating".

## Conventions

* **Units:** the plan is in millimetres (backend convention, unchanged). The 3D model is in metres; the one
  conversion is `toScene` in `model.ts`.
* **Axes:** plan x east / y north → scene X east, Y up, Z south (north is −Z). Origin at the footprint centre,
  ground-floor level, so numbers stay small near the model.
* **Heights:** storey `floor_to_floor_mm` (3.0 m), slab `slab_mm` (0.15 m, part of the storey), doors
  `door_head_mm` (2.1 m), plinth `plinth_mm` (0.45 m) — stored in `wall_spec`, defaults for older plans.
  Storey *n*'s finished floor is at *n* × storey height; its walls run up to the underside of the next slab.
* **Walls:** `WallSegment.rect` is the solid wall material, exactly as the 2D sheet draws it, so thickness is
  never computed twice. Where walls cross, one owner is chosen (outside walls over interior ones, then
  horizontal over vertical) so no two boxes overlap (no flickering faces). Outside walls get a 12 mm interior
  lining on the room side, so the facade and the room each have their own finish. Bathrooms are tiled to
  2.1 m and other rooms get a 100 mm skirting of their floor tile, both stopping at every doorway.
* **Openings:** walls are split along their length around each opening and above / below it (sill, lintel):
  doors and windows are real gaps, never rectangles drawn on a solid wall. Door leaves are drawn open on
  their swing side, as on the 2D sheet.
* **Repeated floors:** an apartment's typical floor (`FloorPlan.repeats`) is built once and drawn at every
  storey it stands for, sharing geometry. A storey cut for the cutaway view gets its own parts.

## Views and controls

| View | What it does |
|---|---|
| Exterior | Orbit / pan / zoom round the whole building, framed from the road |
| Top | One floor at a time (the floor picker on the view, or the floor bar), orthographic, walls cut at 1.4 m. Starts straight down with north up; drag to turn and tilt (up to 65°, so it stays a view from above), right-drag, Shift+drag or two fingers to pan along the floor (kept over the plot), scroll to zoom to the pointer (½× to 16× the fitted plan), or the on-screen buttons: zoom in / out, turn 90° either way, **3D** (tilt 55°), **2D** (straight down) and a tag to show or hide the room names and sizes. Only the floor in focus is drawn, without the neighbours' houses (they would stand over it when tilted); the haze is counted from the camera's 60 m height, so the plan is never washed out. Another floor keeps the zoom, turn and tilt; Reset frames the plot north up again |
| Interior | Standing in the corner of a room with the most room round it, a wide 62° lens as interior photographs use: drag to look round *in place* (the camera never leaves the room), scroll to zoom the lens. Clicking around highlights rooms without moving you; **Go to** moves you to another room |
| Cutaway | Floors above the focus hidden, its walls cut at 1.2 m, roof and ceilings off |
| Character | Third person: a Kenney Mini Characters figure (CC0, 1.3 m: its cartoon proportions made it door-sized at 1.7 m; idle / walk / run clips) walks the same routes as Walk: walls, furniture, doorways, stairs, Go to, the lift and the E key. W A S D move relative to the camera, ← → turn the camera, Shift runs. Seen from above at an angle (a three-quarter view, about 50° down from 8 m back): the floor it walks on is opened up as in the cutaway (walls cut at 1.2 m, no ceilings, the floors above hidden, `navigation.cutsOpen`), and a neighbour's house between the camera and the character is hidden. Drag orbits round the character (32°–75° down), scroll zooms (3.5–16 m) (`CharacterRig.tsx`). Exit walkthrough leaves it |
| Walk | First person: drag to look round (no mouse capture), W A S D / arrows to walk, Q E or ← → to turn, Shift faster, on-screen arrows for touch. Walls, furniture, cars, trunks and the compound wall stop you; doorways let you through. You start just inside the front door; outside, the eye steps down to the garden. On the stairs an **Up / Down** button takes you to the next floor's stair landing; the room you are in is shown top left |

**Go to** (any view): the front (road side), back, left or right of the building with its compass direction, the
**Street view** (standing on the far side of the road at eye height, a little to one side so two faces show, far
enough back for the roof to fit: the house as a passer-by sees it), from above, or any room of the floor in focus (grouped per flat in apartment buildings). Outside it frames that side;
walking, it stands you outside on that side (in the garden when the setback is deep, else a few metres beyond the
compound wall) or in a free corner of the room; elsewhere it opens the room in the Interior view. The geometry
behind it (side directions, standing spots, the ground under the walker, what blocks) is in `navigation.ts`; the
cameras and controls are in `CameraRigs.tsx`.

Toggles: roof, ceilings, outside / inside walls, doors, windows, furniture, room labels (per flat on busy
floors), plot & road. Materials: neutral plaster, warm contemporary, muted brick, concrete & timber. Light:
day / evening (dusk sky, glowing windows, warm room lights). Quality: standard / high (larger shadow maps,
full-resolution ambient occlusion and multisampling; ambient occlusion is on in both). Preferences are
remembered in the browser.

## The design workspace

The 3D page edits two things, kept apart:

| | What | Where it lives | Changed by |
|---|---|---|---|
| Geometry | rooms, walls, doors, windows, stairs, lifts | the canonical `BuildingPlan`, a new **plan version** per edit | typed edit commands, validated by the server |
| Design | themes, finishes, furniture placement, saved views, presentation | a **design document** beside the plan (`design/document.ts`, `GET`/`PUT /plans/{id}/design`) | the panels, saved a moment after each change |

The camera, walkthrough and selection are view state only (saved views are kept in the design). The 2D sheets,
PDF, SVG, DXF and JSON read the plan only, so no finish ever reaches them.

**Layout** (`workspace/`). A plan bar (`PlanContextBar`: the plan's name, option and version, the save state
with retry and offline notice, Undo / Redo with Ctrl+Z and Ctrl+Y / Ctrl+Shift+Z, the Standard / Realistic
switch, the panel toggle and the 2D plan link, which keeps the floor and room). Under it the viewport, the
dominant area, with its toolbar in three groups (camera modes; Go to, time of day, Show, Views and Move; Photo,
fullscreen and GLB) that steps down from labelled to icon-only as space runs out (`densityFor` and an overflow
check), a selection chip over the canvas, and the floor navigator under it (`FloorBar`: a radio group of floors,
a select above six, the linked typical-floor badge, *All floors / Up to selected / Current only / Explode*). On
the right the **Customise** panel (`DesignPanel`): four tabs (*Themes*, *Interior*, *Exterior*, *Selected*) with
arrow, Home and End keys, the scroll kept per tab, and a sticky *Apply to* bar (whole building / floor / room) on
the first three. The panel is a column from 1280 px (it can be folded away, remembered in
`planwright.workspace.v1`), a drawer over the view's right side below that, and on a phone a sheet *under* the
view (the view, its floor bar and the selection stay in sight): its grip folds it to its tabs, half the height
(where it opens) or nearly all of it, by dragging (to the nearest size; below the tabs it closes), tapping or the
arrow keys (`workspace/SheetGrip.tsx`). On a phone the plan bar is two rows, its save state an icon. Escape closes the top-most thing: an open menu or dialog, then the drawer or sheet, then the selection.

Shared parts (`components/ui/studio.tsx`): `IconButton` (always named, with a tooltip), `Disclosure`,
`SearchInput`, `FilterChip`, `Popover`, `ConfirmDialog`, `PanelEmpty`, `Kbd` and `arrowFocus`; tokens in
`tailwind.config.js` (the `studio` canvas colour, `2xs` and `label` sizes, `shadow-float`, `animate-sheet-up`) and
`.hit` in `styles/index.css` (40 px targets on touch screens).

**Selection.** Clicking picks the exact object even though the scene draws merged meshes: every merged triangle
range maps back to its part (`identity.ts`), so a click names the wall, the door leaf or frame, the window glass,
a room's floor or ceiling, or a piece of furniture, and on a repeated floor the storey it was on. The selection
is drawn as an overlay and never changes a material.

**The Selected tab** (`workspace/SelectedTab.tsx`, `buildTree` in `workspace/objectTree.tsx`) shows the building
as a tree: *Building › floor in focus*, each room with its area, and inside it *Walls and surfaces* (floor,
ceiling, skirting, wall tiles, each wall named by what it faces: "North outside wall", "Wall to Kitchen"),
*Doors and windows*, *Furniture*, *Fixtures*, *Lighting* and *Decor* (three or more of one kind gather under one
row, repeats are numbered), then *Outside and structure*. A group shows only when the plan has something in it.
The tree is searchable (matches keep their room and group), moves with the arrow keys (Right / Left open and
close), and follows the view: a click in 3D opens the row's room and group and marks it (`aria-current`, bold and
tinted), and a row selects the same object a click would. Above it: with nothing selected a hint; with a room,
its size and area, *Finishes for this room* (the Interior tab scoped to it), its floor and *Add furniture*; with
an object, its name, floor and room, its finish (this object, all like it in the room, the floor or the
building), texture scale and turn, furniture placement (each change says inline whether it was made) and the
server-validated geometry tools where the plan can be edited. An object a plan edit removed is dropped from the
selection with a message instead of silently.

**Finishes.** `design/catalog.json` holds 106 finishes (paints, tiles, marble and granite, woods, stone, metal,
glass, fabric, concrete, brick, terracotta), about 30 *slots* (outside walls, accent, trim, plinth, roof, each
room type's floor, inside walls, feature wall, ceiling, bathroom walls, doors, frames, handles, worktop,
cabinets, sofa fabric, ...) and 13 themes (the five original styles among them). The backend checks every saved
id against the same catalogue (`backend/app/design/catalog_ids.json`, kept in step by
`scripts/sync_design_catalog.mjs`). A finish is set for the whole building, a floor, one storey of a repeated
floor, a room or one object. The most specific wins:

```
object on this storey > object on the floor > room on this storey > room on the floor > storey > floor > building > theme > base look
```

`design/resolve.ts` works this out per part and storey, `design/merge.ts` re-merges only the mesh groups whose
finish changed, and `design/library.ts` makes each finish's material once. Themes preview before they are
applied; *Reset* clears a scope, an object or the whole design.

**Themes, Interior, Exterior.** The Themes tab says what is on the chosen scope now (and how many places inside
it are customised), filters the 13 themes by search and style tag, and shows them as cards (picture, swatch
strip, name, description, tags, *Applied*). Choosing one previews it on the model and opens its details (a large
room or front picture, its finishes inside and outside, *Also replace finishes set on floors and rooms*) with
one sticky *Apply* / *Cancel*; *Reset everything* asks first. Interior and Exterior group the catalogue's slots
(`INTERIOR_GROUPS`, `EXTERIOR_GROUPS` in `FinishesTab.tsx`: walls, ceilings, floors, kitchen, bathrooms, pooja
room, stairs, doors and hardware, furniture and fabrics; facade, plinth and steps, roof and terrace, parking and
compound, doors and windows, railings) as collapsible, searchable sections; a room scope shows only that room's
slots. Each row shows the current finish and where it comes from (*Set here*, *This floor*, *Building theme*,
*Original look*...); choosing a finish previews it, *Apply* keeps it. Lighting and decor have no finish slots in
the catalogue, so no group is shown for them.

**Theme pictures.** Each card shows a picture of the theme on a living room and on a house front
(`public/3d/themes/{theme}-{room|front}.webp`, 960 × 600). They are path-traced once, offline, from the same
finishes, textures and furniture models as the 3D view: `workspace/themeScene.ts` builds the two small scenes
(a living corner with a window, feature wall, sofa, armchair, table, plant, pendant, curtains and rug; a
two-storey front with plinth, steps, cladding bay, main door, windows with sunshades, parapet and compound wall),
`workspace/themePictureStudio.ts` path-traces them with three-gpu-pathtracer (AgX tone mapping, each sample drawn
in small tiles), and `scripts/render_theme_pictures.mjs` drives it in Chromium on the GPU through its own Vite
server (`tools/theme-pictures.html`) and writes the WebP files. Each picture is made by a process of its own: on an
integrated GPU a long run in one process kept losing the WebGL context (blank pictures) after the first one or
two, while a fresh process made every picture at the first try. A blank or failed picture is retried after a rest.
Expect about two minutes of shader compiling per picture, then two to four minutes for a room and half a minute
for a front:

```
cd frontend && node scripts/render_theme_pictures.mjs            # all themes, skips the ones already rendered
node scripts/render_theme_pictures.mjs --only=modern --fresh      # one theme again (--fresh clears the staging folder)
```

Re-run it after changing a theme's finishes, a finish's look or the picture scenes. In the panel a picture loads
lazily and fades in; if its file is missing, the same scene is drawn live with the raster renderer
(`livePicture`, one small offscreen renderer released when idle), and without WebGL the card shows the theme's
swatches. Every finish swatch is a square of the material's own photo (the scan as it is, or tinted by
the finish's colour for tiles and paints), about 60 cm of material across, so tiles show their joints and wood
its grain; pointing at one shows it larger with its name. A surface with no finish chosen shows its original
material (`originalFinishes` in `design/resolve.ts`). Finishes keyed to a wall or opening carry a
fingerprint, so a geometry edit that renumbers walls keeps them; ones whose object is gone are listed as stale
(kept, not drawn).

**Repeated floors.** The storeys of a typical floor share their geometry and stay *linked*: a finish set on the
floor applies to all of them. Choosing one storey in the scope picker sets it for that storey alone and leaves
the others as they were. Stairs, lift shafts and slab openings are geometry, so the design never moves them.

**Furniture.** Move, turn (quarter turns), scale (0.75–1.25), swap the model, change its finish, remove and
restore, or add a piece from the catalogue. Each change is checked in its room first (`checkPlacement`: inside
the room, clear of door swings and other pieces, a way kept between the doors); a refused one says why.

**Geometry edits.** Moving a room (`move_room`), moving a shared wall to resize two rooms (`move_wall`), moving a
door or window along its wall (`move_opening`), resizing (`resize_opening`) or flipping (`flip_opening`) an
opening are typed commands sent with `expect_latest`. The server validates the whole plan and either stores a
new version or refuses with the failed checks (422), which the page shows. Undo and redo restore the version
before or after (`POST /plans/{id}/restore` makes a new version equal to it; history is never rewritten), so
the 2D page, the 3D page and the server always show the same version.

**Dragging.** With *Drag to move the selected object* on, grabbing the selected piece, door, window, interior
wall or room floor drags an amber preview (snapped to 50 mm, with the distance shown) while the model stays as
it is; letting go sends one edit. Furniture moves freely, openings along their wall, walls across their own
axis; outside walls do not drag.

**Saving.** `useDesign` loads the design, saves it 700 ms after a change against the design version it was made
on (a newer save elsewhere is reported as a conflict to reload, never overwritten), keeps undo and redo, and
previews without saving. The demo keeps its design in the browser tab only. One history on the page covers
design and plan steps. A preview is never dropped silently: the tab showing one tells the page (`ws.holdPreview`),
and picking another object, tab, scope or finish row goes through `ws.guard`, which asks *Keep editing*, *Discard*
or *Apply* first; a preview lost any other way (the floor changed under it) says so in a toast. The Selected tab's
*Apply to* bar stays at the bottom of the panel while the finishes scroll.

## Presentation: Standard and Realistic

*Standard* is the existing real-time view (quality from the toolbar). *Realistic* is a different look, not just
higher settings:

* **The room's own light indoors** (`RoomProbe.tsx`). From where you stand, the room is photographed into a cube
  map (128 px, prefiltered) and used as the environment instead of the sky: walls take the room's warm bounce,
  glossy surfaces reflect the room. It is taken again in another room, after a move of 2.5 m, or when a finish,
  the furniture, the time of day or the floors shown change. Outdoors, the photographed sky as before.
* **Floor reflections** (`FloorMirror.tsx`). A polished floor (tile, marble, granite, Kota stone, rougher than
  0.6 excluded) in the room you are in mirrors the room: the scene is drawn once more from the camera mirrored in
  the floor (half the screen's size, clipped at the floor, without a new shadow pass), and mixed into the floor's
  own finish by a Fresnel term, blurred more the rougher the finish.
* **Detailed textures.** Every photo-scanned finish switches to its 2k texture set (colour and relief at 2048 px,
  roughness and an ambient-occlusion map at 1024 px) with 16x anisotropic filtering, loaded the first time
  Realistic shows that finish and kept; back in Standard the 1k maps return at once (`setTextureDetail` in
  `materials.ts`). The 2k tier is 25 MB in all, fetched only for the finishes in view.
* **Soft shadows** (PCSS) that sharpen at contact and soften with distance, stronger ambient occlusion (wider and
  softer outside, so eaves, sunshades, plinths and the corners of the house read), glossier stone, tile, metal
  and glass (`realism.ts`), bloom only on lamps and the brightest glints (the sky and white walls stay clear).
* **Panelled doors** (`doors.ts`). Every door leaf is drawn as a door modelled in Blender: an internal door with
  two raised panels and a chrome lever, the main door with six panels, a brass lever, a lock plate and a
  peephole. The model is fitted to the leaf's box by its slab (`fit` in the manifest, so the handles keep their
  size) and turned so the handle is at the free edge; its wood takes the door's finish from the design.

A device with four cores or fewer, 4 GB of memory or less, or a frame rate that keeps dropping keeps all of this
at a lower resolution (smaller reflections, half-resolution occlusion, fewer shadow samples, the 1k textures), and the status
line says "reduced". Both modes are rasterised real-time views, not path tracing; **Photo** is the separate
path-traced still. The choice is saved with the design.

## Rendering

* **Materials:** three.js `MeshStandardMaterial` per semantic key (`plaster_exterior`, `tile_large`,
  `wood_floor_light`, `counter_stone`, `clear_glass`, ...), dressed with photo-scanned PBR sets (colour,
  normal and roughness maps) that repeat at their real-world size: vitrified floor tiles, laminate, granite,
  terracotta, subway tiles, oak / teak / walnut, linen and cotton, pavers, asphalt, grass, concrete and brick.
  Painted plaster uses the scan's relief only, in the colour of the chosen material preset; fabrics take the
  scan's weave in their own colour. The plain vitrified tile set is generated by the asset script (600 mm
  tiles, fine grout), since every scanned tile floor shows stains or a rustic pattern.
* **Furniture:** real models fitted to the planner's places: sofa, armchair, coffee table, TV unit, dining
  chairs, bedside tables, bookshelf, ceiling fans, pendant lamps, plants and planters, wall art, cushions,
  a diya in the pooja room, a bistro set on terraces. Beds (frame, mattress, duvet, pillows, upholstered
  headboard), wardrobes with shutters, kitchens (toe kick, shutters, granite top, tiled backsplash, sink
  and tap, hob, chimney, wall cabinets, fridge), bathrooms (WC, vanity, basin, mirror, shower screen),
  curtains, split air conditioners and cars are built from rounded and plain boxes. A storey shows models
  while at most 400 are in view; beyond that (tall apartment buildings) only the floor in focus does and the
  others keep simple boxes.
* **Light:** a photographed sky (HDRI) lights the scene and stands behind it, turned so its sun matches the
  shadow-casting sun from the south-east; a dusk sky in the evening. The land fades into the haze, and a
  ring of haze round the camera hides the seam where the land meets the sky photo. Khronos PBR Neutral tone
  mapping keeps true colours. Ambient occlusion darkens corners and the ground under furniture. Looking
  inside, a few warm unshadowed room lights stand in for the bounce light a real-time renderer does not
  compute.
* **Site:** lawn, paved paths, compound wall with copings and steel gates, a hedge inside the front wall,
  trees in deep setbacks and shrubs in narrow ones, street trees across the road, an overhead water tank on
  the stair cabin.

It is a real-time preview that aims to look like a photograph; it is not a path-traced render.

## Assets and licences

All third-party assets are **CC0** (public domain) from [Poly Haven](https://polyhaven.com), listed with
links in `public/3d/LICENSES.md`. `npm run assets` (`scripts/build_assets.mjs`) downloads them into a fresh
temporary directory, checks each file's MD5 against Poly Haven's, compresses models with meshopt and WebP
textures, converts texture sets to WebP, keeps a 1k HDR for lighting plus a 4k WebP picture of each sky, and
writes the manifest `assets.json` (model sizes, texture real-world sizes and mean colours, sun directions).
`npm run assets -- sofa grass` rebuilds only the keys given. About 10 MB in all, loaded only when the 3D view
is opened, and cached by the browser. `npm run assets -- --hd` (optionally with keys) builds the detailed tier for
Realistic into `public/3d/textures/hd/` from Poly Haven's 2k files (also CC0, also MD5-checked) and records it as
`hd` on each texture set in the manifest; a standard rebuild keeps those entries.

**Blender fixtures and the character.** `npm run assets:blender` (`scripts/build_blender_assets.mjs`) runs
Blender 4.2 headless on `blender/fixtures.py`, which models the WC, basin, hob, kitchen sink, split AC, geyser, the two door leaves
and fridge (real sizes, PBR materials, origin at the bottom centre, front toward +Z). Each is optimised with
gltf-transform (dedup, flatten, join, weld, prune, meshopt) into `public/3d/models/<key>.glb`, checked to stand
on the floor, and recorded in the manifest with its triangle count (`source: "blender:<key>"`). The same script
packs the walkthrough character from Kenney's Mini Characters (idle, walk and sprint clips only, texture as
WebP) into `public/3d/characters/walker.glb` (96 KB). Blender is looked for at
`../_tools/blender-4.2.23-windows-x64/blender.exe` beside the repository, or set `BLENDER`. The fixtures are
original work released CC0; the character is Kenney's, CC0. `public/3d/LICENSES.md` lists every source.

To change a piece: edit the key in `build_assets.mjs`, run the script, check the turn (`MODEL_FRONT` in
`assets.ts`, for a model whose front does not face +Z) and its natural size in a render.

## Export

The **GLB** button exports what is shown (switched-off layers are left out), with the design's finishes and
furniture as they are on screen; the character, the selection outline and the drag preview are never in it.
**Photo** traces the scene as designed and leaves out the same aids (`hideForPhoto`). Furniture shown as a model is
exported as that model (its textures included) once it has loaded. Photo textures are written as JPEG
(transparent ones as PNG): a furnished two-storey house comes to about 18 MB; switch furniture or the site
off to export a lighter file. Each part is a named mesh
(`GroundFloor_ExteriorWall_3_2`, `FirstFloor_Window_o12_Glass`, `MasterBedroom_FirstFloor_Floor`, ...), grouped
per storey; a repeated floor's storeys share their geometry. Very large models are exported merged per storey,
layer and material. The file is a visualisation asset, not a BIM or construction model.

## Fallbacks

No WebGL (old devices, some remote desktops): the view says so and the 2D plan, checks and exports keep
working. A lost graphics context offers a restart. A build error keeps the 2D plan and offers a retry.
The 3D code loads only when the view is first opened. Every asset arrives after the model is on screen:
until then (or if a download fails, and in tests) furniture is drawn as boxes, materials in plain colours
and the sky procedurally, so the view never waits on a download.

## Limits (honest)

* Concept visualisation only: no structural design (foundations, sizes or reinforcement), services, finishes
  schedule or code checks. The columns and beams under a slab over open space are indicative (300 mm columns at
  most 4.5 m apart, 230 x 380 mm beams), drawn so the floors above do not look afloat. Furniture and cars are
  indicative and never authoritative.
* Walls, rooms and openings are rectangles (the planner's geometry); there are no sloped roofs, curved walls
  or railings other than the stair's glass balustrade and the parapets.
* Windows (and doors in Standard mode) are parametric boxes; the furniture models are a fixed catalogue.
* Geometry edits are the ones the server's commands allow (rectangular rooms, walls on the grid). A move that
  would break the stair alignment, a doorway or the footprint is refused, not adapted.
* Realistic mode is a rasterised real-time view, not path tracing; Photo is the path-traced still.
* Shadows and the evening light are approximations; there is no global illumination. The room probe is taken
  from one point, and the floor mirror covers the floor of the room you are in, one room at a time.

## Changelog

* **Columns under open floors:** a slab over open space (a stilt floor's parking, parking under a floor, a terrace
  with a floor over it) stands on columns at the open area's corners and along its open sides, at most 4.5 m apart
  and never in a parked car's lane, with a beam under the slab between them; walls carry it where they stand. Before,
  the floors above a stilt stood on the stair core alone and looked afloat. They take the outside walls' finish, are
  listed as Columns / Beams, stop a walker and are cut in a cutaway (`structure.ts`). Test: `stilt-structure`.
* **A stilt parking closed in, with a gate:** a ground-floor parking under a floor is walled in on its outer sides
  away from the road (infill walls between the columns, up to the beam, the outside walls' finish, "Parking walls").
  Its road front keeps clear of columns, with a deeper beam over the opening and a two-leaf steel gate 2.1 m high
  across it ("Parking gate"); where a front setback has a compound wall with its own gate, the parking's front stays
  open behind it. 3D only: the 2D plan still shows the parking open. Test: `stilt-structure`.

* **Phone layout:** the Customise sheet sits under the 3D view instead of over it, in three sizes (tabs only, half,
  nearly full) set by dragging or tapping its grip, and closes when dragged down; tabs are one line; the plan bar is
  two rows; the viewer's status line shows only while the 3D is updating. Test: `workspace-shell`.
* **Top and Character views:** the Top view is no longer washed out (the haze started below its camera); drag
  turns and tilts it, right-drag or Shift+drag pans it along the floor and over the plot, the tilt stops at 65°, the
  neighbours' houses are left out, and a button on it shows or hides the room labels. Character mode is a
  three-quarter view from above on its floor opened up like the cutaway. Tests: `viewer3d-ui`, `character-walk`.
* **Unapplied previews:** the page asks before a finish or theme preview is dropped (another object, tab, scope or
  row); the Selected tab's *Apply to* bar is pinned in view; the panel no longer scrolls sideways (an edge
  tooltip) and the page fits under the header without a scrollbar. Test: `selected-tree`.
* **Workspace redesign:** plan bar with save state; grouped viewport toolbar that compacts on narrow screens;
  floor navigator; the Customise panel as a column, drawer or bottom sheet with keyboard tabs and a sticky scope
  bar; Themes with search, style filters, details and path-traced pictures; Interior and Exterior in searchable
  groups of finish cards with their source; the Selected tab as a searchable tree in step with the view, a room
  card and inline placement feedback; Escape to close and deselect. Tests: `workspace-shell`, `selected-tree`,
  `viewer3d-pictures` and the `workspace-ui` Playwright spec at six sizes.

* **Outside, textures and pictures:** a Street view in Go to (the house from across the road at eye height);
  2k texture sets with occlusion maps in Realistic; outdoor ambient occlusion and bloom tuned so the facade reads;
  theme cards with a picture of the theme on a room and on the house front; finish swatches as the material's own
  photo, a larger look on hover, and the original material where nothing is chosen. Tests for the 2k files and
  the swap, the street framing, the theme pictures and their fallback, and the swatches.

* **Realistic that looks different:** room-captured environment indoors, planar reflections on polished floors,
  PCSS soft shadows, stronger polish, Blender-modelled panelled doors that take the design's door finish; a slower
  device keeps the look at lower resolution instead of falling back to Standard. Tests for the probe spot and
  timing, which floors mirror, the door fitting and orientation, and the finish swap.

* **Design workspace:** a design document beside the plan (`GET`/`PUT /plans/{id}/design`, versioned and checked
  against the catalogue); finishes catalogue, themes and building / floor / storey / room / object precedence;
  exact picking in merged meshes; Themes / Interior / Exterior / Selected panels and the floor bar; furniture
  editing; server-validated room, wall and opening edits with drag previews, undo through
  `POST /plans/{id}/restore`; Standard / Realistic; Blender fixtures in the asset pipeline; Character mode; the
  page loads on demand. Tests for each.

* **Own page and moving round:** the 3D view moved to its own page; interior view looks round in place instead of
  orbiting through walls; walkthrough drags to look (no pointer lock), walks out to the garden at ground level,
  climbs the stairs, and starts clear of furniture; a Go to menu for every side and room. Tests for doorways,
  standing spots, stairs and the page links.

* **Realistic look:** photographed sky and lighting, photo-scanned materials, real furniture models, fitted
  kitchens, bathrooms and bedrooms, skirting and tiling, copings, gates, planting, wider interior lens, haze
  at the horizon; asset script and licences; tests for the assets, model fitting, room fittings and finishes.

* **3D live view (first release):** canonical-plan → 3D builder with real openings, materials and lighting,
  five view modes, toggles, room selection sync, split / maximised workspace, GLB export, tests (geometry on
  engine output, export round trip, fallbacks, framing) and a Playwright step. Backend: `wall_spec` now carries
  `slab_mm`, `door_head_mm` and `plinth_mm`.
