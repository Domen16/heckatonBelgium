/**
 * Some collectors stored UTF-8 text that was decoded as Latin-1/Windows-1252 ("dÃ©cision", "â€“").
 * This repairs it for display only when the text shows that pattern and re-decodes cleanly;
 * anything else is returned unchanged.
 */
const CP1252: Record<string, number> = {
  "€": 0x80, "‚": 0x82, "ƒ": 0x83, "„": 0x84, "…": 0x85, "†": 0x86, "‡": 0x87, "ˆ": 0x88, "‰": 0x89, "Š": 0x8a,
  "‹": 0x8b, "Œ": 0x8c, "Ž": 0x8e, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "–": 0x96, "—": 0x97,
  "˜": 0x98, "™": 0x99, "š": 0x9a, "›": 0x9b, "œ": 0x9c, "ž": 0x9e, "Ÿ": 0x9f,
};
const SUSPECT = /[ÃÂâ][\u0080-\u00bf€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ]/;

export function fixMojibake(s: string): string;
export function fixMojibake(s: string | null | undefined): string | null | undefined;
export function fixMojibake(s: string | null | undefined) {
  if (!s || !SUSPECT.test(s)) return s;
  const bytes: number[] = [];
  for (const ch of s) {
    const c = ch.codePointAt(0)!;
    if (c < 0x100) bytes.push(c);
    else if (CP1252[ch] != null) bytes.push(CP1252[ch]);
    else return s; // a real non-Latin character: not mojibake
  }
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(new Uint8Array(bytes));
  } catch {
    return s;
  }
}
