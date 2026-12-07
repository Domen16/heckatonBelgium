import { cn } from "@/lib/utils";
import { kindStyle } from "./kinds";

/** The coloured dot for an entity kind, the same colour as its bubble in the graph. */
export function KindDot({ kind, className }: { kind: string; className?: string }) {
  return <span className={cn("size-2.5 shrink-0 rounded-full", className)} style={{ background: kindStyle(kind).color }} aria-hidden />;
}

/** Name with its kind dot and kind label, e.g. "● ACER (regulator)". */
export function EntityName({ name, kind }: { name: string; kind: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <KindDot kind={kind} />
      <span className="font-medium">{name}</span>
      <span className="text-xs text-muted-foreground">({kindStyle(kind).label.toLowerCase()})</span>
    </span>
  );
}
