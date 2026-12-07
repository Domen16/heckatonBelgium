"use client";

import { UniversalSearch } from "@/components/wiki/universal-search";

/** The app bar's search: every kind of data, each result opens its wiki page. Ctrl/⌘ K. */
export function GlobalSearch() {
  return <UniversalSearch className="hidden w-full max-w-md md:block" shortcut />;
}
