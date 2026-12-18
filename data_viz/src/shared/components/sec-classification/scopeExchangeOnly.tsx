/**
 * scopeExchangeOnly — the classification nav's EXCHANGE-ONLY tree shape
 * (the picked venue IS the entity — Margin Trends' exchange attribution,
 * the Signals Risks page): NO classification tree at all — just the base
 * chrome's ONE Exchange row (SSE 上交所 / SZSE 深交所, options overridable
 * through `exchangeOptions`), then the page's navRows.
 */
import SecClassificationNavBase from "./SecClassificationNavBase";
import type { NavDerived } from "./navDerived";

export default function ScopeExchangeOnly({ d }: { d: NavDerived }) {
  return (
    <SecClassificationNavBase d={d}>
      {d.navRows}
    </SecClassificationNavBase>
  );
}
