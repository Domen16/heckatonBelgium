import type { LucideIcon } from "lucide-react";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import type { Profile, Workspace, WorkspaceWidget } from "@/lib/api/persona-models";

/** What every widget gets: its own config (from the persona registry or my layout) and the workspace around it. */
export interface WidgetProps {
  widget: WorkspaceWidget;
  workspace: Workspace & { profile: Profile };
  canAsk: boolean;
}

/** The frame of one widget: the shared Panel, with the registry's description as the hint. */
export function WidgetFrame({
  widget,
  icon,
  actions,
  children,
}: {
  widget: WorkspaceWidget;
  icon: LucideIcon;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Panel title={widget.title} icon={icon} hint={widget.description} actions={actions} className="h-full">
      {children}
    </Panel>
  );
}

export function WidgetError({ widget, icon, message }: { widget: WorkspaceWidget; icon: LucideIcon; message: string }) {
  return (
    <WidgetFrame widget={widget} icon={icon}>
      <ErrorPanel title="Could not load this widget" message={message} />
    </WidgetFrame>
  );
}

/** A quiet "nothing here" line inside a widget (the big EmptyState is for whole screens). */
export function WidgetEmpty({ children }: { children: React.ReactNode }) {
  return <p className="rounded-md border border-dashed px-3 py-4 text-center text-sm text-muted-foreground">{children}</p>;
}
