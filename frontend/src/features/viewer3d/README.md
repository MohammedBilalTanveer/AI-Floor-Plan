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

The 3D view has a page of its own (`features/editor/Plan3DPage.tsx`, `/plans/:id/3d`, the demo at `/demo/3d`).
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
| Top | Orthographic plan of the floor in focus, north up, walls cut at 1.4 m |
| Interior | Standing in the corner of a room with the most room round it, a wide 62° lens as interior photographs use: drag to look round *in place* (the camera never leaves the room), scroll to zoom the lens. Clicking around highlights rooms without moving you; **Go to** moves you to another room |
| Cutaway | Floors above the focus hidden, its walls cut at 1.2 m, roof and ceilings off |
| Walk | First person: drag to look round (no mouse capture), W A S D / arrows to walk, Q E or ← → to turn, Shift faster, on-screen arrows for touch. Walls, furniture, cars, trunks and the compound wall stop you; doorways let you through. You start just inside the front door; outside, the eye steps down to the garden. On the stairs an **Up / Down** button takes you to the next floor's stair landing; the room you are in is shown top left |

**Go to** (any view): the front (road side), back, left or right of the building with its compass direction, from
above, or any room of the floor in focus (grouped per flat in apartment buildings). Outside it frames that side;
walking, it stands you outside on that side (in the garden when the setback is deep, else a few metres beyond the
compound wall) or in a free corner of the room; elsewhere it opens the room in the Interior view. The geometry
behind it (side directions, standing spots, the ground under the walker, what blocks) is in `navigation.ts`; the
cameras and controls are in `CameraRigs.tsx`.

Toggles: roof, ceilings, outside / inside walls, doors, windows, furniture, room labels (per flat on busy
floors), plot & road. Materials: neutral plaster, warm contemporary, muted brick, concrete & timber. Light:
day / evening (dusk sky, glowing windows, warm room lights). Quality: standard / high (larger shadow maps,
full-resolution ambient occlusion and multisampling; ambient occlusion is on in both). Preferences are
remembered in the browser.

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
is opened, and cached by the browser.

To change a piece: edit the key in `build_assets.mjs`, run the script, check the turn (`MODEL_FRONT` in
`assets.ts`, for a model whose front does not face +Z) and its natural size in a render.

## Export

The **GLB** button exports what is shown (switched-off layers are left out). Furniture shown as a model is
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

* Concept visualisation only: no structure (columns, beams, foundations), services, finishes schedule or
  code checks. Furniture and cars are indicative and never authoritative.
* Walls, rooms and openings are rectangles (the planner's geometry); there are no sloped roofs, curved walls
  or railings other than the stair's glass balustrade and the parapets.
* No climbing stairs in the walkthrough; change floors with the floor selector.
* Shadows and the evening light are approximations; there is no global illumination.

## Changelog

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
