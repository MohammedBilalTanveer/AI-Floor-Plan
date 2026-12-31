// Everything inside the 3D canvas: the sky and its light at the chosen time of day, the building's merged meshes
// (copies of a typical floor share their geometry), the furniture models, the lamps, the selected room's highlight,
// room labels, the camera for each view mode, and the walkthrough.

import { Environment, Html, Lightformer, Line, Sky } from "@react-three/drei";
import { type ThreeEvent, useFrame, useThree } from "@react-three/fiber";
import { type MutableRefObject, type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { formatArea, formatLength } from "../../lib/format";
import type { BuildingPlan, Unit } from "../../lib/types";
import { placeModel, type Sky as SkyAsset, useModels, useSky } from "./assets";
import type { BuiltModel, Layer, Part, RoomInfo } from "./model";
import { boxesGeometry, type MergedMesh, mergeParts, partAt } from "./mesh";
import type { MergedScene } from "./design/merge";
import { partsOfSelection, type SceneSelection, selectionOf } from "./identity";

import { CameraRig, type Teleport, TOP, type TopCommand, type WalkInput } from "./CameraRigs";
import type { Daylight } from "./daylight";
import { cutsOpen, onFoot, sideVectors, type Mode, type View } from "./navigation";
import { NO_PHOTO } from "./Photo";
import { RoomProbe } from "./RoomProbe";
import { dressDoor } from "./doors";
import { dressFurniture } from "./furnitureFinish";
import { FloorMirror } from "./FloorMirror";
import type { Resolver } from "./design/resolve";

export type { Mode, View } from "./navigation";
export { framing } from "./navigation";
export type { Teleport, TopAction, TopCommand, WalkInput } from "./CameraRigs";
/** low: phones and old laptops (no ambient occlusion, smaller shadows, furniture models on the floor in focus only) */
export type Quality = "low" | "standard" | "high";

/** Where the camera stands and looks, for the minimap (scene metres; yaw 0 looks north, -Z). */
export interface CameraPose { x: number; z: number; yaw: number }

export interface Toggles {
  roof: boolean;
  ceilings: boolean;
  extWalls: boolean;
  intWalls: boolean;
  doors: boolean;
  windows: boolean;
  furniture: boolean;
  labels: boolean;
  site: boolean;
}

export const LAYER_TOGGLE: Record<Layer, keyof Toggles | null> = {
  site: "site", context: "site", plinth: null, slab: null, floor: null, ceiling: "ceilings", roof: "roof",
  ext_wall: "extWalls", int_wall: "intWalls", door: "doors", window: "windows", glass: "windows", stair: null, furniture: "furniture",
};

/** Which floors are drawn: all of them, those up to the floor in focus, the floor in focus only, or all of them pulled
 * apart vertically (exploded) so every floor can be seen at once. */
export type FloorView = "all" | "upto" | "current" | "explode";

/** The floors drawn in a mode, given the choice on the floor bar: walking and standing in a room draw every floor; the
 * Top view one floor, the one in focus (each floor has its own view from above); the other views as chosen. */
export function floorViewFor(mode: Mode, chosen: FloorView): FloorView {
  return onFoot(mode) || mode === "interior" ? "all" : mode === "top" ? "current" : chosen;
}

/** Storeys drawn in a mode: everything outside; up to the floor in focus when looking into it (or as ``floorView`` asks). */
export function visibleStoreys(model: BuiltModel, mode: Mode, focus: number, floorView: FloorView = "all"): Set<number> {
  const cutting = cutsOpen(mode);
  if (floorView === "current") return new Set(model.storeys.filter((s) => s.storey === focus).map((s) => s.storey));
  const upto = cutting || floorView === "upto";
  return new Set(model.storeys.filter((s) => !upto || s.storey <= focus).map((s) => s.storey));
}

/** How far each storey is lifted when the floors are pulled apart (metres; 0 when not exploded). */
export function explodeLift(model: BuiltModel, floorView: FloorView, mode: Mode): (storey: number) => number {
  if (floorView !== "explode" || onFoot(mode) || mode === "interior") return () => 0;
  const gap = model.heights.storey * 0.9;
  const order = new Map(model.storeys.map((s, i) => [s.storey, i]));
  return (storey: number) => (order.get(storey) ?? 0) * gap;
}

export interface SceneProps {
  plan: BuildingPlan;
  model: BuiltModel;
  /** the building's merged meshes with their finishes (design/merge.ts) */
  merged: MergedScene;
  /** every material in use, by id (base keys and design finishes) */
  materials: Record<string, THREE.MeshStandardMaterial>;
  mode: Mode;
  daylight: Daylight;
  toggles: Toggles;
  focus: number;
  selected: string | null;
  /** the room the interior camera stands in */
  inside: string | null;
  onPick: (roomId: string | null, storey: number) => void;
  /** the object clicked (a wall, a door's leaf, a floor, a furniture item ...), or null on empty space */
  onPickObject?: (selection: SceneSelection | null) => void;
  /** the object selected (highlighted with an overlay; its materials never change) */
  selection?: SceneSelection | null;
  unit: Unit;
  quality: Quality;
  /** the Realistic presentation (indoors: the room's own light and reflections, see RoomProbe; soft shadows) */
  realistic?: boolean;
  /** Realistic on a slower device: lighter reflections */
  reduced?: boolean;
  /** each part's finish on each storey (the design), for the floor mirror */
  resolve?: Resolver;
  /** a photo is being made: labels stay off the picture */
  photo?: boolean;
  /** written every frame with the camera's place (the minimap reads it) */
  pose?: MutableRefObject<CameraPose>;
  /** bumped to frame the building again */
  resetKey: number;
  /** the Top view's zoom / turn / tilt buttons pressed so far */
  topCommands?: TopCommand[];
  /** which floors are drawn (all, up to the floor in focus, that floor only, pulled apart) */
  floorView?: FloorView;
  /** drawn over the scene in the selected storey's frame (drag previews and handles) */
  overlay?: ReactNode;
  walk: MutableRefObject<WalkInput>;
  /** a side of the building chosen in the "Go to" menu (exterior) */
  view: View | null;
  /** a jump of the walker (the "Go to" menu, the stairs) */
  teleport: Teleport | null;
  /** the room the walker is in */
  onWalkRoom?: (room: RoomInfo | null) => void;
  /** the walker reached another storey on the stairs */
  onWalkStorey?: (storey: number) => void;
}

/** Beyond this many furniture models in view, only the floor in focus gets models (the rest keep boxes). */
const MODEL_BUDGET = 400;

export function Scene(p: SceneProps) {
  const { model, merged, materials, mode, toggles, focus, daylight: d } = p;
  const floorView = p.floorView ?? "all";
  const shown = visibleStoreys(model, mode, focus, floorView);
  const lift = explodeLift(model, floorView, mode);
  const top = model.storeys[model.storeys.length - 1]?.storey ?? 0;
  const sky = useSky(d.sky);
  const cutting = cutsOpen(mode);
  const roofOn = toggles.roof && !cutting && shown.size === model.storeys.length && floorView !== "upto";
  const skyColor = d.skyColor;
  // the haze takes the sky's colour at the horizon, dimmed with the sky after sunset
  const haze = useMemo(() => (sky ? sky.horizon.clone().multiplyScalar(d.backgroundIntensity) : new THREE.Color(skyColor)), [sky, d.backgroundIntensity, skyColor]);
  const size = Math.max(model.bounds.max[0] - model.bounds.min[0], model.bounds.max[2] - model.bounds.min[2], model.bounds.max[1] - model.bounds.min[1]);
  const H = model.heights.storey;

  const layerOn = (layer: Layer) => {
    if (layer === "roof") return roofOn;
    const t = LAYER_TOGGLE[layer];
    // looking down into a cut floor, ceilings would hide it
    if (layer === "ceiling" && cutting) return false;
    return t ? toggles[t] : true;
  };

  const pick = (m: MergedMesh, storey: number) => (e: ThreeEvent<MouseEvent>) => {
    if (onFoot(mode) || e.delta > 4) return;
    e.stopPropagation();
    const part = partAt(m, e.faceIndex);
    p.onPick(part?.roomId ?? null, storey);
    p.onPickObject?.(part ? selectionOf(model, p.plan, part, storey) : null);
  };
  const pickPart = (part: Part, storey: number) => (e: ThreeEvent<MouseEvent>) => {
    if (onFoot(mode) || e.delta > 4) return;
    e.stopPropagation();
    p.onPick(part.roomId ?? null, storey);
    p.onPickObject?.(selectionOf(model, p.plan, part, storey));
  };

  // furniture models: on every storey in view while there are few, else on the floor in focus only
  const modelParts = useMemo(() => {
    const bySource = new Map<number, Part[]>();
    for (const part of model.parts) if (part.model) bySource.set(part.storey, [...(bySource.get(part.storey) ?? []), part]);
    return bySource;
  }, [model]);
  const inView = model.storeys.filter((s) => shown.has(s.storey)).reduce((n, s) => n + (modelParts.get(s.source)?.length ?? 0), 0);
  const detailed = (storey: number) => layerOn("furniture") && (p.quality !== "low" ? inView <= MODEL_BUDGET || storey === focus : storey === focus);
  const evening = d.lamps > 0.25;
  // Realistic, indoors: the room as the light and reflections (taken again when the room's look changes)
  const [probe, setProbe] = useState<THREE.Texture | null>(null);
  // the character is seen from above with its floor opened up: lit by the sky, like the cutaway
  const indoors = mode === "interior" || mode === "walk";
  const probeOn = !!p.realistic && !!sky && indoors && !p.photo && floorView !== "explode";
  const probeVersion = `${versionOf(merged)}|${versionOf(materials)}|${d.lamps.toFixed(2)}|${d.sun.map((v) => v.toFixed(2)).join(",")}|${[...shown].join(",")}`;
  const skyYaw = sky ? Math.atan2(d.sun[0], d.sun[2]) - Math.atan2(sky.sun.x, sky.sun.z) : 0;

  return (
    <>
      {/* the haze starts a little beyond the building, counted from where it is seen: the Top view's camera stands
          high above the floor (orthographic, so its height changes nothing else), and the haze must start past it,
          or the whole plan is seen through it, washed out */}
      <fog attach="fog" args={[haze, (mode === "top" ? TOP.distance : 0) + size * 2.5, (mode === "top" ? TOP.distance : 0) + size * 9]} />
      {sky && <HazeRing color={haze} />}
      {sky && (
        <RoomProbe model={model} storey={focus} sky={sky.environment} skyRotation={skyYaw} version={probeVersion}
          enabled={probeOn} onProbe={setProbe} />
      )}
      {sky ? <RealSky sky={sky} daylight={d} probe={probeOn ? probe : null} indoors={indoors} /> : (
        // until the photographed sky arrives (or if it never does): a procedural sky and soft studio light
        <>
          <color attach="background" args={[skyColor]} />
          <Sky distance={8000} sunPosition={new THREE.Vector3(...d.sun).multiplyScalar(100).toArray()} turbidity={evening ? 9 : 4}
            rayleigh={evening ? 2.5 : 1.1} mieCoefficient={0.004} mieDirectionalG={0.86} />
          <Environment resolution={128} frames={1} environmentIntensity={0.1 + 0.35 * (d.envIntensity / 0.75)}>
            <Lightformer form="rect" intensity={evening ? 0.6 : 2} color={evening ? "#9fb0d8" : "#ffffff"} position={[0, 20, 0]} rotation-x={Math.PI / 2} scale={[60, 60, 1]} />
            <Lightformer form="rect" intensity={evening ? 0.8 : 1.2} color={evening ? "#ffb27a" : "#fff4e0"} position={[25, 8, 15]}
              rotation-y={Math.atan2(-25, -15)} scale={[30, 12, 1]} />
            <Lightformer form="rect" intensity={0.5} color="#cfd8e0" position={[-25, 6, -15]} rotation-y={Math.atan2(25, 15)} scale={[30, 12, 1]} />
          </Environment>
        </>
      )}
      <hemisphereLight args={[d.hemiSky, d.hemiGround, d.hemiIntensity * (sky ? 0.35 : 1)]} />
      <Sun model={model} daylight={d} quality={p.quality} />
      {d.lamps > 0.05 && <ambientLight intensity={0.12 * d.lamps} color="#ffe2c4" />}
      {(mode === "interior" || onFoot(mode)) && <RoomLights model={model} focus={focus} lamps={d.lamps} />}
      {/* the porch light under the entrance canopy, from dusk */}
      {model.porch && d.lamps > 0.2 && (
        <pointLight position={model.porch} color="#ffd9a8" intensity={6 * d.lamps} distance={9} decay={2} />
      )}
      {p.pose && <PoseProbe pose={p.pose} />}

      {/* the land beyond the plot, fading into the haze */}
      {/* nearly to the far plane, so no gap opens between the land and the horizon */}
      <FarGround reach={3500} y={-model.heights.plinth - 0.09} footprint={model.footprint} material={materials.field} />
      {p.plan.plot.outline_mm && toggles.site && <IrregularLawn plan={p.plan} model={model} material={materials.grass} />}

      {/* the Top view looks down on one floor from any side: the neighbours' houses would stand over it when tilted */}
      {layerOn("context") && <Street model={model} materials={materials} neighbours={mode !== "top" && mode !== "character"} />}
      {/* site and roof: drawn once, where they are */}
      {merged.shared.filter((m) => layerOn(m.layer)).map((m) => (
        <mesh key={m.key} geometry={m.geometry} material={materials[m.material]} castShadow receiveShadow
          position={[0, m.layer === "roof" ? lift(top) : 0, 0]} onClick={pick(m, m.layer === "roof" ? top : 0)} />
      ))}
      {/* each storey shows its own parts, or those of the storey it repeats */}
      {model.storeys.filter((s) => shown.has(s.storey)).map((s) => (
        <group key={s.storey} position={[0, (s.storey - s.source) * H + lift(s.storey), 0]}>
          {(merged.byStorey.get(s.storey) ?? []).filter((m) => layerOn(m.layer)).map((m) => (
            <mesh key={m.key} geometry={m.geometry} material={materials[m.material]} castShadow={m.layer !== "glass"}
              receiveShadow onClick={pick(m, s.storey)} />
          ))}
          {detailed(s.storey) ? (
            <StoreyModels parts={modelParts.get(s.source) ?? []} materials={materials} onPick={(part) => pickPart(part, s.storey)}
              finish={(part) => (p.resolve ? p.resolve(part, s.storey) : part.material)} />
          ) : layerOn("furniture") && (merged.fallback.get(s.storey) ?? []).map((m) => (
            <mesh key={m.key} geometry={m.geometry} material={materials[m.material]} castShadow receiveShadow onClick={pick(m, s.storey)} />
          ))}
        </group>
      ))}

      {probeOn && p.resolve && (() => {
        const st = model.storeys.find((s) => s.storey === focus);
        return st && (
          <group position={[0, (st.storey - st.source) * H + lift(st.storey), 0]}>
            <FloorMirror model={model} storey={focus} materials={materials} resolve={p.resolve} enabled={probeOn} reduced={!!p.reduced} />
          </group>
        );
      })()}
      <group position={[0, lift(focus), 0]}>
        {!p.photo && (
          <Highlight model={model} selected={p.selected} focus={focus}
            fill={roomWash(mode, p.selection)} />
        )}
        {toggles.labels && !p.photo && (mode === "cutaway" || mode === "top" || mode === "interior" || floorView === "explode") && (
          <Labels rooms={model.rooms.filter((r) => r.storey === focus)} unit={p.unit} selected={p.selected} onPick={(id) => p.onPick(id, focus)} />
        )}
        {toggles.labels && !p.photo && (mode === "cutaway" || mode === "top") && <UnitLabels rooms={model.rooms.filter((r) => r.storey === focus)} />}
      </group>
      {!p.photo && p.selection && p.selection.kind !== "room" && (
        <group position={[0, ["roof", "site", "context"].includes(p.selection.kind) ? (p.selection.kind === "roof" ? lift(top) : 0) : lift(p.selection.storey), 0]}>
          <ObjectHighlight model={model} selection={p.selection} />
        </group>
      )}
      {p.overlay && !p.photo && <group position={[0, lift(p.selection?.storey ?? focus), 0]}>{p.overlay}</group>}
      {toggles.labels && !p.photo && mode === "exterior" && <SizeLabels model={model} roadSide={p.plan.plot.road_side} unit={p.unit} />}
      <CameraRig model={model} plan={p.plan} mode={mode} focus={focus} selected={p.inside} resetKey={p.resetKey} view={p.view}
        topCommands={p.topCommands} walk={p.walk} teleport={p.teleport} onRoom={p.onWalkRoom} onStorey={p.onWalkStorey} />
      {import.meta.env.DEV && <DebugHook model={model} />}
    </>
  );
}

const PROBE_INTENSITY = 1;
const versions = new WeakMap<object, number>();
let nextVersion = 1;
/** A number per object, so a new merge or material set reads as a change. */
function versionOf(o: object): number {
  let v = versions.get(o);
  if (!v) versions.set(o, (v = nextVersion++));
  return v;
}

/** The photographed sky: lighting from its HDR, the picture behind the building, both turned so the sky's sun
 * stands where the shadow-casting sun is. */
/** How strongly the neutral room picture lights and reflects indoors in Standard (it is brighter than the sky's). */
export const ROOM_ENV_SCALE = 0.6;

/** What lights and reflects: indoors in Realistic the room's own picture; indoors in Standard a neutral room (the
 * blue sky reflected in a polished floor indoors turned dark granite and tiles teal); outdoors the sky. */
export function environmentFor(indoors: boolean, probe: boolean): "probe" | "room" | "sky" {
  return probe ? "probe" : indoors ? "room" : "sky";
}

function RealSky({ sky, daylight, probe, indoors }: { sky: SkyAsset; daylight: Daylight; probe: THREE.Texture | null; indoors: boolean }) {
  const scene = useThree((s) => s.scene);
  const gl = useThree((s) => s.gl);
  const [sx, , sz] = daylight.sun;
  const source = environmentFor(indoors, !!probe);
  // the neutral room picture, made once when first needed
  const [room, setRoom] = useState<THREE.Texture | null>(null);
  useEffect(() => {
    if (source !== "room" || room) return;
    const pmrem = new THREE.PMREMGenerator(gl);
    const scenery = new RoomEnvironment();
    setRoom(pmrem.fromScene(scenery, 0.04).texture);
    scenery.dispose();
    pmrem.dispose();
  }, [source, room, gl]);
  useEffect(() => () => room?.dispose(), [room]);
  useLayoutEffect(() => {
    // an azimuth that a turn about Y by ``a`` adds ``a`` to
    const azimuth = (v: THREE.Vector3) => Math.atan2(v.x, v.z);
    const yaw = Math.atan2(sx, sz) - azimuth(sky.sun);
    // indoors in Realistic, the room's own picture (taken in world axes) lights and reflects; else the sky
    scene.environment = probe ?? (source === "room" && room ? room : sky.environment);
    scene.background = sky.background;
    scene.environmentRotation.set(0, scene.environment === sky.environment ? yaw : 0, 0);
    scene.backgroundRotation.set(0, yaw, 0);
    return () => {
      scene.environment = null;
      scene.background = null;
    };
  }, [scene, sky, sx, sz, probe, source, room]);
  useLayoutEffect(() => {
    // the room's picture already holds the room's brightness: it is used as it is
    scene.environmentIntensity = probe ? PROBE_INTENSITY : source === "room" && room ? daylight.envIntensity * ROOM_ENV_SCALE : daylight.envIntensity;
    scene.backgroundIntensity = daylight.backgroundIntensity;
  }, [scene, daylight.envIntensity, daylight.backgroundIntensity, probe, source, room]);
  return null;
}

/** Keeps ``pose`` up to date with the camera (read by the minimap, which redraws a few times a second). */
function PoseProbe({ pose }: { pose: MutableRefObject<CameraPose> }) {
  const dir = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    camera.getWorldDirection(dir);
    pose.current = { x: camera.position.x, z: camera.position.z, yaw: Math.atan2(dir.x, -dir.z) };
  });
  return null;
}

/** Haze where the land meets the sky photo. The land fades into the fog colour, and this ring round the camera
 * (the horizon is always at eye level) hides the photo's horizon below eye level and fades into the photo a few
 * degrees above it, so no line shows between the two. */
function HazeRing({ color }: { color: THREE.Color }) {
  const ring = useRef<THREE.Mesh>(null);
  const geometry = useMemo(() => {
    const segments = 64;
    const g = new THREE.CylinderGeometry(3000, 3000, 1, segments, 2, true);
    const pos = g.getAttribute("position");
    const alpha = new Float32Array(pos.count * 4);
    // rows top to bottom: 200 m above eye level (clear), eye level and 1.5 km below (haze)
    const rows = [[200, 0], [0, 1], [-1500, 1]];
    for (let i = 0; i < pos.count; i++) {
      const [y, a] = rows[Math.floor(i / (segments + 1))];
      pos.setY(i, y);
      alpha.set([1, 1, 1, a], i * 4);
    }
    g.setAttribute("color", new THREE.BufferAttribute(alpha, 4));
    g.computeBoundingSphere();
    return g;
  }, []);
  useEffect(() => () => geometry.dispose(), [geometry]);
  useFrame(({ camera }) => ring.current?.position.copy(camera.position));
  return (
    <mesh ref={ring} geometry={geometry} renderOrder={-1} frustumCulled={false} userData={{ [NO_PHOTO]: true }}>
      <meshBasicMaterial color={color} vertexColors transparent depthWrite={false} side={THREE.BackSide} fog={false} />
    </mesh>
  );
}

/** One storey's furniture models, each a copy fitted to its part; boxes stand in for models still loading. */
function StoreyModels({ parts, materials, onPick, finish }: {
  parts: Part[]; materials: Record<string, THREE.MeshStandardMaterial>; onPick: (part: Part) => (e: ThreeEvent<MouseEvent>) => void;
  /** a part's finish on this storey (its material id): the door models take it in place of their own wood, and a
   * furniture model takes the one the design chose for it (furnitureFinish.ts) */
  finish?: (part: Part) => string;
}) {
  const gltfs = useModels(parts.map((x) => x.model!.key));
  const placed = useMemo(() => parts.flatMap((part) => {
    const g = gltfs.get(part.model!.key);
    return g ? [{ part, object: placeModel(part, g) }] : [];
  }), [parts, gltfs]);
  // each door and piece of furniture in its finish (again when the design changes it, without placing the models again)
  if (finish) {
    for (const { part, object } of placed) {
      const id = finish(part);
      if (part.layer === "door") dressDoor(object, materials[id]);
      else dressFurniture(object, id === part.material ? undefined : materials[id]);
    }
  }
  const waiting = useMemo(() => mergeParts(parts.filter((x) => !gltfs.has(x.model!.key))), [parts, gltfs]);
  useEffect(() => () => waiting.forEach((m) => m.geometry.dispose()), [waiting]);
  return (
    <>
      {placed.map(({ part, object }) => (
        <group key={part.id} userData={{ partId: part.id }} onClick={onPick(part)}><primitive object={object} /></group>
      ))}
      {waiting.map((m) => <mesh key={m.key} geometry={m.geometry} material={materials[m.material]} castShadow receiveShadow />)}
    </>
  );
}

/** The street round the plot, a neighbour at a time: a neighbouring house that stands between the camera and the
 * house, between the camera and what it looks at nearby (the character), or round the camera is hidden for that
 * frame, so the street never blocks the view of the plan. ``neighbours`` off: the street alone. */
function Street({ model, materials, neighbours = true }: { model: BuiltModel; materials: Record<string, THREE.MeshStandardMaterial>; neighbours?: boolean }) {
  const groups = useMemo(() => {
    const by = new Map<string, Part[]>();
    for (const p of model.parts) {
      if (p.layer !== "context") continue;
      const key = p.id.split(":")[1].startsWith("n") ? p.id.split(":")[1] : "street";
      by.set(key, [...(by.get(key) ?? []), p]);
    }
    return [...by.entries()].map(([key, parts]) => {
      const min = [Infinity, Infinity, Infinity];
      const max = [-Infinity, -Infinity, -Infinity];
      for (const p of parts) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], p.box.min[k]); max[k] = Math.max(max[k], p.box.max[k]); }
      return { key, meshes: mergeParts(parts), box: new THREE.Box3(new THREE.Vector3(...min), new THREE.Vector3(...max)).expandByScalar(0.3) };
    });
  }, [model]);
  useEffect(() => () => groups.forEach((g) => g.meshes.forEach((m) => m.geometry.dispose())), [groups]);
  const refs = useRef<(THREE.Group | null)[]>([]);
  const [target, ray, ahead, hit] = useMemo(() => {
    const b = model.bounds;
    return [new THREE.Vector3((b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2), new THREE.Ray(), new THREE.Ray(), new THREE.Vector3()];
  }, [model]);
  useFrame(({ camera }) => {
    const toHouse = camera.position.distanceTo(target);
    ray.set(camera.position, target.clone().sub(camera.position).normalize());
    ahead.set(camera.position, camera.getWorldDirection(new THREE.Vector3()));
    // what the camera looks at close by (the character, followed from a few metres back)
    const near = Math.min(toHouse, 18);
    groups.forEach((g, i) => {
      const o = refs.current[i];
      if (!o || g.key === "street") return;
      const before = (r: THREE.Ray, d: number) => r.intersectBox(g.box, hit) !== null && camera.position.distanceTo(hit) < d;
      o.visible = neighbours && !(g.box.containsPoint(camera.position) || before(ray, toHouse) || before(ahead, near));
    });
  });
  return (
    <>
      {groups.map((g, i) => (
        <group key={g.key} ref={(el) => { refs.current[i] = el; }}>
          {g.meshes.map((m) => <mesh key={m.key} geometry={m.geometry} material={materials[m.material]} castShadow receiveShadow />)}
        </group>
      ))}
    </>
  );
}

function Sun({ model, daylight, quality }: { model: BuiltModel; daylight: Daylight; quality: Quality }) {
  const light = useRef<THREE.DirectionalLight>(null);
  const { bounds } = model;
  const cx = (bounds.min[0] + bounds.max[0]) / 2;
  const cz = (bounds.min[2] + bounds.max[2]) / 2;
  const r = Math.hypot(bounds.max[0] - bounds.min[0], bounds.max[1] - bounds.min[1], bounds.max[2] - bounds.min[2]) / 2 + 12;
  // the sun where it stands at the chosen hour (north is -Z); after dark, a faint moon
  const [dx, dy, dz] = daylight.sun;
  const pos: [number, number, number] = [cx + dx * r * 2, dy * r * 2, cz + dz * r * 2];
  useEffect(() => {
    const l = light.current;
    if (!l) return;
    l.target.position.set(cx, 0, cz);
    l.target.updateMatrixWorld();
    const cam = l.shadow.camera as THREE.OrthographicCamera;
    cam.left = -r; cam.right = r; cam.top = r; cam.bottom = -r; cam.near = 0.5; cam.far = r * 5;
    cam.updateProjectionMatrix();
    l.shadow.needsUpdate = true;
  }, [cx, cz, r]);
  useEffect(() => {
    if (light.current) light.current.shadow.needsUpdate = true;
  }, [dx, dy, dz]);
  const res = quality === "high" ? 4096 : quality === "standard" ? 2048 : 1024;
  return (
    <directionalLight key={res} ref={light} position={pos} intensity={daylight.sunIntensity} color={daylight.sunColor} castShadow
      shadow-mapSize-width={res} shadow-mapSize-height={res} shadow-bias={-0.0003} shadow-normalBias={0.03} userData={{ sun: true }} />
  );
}

/** Warm ceiling lights in the main rooms of the floor in focus (looking inside, real windows alone leave rooms
 * too dark without global illumination). A handful of unshadowed point lights keeps it cheap. */
function RoomLights({ model, focus, lamps }: { model: BuiltModel; focus: number; lamps: number }) {
  const rooms = model.rooms
    .filter((r) => r.storey === focus && !["void", "shaft", "lift", "parking", "terrace"].includes(r.type))
    .sort((a, b) => b.areaM2 - a.areaM2)
    .slice(0, 10);
  return (
    <>
      {rooms.map((r) => (
        <pointLight key={r.id} position={[r.center[0], r.ceilingY - 0.8, r.center[2]]} color="#fff1df" decay={2}
          distance={Math.max(6, Math.sqrt(r.areaM2) * 3)} intensity={(3.5 + 4 * lamps) * Math.max(1, Math.sqrt(r.areaM2) / 3)} />
      ))}
    </>
  );
}

function FarGround({ reach, y, footprint, material }: {
  reach: number; y: number; footprint: [number, number, number, number]; material: THREE.Material;
}) {
  // a thin slab round the building, open under its footprint: the plinth and the lawn cover that gap, and a
  // basement seen in the cutaway shows as an excavation instead of being buried under the field
  const [x0, z0, x1, z1] = footprint;
  const geometry = useMemo(() => boxesGeometry([
    { min: [-reach, y - 0.05, -reach], max: [x0, y, reach] }, { min: [x1, y - 0.05, -reach], max: [reach, y, reach] },
    { min: [x0, y - 0.05, -reach], max: [x1, y, z0] }, { min: [x0, y - 0.05, z1], max: [x1, y, reach] },
  ]), [reach, y, x0, z0, x1, z1]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return <mesh geometry={geometry} material={material} receiveShadow />;
}

function IrregularLawn({ plan, model, material }: { plan: BuildingPlan; model: BuiltModel; material: THREE.Material }) {
  const geometry = useMemo(() => {
    const fp = plan.plot.footprint;
    const ox = fp.x + fp.w / 2;
    const oy = fp.y + fp.h / 2;
    const s = new THREE.Shape(plan.plot.outline_mm!.map(([x, y]) => new THREE.Vector2((x - ox) / 1000, (y - oy) / 1000)));
    const [x0, z0, x1, z1] = model.footprint;
    s.holes.push(new THREE.Path([new THREE.Vector2(x0, -z1), new THREE.Vector2(x1, -z1), new THREE.Vector2(x1, -z0), new THREE.Vector2(x0, -z0)]));
    return new THREE.ShapeGeometry(s);
  }, [plan, model]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  // the shape is drawn in plan x / y; turned flat, y becomes -z (north away from the viewer)
  return <mesh geometry={geometry} material={material} rotation-x={-Math.PI / 2} position={[0, -model.heights.plinth + 0.001, 0]} receiveShadow />;
}

/** Colour of the selection outline. */
export const SELECT_COLOR = "#14b8a6";

/** The selected room: an outline round its floor. Only seen from above (Top, Cutaway, Exterior) does the floor get a
 * faint wash as well, so the room stands out on the plan; standing in the room, or with one of its objects selected,
 * there is no wash, so the floor shows its real finish (a tinted wash turned every tile and granite the same teal). */
function Highlight({ model, selected, focus, fill }: { model: BuiltModel; selected: string | null; focus: number; fill: boolean }) {
  const room = selected ? model.rooms.find((r) => r.id === selected && r.storey === focus) ?? model.rooms.find((r) => r.id === selected) : null;
  // the same points while the room is the same, so the thick line keeps its geometry between renders
  const outline = useMemo((): [number, number, number][] | null => {
    if (!room) return null;
    const [x0, z0, x1, z1] = room.area;
    const y = room.floorY + 0.03;
    return [[x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1], [x0, y, z0]];
  }, [room]);
  if (!room || !outline) return null;
  const [x0, z0, x1, z1] = room.area;
  const y = room.floorY + 0.03;
  return (
    <group userData={{ [NO_PHOTO]: true, highlight: true }}>
      {fill && (
        <mesh position={[(x0 + x1) / 2, y, (z0 + z1) / 2]} rotation-x={-Math.PI / 2}>
          <planeGeometry args={[x1 - x0, z1 - z0]} />
          <meshBasicMaterial color={SELECT_COLOR} transparent opacity={0.12} depthWrite={false} />
        </mesh>
      )}
      <Line points={outline} color={SELECT_COLOR} lineWidth={3} />
    </group>
  );
}

/** Whether the selected room's floor gets the faint wash: only seen from above, and only when the room itself (not
 * one of its objects) is selected. */
export function roomWash(mode: Mode, selection: SceneSelection | null | undefined): boolean {
  return (mode === "top" || mode === "cutaway" || mode === "exterior") && (!selection || selection.kind === "room");
}

/** The edges of a geometry as point pairs, for a thick outline. */
export function edgePairs(edges: THREE.BufferGeometry): [number, number, number][] {
  const a = edges.getAttribute("position");
  const out: [number, number, number][] = [];
  for (let i = 0; i < a.count; i++) out.push([a.getX(i), a.getY(i), a.getZ(i)]);
  return out;
}

/** The selected object (a wall, a floor, a door, a furniture item ...): a thick outline round its pieces, drawn on top,
 * on the storey it was picked on. No tinted shell: the object shows its real finish, so a finish being previewed or
 * applied is seen as it is. An overlay only: the object's own materials never change, so a highlight can never leak
 * into a photo, a GLB or a saved finish. */
function ObjectHighlight({ model, selection }: { model: BuiltModel; selection: SceneSelection }) {
  const parts = useMemo(() => partsOfSelection(model, selection), [model, selection]);
  const st = model.storeys.find((s) => s.storey === selection.storey);
  const dy = st && parts.some((x) => x.layer !== "roof" && x.layer !== "site") ? (st.storey - st.source) * model.heights.storey : 0;
  const geometry = useMemo(() => (parts.length ? boxesGeometry(parts.map((x) => ({
    min: [x.box.min[0] - 0.015, x.box.min[1] - 0.015, x.box.min[2] - 0.015] as [number, number, number],
    max: [x.box.max[0] + 0.015, x.box.max[1] + 0.015, x.box.max[2] + 0.015] as [number, number, number],
  }))) : null), [parts]);
  const pairs = useMemo(() => {
    if (!geometry) return null;
    const edges = new THREE.EdgesGeometry(geometry, 30);
    const out = edgePairs(edges);
    edges.dispose();
    return out.length ? out : null;
  }, [geometry]);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  if (!pairs) return null;
  return (
    <group position={[0, dy, 0]} userData={{ [NO_PHOTO]: true, highlight: true }}>
      <Line points={pairs} segments color={SELECT_COLOR} lineWidth={2.5} depthTest={false} transparent opacity={0.95} renderOrder={6} />
    </group>
  );
}

/** The building's size where it can be read against the house: frontage along the road edge, depth along the
 * right side, height at the front corner (the plan's own dimensions, in the plan's units). */
function SizeLabels({ model, roadSide, unit }: { model: BuiltModel; roadSide: string; unit: Unit }) {
  const [x0, z0, x1, z1] = model.footprint;
  const [cx, cz] = [(x0 + x1) / 2, (z0 + z1) / 2];
  const [hx, hz] = [(x1 - x0) / 2, (z1 - z0) / 2];
  const y = -model.heights.plinth + 0.25;
  const v = sideVectors(roadSide);
  const edge = (d: [number, number]): [number, number, number] => [cx + d[0] * (hx + 0.9), y, cz + d[1] * (hz + 0.9)];
  const length = (d: [number, number]) => (d[0] !== 0 ? z1 - z0 : x1 - x0) * 1000;
  const corner: [number, number, number] = [cx + (v.front[0] || v.right[0]) * (hx + 0.4), (model.bounds.max[1] + y) / 2,
    cz + (v.front[1] || v.right[1]) * (hz + 0.4)];
  const height = (model.bounds.max[1] + model.heights.plinth) * 1000;
  const chip = "pointer-events-none whitespace-nowrap rounded bg-ink/75 px-1.5 py-0.5 text-2xs font-medium text-white shadow";
  return (
    <>
      <Html position={edge(v.front)} center zIndexRange={[10, 0]}><span className={chip}>Frontage {formatLength(length(v.front), unit)}</span></Html>
      <Html position={edge(v.right)} center zIndexRange={[10, 0]}><span className={chip}>Depth {formatLength(length(v.right), unit)}</span></Html>
      <Html position={corner} center zIndexRange={[10, 0]}><span className={chip}>Height {formatLength(height, unit)}</span></Html>
    </>
  );
}

/** Beyond this many rooms a floor is labelled per flat (and the selected room), not per room. */
const DENSE = 18;

function UnitLabels({ rooms }: { rooms: RoomInfo[] }) {
  if (rooms.length <= DENSE) return null;
  const units = new Map<string, RoomInfo[]>();
  for (const r of rooms) if (r.unit && r.unit !== "common") units.set(r.unit, [...(units.get(r.unit) ?? []), r]);
  return (
    <>
      {[...units.entries()].map(([unit, rs]) => {
        const x = rs.reduce((s, r) => s + r.center[0] * r.areaM2, 0) / rs.reduce((s, r) => s + r.areaM2, 0);
        const z = rs.reduce((s, r) => s + r.center[2] * r.areaM2, 0) / rs.reduce((s, r) => s + r.areaM2, 0);
        return (
          <Html key={unit} position={[x, rs[0].floorY + 1.4, z]} center zIndexRange={[15, 0]}>
            <span className="pointer-events-none whitespace-nowrap rounded bg-ink/80 px-2 py-0.5 text-2xs font-medium text-white shadow">{unit}</span>
          </Html>
        );
      })}
    </>
  );
}

function Labels({ rooms, unit, selected, onPick }: { rooms: RoomInfo[]; unit: Unit; selected: string | null; onPick: (id: string) => void }) {
  const dense = rooms.length > DENSE;
  return (
    <>
      {rooms.filter((r) => r.type !== "void" && r.type !== "shaft" && (!dense || r.id === selected)).map((r) => (
        <Html key={r.id} position={[r.center[0], r.floorY + 0.3, r.center[2]]} center zIndexRange={[20, 0]}>
          <button type="button" onClick={() => onPick(r.id)}
            className={`pointer-events-auto select-none whitespace-nowrap rounded border px-1.5 py-0.5 text-center text-2xs leading-tight shadow-sm ${
              selected === r.id ? "border-accent bg-accent text-white" : "border-line bg-surface/90 text-ink"}`}>
            <span className="block font-medium">{r.name}</span>
            <span className="block opacity-75">{formatLength(r.clearMm.w, unit)} × {formatLength(r.clearMm.h, unit)} · {formatArea(r.areaM2, unit)}</span>
          </button>
        </Html>
      ))}
    </>
  );
}

/** Development builds only: the browser tests read the camera from here to check that moving works. */
function DebugHook({ model }: { model: BuiltModel }) {
  const camera = useThree((s) => s.camera);
  const scene = useThree((s) => s.scene);
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    (window as unknown as { __viewer3d?: unknown }).__viewer3d = { camera, scene, gl, stairWalks: model.stairWalks };
  }, [camera, scene, gl, model]);
  return null;
}
