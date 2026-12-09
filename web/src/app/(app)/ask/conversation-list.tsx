"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { MessageSquare, MoreHorizontal, Pencil, Pin, PinOff, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import type { AskConversationSummary } from "@/lib/api/models";
import { deleteConversationAction, pinConversationAction, renameConversationAction } from "./actions";

/** "Today", "Yesterday", "Previous 7 days", "Older": the groups a chat app shows. */
function groupOf(iso: string, now: Date): string {
  const d = new Date(iso);
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86_400_000);
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff < 7) return "Previous 7 days";
  if (diff < 30) return "Previous 30 days";
  return "Older";
}

/** The saved conversations (pinned first, then by last activity), with New chat, rename, pin and delete. */
export function ConversationList({
  conversations,
  activeId,
  onNavigate,
}: {
  conversations: AskConversationSummary[];
  activeId: number | null;
  /** called after a link is followed (closes the mobile sheet) */
  onNavigate?: () => void;
}) {
  const router = useRouter();
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [confirm, setConfirm] = useState<AskConversationSummary | null>(null);
  const [busy, start] = useTransition();

  const now = new Date();
  const groups: { label: string; items: AskConversationSummary[] }[] = [];
  for (const c of conversations) {
    const label = c.pinned ? "Pinned" : groupOf(c.updated_at, now);
    const g = groups.find((x) => x.label === label);
    if (g) g.items.push(c);
    else groups.push({ label, items: [c] });
  }

  function rename(id: number) {
    const title = draft.trim();
    setEditing(null);
    if (!title) return;
    start(async () => {
      const r = await renameConversationAction(id, title);
      if (!r.ok) toast.error(r.message);
      router.refresh();
    });
  }

  function pin(c: AskConversationSummary) {
    start(async () => {
      const r = await pinConversationAction(c.id, !c.pinned);
      if (!r.ok) toast.error(r.message);
      router.refresh();
    });
  }

  function remove(c: AskConversationSummary) {
    setConfirm(null);
    start(async () => {
      const r = await deleteConversationAction(c.id);
      if (!r.ok) {
        toast.error(r.message);
        return;
      }
      toast.success("Conversation deleted");
      if (c.id === activeId) router.push("/ask");
      router.refresh();
    });
  }

  return (
    <nav aria-label="Conversations" className="flex h-full min-h-0 flex-col">
      <Button asChild variant="outline" className="mb-3 w-full justify-start">
        <Link href="/ask" onClick={onNavigate}>
          <Plus aria-hidden /> New chat
        </Link>
      </Button>

      <div className={cn("-mx-1 min-h-0 flex-1 overflow-y-auto px-1", busy && "opacity-70")}>
        {conversations.length === 0 && (
          <p className="px-2 py-4 text-sm text-muted-foreground">Your conversations are saved here.</p>
        )}
        {groups.map((g) => (
          <section key={g.label} className="mb-3">
            <h2 className="px-2 pb-1 text-xs font-medium text-muted-foreground">{g.label}</h2>
            <ul className="space-y-0.5">
              {g.items.map((c) => {
                const active = c.id === activeId;
                return (
                  <li key={c.id} className="group relative">
                    {editing === c.id ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          rename(c.id);
                        }}
                      >
                        <Input
                          autoFocus
                          value={draft}
                          maxLength={120}
                          aria-label="Conversation title"
                          onChange={(e) => setDraft(e.target.value)}
                          onBlur={() => rename(c.id)}
                          onKeyDown={(e) => e.key === "Escape" && setEditing(null)}
                          className="h-8 text-sm"
                        />
                      </form>
                    ) : (
                      <Link
                        href={`/ask/${c.id}`}
                        onClick={onNavigate}
                        aria-current={active ? "page" : undefined}
                        title={c.title}
                        className={cn(
                          "flex items-center gap-2 rounded-md py-1.5 pr-8 pl-2 text-sm transition-colors hover:bg-muted",
                          active && "bg-accent font-medium text-accent-foreground hover:bg-accent",
                        )}
                      >
                        <MessageSquare className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="truncate">{c.title}</span>
                      </Link>
                    )}
                    {editing !== c.id && (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button
                            variant="ghost"
                            size="icon-xs"
                            aria-label={`Options for ${c.title}`}
                            className="absolute top-1/2 right-1 -translate-y-1/2 opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100 md:aria-expanded:opacity-100"
                          >
                            <MoreHorizontal aria-hidden />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem
                            onSelect={() => {
                              setDraft(c.title);
                              setEditing(c.id);
                            }}
                          >
                            <Pencil aria-hidden /> Rename
                          </DropdownMenuItem>
                          <DropdownMenuItem onSelect={() => pin(c)}>
                            {c.pinned ? <PinOff aria-hidden /> : <Pin aria-hidden />} {c.pinned ? "Unpin" : "Pin"}
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem variant="destructive" onSelect={() => setConfirm(c)}>
                            <Trash2 aria-hidden /> Delete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>

      <Dialog open={confirm !== null} onOpenChange={(o) => !o && setConfirm(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this conversation?</DialogTitle>
            <DialogDescription>
              &ldquo;{confirm?.title}&rdquo; and all its answers will be deleted. This can&rsquo;t be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={() => confirm && remove(confirm)}>
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </nav>
  );
}
