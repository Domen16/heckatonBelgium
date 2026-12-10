/**
 * The official sources the Challenge 1 mentors named (9 Dec 2026), in their grouping.
 * Each publisher points at its registry rows (collected through the normal four-eyes registry), or says plainly
 * why it is not collected. Nothing here bypasses the registry: a row only shows documents once it is approved.
 */
import { BookOpenText, Building2, Landmark, Scale, UtilityPole, type LucideIcon } from "lucide-react";

export type OfficialGroupKey = "newsletters" | "regulators" | "dsos" | "tsos" | "rulebooks" | "other";

export interface OfficialPublisher {
  name: string;
  /** where a person reads it */
  url: string;
  /** source_registry ids that collect it */
  registry: number[];
  /** why it is not collected (shown instead of documents) */
  blocked?: string;
}

export interface OfficialGroup {
  key: OfficialGroupKey;
  label: string;
  blurb: string;
  icon: LucideIcon;
  publishers: OfficialPublisher[];
}

const REFUSES = "The site refuses automated access (HTTP 403). We respect that and do not work around it.";
const BROWSER_ONLY = "Its news list is built in the browser: no feed, no readable list and no sitemap entries to collect.";

export const OFFICIAL_GROUPS: OfficialGroup[] = [
  {
    key: "newsletters",
    label: "Newsletters",
    blurb: "European bodies, research and the regional energy agencies.",
    icon: BookOpenText,
    publishers: [
      { name: "ENTSO-E", url: "https://www.entsoe.eu/news/", registry: [90] },
      { name: "ACER", url: "https://www.acer.europa.eu/news", registry: [7, 71] },
      { name: "Florence School of Regulation", url: "https://fsr.eui.eu/news/", registry: [91] },
      { name: "EnergyVille", url: "https://energyville.be/en/news", registry: [92] },
      {
        name: "VEKA (Flanders)",
        url: "https://www.vlaanderen.be/veka/nieuwsbrieven-van-het-vlaams-energie-en-klimaatagentschap",
        registry: [],
        blocked: "Its newsletters go out by email only; vlaanderen.be has no public archive, feed or sitemap for them.",
      },
      {
        name: "Bruxelles Environnement (Brussels)",
        url: "https://environnement.brussels/",
        registry: [],
        blocked: "The site answered 503 (unavailable) when we checked on 9 Dec 2026. To retry.",
      },
      { name: "SPW Énergie (Wallonia)", url: "https://energie.wallonie.be/", registry: [94] },
    ],
  },
  {
    key: "regulators",
    label: "Regulators",
    blurb: "Federal and regional energy regulators.",
    icon: Scale,
    publishers: [
      { name: "CREG", url: "https://www.creg.be/en/publications", registry: [6, 70] },
      { name: "VNR (Flanders)", url: "https://www.vlaamsenutsregulator.be/nieuws", registry: [95] },
      { name: "Brugel (Brussels)", url: "https://brugel.brussels/", registry: [96] },
      { name: "CWaPE (Wallonia)", url: "https://www.cwape.be/", registry: [63] },
    ],
  },
  {
    key: "dsos",
    label: "DSOs",
    blurb: "Belgian distribution system operators.",
    icon: UtilityPole,
    publishers: [
      { name: "Fluvius", url: "https://www.fluvius.be/nl/nieuws", registry: [97] },
      { name: "Sibelga", url: "https://www.sibelga.be/fr/nouvelles", registry: [98] },
      { name: "ORES", url: "https://www.ores.be/", registry: [], blocked: "No public news list, feed or sitemap found on ores.be." },
      { name: "RESA", url: "https://www.resa.be/fr/news/", registry: [], blocked: BROWSER_ONLY },
    ],
  },
  {
    key: "tsos",
    label: "TSOs",
    blurb: "Elia and the neighbouring and European transmission system operators.",
    icon: Landmark,
    publishers: [
      { name: "Elia", url: "https://www.elia.be/en/news/press-releases", registry: [72] },
      { name: "RTE", url: "https://www.rte-france.com/actualites", registry: [99] },
      { name: "TenneT", url: "https://www.tennet.eu/news", registry: [], blocked: REFUSES },
      { name: "50Hertz", url: "https://www.50hertz.com/en/Media/", registry: [], blocked: BROWSER_ONLY },
      { name: "National Grid", url: "https://www.nationalgrid.com/media-centre/press-releases", registry: [], blocked: REFUSES },
      { name: "Amprion", url: "https://www.amprion.net/Presse/", registry: [], blocked: REFUSES },
      { name: "TransnetBW", url: "https://www.transnetbw.com/en/newsroom", registry: [], blocked: REFUSES },
      { name: "Terna", url: "https://www.terna.it/en/media/press-releases", registry: [], blocked: BROWSER_ONLY },
    ],
  },
  {
    key: "rulebooks",
    label: "Rulebooks",
    blurb: "The rules behind balancing and emergency operation, as full text Ask can cite article by article.",
    icon: Scale,
    publishers: [
      {
        name: "EU network codes: EB GL, SO GL, NC ER (Publications Office)",
        url: "https://eur-lex.europa.eu/eli/reg/2017/2195/oj",
        registry: [103],
      },
      {
        name: "Elia Balancing Rules, T&C BSP and T&C BRP",
        url: "https://www.elia.be/en/electricity-market-and-system/document-library",
        registry: [],
        blocked: REFUSES,
      },
    ],
  },
  {
    key: "other",
    label: "Other",
    blurb: "Gas and other system operators.",
    icon: Building2,
    publishers: [{ name: "Fluxys", url: "https://www.fluxys.com/en/news", registry: [100] }],
  },
];

/** Elia's own press page (elia.be) refuses bots; its investor newsroom (row 72) is what we collect. */
export const OFFICIAL_NOTES: Record<string, string> = {
  Elia: "elia.be press releases refuse automated access (HTTP 403); we collect the Elia Group investor newsroom instead.",
};

export const OFFICIAL_REGISTRY_IDS = OFFICIAL_GROUPS.flatMap((g) => g.publishers.flatMap((p) => p.registry));
