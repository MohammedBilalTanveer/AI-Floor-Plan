// Parts → a few merged meshes (one per storey, layer and material), so even a tall apartment building draws in
// a few hundred calls. Texture coordinates are in metres on every face, so tiles and planks keep their real size.
// Parts with a shape (rounded box, cylinder, leafy blob) fill their box with that shape instead.

import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { Box, Layer, MaterialKey, Part, Shape } from "./model";

export interface MergedMesh {
  key: string;
  /** the storey whose parts these are (copies of a repeated floor reuse the geometry) */
  storey: number;
  layer: Layer;
  material: MaterialKey;
  geometry: THREE.BufferGeometry;
  parts: Part[];
  /** the index in ``parts`` of each triangle */
  triPart: Uint32Array;
}

// each face: normal axis and sign, then the two in-face axes (u, v) with u × v = normal (counter-clockwise outside)
const FACES: { n: [number, number]; u: [number, number]; v: [number, number] }[] = [
  { n: [0, 1], u: [2, -1], v: [1, 1] }, // +X
  { n: [0, -1], u: [2, 1], v: [1, 1] }, // -X
  { n: [1, 1], u: [0, 1], v: [2, -1] }, // +Y
  { n: [1, -1], u: [0, 1], v: [2, 1] }, // -Y
  { n: [2, 1], u: [0, 1], v: [1, 1] }, // +Z
  { n: [2, -1], u: [0, -1], v: [1, 1] }, // -Z
];

interface Chunk { pos: ArrayLike<number>; nor: ArrayLike<number>; uv: ArrayLike<number>; index: ArrayLike<number> }

function boxChunk(b: Box): Chunk {
  const pos = new Float32Array(24 * 3);
  const nor = new Float32Array(24 * 3);
  const uv = new Float32Array(24 * 2);
  const index = new Uint32Array(36);
  const c = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2];
  const h = [(b.max[0] - b.min[0]) / 2, (b.max[1] - b.min[1]) / 2, (b.max[2] - b.min[2]) / 2];
  let vi = 0;
  let ii = 0;
  for (const face of FACES) {
    const base = vi;
    for (const [su, sv] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
      const p = [c[0], c[1], c[2]];
      p[face.n[0]] += face.n[1] * h[face.n[0]];
      p[face.u[0]] += su * face.u[1] * h[face.u[0]];
      p[face.v[0]] += sv * face.v[1] * h[face.v[0]];
      pos.set(p, vi * 3);
      const nn = [0, 0, 0];
      nn[face.n[0]] = face.n[1];
      nor.set(nn, vi * 3);
      // world-metre texture coordinates along the face's own axes
      uv[vi * 2] = p[face.u[0]] * face.u[1];
      uv[vi * 2 + 1] = p[face.v[0]] * face.v[1];
      vi += 1;
    }
    index.set([base, base + 1, base + 2, base, base + 2, base + 3], ii);
    ii += 6;
  }
  return { pos, nor, uv, index };
}

// unit shapes (centred, size 1), shared by every part of that kind
let unitCylinder: THREE.BufferGeometry | null = null;
const unitBlobs = new Map<number, THREE.BufferGeometry>();

function blob(seed: number): THREE.BufferGeometry {
  let g = unitBlobs.get(seed % 8);
  if (!g) {
    // a lumpy sphere: a canopy or a shrub reads as foliage, not as a ball
    g = new THREE.IcosahedronGeometry(0.5, 3);
    const p = g.getAttribute("position") as THREE.BufferAttribute;
    const v = new THREE.Vector3();
    const k = (seed % 8) * 1.7 + 0.3;
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i).normalize();
      const n = Math.sin(v.x * 7 + k) * Math.sin(v.y * 6 - k) * Math.sin(v.z * 8 + 2 * k)
        + 0.5 * Math.sin(v.x * 17 + v.z * 13 + k) * Math.sin(v.y * 15);
      v.multiplyScalar(0.5 * (0.88 + 0.12 * n));
      p.setXYZ(i, v.x, v.y, v.z);
    }
    g = mergeVertices(g);
    g.computeVertexNormals();
    unitBlobs.set(seed % 8, g);
  }
  return g;
}

/** Welds the icosahedron's duplicated seam vertices so the lumps shade smoothly. */
function mergeVertices(g: THREE.BufferGeometry): THREE.BufferGeometry {
  const p = g.getAttribute("position");
  const map = new Map<string, number>();
  const pos: number[] = [];
  const index: number[] = [];
  for (let i = 0; i < p.count; i++) {
    const key = `${p.getX(i).toFixed(5)},${p.getY(i).toFixed(5)},${p.getZ(i).toFixed(5)}`;
    let j = map.get(key);
    if (j === undefined) {
      j = pos.length / 3;
      map.set(key, j);
      pos.push(p.getX(i), p.getY(i), p.getZ(i));
    }
    index.push(j);
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  out.setIndex(index);
  return out;
}

/** A shape fitted to a box, with world-metre texture coordinates projected along each vertex's main axis. */
function shapeChunk(b: Box, shape: Shape): Chunk {
  const size = [b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]];
  const c = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2];
  let g: THREE.BufferGeometry;
  if (shape.kind === "round") {
    const r = Math.max(0.001, Math.min(shape.radius, Math.min(...size) / 2 - 0.0005));
    g = new RoundedBoxGeometry(size[0], size[1], size[2], 2, r);
    g.translate(c[0], c[1], c[2]);
  } else {
    if (shape.kind === "cyl") {
      unitCylinder ??= new THREE.CylinderGeometry(0.5, 0.5, 1, 24);
      g = unitCylinder.clone();
      if (shape.axis === "x") g.rotateZ(Math.PI / 2);
      if (shape.axis === "z") g.rotateX(Math.PI / 2);
    } else {
      g = blob(shape.seed).clone();
    }
    // scale the unit shape to the box; normals follow the inverse scale
    const p = g.getAttribute("position");
    const n = g.getAttribute("normal");
    const v = new THREE.Vector3();
    for (let i = 0; i < p.count; i++) {
      p.setXYZ(i, c[0] + p.getX(i) * size[0], c[1] + p.getY(i) * size[1], c[2] + p.getZ(i) * size[2]);
      v.set(n.getX(i) / Math.max(size[0], 1e-6), n.getY(i) / Math.max(size[1], 1e-6), n.getZ(i) / Math.max(size[2], 1e-6)).normalize();
      n.setXYZ(i, v.x, v.y, v.z);
    }
  }
  const p = g.getAttribute("position");
  const n = g.getAttribute("normal");
  const uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i++) {
    const a = [Math.abs(n.getX(i)), Math.abs(n.getY(i)), Math.abs(n.getZ(i))];
    const axis = a[0] >= a[1] && a[0] >= a[2] ? 0 : a[1] >= a[2] ? 1 : 2;
    const xyz = [p.getX(i), p.getY(i), p.getZ(i)];
    const [u, w] = axis === 0 ? [xyz[2], xyz[1]] : axis === 1 ? [xyz[0], xyz[2]] : [xyz[0], xyz[1]];
    uv[i * 2] = u;
    uv[i * 2 + 1] = w;
  }
  const index = g.index ? g.index.array : Uint32Array.from({ length: p.count }, (_, i) => i);
  return { pos: p.array, nor: n.array, uv, index };
}

/** One geometry for many parts; ``triPart[t]`` is the index of the part triangle ``t`` belongs to. */
export function partsGeometry(parts: Part[]): { geometry: THREE.BufferGeometry; triPart: Uint32Array } {
  const chunks = parts.map((p) => (p.shape ? shapeChunk(p.box, p.shape) : boxChunk(p.box)));
  const verts = chunks.reduce((s, c) => s + c.pos.length / 3, 0);
  const idx = chunks.reduce((s, c) => s + c.index.length, 0);
  const pos = new Float32Array(verts * 3);
  const nor = new Float32Array(verts * 3);
  const uv = new Float32Array(verts * 2);
  const index = new Uint32Array(idx);
  const triPart = new Uint32Array(idx / 3);
  let v = 0;
  let i = 0;
  chunks.forEach((c, k) => {
    pos.set(c.pos, v * 3);
    nor.set(c.nor, v * 3);
    uv.set(c.uv, v * 2);
    for (let j = 0; j < c.index.length; j++) index[i + j] = c.index[j] + v;
    triPart.fill(k, i / 3, (i + c.index.length) / 3);
    v += c.pos.length / 3;
    i += c.index.length;
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(index, 1));
  g.computeBoundingSphere();
  g.computeBoundingBox();
  return { geometry: g, triPart };
}

/** One geometry for many plain axis-aligned boxes. */
export function boxesGeometry(boxes: Box[]): THREE.BufferGeometry {
  return partsGeometry(boxes.map((box) => ({ box }) as Part)).geometry;
}

/** Group the parts by storey, layer and material and merge each group. */
export function mergeParts(parts: Part[]): MergedMesh[] {
  const groups = new Map<string, Part[]>();
  for (const p of parts) {
    const key = `${p.storey}|${p.layer}|${p.material}`;
    const list = groups.get(key);
    if (list) list.push(p);
    else groups.set(key, [p]);
  }
  return [...groups.entries()].map(([key, list]) => {
    const { geometry, triPart } = partsGeometry(list);
    return { key, storey: list[0].storey, layer: list[0].layer, material: list[0].material, geometry, parts: list, triPart };
  });
}

/** The part a ray hit, from the hit triangle. */
export function partAt(m: MergedMesh, faceIndex: number | undefined | null): Part | null {
  if (faceIndex == null) return null;
  return m.parts[m.triPart[faceIndex]] ?? null;
}
