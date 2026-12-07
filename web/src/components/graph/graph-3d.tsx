"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Html, Line, OrbitControls } from "@react-three/drei";
import { AdditiveBlending, Color, Vector3, type Camera } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { SeverityBadge } from "@/components/severity-badge";
import { fmtValue } from "@/lib/domain/overview";
import {
  bubbleRadius,
  shortName,
  type Placement,
  type Scene,
  type SceneNode,
  type Vec3,
} from "@/lib/domain/graph-scene";
import { cn } from "@/lib/utils";
import { groupStyle, type GroupKey } from "./kinds";

interface Props {
  scene: Scene;
  placement: Placement;
  selected: number | null;
  /** bubbles matching the search; empty = no search */
  matches: ReadonlySet<number>;
  searching: boolean;
  dark: boolean;
  /** change it to put the camera back where it started */
  resetSignal: number;
  onSelect: (id: number) => void;
}

const CENTER_BUBBLE = 1.45;

function tint(hex: string, dark: boolean, amount: number) {
  return new Color(hex).lerp(new Color(dark ? "#1b1b1f" : "#ffffff"), amount);
}

/** A line between two bubbles, bowed slightly away from the centre so lines don't all cross in one point. */
function curve(a: Vec3, b: Vec3, bow: number, steps = 20): Vec3[] {
  const m: Vec3 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
  const l = Math.hypot(...m) || 1;
  const len = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
  const k = (bow * len) / l;
  const c: Vec3 = [
    m[0] + m[0] * k,
    m[1] + m[1] * k + bow * 0.4,
    m[2] + m[2] * k,
  ];
  const out: Vec3[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const u = 1 - t;
    out.push([
      u * u * a[0] + 2 * u * t * c[0] + t * t * b[0],
      u * u * a[1] + 2 * u * t * c[1] + t * t * b[1],
      u * u * a[2] + 2 * u * t * c[2] + t * t * b[2],
    ]);
  }
  return out;
}

/**
 * The knowledge graph as a 3D network: the centre bubble in the middle, each group a cloud of bubbles
 * floating around it, every verified line drawn between them. It turns slowly until you touch it.
 * Drag to rotate, scroll to zoom, right-drag to pan, click a bubble (or its name) to open it.
 */
export default function Graph3D({
  scene,
  placement,
  selected,
  matches,
  searching,
  dark,
  resetSignal,
  onSelect,
}: Props) {
  const controls = useRef<OrbitControlsImpl>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [spin, setSpin] = useState(true);
  const far = placement.extent;
  // far enough that the whole network fits the 40° field of view, seen from a little above
  const home = useMemo<Vec3>(() => {
    const d = far * 2.35 + 3;
    return [0, d * 0.3, d * 0.95];
  }, [far]);

  useEffect(() => {
    const c = controls.current;
    if (!c || !resetSignal) return;
    c.object.position.set(...home);
    c.target.set(0, 0, 0);
    c.update();
    setSpin(true);
  }, [resetSignal, home]);

  const focus = hover ?? selected;
  const pos = (id: number) => placement.pos.get(id) ?? null;
  const radius = (n: SceneNode) =>
    n.id === scene.center.id ? CENTER_BUBBLE : bubbleRadius(n.lines);
  const spinning =
    spin &&
    !searching &&
    (selected == null || selected === scene.center.id) &&
    hover == null;

  return (
    <Canvas
      camera={{ position: home, fov: 40, near: 0.5, far: far * 14 }}
      dpr={[1, 2]}
      onPointerMissed={() => setHover(null)}
      fallback={
        <p className="p-6 text-sm text-muted-foreground">
          The 3D view needs WebGL. Use the 2D graph or the list instead.
        </p>
      }
      aria-label={`3D knowledge graph centred on ${scene.center.name}: ${scene.nodes.size - 1} connected bubbles in ${scene.groups.length} groups. The list view shows the same content as text.`}
    >
      {/* drei's first <Html> of a canvas can stay empty (seen with React 19.3): this empty one takes that slot */}
      <Html position={[0, -500, 0]} style={{ display: "none" }}>
        <span />
      </Html>
      <ambientLight intensity={dark ? 0.75 : 1.25} />
      <hemisphereLight
        args={[dark ? "#6a6a80" : "#ffffff", dark ? "#101014" : "#efe7df", 0.7]}
      />
      <directionalLight position={[14, 22, 18]} intensity={dark ? 1.1 : 1.3} />
      <pointLight
        position={[0, 0, 0]}
        intensity={dark ? 18 : 10}
        distance={far * 1.2}
        color={groupStyle(scene.center.kind).light}
      />

      {/* a faint glow around each cluster, like a lobe */}
      {placement.groups.map((g) => {
        const st = groupStyle(g.key);
        const group = scene.groups.find((x) => x.key === g.key)!;
        return (
          <group key={g.key}>
            <mesh position={g.at}>
              <sphereGeometry args={[g.r, 32, 24]} />
              <meshBasicMaterial
                color={dark ? st.dark : st.light}
                transparent
                opacity={dark ? 0.07 : 0.06}
                depthWrite={false}
                blending={dark ? AdditiveBlending : undefined}
              />
            </mesh>
            <Html
              position={[g.at[0], g.at[1] + g.r + 0.3, g.at[2]]}
              center
              zIndexRange={[30, 21]}
              style={{ pointerEvents: "none" }}
            >
              <GroupLabel
                kind={g.key}
                count={group.total}
                shown={group.members.length}
              />
            </Html>
          </group>
        );
      })}

      {scene.links.map((l) => {
        const a = pos(l.source);
        const b = pos(l.target);
        if (!a || !b) return null;
        const touches =
          focus != null && (l.source === focus || l.target === focus);
        const hit =
          !searching || matches.has(l.source) || matches.has(l.target);
        const other = l.source === scene.center.id ? l.target : l.source;
        const st = groupStyle(scene.nodes.get(other)?.kind ?? "document");
        const agent = l.source < 0;
        const hue = dark ? st.dark : st.light;
        const color = agent || l.primary ? hue : dark ? "#7a7a86" : "#b4aca4";
        return (
          <Line
            key={l.key}
            points={curve(a, b, l.primary ? 0.08 : 0.18)}
            color={color}
            lineWidth={touches ? 3 : l.primary ? 1.6 : 1}
            dashed={!l.primary}
            dashSize={0.45}
            gapSize={0.3}
            transparent
            opacity={
              !hit
                ? 0.08
                : focus != null && !touches
                  ? 0.22
                  : touches
                    ? 1
                    : 0.65
            }
          />
        );
      })}

      <Bubble
        node={scene.center}
        at={[0, 0, 0]}
        r={CENTER_BUBBLE}
        dark={dark}
        center
        selected={selected === scene.center.id}
        hovered={hover === scene.center.id}
        dim={searching && !matches.has(scene.center.id)}
        matched={searching && matches.has(scene.center.id)}
        label
        onSelect={onSelect}
        onHover={setHover}
      />
      {scene.groups.flatMap((g) =>
        g.members.map((n, i) => {
          const at = pos(n.id);
          if (!at) return null;
          const matched = searching && matches.has(n.id);
          return (
            <Bubble
              key={n.id}
              node={n}
              at={at}
              r={radius(n)}
              dark={dark}
              selected={selected === n.id}
              hovered={hover === n.id}
              dim={searching && !matched}
              matched={matched}
              label={
                matched ||
                selected === n.id ||
                hover === n.id ||
                g.members.length <= 3 ||
                (g.key !== "event" && i < 2)
              }
              onSelect={onSelect}
              onHover={setHover}
            />
          );
        }),
      )}

      <OrbitControls
        ref={controls}
        makeDefault
        enableDamping
        dampingFactor={0.08}
        autoRotate={spinning}
        autoRotateSpeed={0.55}
        minDistance={4}
        maxDistance={far * 6 + 20}
        onStart={() => setSpin(false)}
      />
      <FocusRig
        target={
          selected != null && selected !== scene.center.id
            ? pos(selected)
            : null
        }
      />
    </Canvas>
  );
}

/** Glides the orbit centre to the selected bubble, keeping the viewing angle; stops when you grab the view. */
export function FocusRig({ target }: { target: Vec3 | null }) {
  const { controls, camera } = useThree() as unknown as {
    controls: OrbitControlsImpl | null;
    camera: Camera;
  };
  const goal = useRef<Vector3 | null>(null);
  const key = target ? target.join(",") : "";
  useEffect(() => {
    goal.current = target ? new Vector3(...target) : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => {
    if (!controls) return;
    const stop = () => (goal.current = null);
    controls.addEventListener("start", stop);
    return () => controls.removeEventListener("start", stop);
  }, [controls]);
  useFrame(() => {
    const g = goal.current;
    if (!g || !controls) return;
    const step = g.clone().sub(controls.target).multiplyScalar(0.08);
    if (step.lengthSq() < 1e-5) {
      goal.current = null;
      return;
    }
    controls.target.add(step);
    camera.position.add(step);
    controls.update();
  });
  return null;
}

export function Bubble({
  node,
  at,
  r,
  dark,
  center,
  selected,
  hovered,
  dim,
  matched,
  label,
  onSelect,
  onHover,
}: {
  node: SceneNode;
  at: Vec3;
  r: number;
  dark: boolean;
  center?: boolean;
  selected: boolean;
  hovered: boolean;
  dim: boolean;
  matched: boolean;
  label: boolean;
  onSelect: (id: number) => void;
  onHover: (id: number | null) => void;
}) {
  const st = groupStyle(node.kind);
  const hue = dark ? st.dark : st.light;
  const body = useMemo(
    () => (center ? new Color(hue) : tint(hue, dark, dark ? 0.2 : 0.3)),
    [hue, dark, center],
  );
  const scale = selected || hovered ? 1.2 : matched ? 1.12 : 1;
  const opacity = dim ? 0.2 : 1;
  return (
    <group position={at}>
      <group
        onClick={(e) => {
          e.stopPropagation();
          onSelect(node.id);
        }}
        onPointerOver={(e) => {
          e.stopPropagation();
          onHover(node.id);
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          onHover(null);
          document.body.style.cursor = "";
        }}
      >
        {/* a hit target bigger than the bubble, so small bubbles are easy to click */}
        <mesh visible={false}>
          <sphereGeometry args={[Math.max(r * 1.5, 0.95), 12, 8]} />
        </mesh>
        <mesh scale={scale}>
          <sphereGeometry args={[r, 40, 28]} />
          <meshStandardMaterial
            color={body}
            emissive={hue}
            emissiveIntensity={
              selected ? 0.6 : matched ? 0.45 : center ? 0.35 : 0.12
            }
            roughness={0.3}
            metalness={0.05}
            transparent={dim}
            opacity={opacity}
          />
        </mesh>
        {/* soft halo */}
        <mesh scale={scale * (center ? 1.45 : 1.3)}>
          <sphereGeometry args={[r, 24, 16]} />
          <meshBasicMaterial
            color={hue}
            transparent
            opacity={
              dim ? 0.02 : selected || matched ? 0.22 : center ? 0.16 : 0.08
            }
            depthWrite={false}
          />
        </mesh>
      </group>
      {label && (
        <Html
          position={[0, -r * scale - (center ? 0.35 : 0.25), 0]}
          center
          zIndexRange={center ? [35, 31] : [20, 0]}
          style={{ opacity: dim ? 0.35 : 1 }}
        >
          <button
            type="button"
            className="cursor-pointer"
            onClick={() => onSelect(node.id)}
            onPointerEnter={() => onHover(node.id)}
            onPointerLeave={() => onHover(null)}
          >
            {center ? (
              <CenterCard node={node} />
            ) : (
              <NodeLabel node={node} strong={selected || hovered || matched} />
            )}
          </button>
        </Html>
      )}
    </group>
  );
}

function GroupLabel({
  kind,
  count,
  shown,
}: {
  kind: GroupKey;
  count: number;
  shown: number;
}) {
  const st = groupStyle(kind);
  const Icon = st.icon;
  return (
    <div
      className="flex items-center gap-1.5 rounded-full border bg-card/90 px-3 py-1 text-sm font-semibold whitespace-nowrap shadow-sm backdrop-blur-sm"
      style={{ borderColor: `var(--kind-${kind})` }}
    >
      <Icon
        className="size-4"
        style={{ color: `var(--kind-${kind})` }}
        aria-hidden
      />
      {st.label}
      <span className="font-normal text-muted-foreground">
        ({count}
        {shown < count && `, ${shown} shown`})
      </span>
    </div>
  );
}

function NodeLabel({ node, strong }: { node: SceneNode; strong: boolean }) {
  return (
    <div
      className={cn(
        "max-w-44 rounded-md border bg-card/90 px-2 py-0.5 text-center text-[11px] leading-tight whitespace-nowrap shadow-sm",
        strong && "font-semibold ring-2 ring-primary/60",
      )}
    >
      {shortName(
        node.alert ? node.name.split(":")[0] : node.name,
        strong ? 40 : 22,
      )}
      {node.alert && (
        <span className="block font-semibold tabular-nums">
          {fmtValue(node.alert.new_value, node.alert.unit)}
        </span>
      )}
    </div>
  );
}

function CenterCard({ node }: { node: SceneNode }) {
  const st = groupStyle(node.kind);
  const Icon = st.icon;
  const a = node.alert;
  return (
    <div
      className="rounded-lg border-2 bg-card/90 px-2.5 py-1 text-center whitespace-nowrap shadow-md backdrop-blur-sm"
      style={{ borderColor: `var(--kind-${node.kind})` }}
    >
      <p className="flex items-center justify-center gap-1 text-[13px] leading-snug font-semibold">
        <Icon
          className="size-3.5 shrink-0"
          style={{ color: `var(--kind-${node.kind})` }}
          aria-label={st.singular}
        />
        {shortName(a ? node.name.split(":")[0] : node.name, 44)}
      </p>
      {a && (
        <p className="flex items-center justify-center gap-1.5 text-[13px]">
          <span className="font-semibold tabular-nums">
            {fmtValue(a.new_value, a.unit)}
          </span>
          <SeverityBadge severity={a.severity} />
        </p>
      )}
    </div>
  );
}
