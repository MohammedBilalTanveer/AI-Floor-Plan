# 3D workspace UI upgrade: Phase 0 baseline (16 Dec 2026)

Spec: `AI_Floor_Plan_UI_Visual_Upgrade_Implementation_Plan.md`. Checkout: `main` at `634e68f`. The only uncommitted file
is the generated `frontend/tsconfig.tsbuildinfo`, which stays out of every commit.

The four reference screenshots named in the spec were not attached to the request, so the "before" pictures below were
taken from the running app (demo plan `/demo/3d?version=1`, the two-storey 30×40 ft fixture) in the in-app browser.

## Baseline checks (before any change)

| Check | Command | Result |
|---|---|---|
| ESLint | `npx eslint .` | exit 0, no findings |
| TypeScript | `npx tsc -b --noEmit` | exit 0 |
| Unit / component tests | `npx vitest run` | 33 files, 238 passed, 1 skipped, 0 failed (69.7 s) |
| Production build | `npm run build` | passes (21.5 s; the usual large-chunk warning for three.js) |
| Playwright E2E | `npx playwright test` | 2 passed, 1 failed (1.6 min). `create-generate-export` timed out after 30 s waiting for the 3D canvas, with a dev server and the in-app browser rendering WebGL at the same time. The same suite passed 3/3 at the end of the previous task (`634e68f`, idle machine). |
| Playwright rerun | `npx playwright test create-generate-export.spec.ts -g "sign up"` | failed: the canvas appeared this time, then the "Go to → Back" menu item click timed out. Not a clean baseline: the machine was running a typecheck at the same time, and the Phase 2 edits had started. The E2E suite is rerun on an idle machine after the toolbar change (see IMPLEMENTATION_REPORT.md). |

Raw logs: `baseline-eslint.txt`, `baseline-tsc.txt`, `baseline-vitest.txt`, `baseline-build.txt`, `baseline-playwright.txt`.

## Component map (screen region → code)

| Region | Component | File |
|---|---|---|
| A. App header | `AppShell` (Logo, Projects, Create plan, account menu) | `components/layout/AppShell.tsx` |
| B. Plan header | inline JSX in `Plan3DPage` (back, title, badges, meta, save words, undo/redo, Standard/Realistic, Customise, 2D plan) | `features/editor/Plan3DPage.tsx` |
| C. Viewport toolbar | inline JSX in `Viewer` (modes, Go to, time, Show, Views, Photo, fullscreen, reset, GLB) plus a second row passed in as `toolbar` (drag-to-move checkbox, selection hint) | `features/viewer3d/Live3DView.tsx`, `Plan3DPage.tsx` |
| 3D canvas + overlays | `Scene`, `Minimap`, Top-view camera buttons, walk / lift / stairs controls, photo progress and result dialog | `Scene.tsx`, `Minimap.tsx`, `Live3DView.tsx` |
| E. Floor navigator | `FloorBar` (floor chips, All / Up to / Current / Explode) and a separate status strip | `workspace/FloorBar.tsx`, `Live3DView.tsx` |
| D. Sidebar | `DesignPanel` (tabs) → `ThemesTab`, `FinishesTab` (Interior, Exterior), `SelectedTab` (browser / inspector), `GeometryTools`, `ScopePicker`, `Swatches` | `features/viewer3d/workspace/*` |
| Theme pictures | `ThemePicture` + `themePictures.ts` (box room and box house front drawn live with WebGL) | `workspace/` |
| Design state | `useDesign` (load, preview, undo, autosave, conflict), `document.ts` (scopes, themes, slots, objects, furniture) | `features/viewer3d/design/` |
| Selection contract | `SceneSelection` (kind, id, component, storey, level, roomId, partId, material, movable, label) and `selectionOf`, `partsOfSelection` | `features/viewer3d/identity.ts` |

A typed selection contract already exists (`SceneSelection`): picking resolves the hit triangle to its source part and
from it to the plan entity. The redesign reuses it rather than adding a second type.

## Primitives and tokens already in place

- Tailwind with CSS-variable colours (`styles/index.css`): warm paper neutrals, teal accent `#0F766E`, ok / warn / bad,
  `shadow-card`, `shadow-pop`, a type scale (`2xs` 11 px, `label` 13 px, `md`, `lead`), Inter + Fraunces.
- `components/ui/index.tsx`: `Button`, `buttonCls`, `Badge`, `Field`, `Input`, `Select`, `Toggle`, `Segmented`,
  `Spinner`, `Skeleton`, `Alert`, `EmptyState`, `Dialog`, `ToastProvider`.
- Missing for the workspace: an icon button with a tooltip, a popover / menu, a disclosure group, a search field,
  filter chips, a compact empty state, a save-status component, a confirm dialog built on `Dialog`.
- Breakpoints: Tailwind defaults (`sm` 640, `md` 768, `lg` 1024, `xl` 1280). The panel is a fixed column only at `xl`.

## Issues found before changing anything

1. **Toolbar wraps.** At 1440 × 900 the toolbar breaks onto two rows (Photo, fullscreen, reset and GLB drop to a second
   line), then a third row (drag-to-move checkbox and selection hint) follows. At 1024 the right-hand group is cut off.
2. **Five stacked chrome rows** (app header, plan header, toolbar, edit row, then floor bar and status strip under the
   canvas) leave the canvas about 60 % of the height on a laptop.
3. **Theme cards** show a box-model room and house front (flat boxes, no furniture models), so a theme does not look
   like a real room. Cards differ in height while pictures load; the picture area is blank where WebGL is missing.
4. **Interior / Exterior** are one flat list of 20 and 14 rows, each with a 16 px swatch and the repeated words
   "Original finish · Original look". There are no category groups, and only one row can be open at a time.
5. **Selected (nothing selected)** is a plain list of rooms; expanding a room lists every part flatly (about 40 rows in
   the living room: "Decor · Living Room" ×20, "Light fitting · Living Room" ×4) with no grouping.
6. **Selected (an object)** shows the finish picker first and a long column of controls; no identity block (type,
   floor, room, dimensions) and no way back to the room's contents except clearing the selection.
7. **Scope** is a separate select inside each tab, with no shared look; the panel has no search.
8. **Save state** is plain text ("Demo: changes stay in this tab"); no offline state.
9. **Header at 390 px** takes about 340 px of height (title, badges, meta, save, undo, presentation, Customise and 2D
   plan wrap onto four lines); the panel covers the whole canvas when open.
10. **No collapse on desktop**: the panel is always open at `xl` and up.
11. **Stale selection** after a plan edit is dropped silently.
12. **Reset everything** uses the browser's `window.confirm`.

## Labels the existing tests depend on (kept through the redesign)

Unit: tab texts exactly `Themes / Interior / Exterior / Selected` in a tablist "Customise"; buttons "Undo", "Redo",
"Apply", "Clear the selection", "Close the customise panel"; radiogroup "Presentation"; the panel wrapper hidden below
`xl` until opened; rooms as buttons named after the room; furniture as buttons starting "Sofa" / "Armchair" /
"Coffee table"; region "Placement"; header meta "version 1 · <room>"; link "2D plan". E2E: radiogroup "3D view" with
radios Top / Exterior, button "Go to", menu item "Back…", button "GLB", text "3D · version 1 · matches the plan".

## Files to modify / extract

`Plan3DPage.tsx` (header → `PlanContextBar`), `Live3DView.tsx` (toolbar → `ViewportToolbar` groups), `FloorBar.tsx`,
`DesignPanel.tsx`, `ThemesTab.tsx`, `ThemePicture.tsx`, `themePictures.ts`, `FinishesTab.tsx`, `Swatches.tsx`,
`SelectedTab.tsx`, `GeometryTools.tsx`, `ScopePicker.tsx`, `components/ui/`, `styles/index.css`.

## Screenshots

`screenshots/before/`: `themes-1440.jpg`, `themes-cards-1440.png`, `interior-1440.jpg`, `exterior-1440.jpg`,
`selected-empty-1440.jpg`, `selected-room-list-1440.jpg`, `selected-furniture-1440.jpg`, `drawer-1024.jpg`,
`mobile-390.jpg`.
