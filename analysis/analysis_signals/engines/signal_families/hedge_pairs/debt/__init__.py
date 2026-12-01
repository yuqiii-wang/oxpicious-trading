"""hedge_pairs DEBT mode — the sub package of the family's second pair
universe (2026-11-29): a broad-market index curve + a ChinaBond YIELD
leg (the treasury curve at a tenor, or a credit curve — config
HP_DEBT_YIELD_LEGS). The rules are the pair's TWO legs (the 2026-11-29
two-leg refactor, user-directed "refactor the rule that there should be
two legs" — the broad-market curve left the trigger and the witnesses;
it stays in the INDUSTRY trio's rule) governed by the bond yield
curve's LEVEL and the stock-bond SEE-SAW since the 2026-11-30
yield-level refactor (user-directed "on low yield consider sell, high
yield consider buy, totally refactor portfolio rules disregarding the
current set up"). The methods are MERGED INTO the signal base class:
DebtSub (DebtModeMixin + DebtWashMixin + DebtYieldHighMixin +
DebtMembersMixin) is composed into HedgePairTrioEntry.

  mode        the mode's ONE chunk — every debt pair built on the
              family's pair machinery, the yield leg's level / trend
              gauges, the pair's see-saw reading and the two leg
              response axes attached, then the rules + the checks + the
              fragment collection
  wash        the hp_debt_wash run — BUY the index with the bond as the
              hedge: the index in its own RSI capitulation tail, the
              bond rallying (the rally rungs, NONE the loosest at-least
              rung), under the LEVEL VETO (the yield NOT approaching its
              all-year low — the bond at its all-year high is the SELL
              stance, never a hedge to buy) and the SEE-SAW ON (the two
              legs actually hedge); the response axis the index leg's
              own forward blend. Plus the mode's measured asymmetry
              checks (the selloff wash, the blow-off x rich premium, the
              low-yield SELL both ways, the veto's own evidence) — run,
              logged, never shipped.
  yield_high  the hp_debt_yield_high run — BUY the bond at the HIGH-
              yield turn (the yield back below its trailing-year band
              high after its HIGH streak); the response axis the bond
              leg's own forward blend.
  members     the events' member records — the index witness and the
              yield leg's witness for either rule, the regime readings
              (the level, the see-saw) and the premium riding as
              context.
"""
from .members import DebtMembersMixin
from .mode import DebtModeMixin
from .wash import DebtWashMixin
from .yield_high import DebtYieldHighMixin


class DebtSub(DebtModeMixin, DebtWashMixin, DebtYieldHighMixin,
              DebtMembersMixin):
    """The DEBT mode's methods, composed into HedgePairTrioEntry (a
    partial of it — never instantiated alone)."""
    pass


__all__ = ["DebtSub", "DebtModeMixin", "DebtWashMixin",
           "DebtYieldHighMixin", "DebtMembersMixin"]
