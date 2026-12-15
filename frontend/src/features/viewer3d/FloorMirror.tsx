// Realistic mode, indoors: a polished floor (vitrified tile, marble, granite, Kota stone) under the camera mirrors the
// room. The room's own picture (RoomProbe) gives every surface the room's light, but taken from one point it cannot
// put the sofa's reflection under the sofa; this does.
//
// Each frame the scene is drawn once more from the camera mirrored in the floor (clipped at the floor, at half the
// screen's size, without updating the shadows) into a texture with mipmaps. The floor of the room you are in is drawn
// a millimetre above itself with its own finish (colour, tile, relief) and that reflection mixed in: stronger at a
// glancing angle (Fresnel), sharper on a glossy finish and blurrier on a honed one (a coarser mipmap). One room at a
// time; other floors keep the room's picture. It is not clickable (a click goes to the floor beneath) and not in
// photos or the GLB export.

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { Resolver } from "./design/resolve";
import type { BuiltModel, Part } from "./model";
import { roomAt } from "./navigation";
import { NO_PHOTO } from "./Photo";
import { isPolished } from "./realism";

/** How strongly a finish of this roughness mirrors (at a glancing angle), and how blurred: glossy reads sharp. */
export function mirrorOf(roughness: number): { strength: number; blur: number } | null {
  if (roughness > 0.6) return null; // honed, matte: the room's picture is enough
  const gloss = 1 - roughness / 0.6;
  return { strength: 0.4 + 0.55 * gloss, blur: 0.5 + 5 * (1 - gloss) };
}

/** The polished floor pieces of the room the camera stands in (the storey's own frame), with their finish. */
export function mirrorFloors(model: BuiltModel, storey: number, roomId: string | null, materials: Record<string, THREE.Material>,
  resolve: Resolver): { part: Part; material: THREE.MeshStandardMaterial }[] {
  if (!roomId) return [];
  const source = model.storeys.find((s) => s.storey === storey)?.source ?? storey;
  return model.parts
    .filter((p) => p.layer === "floor" && p.roomId === roomId && p.storey === source && p.id.includes(":floor:"))
    .map((part) => ({ part, material: materials[resolve(part, storey)] as THREE.MeshStandardMaterial }))
    .filter(({ material }) => !!material && material.isMeshStandardMaterial && isPolished(material) && mirrorOf(material.roughness) !== null);
}

/** A flat top face over a part's box, with the same metre UVs as the merged floor (u = x, v = -z). */
function topFace(part: Part): THREE.BufferGeometry {
  const [x0, , z0] = part.box.min;
  const [x1, y1, z1] = part.box.max;
  const y = y1 + 0.0015;
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array([x0, y, z0, x0, y, z1, x1, y, z1, x1, y, z0]), 3));
  g.setAttribute("normal", new THREE.BufferAttribute(new Float32Array([0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0]), 3));
  g.setAttribute("uv", new THREE.BufferAttribute(new Float32Array([x0, -z0, x0, -z1, x1, -z1, x1, -z0]), 2));
  g.setIndex([0, 1, 2, 0, 2, 3]);
  return g;
}

/** The floor's own finish with the reflection mixed in (uniforms shared by every piece of the room's floor). */
function mirrorMaterial(base: THREE.MeshStandardMaterial, uniforms: { tReflect: { value: THREE.Texture | null }; textureMatrix: { value: THREE.Matrix4 } },
  strength: number, blur: number): THREE.MeshStandardMaterial {
  const m = base.clone();
  m.name = `${base.name}~mirror`;
  m.onBeforeCompile = (shader) => {
    shader.uniforms.tReflect = uniforms.tReflect;
    shader.uniforms.textureMatrix = uniforms.textureMatrix;
    shader.uniforms.mirrorStrength = { value: strength };
    shader.uniforms.mirrorBlur = { value: blur };
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nuniform mat4 textureMatrix;\nvarying vec4 vReflectCoord;")
      .replace("#include <project_vertex>", "#include <project_vertex>\nvReflectCoord = textureMatrix * modelMatrix * vec4( transformed, 1.0 );");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform sampler2D tReflect;\nuniform float mirrorStrength;\nuniform float mirrorBlur;\nvarying vec4 vReflectCoord;")
      .replace("#include <opaque_fragment>", `
        vec2 reflectUv = vReflectCoord.xy / vReflectCoord.w;
        vec3 reflected = textureLod( tReflect, reflectUv, mirrorBlur ).rgb;
        float facing = clamp( dot( normalize( vViewPosition ), normal ), 0.0, 1.0 );
        float fresnel = 0.35 + 0.65 * pow( 1.0 - facing, 3.0 );
        outgoingLight = mix( outgoingLight, reflected, clamp( mirrorStrength * fresnel, 0.0, 0.85 ) );
        #include <opaque_fragment>`);
  };
  m.customProgramCacheKey = () => `mirror|${strength.toFixed(3)}|${blur.toFixed(3)}`;
  return m;
}

const noRaycast = () => undefined;

export function FloorMirror({ model, storey, materials, resolve, enabled, reduced }: {
  model: BuiltModel; storey: number; materials: Record<string, THREE.Material>; resolve: Resolver; enabled: boolean; reduced: boolean;
}) {
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const size = useThree((s) => s.size);
  const [room, setRoom] = useState<string | null>(null);
  const current = useRef<string | null>(null);
  const group = useRef<THREE.Group>(null);
  const floors = useMemo(() => (enabled ? mirrorFloors(model, storey, room, materials, resolve) : []), [enabled, model, storey, room, materials, resolve]);
  const faces = useMemo(() => floors.map(({ part }) => topFace(part)), [floors]);
  const uniforms = useMemo(() => ({ tReflect: { value: null as THREE.Texture | null }, textureMatrix: { value: new THREE.Matrix4() } }), []);
  const shaded = useMemo(() => floors.map(({ material: m }) => {
    const { strength, blur } = mirrorOf(m.roughness)!;
    return mirrorMaterial(m, uniforms, strength, blur);
  }), [floors, uniforms]);
  useEffect(() => () => faces.forEach((g) => g.dispose()), [faces]);
  useEffect(() => () => shaded.forEach((m) => m.dispose()), [shaded]);

  // half the screen (about a third on a slower device), with mipmaps for the blur
  const target = useMemo(() => {
    const k = reduced ? 0.35 : 0.5;
    const t = new THREE.WebGLRenderTarget(Math.max(64, Math.round(size.width * k)), Math.max(64, Math.round(size.height * k)), {
      type: THREE.HalfFloatType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
    });
    t.texture.name = "floor-mirror";
    return t;
  }, [size.width, size.height, reduced]);
  useEffect(() => {
    uniforms.tReflect.value = target.texture;
    return () => target.dispose();
  }, [target, uniforms]);

  const work = useMemo(() => ({
    mirror: new THREE.PerspectiveCamera(), plane: new THREE.Plane(), normal: new THREE.Vector3(0, 1, 0), point: new THREE.Vector3(),
    eye: new THREE.Vector3(), look: new THREE.Vector3(), aim: new THREE.Vector3(), rotation: new THREE.Matrix4(),
    clip: new THREE.Vector4(), q: new THREE.Vector4(),
  }), []);

  useFrame((state) => {
    if (!enabled) return;
    const cam = state.camera as THREE.PerspectiveCamera;
    const id = roomAt(model, storey, cam.position.x, cam.position.z)?.id ?? null;
    if (id !== current.current) {
      current.current = id;
      setRoom(id);
    }
    const first = group.current?.children[0] as THREE.Mesh | undefined;
    if (!first || !cam.isPerspectiveCamera) return;
    const w = work;
    // the mirror plane: the floor's top, facing up, in world space
    first.updateWorldMatrix(true, false);
    w.point.set(0, (first.geometry.attributes.position as THREE.BufferAttribute).getY(0), 0).applyMatrix4(first.matrixWorld);
    w.eye.setFromMatrixPosition(cam.matrixWorld);
    if (w.eye.y <= w.point.y) return; // under the floor: nothing to mirror
    // the camera mirrored in the plane
    w.rotation.extractRotation(cam.matrixWorld);
    w.look.set(0, 0, -1).applyMatrix4(w.rotation).add(w.eye);
    const mirror = w.mirror;
    mirror.position.set(w.eye.x, 2 * w.point.y - w.eye.y, w.eye.z);
    w.aim.set(w.look.x, 2 * w.point.y - w.look.y, w.look.z);
    mirror.up.set(0, 1, 0).applyMatrix4(w.rotation);
    mirror.up.y = -mirror.up.y;
    mirror.lookAt(w.aim);
    mirror.near = cam.near;
    mirror.far = cam.far;
    mirror.updateMatrixWorld();
    mirror.projectionMatrix.copy(cam.projectionMatrix);
    // clip everything under the floor (an oblique near plane)
    w.plane.setFromNormalAndCoplanarPoint(w.normal, w.point).applyMatrix4(mirror.matrixWorldInverse);
    w.clip.set(w.plane.normal.x, w.plane.normal.y, w.plane.normal.z, w.plane.constant);
    const e = mirror.projectionMatrix.elements;
    w.q.set((Math.sign(w.clip.x) + e[8]) / e[0], (Math.sign(w.clip.y) + e[9]) / e[5], -1, (1 + e[10]) / e[14]);
    w.clip.multiplyScalar(2 / w.clip.dot(w.q));
    e[2] = w.clip.x;
    e[6] = w.clip.y;
    e[10] = w.clip.z + 1 - 0.003;
    e[14] = w.clip.w;
    mirror.projectionMatrixInverse.copy(mirror.projectionMatrix).invert();
    uniforms.textureMatrix.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1)
      .multiply(mirror.projectionMatrix).multiply(mirror.matrixWorldInverse);

    // draw: without the mirror itself, the editing aids, or a fresh shadow pass
    const hidden: THREE.Object3D[] = [];
    scene.traverse((o) => {
      if (o.visible && (o === group.current || (o.userData[NO_PHOTO] && !o.userData.character))) {
        o.visible = false;
        hidden.push(o);
      }
    });
    const shadows = gl.shadowMap.autoUpdate;
    const before = gl.getRenderTarget();
    gl.shadowMap.autoUpdate = false;
    gl.setRenderTarget(target);
    gl.clear();
    gl.render(scene, mirror);
    gl.setRenderTarget(before);
    gl.shadowMap.autoUpdate = shadows;
    for (const o of hidden) o.visible = true;
  }, -1);

  if (!enabled || !floors.length) return null;
  return (
    <group ref={group} userData={{ mirror: true }}>
      {floors.map(({ part }, i) => (
        <mesh key={part.id} geometry={faces[i]} material={shaded[i]} receiveShadow raycast={noRaycast} name={`${part.name}_Mirror`} />
      ))}
    </group>
  );
}
