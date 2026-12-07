"use client";

import { useState, useTransition } from "react";
import type { EntityDetail } from "@/lib/api/models";
import { getEntity } from "../actions";

/** The selected bubble's detail, loaded on demand; starts with what the server already sent. */
export function useEntityDetail(initial: EntityDetail | null) {
  const [detail, setDetail] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [loading, start] = useTransition();
  function load(id: number) {
    setError(null);
    start(async () => {
      const r = await getEntity(id);
      if (r.ok) setDetail(r.data);
      else setError(r.message);
    });
  }
  return { detail, error, loading, load };
}
