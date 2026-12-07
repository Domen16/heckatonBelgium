/** Human names for the change detector's rules (change_rules.name). */
const RULE_LABELS: Record<string, string> = {
  price_spike: "Price spike",
  negative_price: "Negative price",
  daily_move: "Daily move",
  imbalance_extreme: "Extreme imbalance",
  new_document: "New document",
  document_version: "Document changed",
  revision: "Data revised",
  validation: "Quality status changed",
  graph_fact: "New verified fact",
};

export function ruleLabel(rule: string): string {
  return RULE_LABELS[rule] ?? rule.replace(/_/g, " ");
}
