# Real-money battles: state research notes (for an attorney — NOT legal advice, NOT clearance)

Written by an AI assistant from general knowledge, with no live statute lookup. Treat every line as "ask about this",
not as a fact. Nothing in the code allows any state; `ALLOWED_STATES` in `apps/economy/moneybattle_gate.py` is empty.

## The format to be assessed
Members pay an entry stake. Each submits a performance. Other members rate them. The best community rating wins the pot.

## Why it is not obviously safe anywhere
Most US states test a paid contest with a prize by three elements: entry fee (consideration), a prize, and whether
chance or skill decides the winner. Two things push this format toward risk: the judging is subjective and crowd-driven
(some states ask whether the outcome is predominantly skill, others whether chance plays ANY material part), and the
winners are paid from other entrants' money rather than by a sponsor.

## States commonly flagged for extra care with paid skill contests (VERIFY each; some may be wrong or outdated)
Arizona, Arkansas, Connecticut, Delaware, Louisiana, Montana, South Carolina, South Dakota, Tennessee, Vermont, and
Washington (known for strict gambling rules). Several others require registration or bonding for prize promotions
(New York, Florida, Rhode Island) when a sponsor funds prizes. The attorney's list replaces this one.

## Questions for the attorney
1. Skill or chance, state by state, for rating-decided winners?
2. Would free entry with a sponsor-funded prize avoid most of it?
3. Money-transmitter licensing, or does Stripe Connect cover holding and paying out?
4. Required terms, age/ID checks, tax reporting (1099), and state registration or bonding.
5. Which states to block, in writing, so the allowlist can be filled from it.

## Mechanism (already built, deny-by-default)
`moneybattle_gate.check(user)` refuses when the list is empty, when the member's state is unknown, and when it is not
listed. The member's state has no trusted source yet; the plan is the address on the Stripe Identity check.
