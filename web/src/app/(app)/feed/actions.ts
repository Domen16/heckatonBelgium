"use server";

import { revalidatePath } from "next/cache";
import { api, toResult, unwrap } from "@/lib/api/server";

export async function markRead(id: number) {
  const r = await toResult(() => unwrap(api().POST("/feed/{nid}/read", { params: { path: { nid: id } } })));
  revalidatePath("/feed");
  return r;
}

export async function markAllRead() {
  const r = await toResult(() => unwrap<{ marked_read: number }>(api().POST("/feed/read-all")));
  revalidatePath("/feed");
  return r;
}
