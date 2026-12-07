/** Adds the value if missing, removes it if present (for multi-select toggles). */
export function toggleIn<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}
