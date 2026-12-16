// The live 3D view of a plan revision. The model is rebuilt from the canonical plan whenever the revision
// changes (never from a drawing), and the header always says which revision it shows.

import { PerformanceMonitor, SoftShadows } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Bloom, EffectComposer, N8AO } from "@react-three/postprocessing";
import {
  ArrowUpDown, Bookmark, Box as BoxIcon, Camera, ChevronsDown, ChevronsUp, Download, Eye, Footprints, LogOut, Map as MapIcon, MapPin, Maximize2, Minimize2, Moon, MoreHorizontal, Palette, PersonStanding, RotateCcw, RotateCw, Scissors, Sofa, SquareDashed, Sun as SunIcon, Tag, X, ZoomIn, ZoomOut,
} from "lucide-react";
import { Component, type ReactNode, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { NeutralToneMapping } from "three";
import type * as THREE from "three";
import { cx, Segmented, Select, Spinner } from "../../components/ui";
import { IconButton, Popover, ToolButton, ToolDivider, Tooltip } from "../../components/ui/studio";
import type { BuildingPlan, Unit } from "../../lib/types";
import { buildModel } from "./build";
import { clockLabel, DEFAULT_HOUR, daylight, HOURS, TIMES } from "./daylight";
import { disposeScene, exportGlb, exportScene } from "./exportGlb";
import { type Preset, PRESETS } from "./materials";
import { THEME_BY_ID } from "./design/catalog";
import { type DesignDocument, emptyDesign, type SavedView } from "./design/document";
import { applyFurniture } from "./design/furnishing";
import { MaterialLibrary } from "./design/library";
import { MergeCache, mergeResolved } from "./design/merge";
import { makeResolver } from "./design/resolve";
import type { SceneSelection } from "./identity";
import { Minimap } from "./Minimap";
import type { BuiltModel, Layer, RoomInfo } from "./model";
import { cutHeight, cutsOpen, liftArrival, liftLanding, onFoot, outsideSpot, roomSpot, sideCompass, type Side, type Spot, stairArrival, type View } from "./navigation";
import { type PhotoProgress, PhotoRenderer, SnapshotNow } from "./Photo";
import { applyRealism, weakDevice } from "./realism";
import { withDoorModels } from "./doors";
import { type CameraPose, floorViewFor, type FloorView, LAYER_TOGGLE, type Mode, type Quality, Scene, type Teleport, type Toggles, type TopAction, type TopCommand, type WalkInput } from "./Scene";
import { type CameraApi, CameraProbe } from "./workspace/CameraProbe";
import { FloorBar } from "./workspace/FloorBar";
import { ActionButtons, Joystick, useTouchUI } from "./TouchControls";

export interface Live3DViewProps {
  plan: BuildingPlan;
  /** the plan revision (version) on screen; the 3D view says which one it shows */
  revision: number;
  /** the floor in focus (the 2D sheet's floor) */
  level: number;
  onLevel?: (level: number) => void;
  selectedRoom: string | null;
  onSelectRoom: (roomId: string | null, level: number) => void;
  unit: Unit;
  /** file name for exports */
  title: string;
  /** the object selected in the scene (a wall, a door's leaf, a furniture item ...) */
  selection?: SceneSelection | null;
  onSelect?: (selection: SceneSelection | null) => void;
  /** how the plan looks: themes, finishes and furniture (design/document.ts); none: the original look */
  design?: DesignDocument | null;
  /** the physical storey in focus (a repeated typical floor has many storeys for one plan level) */
  onStorey?: (storey: number) => void;
  /** Standard: fast on any laptop; Realistic: sharper shadows, finer ambient occlusion, more reflections */
  presentation?: "standard" | "realistic";
  /** saved camera views of the design, and saving / deleting one */
  views?: SavedView[];
  onSaveView?: (view: SavedView) => void;
  onDeleteView?: (id: string) => void;
  /** drawn in the scene over the selected object's storey (drag handles and previews), given the model on screen */
  overlay?: (model: BuiltModel) => ReactNode;
  /** the workspace's own tools, in the toolbar after the view tools (``onFoot``: walking, where editing is off) */
  tools?: (ctx: { onFoot: boolean; compact: boolean }) => ReactNode;
  /** drawn over the canvas, bottom left (the selection chip), except while walking or making a photo */
  canvasOverlay?: ReactNode;
}

const MODES: { value: Mode; label: string; icon: ReactNode; hint: string }[] = [
  { value: "exterior", label: "Exterior", icon: <BoxIcon className="h-3.5 w-3.5" />, hint: "Drag to orbit · right-drag to pan · scroll to zoom · Go to: any side" },
  { value: "top", label: "Top", icon: <SquareDashed className="h-3.5 w-3.5" />, hint: "One floor from above · drag to turn and tilt · right-drag or Shift+drag to pan · scroll to zoom where you point" },
  { value: "interior", label: "Interior", icon: <Sofa className="h-3.5 w-3.5" />, hint: "Standing in a room · drag to look around · scroll to zoom · Go to: another room" },
  { value: "cutaway", label: "Cutaway", icon: <Scissors className="h-3.5 w-3.5" />, hint: "Floors above hidden, walls cut at 1.2 m · drag to orbit" },
  { value: "walk", label: "Walk", icon: <Footprints className="h-3.5 w-3.5" />, hint: "Drag to look around · W A S D or the joystick to walk · ← → to turn · E for the lift or stairs · Shift to run" },
  { value: "character", label: "Character", icon: <PersonStanding className="h-3.5 w-3.5" />, hint: "Walk a character through the house, seen from above at an angle · W A S D to walk · drag to turn the camera round it · scroll to zoom · Shift to run" },
];

const SIDES: Side[] = ["front", "back", "left", "right"];
const SIDE_NAMES: Record<Side, string> = { front: "Front · road side", back: "Back", left: "Left side", right: "Right side" };
const HIDDEN_ROOMS = new Set(["void", "shaft", "lift"]);
const QUALITIES: { value: Quality; label: string }[] = [{ value: "low", label: "Low" }, { value: "standard", label: "Standard" }, { value: "high", label: "High" }];
/** samples per pixel for a photo at each quality */
const PHOTO_SAMPLES: Record<Quality, number> = { low: 48, standard: 96, high: 200 };

function storeyName(s: number): string {
  return s < 0 ? "Basement" : s === 0 ? "Ground floor" : `Floor ${s}`;
}

const TOGGLE_LABELS: [keyof Toggles, string][] = [
  ["roof", "Roof"], ["ceilings", "Ceilings"], ["extWalls", "Outside walls"], ["intWalls", "Inside walls"], ["doors", "Doors"],
  ["windows", "Windows"], ["furniture", "Furniture"], ["labels", "Room labels"], ["site", "Plot & road"],
];

const DEFAULT_TOGGLES: Toggles = { roof: true, ceilings: true, extWalls: true, intWalls: true, doors: true, windows: true, furniture: true, labels: true, site: true };
const PREFS = "planwright.viewer3d.v1";

interface Prefs { toggles: Toggles; preset: Preset; hour: number; quality: Quality; minimap: boolean; floorView: FloorView }

/** Phones and small touch screens start on low quality; everything else on standard. */
function defaultQuality(): Quality {
  try {
    return window.matchMedia("(pointer: coarse)").matches && window.innerWidth < 900 ? "low" : "standard";
  } catch {
    return "standard";
  }
}

function loadPrefs(): Prefs {
  const base: Prefs = { toggles: DEFAULT_TOGGLES, preset: "plaster", hour: DEFAULT_HOUR, quality: defaultQuality(), minimap: true, floorView: "all" };
  try {
    const raw = localStorage.getItem(PREFS);
    if (!raw) return base;
    const p = JSON.parse(raw) as Partial<Prefs> & { lighting?: string; high?: boolean };
    // earlier settings: a day / evening switch and a high-quality flag
    const hour = typeof p.hour === "number" ? p.hour : p.lighting === "evening" ? 17.75 : base.hour;
    const quality = p.quality ?? (typeof p.high === "boolean" ? (p.high ? "high" : "standard") : base.quality);
    const preset = PRESETS.some((x) => x.value === p.preset) ? p.preset! : base.preset;
    const floorView = (["all", "upto", "current", "explode"] as FloorView[]).includes(p.floorView as FloorView) ? p.floorView! : "all";
    return { ...base, ...p, preset, hour, quality, floorView, toggles: { ...DEFAULT_TOGGLES, ...(p.toggles ?? {}) } };
  } catch {
    return base;
  }
}

/** WebGL can be off (old devices, some remote desktops, test runners): the 2D plan stays usable. */
export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch {
    return false;
  }
}

class ViewerBoundary extends Component<{ children: ReactNode; onRetry: () => void; revision: number }, { error: string | null }> {
  state = { error: null as string | null };

  static getDerivedStateFromError(e: Error) {
    return { error: e.message || "The 3D view stopped." };
  }

  componentDidUpdate(prev: { revision: number }) {
    if (prev.revision !== this.props.revision && this.state.error) this.setState({ error: null });
  }

  render() {
    if (this.state.error) {
      return (
        <Notice title="The 3D view could not be built">
          {this.state.error} The 2D plan is unaffected.
          <button type="button" className="mt-3 block rounded-md border border-line px-3 py-1.5 text-xs font-medium hover:bg-sunken"
            onClick={() => { this.setState({ error: null }); this.props.onRetry(); }}>Try again</button>
        </Notice>
      );
    }
    return this.props.children;
  }
}

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex h-full items-center justify-center bg-sunken/50 p-6 text-center">
      <div className="max-w-sm text-sm">
        <p className="font-medium text-ink">{title}</p>
        <div className="mt-1 text-muted">{children}</div>
      </div>
    </div>
  );
}

export default function Live3DView(props: Live3DViewProps) {
  const [supported] = useState(webglAvailable);
  const [attempt, setAttempt] = useState(0);
  if (!supported) {
    return (
      <Notice title="3D needs WebGL">
        This browser or device has WebGL switched off, so the live 3D view cannot run here. The 2D plan, checks and
        exports all work. Try a current Chrome, Edge, Firefox or Safari with hardware acceleration on.
      </Notice>
    );
  }
  return (
    <ViewerBoundary key={attempt} onRetry={() => setAttempt((a) => a + 1)} revision={props.revision}>
      <Viewer {...props} />
    </ViewerBoundary>
  );
}

/** A photo being made, or made. */
type PhotoState =
  | { phase: "tracing"; progress: PhotoProgress; finishNow: boolean }
  | { phase: "snapshot"; note: string }
  | { phase: "done"; jpeg: string; note: string | null };

type Menu = "go" | "show" | "time" | "views" | "more";

/** How much the toolbar shows: every label; icons for the view modes but the one in use, and for time and views; or
 * the view modes in a list and the rarer tools in "More". */
export type Density = "full" | "compact" | "narrow";
export function densityFor(width: number): Density {
  return width >= 1180 ? "full" : width >= 760 ? "compact" : "narrow";
}

const NO_DESIGN = emptyDesign();

function Viewer({
  plan, revision, level, onLevel, selectedRoom, onSelectRoom, unit, title, selection = null, onSelect, design, onStorey, presentation,
  views, onSaveView, onDeleteView, overlay, tools, canvasOverlay,
}: Live3DViewProps) {
  const [prefs, setPrefs] = useState<Prefs>(loadPrefs);
  const [mode, setMode] = useState<Mode>("exterior");
  const [focus, setFocus] = useState(level);
  const [resetKey, setResetKey] = useState(0);
  // the Top view's zoom / turn / tilt buttons, passed to its camera
  const [topCommands, setTopCommands] = useState<TopCommand[]>([]);
  const top = (action: TopAction) => setTopCommands((cs) => [...cs.slice(-15), { action, n: (cs[cs.length - 1]?.n ?? 0) + 1 }]);
  const [lost, setLost] = useState(false);
  const [menu, setMenu] = useState<Menu | null>(null);
  const anchors = {
    go: useRef<HTMLButtonElement>(null), time: useRef<HTMLButtonElement>(null), show: useRef<HTMLButtonElement>(null),
    views: useRef<HTMLButtonElement>(null), more: useRef<HTMLButtonElement>(null),
  };
  // how much the toolbar can show, from the viewer's own width (the panel beside it takes a share of the window)
  const bar = useRef<HTMLDivElement>(null);
  const [density, setDensity] = useState<Density>("full");
  const [boxWidth, setBoxWidth] = useState(0);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => {
      setBoxWidth(e.contentRect.width);
      setDensity(densityFor(e.contentRect.width));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // whatever the width says, a row that still does not fit steps down (longer labels, an extra workspace tool)
  useLayoutEffect(() => {
    const el = bar.current;
    if (el && boxWidth > 0 && el.scrollWidth > el.clientWidth + 1 && density !== "narrow") setDensity(density === "full" ? "compact" : "narrow");
  }, [density, boxWidth]);
  const cameraApi = useRef<CameraApi | null>(null);
  const [viewName, setViewName] = useState("");
  // the side of the building framed outside (null: the usual three-quarter view from the road)
  const [view, setView] = useState<View | null>(null);
  // the room the interior camera stands in: set on entering the view and by "Go to", never by clicking around
  const [inside, setInside] = useState<string | null>(selectedRoom);
  const [teleport, setTeleport] = useState<Teleport | null>(null);
  const [walkRoom, setWalkRoom] = useState<RoomInfo | null>(null);
  const [walkHint, setWalkHint] = useState(false);
  const jumps = useRef(0);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [photo, setPhoto] = useState<PhotoState | null>(null);
  const [full, setFull] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const walk = useRef<WalkInput>({ forward: 0, turn: 0, strafe: 0 });
  const [running, setRunning] = useState(false);
  const touchUI = useTouchUI();
  const [liftOpen, setLiftOpen] = useState(false);
  const pose = useRef<CameraPose>({ x: 0, z: 0, yaw: 0 });

  useEffect(() => {
    try { localStorage.setItem(PREFS, JSON.stringify(prefs)); } catch { /* a convenience only */ }
  }, [prefs]);
  useEffect(() => {
    const sync = () => setFull(document.fullscreenElement === box.current && !!box.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);

  // the 2D sheet's floor and the 3D focus follow each other (a repeated floor maps to its first storey)
  const levelOf = useRef(new Map<number, number>());
  useEffect(() => {
    // keep a chosen storey of a repeated typical floor when the 2D sheet shows that floor
    setFocus((f) => (levelOf.current.get(f) === level ? f : level));
  }, [level]);

  // the model follows the plan revision; while a new one builds, the old one stays on screen
  const shown = useDeferredValue({ plan, revision });
  const updating = shown.revision !== revision || shown.plan !== plan;
  const cutting = cutsOpen(mode);
  const model = useMemo(
    () => buildModel(shown.plan, { cut: cutting ? { storey: focus, height: cutHeight(mode) } : null }),
    [shown.plan, cutting, focus, mode],
  );
  // the look: the design's theme style (else the style chosen here), its finishes resolved per part and storey;
  // merged groups are cached, so a finish change re-merges only the groups it touches
  const doc = design ?? NO_DESIGN;
  const preset: Preset = (doc.theme && THEME_BY_ID.get(doc.theme)?.preset) || prefs.preset;
  const library = useMemo(() => new MaterialLibrary(preset), [preset]);
  useEffect(() => () => library.dispose(), [library]);
  const cache = useRef<MergeCache | null>(null);
  cache.current ??= new MergeCache();
  useEffect(() => () => cache.current?.dispose(), []);
  // the design's furniture on top of the generated model (moved, turned, swapped, removed, added pieces)
  const edited = useMemo(() => applyFurniture(model, shown.plan, doc), [model, shown.plan, doc]);
  const resolve = useMemo(() => makeResolver(doc, shown.plan, edited), [doc, shown.plan, edited]);
  // furniture models draw themselves (see Scene); their boxes stand in where models are not drawn
  // (the street round the plot is drawn by the scene, a neighbour at a time, so one in the way can be hidden)
  // Realistic: the door leaves as the panelled doors modelled in Blender (see doors.ts)
  const realistic = presentation === "realistic";
  const drawn = useMemo(() => (realistic ? withDoorModels(edited) : edited), [realistic, edited]);
  const merged = useMemo(() => mergeResolved(drawn, drawn.parts, resolve, cache.current!), [drawn, resolve]);
  const materials = useMemo(() => {
    for (const id of merged.materials) library.get(id);
    return library.all();
  }, [merged, library]);
  useEffect(() => library.prune(merged.materials), [library, merged]);
  const light = useMemo(() => daylight(prefs.hour), [prefs.hour]);
  // Realistic presentation: the high settings whatever the quality chosen in Show, polished materials, bloom on
  // lamps; stepped down on a weak device or when frames get slow (see realism.ts)
  const [reduced, setReduced] = useState(() => weakDevice());
  const quality: Quality = realistic ? (reduced ? "standard" : "high") : prefs.quality;
  const maxAniso = useRef(8);
  useEffect(() => library.applyLighting(light.lamps), [library, materials, light.lamps]);
  // the 2k textures too, except on a weak device (memory), which keeps the standard maps
  useEffect(() => applyRealism(materials, realistic, maxAniso.current, !weakDevice()), [materials, realistic]);

  const storeys = edited.storeys;
  levelOf.current = new Map(storeys.map((s) => [s.storey, s.level]));
  const focusStorey = storeys.some((s) => s.storey === focus) ? focus : storeys[0].storey;
  const setStorey = (s: number) => {
    setFocus(s);
    const st = storeys.find((x) => x.storey === s);
    if (st && onLevel) onLevel(st.level);
  };
  const toggle = (k: keyof Toggles) => setPrefs((p) => ({ ...p, toggles: { ...p.toggles, [k]: !p.toggles[k] } }));
  const layerOn = (layer: Layer) => {
    const t = LAYER_TOGGLE[layer];
    return t ? prefs.toggles[t] : true;
  };
  const openMenu = (m: Menu) => setMenu((cur) => (cur === m ? null : m));
  useEffect(() => { onStorey?.(focusStorey); }, [focusStorey, onStorey]);
  // the Top view is of one floor, the one chosen; walking and standing in a room draw every floor
  const floorView: FloorView = floorViewFor(mode, prefs.floorView);
  // looking at the house from outside (orbit views), not standing in it
  const outdoors = mode !== "interior" && !onFoot(mode);
  const saveView = () => {
    const cam = cameraApi.current?.capture();
    if (!cam || !onSaveView) return;
    const name = viewName.trim() || `View ${(views?.length ?? 0) + 1}`;
    onSaveView({ id: `v${Date.now().toString(36)}`, name: name.slice(0, 60), mode, storey: focusStorey, position: cam.position, target: cam.target });
    setViewName("");
  };
  const openView = (v: SavedView) => {
    setMenu(null);
    const m = (MODES.some((x) => x.value === v.mode) ? v.mode : "exterior") as Mode;
    if (storeys.some((s) => s.storey === v.storey)) setStorey(v.storey);
    if (m !== mode) setMode(onFoot(m) || m === "interior" ? "exterior" : m);
    cameraApi.current?.restore(v.position, v.target);
  };

  const download = async () => {
    setExporting(true);
    setExportError(null);
    let scene: THREE.Scene | null = null;
    try {
      scene = exportScene(drawn, materials, layerOn, resolve);
      const glb = await exportGlb(scene);
      const url = URL.createObjectURL(new Blob([glb], { type: "model/gltf-binary" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${title.replace(/[^\w.-]+/g, "_")}_v${shown.revision}.glb`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      setExportError(e instanceof Error ? e.message : "The 3D export failed.");
    } finally {
      if (scene) disposeScene(scene);
      setExporting(false);
    }
  };

  const takePhoto = () => {
    setMenu(null);
    setPhoto({ phase: "tracing", progress: { samples: 0, target: PHOTO_SAMPLES[quality] }, finishNow: false });
  };
  const savePhoto = (jpeg: string) => {
    const a = document.createElement("a");
    a.href = jpeg;
    a.download = `${title.replace(/[^\w.-]+/g, "_")}_v${shown.revision}_photo.jpg`;
    a.click();
  };
  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen?.();
    else void box.current?.requestFullscreen?.().catch(() => undefined);
  };

  const changeMode = (m: Mode) => {
    if (m === "interior") setInside(selectedRoom);
    if (m === "exterior") setView(null);
    if (onFoot(m)) setWalkHint(true);
    setMode(m);
  };
  useEffect(() => {
    if (!walkHint) return;
    const t = setTimeout(() => setWalkHint(false), 7000);
    return () => clearTimeout(t);
  }, [walkHint]);

  // "Go to": a side of the building or a room; walking, it moves the walker there
  const walkTo = (storey: number, spot: Spot) => {
    if (storey !== focusStorey) setStorey(storey);
    jumps.current += 1;
    setTeleport({ ...spot, storey, n: jumps.current });
  };
  const goSide = (side: View) => {
    setMenu(null);
    if (onFoot(mode) && side !== "above" && side !== "street") {
      const ground = storeys.some((s) => s.storey === 0) ? 0 : storeys[0].storey;
      walkTo(ground, outsideSpot(edited, shown.plan.plot.road_side, side));
      return;
    }
    setMode("exterior");
    setView(side);
    setResetKey((k) => k + 1);
  };
  const goRoom = (room: RoomInfo) => {
    setMenu(null);
    if (onFoot(mode)) {
      walkTo(room.storey, roomSpot(edited, room));
      return;
    }
    if (room.storey !== focusStorey) setStorey(room.storey);
    setInside(room.id);
    onSelectRoom(room.id, room.level);
    setMode("interior");
    setResetKey((k) => k + 1);
  };
  const goRooms = edited.rooms.filter((r) => r.storey === focusStorey && !HIDDEN_ROOMS.has(r.type));
  const byUnit = new Map<string, RoomInfo[]>();
  for (const r of goRooms) byUnit.set(r.unit ?? "", [...(byUnit.get(r.unit ?? "") ?? []), r]);
  // on the stairs, walking: up or down a floor
  const stairUp = walkRoom?.type === "staircase" ? storeys.find((s) => s.storey === focusStorey + 1) : undefined;
  const stairDown = walkRoom?.type === "staircase" ? storeys.find((s) => s.storey === focusStorey - 1) : undefined;
  const climb = (to: number) => {
    const spot = walkRoom && stairArrival(edited, walkRoom, to);
    if (spot) walkTo(to, spot);
  };
  // at the lift: its hall on this floor, and every floor it serves
  const landing = onFoot(mode) ? liftLanding(edited, focusStorey) : null;
  const atLift = !!landing && walkRoom?.id === landing.hall.id;
  const liftFloors = storeys.filter((s) => liftLanding(edited, s.storey));
  const ride = (to: number) => {
    const spot = liftArrival(edited, to);
    setLiftOpen(false);
    if (spot) walkTo(to, spot);
  };
  // what E (the action button) does here: the lift (up a floor, back to the lowest from the top), else the stairs
  const nextLift = liftFloors.find((s) => s.storey > focusStorey) ?? liftFloors.find((s) => s.storey !== focusStorey);
  const action = atLift && nextLift ? { label: `Lift to ${storeyName(nextLift.storey)}`, run: () => ride(nextLift.storey) }
    : stairUp ? { label: `Up to ${storeyName(stairUp.storey)}`, run: () => climb(stairUp.storey) }
      : stairDown ? { label: `Down to ${storeyName(stairDown.storey)}`, run: () => climb(stairDown.storey) } : null;
  const actionRef = useRef(action);
  actionRef.current = action;
  useEffect(() => {
    if (!onFoot(mode)) return;
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.code !== "KeyE" || e.repeat || (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
      actionRef.current?.run();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [mode]);
  useEffect(() => { walk.current.run = running ? 1 : 0; }, [running]);
  useEffect(() => { if (!atLift) setLiftOpen(false); }, [atLift]);

  // walking: the controls of this device (keyboard on a laptop or desktop, the on-screen ones on a phone or tablet)
  const hint = mode === "walk"
    ? touchUI ? "Drag to look around · joystick to walk · Run to go faster · E for the lift or stairs"
      : "Drag to look around · W A S D or arrow keys to walk · ← → to turn · E for the lift or stairs · Shift to run"
    : mode === "character"
      ? touchUI ? "Joystick to walk the character · drag to turn the camera · Run to go faster · E for the lift or stairs"
        : "W A S D to walk the character · drag to turn the camera round it · scroll to zoom · E for the lift or stairs · Shift to run"
      : MODES.find((m) => m.value === mode)!.hint;
  const tracing = photo?.phase === "tracing";
  const busy = photo !== null && photo.phase !== "done";
  const night = light.lamps > 0.5;
  const minimapRoom = onFoot(mode) ? walkRoom?.id ?? null : mode === "interior" ? inside : selectedRoom;

  return (
    <div ref={box} className="relative flex h-full flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-card">
      {/* toolbar, one row: what to look at (view modes) · where and when (go to, time, show, views, the workspace's
          tools) · what to take away (photo, GLB) and the camera's own buttons. Narrower viewers drop the labels, then
          move the view modes into a list and the rarer tools into "More" (the row never wraps). */}
      <div ref={bar} className="relative z-20 flex h-12 shrink-0 items-center gap-1.5 border-b border-line bg-surface px-2" role="toolbar" aria-label="3D view tools">
        {density === "narrow" ? (
          <Select aria-label="3D view mode" value={mode} onChange={(e) => changeMode(e.target.value as Mode)} className="!h-8 !w-[7.5rem] shrink-0 !py-0 !pl-2 !text-xs">
            {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </Select>
        ) : (
          <Segmented ariaLabel="3D view" size="sm" nowrap value={mode} onChange={changeMode} className="shrink-0"
            options={MODES.map((m) => ({
              value: m.value, name: density === "full" || m.value === mode ? undefined : m.label, hint: `${m.label}: ${m.hint}`,
              label: <span className="flex items-center gap-1">{m.icon}{(density === "full" || m.value === mode) && <span>{m.label}</span>}</span>,
            }))} />
        )}
        <ToolDivider />
        <div className="relative">
          <ToolButton ref={anchors.go} aria-expanded={menu === "go"} aria-haspopup="menu" onClick={() => openMenu("go")} active={menu === "go"}
            aria-label={density === "narrow" ? "Go to" : undefined} compact={density === "narrow"} icon={<MapPin className="h-3.5 w-3.5" aria-hidden />}>
            {density !== "narrow" && "Go to"}
          </ToolButton>
          <Popover open={menu === "go"} onClose={() => setMenu(null)} anchor={anchors.go} label="Go to" role="menu" width="w-64">
            <p className="px-1.5 pb-1 pt-0.5 section-label">Outside</p>
            {SIDES.map((s) => (
              <button key={s} type="button" role="menuitem" onClick={() => goSide(s)}
                className="flex w-full items-center justify-between rounded-md px-1.5 py-1.5 text-left hover:bg-sunken">
                <span>{SIDE_NAMES[s]}</span>
                <span className="capitalize text-muted">{sideCompass(shown.plan.plot.road_side, s)}</span>
              </button>
            ))}
            {!onFoot(mode) && (
              <>
                <button type="button" role="menuitem" onClick={() => goSide("street")}
                  className="flex w-full items-center justify-between rounded-md px-1.5 py-1.5 text-left hover:bg-sunken">
                  <span>Street view</span><span className="text-muted">from across the road</span>
                </button>
                <button type="button" role="menuitem" onClick={() => goSide("above")}
                  className="flex w-full items-center rounded-md px-1.5 py-1.5 text-left hover:bg-sunken">From above</button>
              </>
            )}
            <p className="mt-1.5 border-t border-line px-1.5 pb-1 pt-2 section-label">Rooms · {storeyName(focusStorey)}</p>
            {[...byUnit.entries()].map(([u, rooms]) => (
              <div key={u || "home"}>
                {byUnit.size > 1 && u && <p className="px-1.5 pt-1 text-2xs text-muted">{u === "common" ? "Common areas" : u}</p>}
                {rooms.map((r) => (
                  <button key={r.id} type="button" role="menuitem" onClick={() => goRoom(r)}
                    className={cx("flex w-full items-center rounded-md px-1.5 py-1.5 text-left hover:bg-sunken", r.id === selectedRoom && "font-medium text-accent")}>
                    {r.name}
                  </button>
                ))}
              </div>
            ))}
            {storeys.length > 1 && <p className="px-1.5 pt-1.5 text-2xs text-muted">Rooms on other floors: choose the floor first.</p>}
          </Popover>
        </div>
        {!design && density === "full" && (
          <label className="flex shrink-0 items-center gap-1 text-xs" title={PRESETS.find((x) => x.value === prefs.preset)?.hint}>
            <Palette className="h-3.5 w-3.5 text-muted" aria-hidden />
            <Select aria-label="Style" value={prefs.preset} onChange={(e) => setPrefs((p) => ({ ...p, preset: e.target.value as Preset }))} className="!h-8 !w-auto !py-0 text-xs">
              {PRESETS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
            </Select>
          </label>
        )}
        <div className="relative">
          <Tooltip text={`Time of day: ${clockLabel(prefs.hour)}`}>
            <ToolButton ref={anchors.time} aria-expanded={menu === "time"} onClick={() => openMenu("time")} active={menu === "time"}
              aria-label={`Time of day, ${clockLabel(prefs.hour)}`} compact
              icon={night ? <Moon className="h-3.5 w-3.5" aria-hidden /> : <SunIcon className="h-3.5 w-3.5" aria-hidden />}>
              {density === "full" && <span className="tabular-nums">{clockLabel(prefs.hour)}</span>}
            </ToolButton>
          </Tooltip>
          <Popover open={menu === "time"} onClose={() => setMenu(null)} anchor={anchors.time} label="Time of day" width="w-72" className="p-3">
            <div className="flex items-center justify-between">
              <span className="font-medium">Time of day</span>
              <span className="tabular-nums text-muted">{clockLabel(prefs.hour)}</span>
            </div>
            <input type="range" aria-label="Time of day" min={HOURS[0]} max={HOURS[1]} step={0.25} value={prefs.hour}
              onChange={(e) => setPrefs((p) => ({ ...p, hour: Number(e.target.value) }))}
              className="mt-2 w-full accent-accent" />
            <div className="mt-2 flex flex-wrap gap-1">
              {TIMES.map((t) => (
                <button key={t.label} type="button" onClick={() => setPrefs((p) => ({ ...p, hour: t.hour }))} aria-pressed={Math.abs(prefs.hour - t.hour) < 0.01}
                  className={cx("rounded-md border px-2 py-0.5", Math.abs(prefs.hour - t.hour) < 0.01 ? "border-accent bg-accent-soft font-medium text-accent-ink" : "border-line hover:bg-sunken")}>
                  {t.label}
                </button>
              ))}
            </div>
            <p className="mt-2 text-2xs leading-snug text-muted">
              The sun moves over the plot as it really would: morning sun from the east, noon from the south, evening from
              the west. From sunset the lamps, the cove lights and the lit windows come on.
            </p>
          </Popover>
        </div>
        <div className="relative">
          <ToolButton ref={anchors.show} aria-expanded={menu === "show"} onClick={() => openMenu("show")} active={menu === "show"}
            aria-label={density === "narrow" ? "Show" : undefined} compact={density === "narrow"} icon={<Eye className="h-3.5 w-3.5" aria-hidden />}>
            {density !== "narrow" && "Show"}
          </ToolButton>
          <Popover open={menu === "show"} onClose={() => setMenu(null)} anchor={anchors.show} label="What to show" width="w-72">
            {!design && density !== "full" && (
              <label className="mb-1 block border-b border-line px-1.5 pb-2">
                <span className="text-muted">Style</span>
                <Select aria-label="Style (menu)" value={prefs.preset} onChange={(e) => setPrefs((p) => ({ ...p, preset: e.target.value as Preset }))} className="mt-1 !h-8 !py-0 text-xs">
                  {PRESETS.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
                </Select>
              </label>
            )}
            <p className="px-1.5 pb-1 pt-0.5 section-label">Parts of the model</p>
            <div className="grid grid-cols-2 gap-x-1">
              {TOGGLE_LABELS.map(([k, label]) => (
                <label key={k} className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-sunken">
                  <input type="checkbox" checked={prefs.toggles[k]} onChange={() => toggle(k)} className="accent-accent" /> {label}
                </label>
              ))}
              <label className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-sunken">
                <input type="checkbox" checked={prefs.minimap} onChange={() => setPrefs((p) => ({ ...p, minimap: !p.minimap }))} className="accent-accent" /> Minimap
              </label>
            </div>
            <hr className="my-1.5 border-line" />
            <div className="px-1.5 py-1">
              <span className="section-label">Rendering quality</span>
              <div className="mt-1">
                <Segmented ariaLabel="Quality" size="sm" value={prefs.quality} onChange={(v) => setPrefs((p) => ({ ...p, quality: v }))} options={QUALITIES} />
              </div>
              <p className="mt-1 text-2xs leading-snug text-muted">
                {presentation === "realistic" ? "Realistic presentation is on: it always uses the High settings." : "Performance only: Low suits phones; High sharpens shadows and edges on a fast computer."}
              </p>
            </div>
          </Popover>
        </div>
        {onSaveView && (
          <div className="relative">
            <Tooltip text="Saved camera views">
              <ToolButton ref={anchors.views} aria-expanded={menu === "views"} onClick={() => openMenu("views")} active={menu === "views"}
                aria-label={density !== "full" ? `Views${views?.length ? ` (${views.length})` : ""}` : undefined} compact={density !== "full"}
                icon={<Bookmark className="h-3.5 w-3.5" aria-hidden />}>
                {density === "full" ? `Views${views?.length ? ` (${views.length})` : ""}` : views?.length ? <span className="tabular-nums">{views.length}</span> : null}
              </ToolButton>
            </Tooltip>
            <Popover open={menu === "views"} onClose={() => setMenu(null)} anchor={anchors.views} label="Saved views" width="w-64">
              {views?.length ? views.map((v) => (
                <div key={v.id} className="flex items-center gap-1 rounded-md hover:bg-sunken">
                  <button type="button" onClick={() => openView(v)} className="min-w-0 flex-1 truncate px-1.5 py-1.5 text-left">
                    {v.name} <span className="text-muted">· {storeyName(v.storey)}</span>
                  </button>
                  <button type="button" aria-label={`Delete the view ${v.name}`} onClick={() => onDeleteView?.(v.id)} className="rounded p-1 text-muted hover:text-bad">
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )) : <p className="px-1.5 py-1 text-muted">No saved views yet. Frame the building as you like it, then save the view.</p>}
              <form className="mt-1.5 flex gap-1 border-t border-line pt-2" onSubmit={(e) => { e.preventDefault(); saveView(); }}>
                <input aria-label="Name of the view" value={viewName} onChange={(e) => setViewName(e.target.value)} maxLength={60}
                  placeholder={`View ${(views?.length ?? 0) + 1}`} className="h-8 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2" />
                <button type="submit" disabled={(views?.length ?? 0) >= 30 || onFoot(mode)}
                  title={onFoot(mode) ? "Leave the walkthrough to save a view" : undefined}
                  className="h-8 rounded-lg bg-accent px-2.5 font-medium text-white disabled:opacity-50">Save view</button>
              </form>
            </Popover>
          </div>
        )}
        {tools?.({ onFoot: onFoot(mode), compact: density !== "full" })}

        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          <Tooltip text="Render a near-photo still of this view (path traced: light bounces round the rooms)" align="end">
            <ToolButton primary onClick={takePhoto} disabled={busy || lost} compact={density === "narrow"} aria-label={density === "narrow" ? "Photo" : undefined}
              icon={<Camera className="h-3.5 w-3.5" aria-hidden />}>
              {density !== "narrow" && "Photo"}
            </ToolButton>
          </Tooltip>
          {density !== "narrow" ? (
            <>
              <Tooltip text="Download the 3D model (GLB) of what is shown" align="end">
                <ToolButton onClick={download} disabled={exporting} icon={exporting ? <Spinner className="h-3.5 w-3.5" /> : <Download className="h-3.5 w-3.5" aria-hidden />}>
                  GLB
                </ToolButton>
              </Tooltip>
              <ToolDivider className="mx-0.5" />
              <IconButton label="Reset camera" tip="Reset the camera to the view's starting point" onClick={() => setResetKey((k) => k + 1)}
                icon={<RotateCcw className="h-3.5 w-3.5" />} tipAlign="end" />
              <IconButton label={full ? "Leave full screen" : "Full screen"} onClick={toggleFull} pressed={full}
                icon={full ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />} tipAlign="end" />
            </>
          ) : (
            <div className="relative">
              <IconButton ref={anchors.more} label="More tools" aria-expanded={menu === "more"} aria-haspopup="menu" onClick={() => openMenu("more")}
                icon={<MoreHorizontal className="h-4 w-4" />} tipAlign="end" />
              <Popover open={menu === "more"} onClose={() => setMenu(null)} anchor={anchors.more} label="More tools" role="menu" align="end" width="w-56">
                <button type="button" role="menuitem" onClick={() => { setMenu(null); void download(); }} disabled={exporting}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left hover:bg-sunken disabled:opacity-50">
                  {exporting ? <Spinner className="h-3.5 w-3.5" /> : <Download className="h-3.5 w-3.5" aria-hidden />} Download GLB
                </button>
                <button type="button" role="menuitem" onClick={() => { setMenu(null); setResetKey((k) => k + 1); }}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left hover:bg-sunken"><RotateCcw className="h-3.5 w-3.5" aria-hidden /> Reset camera</button>
                <button type="button" role="menuitem" onClick={() => { setMenu(null); toggleFull(); }}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left hover:bg-sunken">
                  {full ? <Minimize2 className="h-3.5 w-3.5" aria-hidden /> : <Maximize2 className="h-3.5 w-3.5" aria-hidden />} {full ? "Leave full screen" : "Full screen"}
                </button>
              </Popover>
            </div>
          )}
        </div>
      </div>
      {exportError && (
        <div role="alert" className="flex items-center justify-between gap-2 border-b border-bad/30 bg-bad/5 px-3 py-1.5 text-xs text-bad">
          <span>The GLB export failed: {exportError}. Try again, or switch some parts off in Show to make the model smaller.</span>
          <button type="button" onClick={() => setExportError(null)} aria-label="Dismiss the export error" className="rounded p-0.5 hover:bg-bad/10"><X className="h-3.5 w-3.5" /></button>
        </div>
      )}

      {/* canvas */}
      <div className="relative min-h-0 flex-1 touch-none">
        {lost ? (
          <Notice title="The 3D view lost its graphics context">
            The browser reset the graphics card connection (often after sleep or with many tabs open).
            <button type="button" className="mt-3 block w-full rounded-md border border-line px-3 py-1.5 text-xs font-medium hover:bg-sunken"
              onClick={() => setLost(false)}>Restart the 3D view</button>
          </Notice>
        ) : (
          <Canvas shadows="soft" dpr={realistic ? (reduced ? [1, 1.25] : [1, 2]) : quality === "high" ? [1, 2] : quality === "standard" ? [1, 1.5] : [1, 1]}
            gl={{ antialias: quality !== "low", preserveDrawingBuffer: true }}
            aria-label={`3D model of ${title}, version ${shown.revision}`}
            onCreated={({ gl }) => {
              // Khronos PBR Neutral: true colours for plaster, timber and the sky photo, only highlights rolled off
              gl.toneMapping = NeutralToneMapping;
              maxAniso.current = gl.capabilities.getMaxAnisotropy();
              gl.domElement.addEventListener("webglcontextlost", (e) => { e.preventDefault(); setLost(true); });
            }}
            onPointerMissed={() => {
              if (onFoot(mode) || mode === "interior") return;
              onSelectRoom(null, storeys.find((s) => s.storey === focusStorey)?.level ?? 0);
              onSelect?.(null);
            }}>
            <CameraProbe api={cameraApi} />
            <Scene plan={shown.plan} model={drawn} merged={merged} materials={materials} mode={mode} daylight={light} floorView={floorView}
              overlay={overlay?.(edited)}
              toggles={prefs.toggles} focus={focusStorey} selected={selectedRoom} inside={inside} unit={unit} quality={quality} realistic={realistic} reduced={reduced} resolve={resolve} resetKey={resetKey} topCommands={topCommands}
              walk={walk} view={view} teleport={teleport} onWalkRoom={setWalkRoom} photo={busy} pose={pose} onWalkStorey={setStorey}
              selection={selection} onPickObject={(sel) => {
                if (!sel && (mode === "interior" || onFoot(mode))) return;
                onSelect?.(sel);
              }}
              onPick={(id, storey) => {
                // inside, a click on a wall or the sky keeps the room selected
                if (!id && (mode === "interior" || onFoot(mode))) return;
                onSelectRoom(id, storeys.find((s) => s.storey === storey)?.level ?? 0);
              }} />
            {/* contact shadows in corners and under furniture: what makes a real-time room read as real (not on low, nor while a
                photo is traced: the path tracer draws the frame itself) */}
            {realistic && !busy && (
              <PerformanceMonitor onDecline={() => setReduced(true)} onIncline={() => setReduced(weakDevice())} flipflops={3} />
            )}
            {/* Realistic: soft shadows that sharpen near what casts them and blur further away (PCSS) */}
            {realistic && <SoftShadows size={reduced ? 18 : 24} samples={reduced ? 6 : 12} focus={0.4} />}
            {!busy && quality !== "low" && (
              // a slower device keeps the Realistic look at a lower resolution (see the Canvas dpr), not the Standard one
              realistic ? (
                <EffectComposer multisampling={reduced ? 0 : 4}>
                  {/* outside, occlusion over a house's scale (eaves, sunshades, the plinth on the ground); inside, a room's */}
                  <N8AO aoRadius={outdoors ? 1.8 : 0.7} intensity={outdoors ? 2.2 : 2.6} distanceFalloff={outdoors ? 1.2 : 0.5} halfRes={reduced}
                    quality={reduced ? "medium" : "high"} />
                  {/* only what is brighter than white glows (lamps, lit glass at dusk): never the sky photo or sunlit walls */}
                  <Bloom mipmapBlur luminanceThreshold={1.05} luminanceSmoothing={0.1} intensity={0.2 + 0.6 * light.lamps} />
                </EffectComposer>
              ) : (
                <EffectComposer multisampling={quality === "high" ? 4 : 0}>
                  <N8AO aoRadius={0.6} intensity={2.2} distanceFalloff={0.5} halfRes={quality !== "high"} quality={quality === "high" ? "high" : "performance"} />
                </EffectComposer>
              )
            )}
            {tracing && (
              <PhotoRenderer target={photo.progress.target} finishNow={photo.finishNow} own={Object.values(materials)}
                onProgress={(progress) => setPhoto((p) => (p?.phase === "tracing" ? { ...p, progress } : p))}
                onDone={(jpeg) => setPhoto({ phase: "done", jpeg, note: null })}
                onError={(msg) => setPhoto({ phase: "snapshot", note: `Path tracing is not available on this device (${msg}); this is the live view instead.` })} />
            )}
            {photo?.phase === "snapshot" && (
              <SnapshotNow onDone={(jpeg) => setPhoto((p) => ({ phase: "done", jpeg, note: p?.phase === "snapshot" ? p.note : null }))} />
            )}
          </Canvas>
        )}

        {/* the Top view: which floor (each floor has its own plan from above) and the camera's buttons */}
        {mode === "top" && !lost && !busy && (
          <>
            {storeys.length > 1 && (
              <div role="radiogroup" aria-label="Floor seen from above" className="absolute left-3 top-3 flex flex-col gap-1 rounded-lg border border-line bg-surface/95 p-1 text-xs shadow-float">
                {[...storeys].reverse().map((s) => (
                  <button key={s.storey} type="button" role="radio" aria-checked={s.storey === focusStorey} onClick={() => setStorey(s.storey)}
                    className={cx("rounded-md px-2.5 py-1 text-left font-medium", s.storey === focusStorey ? "bg-accent text-white" : "hover:bg-sunken")}>
                    {storeyName(s.storey)}
                  </button>
                ))}
              </div>
            )}
            <div role="group" aria-label="Top view camera" className="absolute right-3 top-3 flex flex-col gap-1 rounded-lg border border-line bg-surface/95 p-1 shadow-float">
              <button type="button" onClick={() => top("zoom-in")} aria-label="Zoom in" title="Zoom in (or scroll where you want to look)" className="rounded-md p-1.5 hover:bg-sunken"><ZoomIn className="h-4 w-4" /></button>
              <button type="button" onClick={() => top("zoom-out")} aria-label="Zoom out" title="Zoom out" className="rounded-md p-1.5 hover:bg-sunken"><ZoomOut className="h-4 w-4" /></button>
              <span className="mx-1 border-t border-line" aria-hidden />
              <button type="button" onClick={() => top("turn-left")} aria-label="Turn left 90°" title="Turn the plan 90° (or drag sideways)" className="rounded-md p-1.5 hover:bg-sunken"><RotateCcw className="h-4 w-4" /></button>
              <button type="button" onClick={() => top("turn-right")} aria-label="Turn right 90°" title="Turn the plan 90° the other way" className="rounded-md p-1.5 hover:bg-sunken"><RotateCw className="h-4 w-4" /></button>
              <span className="mx-1 border-t border-line" aria-hidden />
              <button type="button" onClick={() => top("tilt")} aria-label="Tilt to see in 3D" title="Tilt: see the floor's walls and furniture in 3D (or drag up and down)" className="rounded-md px-1.5 py-1 text-2xs font-semibold hover:bg-sunken">3D</button>
              <button type="button" onClick={() => top("flat")} aria-label="Look straight down" title="Straight down, like the 2D plan" className="rounded-md px-1.5 py-1 text-2xs font-semibold hover:bg-sunken">2D</button>
              <span className="mx-1 border-t border-line" aria-hidden />
              <button type="button" onClick={() => toggle("labels")} aria-pressed={prefs.toggles.labels}
                aria-label={prefs.toggles.labels ? "Hide room names and sizes" : "Show room names and sizes"}
                title={prefs.toggles.labels ? "Hide the room names and sizes (also under Show)" : "Show the room names and sizes"}
                className={cx("rounded-md p-1.5", prefs.toggles.labels ? "bg-accent-soft text-accent-ink hover:bg-accent-soft/80" : "text-muted hover:bg-sunken")}>
                <Tag className="h-4 w-4" />
              </button>
            </div>
          </>
        )}

        {/* the minimap: where you are and which way you look */}
        {prefs.minimap && !lost && !busy && mode !== "top" && (
          <div className={cx("pointer-events-none absolute right-3 hidden sm:block", onFoot(mode) ? "top-14" : "top-3")}>
            <Minimap model={edited} storey={focusStorey} pose={pose} current={minimapRoom} roadSide={shown.plan.plot.road_side} onRoom={goRoom} />
          </div>
        )}
        {!prefs.minimap && !lost && !busy && mode !== "top" && (
          <button type="button" onClick={() => setPrefs((p) => ({ ...p, minimap: true }))} aria-label="Show the minimap" title="Show the minimap"
            className={cx("absolute right-3 hidden rounded-md border border-line bg-surface/90 p-1.5 shadow sm:block", onFoot(mode) ? "top-14" : "top-3")}>
            <MapIcon className="h-3.5 w-3.5" />
          </button>
        )}

        {onFoot(mode) && !lost && !busy && (
          <>
            {walkHint && (
              <div role="note" className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-lg border border-line bg-surface/95 px-4 py-2 text-center text-sm shadow">
                <span className="font-medium">{mode === "character" ? "Walk the character" : "Drag to look around"}</span>
                {mode === "character" ? (
                  <span className="block text-xs text-muted">
                    {touchUI ? "Joystick to walk · drag to turn the camera · Run to go faster" : "W A S D to walk · drag to turn the camera round · scroll to zoom · Shift to run"}
                  </span>
                ) : touchUI ? (
                  <span className="block text-xs text-muted">Joystick to walk · Run to go faster · E at the lift or the stairs</span>
                ) : (
                  <span className="block text-xs text-muted">W A S D or arrow keys to walk · ← → to turn · Shift to run · E at the lift</span>
                )}
                <span className="block text-xs text-muted">Walk up the stairs to the next floor · Go to: any room or side</span>
              </div>
            )}
            {walkRoom && (
              <div className="pointer-events-none absolute left-3 top-3 rounded-md bg-ink/75 px-2 py-1 text-2xs font-medium text-white">
                {walkRoom.name} · {storeyName(walkRoom.storey)}
              </div>
            )}
            {atLift && (
              <div className={cx("absolute left-1/2 flex max-w-[calc(100%-1.5rem)] -translate-x-1/2 flex-col items-center gap-1.5", touchUI ? "bottom-36" : "bottom-3")}>
                {liftOpen && (
                  <div role="menu" aria-label="Lift" className="flex flex-wrap justify-center gap-1 rounded-lg border border-line bg-surface/95 p-1.5 shadow-lg">
                    {liftFloors.map((s) => (
                      <button key={s.storey} type="button" role="menuitem" disabled={s.storey === focusStorey} onClick={() => ride(s.storey)}
                        className={cx("rounded-md px-2.5 py-1 text-xs font-medium", s.storey === focusStorey ? "bg-accent text-white" : "hover:bg-sunken")}>
                        {storeyName(s.storey)}
                      </button>
                    ))}
                  </div>
                )}
                <button type="button" onClick={() => setLiftOpen((v) => !v)} aria-expanded={liftOpen}
                  className="flex items-center gap-1 rounded-md border border-line bg-surface/95 px-3 py-1.5 text-xs font-medium shadow hover:bg-sunken">
                  <ArrowUpDown className="h-4 w-4" /> Take the lift
                </button>
              </div>
            )}
            {!atLift && !touchUI && (stairUp || stairDown) && (
              <div className="absolute bottom-3 left-1/2 flex -translate-x-1/2 gap-2">
                {stairUp && (
                  <button type="button" onClick={() => climb(stairUp.storey)}
                    className="flex items-center gap-1 rounded-md border border-line bg-surface/95 px-3 py-1.5 text-xs font-medium shadow hover:bg-sunken">
                    <ChevronsUp className="h-4 w-4" /> Up to {storeyName(stairUp.storey)}
                  </button>
                )}
                {stairDown && (
                  <button type="button" onClick={() => climb(stairDown.storey)}
                    className="flex items-center gap-1 rounded-md border border-line bg-surface/95 px-3 py-1.5 text-xs font-medium shadow hover:bg-sunken">
                    <ChevronsDown className="h-4 w-4" /> Down to {storeyName(stairDown.storey)}
                  </button>
                )}
              </div>
            )}
            {/* phones and tablets: a joystick, the action button (E) and run; laptops and desktops use the keyboard */}
            {touchUI && (
              <>
                <div className="absolute bottom-3 left-3" aria-label="Walk controls">
                  <Joystick walk={walk} />
                </div>
                <div className="absolute bottom-3 right-3">
                  <ActionButtons action={action?.label ?? null} onAction={() => action?.run()} running={running} onRun={() => setRunning((v) => !v)} />
                </div>
              </>
            )}
            {!touchUI && action && (
              <div className="pointer-events-none absolute bottom-3 right-3 rounded-md bg-ink/75 px-2 py-1 text-2xs font-medium text-white">
                Press <kbd className="rounded bg-white/20 px-1">E</kbd>: {action.label}
              </div>
            )}
            <button type="button" onClick={() => changeMode("exterior")}
              className="absolute right-3 top-3 flex items-center gap-1 rounded-md border border-line bg-surface/95 px-2.5 py-1.5 text-xs font-medium shadow">
              <LogOut className="h-3.5 w-3.5" /> Exit walkthrough
            </button>
          </>
        )}

        {/* the workspace's chip for the selected object (what is selected, move it, open its details) */}
        {canvasOverlay && !onFoot(mode) && !lost && !busy && (
          <div className="absolute bottom-3 left-3 z-10 max-w-[calc(100%-1.5rem)]">{canvasOverlay}</div>
        )}
        {/* a new plan version is being built: the last one stays on screen meanwhile */}
        {updating && !lost && (
          <div role="status" className="pointer-events-none absolute left-1/2 top-3 z-10 flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-surface/95 px-3 py-1 text-xs font-medium shadow-float">
            <Spinner className="h-3.5 w-3.5" /> Updating the 3D model to version {revision}…
          </div>
        )}

        {/* a photo in the making: the view is held still until it is done */}
        {busy && (
          <div className="absolute inset-0 z-10 flex items-end justify-center bg-transparent p-4" role="status" aria-live="polite">
            <div className="w-full max-w-sm rounded-lg border border-line bg-surface/95 p-3 text-xs shadow-lg">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 font-medium"><Spinner className="h-3.5 w-3.5" /> Rendering the photo…</span>
                {tracing && <span className="tabular-nums text-muted">{photo.progress.samples} / {photo.progress.target}</span>}
              </div>
              {tracing && (
                <>
                  <div className="mt-2 h-1.5 overflow-hidden rounded bg-sunken">
                    <div className="h-full bg-accent transition-[width]" style={{ width: `${Math.min(100, (100 * photo.progress.samples) / photo.progress.target)}%` }} />
                  </div>
                  <p className="mt-1.5 text-2xs text-muted">
                    {photo.progress.samples === 0
                      ? "Preparing the renderer: the first photo takes up to a minute while the graphics card gets ready."
                      : "The picture sharpens as light is traced. Save now keeps it as it is."}
                  </p>
                  <div className="mt-2 flex justify-end gap-1.5">
                    <button type="button" onClick={() => setPhoto(null)} className="rounded-md border border-line px-2.5 py-1 font-medium hover:bg-sunken">Cancel</button>
                    <button type="button" onClick={() => setPhoto((p) => (p?.phase === "tracing" ? { ...p, finishNow: true } : p))}
                      className="rounded-md bg-accent px-2.5 py-1 font-medium text-white hover:bg-accent/90">Save now</button>
                  </div>
                </>
              )}
            </div>
          </div>
        )}
        {photo?.phase === "done" && (
          <div className="absolute inset-0 z-20 flex items-center justify-center bg-ink/60 p-4" role="dialog" aria-modal="true" aria-label="Photo">
            <div className="flex max-h-full w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-pop">
              <div className="flex items-center justify-between border-b border-line px-3 py-2 text-sm">
                <span className="font-medium">Photo · {clockLabel(prefs.hour)} · {PRESETS.find((x) => x.value === prefs.preset)?.label}</span>
                <button type="button" onClick={() => setPhoto(null)} aria-label="Close the photo" className="rounded p-1 hover:bg-sunken"><X className="h-4 w-4" /></button>
              </div>
              <img src={photo.jpeg} alt={`Rendered photo of ${title}`} className="min-h-0 flex-1 object-contain" />
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-3 py-2 text-xs">
                <span className="text-muted">{photo.note ?? "Concept visualisation: materials and furniture are indicative."}</span>
                <span className="flex gap-1.5">
                  <button type="button" onClick={() => setPhoto(null)} className="rounded-md border border-line px-2.5 py-1 font-medium hover:bg-sunken">Close</button>
                  <button type="button" onClick={() => savePhoto(photo.jpeg)}
                    className="flex items-center gap-1 rounded-md bg-accent px-2.5 py-1 font-medium text-white hover:bg-accent/90">
                    <Download className="h-3.5 w-3.5" /> Download JPG
                  </button>
                </span>
              </div>
            </div>
          </div>
        )}
      </div>

      {storeys.length > 1 && (
        <FloorBar storeys={storeys} focus={focusStorey} onFocus={setStorey} view={mode === "top" ? floorViewFor(mode, prefs.floorView) : prefs.floorView}
          onView={(v) => setPrefs((p) => ({ ...p, floorView: v }))} disabled={onFoot(mode) || mode === "interior" || mode === "top"}
          disabledHint={mode === "top" ? "The Top view shows one floor at a time: choose it here or on the view" : undefined} />
      )}

      {/* status: which version the 3D shows and whether it matches the plan; how to move in this view */}
      {/* on a phone the line shows only while the 3D catches up with the plan: the height goes to the view */}
      <div className={cx("flex items-center gap-3 whitespace-nowrap border-t border-line bg-surface px-3 py-1 text-2xs text-muted", !updating && "max-md:hidden")}>
        <span className="flex shrink-0 items-center gap-1.5">
          <span className={cx("h-1.5 w-1.5 rounded-full", updating ? "bg-warn" : "bg-ok")} aria-hidden />
          3D · version {shown.revision} · {updating ? "updating…" : "matches the plan"}
          {realistic && (
            <span title="Real-time rendering with polished materials, full-resolution shading and bloom. For a path-traced still, use Photo.">
              · Realistic{reduced ? " (reduced for this device)" : ""}
            </span>
          )}
        </span>
        <span className="hidden min-w-0 flex-1 truncate text-center lg:inline" title={hint}>{hint}</span>
        <span className="ml-auto hidden shrink-0 sm:inline">Concept visualisation, not a construction model</span>
      </div>
    </div>
  );
}
