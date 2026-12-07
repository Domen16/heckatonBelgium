import "server-only";
import { cache } from "react";

/** One "now" per request, so every number on a server-rendered page uses the same instant. */
export const requestNow = cache((): number => Date.now());
