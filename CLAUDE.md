# Music ConnectZ — working notes

## What we build, and for whom (Corey's rules, January 2027)

- **Improve what is here before building anything new.** MCZ has enough apps. An idea starts as a better version of an app it already fits; a new app, tab or brand name needs Corey to ask for one.
- **Services that charge elsewhere are rebuilt here for members, and StatZ always has full use.** Free and Premium may have less of it where it costs money to run; something that costs nothing to run is given whole to everyone (the PoliticZ test, whose rivals sell the result).

## The cost/gain paradigm (Corey's rule — applies everywhere)

**Every action that moves a resource states its cost and its gain UP FRONT,
before the member commits to it.** Never after, never only in the response.

Format: a red minus for what leaves, a green plus for what arrives, each with
its resource emoji.

```
−1 🏷️   +8 ⚡
```

- **Red / minus** — what it costs you
- **Green / plus** — what you get
- Always the **resource emoji**, never a bare number
- **Up front.** A price discovered by paying it is not a price, it's a bill.

### Resource emoji — use these, they are already established in the codebase

| Resource | Emoji | Where |
|---|---|---|
| Energy | ⚡ | mana; regenerates hourly at reach ÷ tier |
| SpinaZ | 🍥 | coin; earned by rating, referring, AdZ/OfferZ |
| PromptZ | 🏷️ | prepaid AI credits; daily free allowance is separate |
| Money | 💵 | real cash balance, in cents server-side |
| XP | ⭐ | SkillZ progression |

### What this means in practice

- A button that spends something says so **on the button or immediately beside
  it**, not in the result.
- Free actions that *earn* still show the gain — `+1 ⚡` on a rating is the
  reason people rate.
- If an action can fail, say whether a failed attempt is charged. (It usually
  should not be — see `vocalcoach.py`, which bills only after a usable result
  parses.)
- Both sides of a two-sided reward get stated: a referral is `+300 🍥` for the
  referrer and `+100 🍥` for the joinee, and both numbers belong on screen.

### Known violations, not yet fixed

- *(none open on this list.)* CallZ was here for the whole life of this file —
  no live 1:1 surface existed, LessonZ's "CallZ" was a delivery method on a
  booking priced the same as remote or in-person, so there was no per-minute
  rate to state because there was no call. It ships now: `apps/economy/callz.py`
  publishes the callee's rate, the caller's balance and the minutes they can
  afford BEFORE anything rings, the running cost is on screen during the call,
  and the receipt matches the quote. The rate is snapshot at ring so it cannot
  move under a call in progress.

Previously listed here and since fixed, client-side — BossTake's "Send it to
the coach", OCC chat, DirectZ craft, and KeyConnectZ translate all render the
price beside the control that spends it now, before it's pressed. Don't read
this list as exhaustive: a surface not named here was never audited, not
cleared.

---

## The plan numbers as they are now (Dec 25, 2026) — a number quoted lower down is what it was when that section was written

Corey raised the ladders in December. **Read the constant, or `/api/economy/ladders/`, before quoting any of these.** Most
sections below still say "Free 3, Premium 6, StatZ 12"; the RULES in them stand, the figures are history.

- **6 / 12 / 24**: journals, journal templates, note folders, note links, note versions, Parcel templates and groups, budget
  goals, category rules, breath patterns, widgets open, embeds a post, custom groups.
- **6 / 12 / unlimited**: DAW tracks and ImageZ layers (`imagez_layers`), fonts, PaneZ opens, BodieZ on screen and auto-trim, Pro
  Tools edits, pitch changes, duplicate scans.
- **Still 3 / 6 / 12**: daily free prompts, releases a month, FaceZ faces, saved tones, characters, Sonday boards, fields and forms,
  Lilith routines and what follows them (repeating tasks, reminders, projects, areas).
- **Their own**: dock 5 / 10 / 20, EQ bands 5 / 10 / unlimited, glow colours 5 / 8 / unlimited, album songs 12 / 16 / unlimited, anime
  shots 3 / 6 / unlimited, BookZ minutes 5 / 10 / 15, characters in a post 1,000 / 3,000 / unlimited, one upload 300 MB / 1 GB / 10 GB, storage
  2 / 10 / 100 GB.

---

## Substance before the game layer (Corey's third rule)

**Every skill, score and rating must measure the real thing.** The game layer —
XP, badges, ⭐, medians, leaderboards — is a way of SHOWING reality, never a
substitute for measuring it. Gamified reality, not gamified nothing.

The test for any number this app displays: **could a member get a good one
without getting good?** If yes, it is decoration wearing a measurement's
clothes, and it will be found out by the first person who tries.

Two things in this codebase, doing the opposite of each other:

- **`vocalcoach.py` — substance.** The take is sent to a model that actually
  listens, and comes back scored on pitch, timing and tone. The number moves
  because the singing moved. The dimensions come from the instrument's own
  profile, so a drummer isn't scored on breath.
- **`models.directz_ai_rating` — the failure.** It calls itself "a deterministic
  AI craft estimate" and measures contributor count, how many skills were
  listed, description length, sum of skill prices, and whether the duration fits
  the band. **None of that is craft.** A bad video with five contributors and a
  long description scores ~8; a brilliant one-person video with a terse
  description scores ~4. `directz_display_rating` then shows it as the rating
  until three real members rate it.

So the rule, in practice:

- A score derived from **form completeness** is not a score. Count of fields
  filled, length of text, number of collaborators, money spent — none of these
  are quality, and a rating built on them teaches members to pad.
- If the real thing genuinely cannot be measured yet, **say what the number is**
  rather than dressing it up. "Seeded from how staffed this work is" is honest;
  "AI craft estimate" is not.
- Prefer no number to a fake one. An empty rating invites a real one; a fake one
  ends the question.
- **XP and badges may reward effort. Ratings and skill levels may not.** Turning
  up is worth something; it is not worth being called good.

### Known violation — closed

- **`directz_ai_rating` is deleted.** This entry outlived the fix by some weeks,
  which is worth noticing on its own: a "not yet fixed" list nobody re-checks
  sends the next reader to fix something twice.

  What actually happened: `directz_craft.py` replaced it with a model that
  WATCHES the video and scores framing, editing, lighting, sound and story —
  none of which can be satisfied by filling in a form. Migration 0073 nulled
  every score the old formula had already written, because fixing the code that
  makes a number and leaving the number on screen fixes the future and keeps
  the past. And `directz_display_rating` has three states rather than two:
  users / ai / **nothing**, and when it is nothing the rating is None and
  callers render the absence.

  The function then sat deprecated, kept by a docstring saying old rows still
  carried its numbers — untrue from the moment 0073 ran. It is gone now, and
  `test_directz_craft` pins both its absence and that nothing calls it, because
  a discredited scoring function within reach of an import is one somebody will
  reach for.

### ZodiacZ bonuses — the substance rule applied to a horoscope

`apps/economy/signbonus.py` is twelve bonuses, one per star sign, and the
obvious version of it breaks the substance rule in the first line. "Leos get
free SpinaZ" pays a **birthday** — nobody earned one, nobody can change one,
and the test the rule gives ("could a member get a good number without getting
good?") answers itself.

So **every bonus pays an ACTION, and the sign only decides WHICH action you
are nudged at.** A Leo and a Capricorn are pushed at different doors into the
same building and both still have to walk through one. That lands it on the
right side of the line CLAUDE.md already draws — *XP and badges may reward
effort. Ratings and skill levels may not* — because 🍥 is exactly the resource
effort is allowed to move.

Four properties hold it, and each is here because dropping it turns the
feature into a problem:

- **All twelve are worth the same** — `BASE` 20 🍥, `STRETCH` 50 🍥, one pair
  of numbers, not a table. A birthday is the one attribute a member cannot
  change, so it must never be the reason somebody earns less. There is a test
  asserting no bonus carries an amount of its own, because a per-sign number
  is the change that would look harmless.
- **It never touches a measurement.** No rating, no median, no skill level, no
  leaderboard position moves. The sign flavours what you are nudged toward,
  never what you are called.
- **Once each, plus a daily cap.** `unique_together = (user, sign, tier)` caps
  a member at 70 🍥 for life; `DAILY_CAP` is belt and braces for whoever adds
  a thirteenth.
- **The stretch is the SAME action, harder** — never a second action, and
  never the base reworded. Aries's base is going first and its stretch is
  going first *within the hour*; "first while it's empty" would have been the
  same sentence twice and a stretch nobody can miss is not one.

`try_award` swallows: a battle entry, a post and a rating all have to succeed
whether or not the bonus does. And **only actions that already exist** get a
bonus — every hook fires from a live call site (`postz.create_post`,
`battlez.BattleEnterView`, `models.record_referral`, `models.reward_for_rating`,
`skillz.training`, `venuez.VenueBookView`, `collab.CollabDealsView`), because a
bonus for something nobody can do is decoration and this codebase already
knows how those end up.

#### The other zodiac — twelve more, somewhere else in the app

`ANIMALS` is the same engine with the same two numbers, and what makes it
worth adding rather than doubling the first list is that the two zodiacs
disagree on a **different axis**: a star sign is a month and an animal is a
year, so the pairing is 144 combinations rather than 12. Two members born five
weeks apart share a sign and rarely an animal; two born eleven months apart
share an animal and never a sign. Nobody is nudged at the same pair as the
person beside them — and a push everybody gets is a push nobody notices.

**The animal actions are deliberately elsewhere in the app.** The star signs
cluster on posting, battling and being scored, because that is what a sign's
character is about — how you show up. The animals sit on the parts a member
can go a month without finding: escrow (`collab_deliver`, `collab_fund`),
the journal, the bug queue, curation, translation, OCC, external verification,
and the wallet's own 🍥 → 🏷️ door. A second zodiac aimed at the same twelve
buttons would be a louder copy of the first; aimed at twelve different ones it
is a map of the app. `test_signbonus` pins that: most of the animal tabs must
be tabs no star sign names.

Three things hold the two lists together:

- **One column addresses both.** `SignBonusAward.sign` takes a star sign OR an
  animal, and no name appears in both lists (no Aries is a Rat) — which is why
  `unique_together (user, sign, tier)` still means once-each. There is a test
  asserting the non-overlap, because it is load-bearing rather than a happy
  accident.
- **`_BY_ACTION` carries the KIND.** An action resolves to `("sign", key)` or
  `("animal", key)`, so a star sign can never answer an animal's action, and
  only one of the two lookups runs per call. A duplicated action key would
  silently make one of the twenty-four unreachable, so the module asserts on
  import rather than letting it ship.
- **The daily cap spans both.** Still 3, deliberately, now the board is twice
  the size — the cap's job is to stop somebody clearing it in one afternoon,
  and raising it because there is more to clear would undo the only thing it
  does. Once-each fixes the lifetime total at 140 🍥.

**The stretch pays the base with it.** Every one of the twenty-four is built
so the harder version includes the easier one — rating five today means you
rated one; being challenged by name to a 1v1 means somebody was already there
— so clearing the stretch first pays 70, not 50. Without that, a member whose
FIRST attempt clears the stretch is left owed 20 until they happen to do a
smaller version of the same thing, which reads as a punishment for doing well
and lands hardest on whoever engages most.

Two call sites are worth knowing about because they are the ones easy to get
backwards:

- **`social_verify._dragon` pays the LINK'S OWNER, never `request.user`.** On
  the manual-approval path the person pressing the button is the platform
  owner, and paying them for approving somebody else's account would be the
  feature exactly inverted. It fires from three places because verification
  has three genuinely different endings and no single line all of them cross.
- **`keyconnectz` and `occ_run` fire BEHIND their own meters.** A run not real
  enough to bill for is not real enough to pay for, which is the same rule
  `vocalcoach` already follows in the other direction.


`GET /api/economy/signbonus/` publishes **both of yours and all twenty-four**,
and both halves are the point: yours because the cost/gain rule is about the
gain being readable BEFORE you go and do the thing, and the other twenty-two
because the fairness of this is only checkable by seeing them. Each row carries
`tab`, so the screen offers the jump rather than naming an app and leaving you
to find it.

**The animal keys were added, never substituted.** `mine` and `all` keep the
names they shipped with and `mine_animal` / `all_animals` sit beside them,
because the screen reading this is in the other repo and the two deploy
independently — renaming `mine` would blank a live panel for however long the
frontend took to follow. An endpoint may grow keys ahead of its client; it may
never lose one, and `test_signbonus` holds the old ones in place.

---

## Cross-pollination (Corey's crux — applies to everything)

**Nothing is a dead end.** Something created, recorded or noticed in one app
opens in another to edit or analyse. A member should never hit a screen that
shows them a fact and gives them nowhere to take it.

In practice, anything that stores a thing also stores WHERE it came from:

```python
Observation(kind=..., key=..., app_key="singz", target="singz:coach")
```

and every row it serves carries `open_in` so the client can offer the jump.
`goto.js` (`goToSpot(tab, target)`) already lands on the exact control, so the
handoff is one call — not a tab switch that dumps you at the top of an app.

Existing examples to follow:

- OnboardZ steps link to the control that completes them, not just the tab.
- A Boss Take is scored in SingZ and its dimensions come from that app's
  profile, so the same recorder serves RapZ without inventing scores.
- A post carries `destinations` — every app that can do something with it, what
  each still needs, and what it costs before it is spent. `apps/economy/crosspost.py`
  is the one list; SingZ and RapZ take the post itself as a Boss Take, so a
  finished track can be coached without being uploaded a second time.

When adding a screen, ask what a member would want to DO with each row, and
give them the link. A read-only surface is usually an unfinished one.

### Known violation, not yet fixed

- **LogZ was this rule's own counter-example, and it's fixed now.** This
  section used to say `Transaction.note` was free text with nowhere to go —
  true when it was written. `Transaction` carries `app_key`/`target`/`ref`
  now (the same shape `Observation` already used), threaded through
  `spend_spinaz`/`award_spinaz`/`award_energy`/`log_resource`, and
  `LogZ.jsx` renders real `goToSpot` links off `open_in`. See "Credits buy
  outcomes" below for the current state — `ref` (which resolves to a
  rating/report/file via `logz_outcomes.outcomes_for`) is still only set by
  the coach and Sentence ConnectZ, so most spends carry `app_key`/`target`
  but not yet a `ref`. That's the real remaining gap, not a free-text note.


---

## PartnerZ gets a benefit, never a stipend

Corey asked whether PartnerZ should be paid "for upholding the economy by
existing". The answer this codebase has to give is **no to a payout and yes to
a benefit**, and the line between them is one question:

> **Would this be worth anything to somebody faking it?**

A 🍥 or ⚡ stipend for HOLDING the status answers yes, twice over. It pays a
fixed past achievement forever — the substance rule inverted, because *could a
member get a good number without getting good?* becomes "yes: by getting good
once, in one week, in 2024". And the gate is passed once while the income never
stops, which is an annuity behind a one-time door.

`groupz.PARTNER_ESCROW_DAYS_OFF` answers no by construction. Escrow between
PartnerZ releases four days sooner, which is worth nothing at all to somebody
running two accounts: they own both wallets, so their own money reaching their
own other account sooner is money moving from one pocket to another. It only
pays when two genuinely separate people, with genuinely opposed interests, work
together AGAIN — so it costs nothing while a partnership is idle and cannot be
farmed while it is active.

It follows the Patron badge exactly, because Patron already solved the same
problem: the window is each PAYER'S own last chance to dispute, so **every payer
has to be a PartnerZ of every payee**, and it is still floored at
`ESCROW_MIN_RELEASE_DAYS`. Four rather than Patron's seven so the badge stays
the stronger thing and the two stack down to the floor.

### The hole this found, which is why the gate moved

`payers()` returns `[]` when nobody pays, so `all_funded()` is `all([]) == True`
— **one Fund call flips a zero-value deal to FUNDED, and `maybe_auto_release`
releases it on its own.** Three empty deals between two accounts cost nothing,
took no work and were PartnerZ. A list that is free to earn cannot carry a
benefit, so the count now requires the escrow to have actually HELD something
(money, SpinaZ or a stake), read before `release_deal` zeroes it.

### Battles count, and the reason is the same reason

Corey asked for battles alongside collabs. What makes it safe is not that a
battle is hard — it is that `settle_battle` only sets a `winner` when a side
cleared `BATTLE_MIN_RATINGS` judges, so somebody who is not one of the two of
them had to turn up. A battle that settles as a **draw** is one nobody rated,
and it does not count. Same shape as the collab rule: a third party settled it.

### It is a tally now, not a scan

`Partnership` is an ordered pair (`a_id < b_id`, so one row and never two that
disagree) with two counters, incremented once by the thing that just settled.
It replaced a Python scan of up to 2000 released deals per read, which was
affordable for one tab and impossible for `escrow_release_days`, which has to
answer per deal card.

It is a **tally of events, not a second opinion** — which is the distinction
`groupz.py`'s own docstring draws when it refuses to store FriendZ. Follow is a
live table you can read cheaply; a settlement is an event that has to be
counted when it happens. Both hooks are swallowed (the money has already moved
and a tally must never be able to undo that), which means the tally can drift,
which is why `manage.py rebuild_partnerships [--write]` exists — dry by default
like `reconcile_uploads`, and it **replaces** rather than adds, because a
counter you can only increase is one a double-fire corrupts permanently.
Migration 0119 seeds it from the events that already happened; without it,
shipping the tally would have silently emptied the tab for everybody who had
already earned a place on it.

### And the window is finally on the screen

`auto_release_days` has been in `deal_dict` since CollabZ was written and **no
screen ever read it**, so a payer funded a deal without being told how long
their money sits or when their dispute window shuts. The cost of funding is the
amount AND the days, and only the amount was on the button. `EscrowWindow` in
`CollabZ.jsx` states both now, which is also the only place the PartnerZ
benefit is visible — a window quietly four days shorter than the card beside it
reads as a bug rather than a reward.

---

## One person, one account (Corey's rule — a platform rule, not a design one)

**Every member gets one account. Duplicate accounts are not accepted.**

It is written down for members in `apps/economy/rulez.py` and served by
`GET /api/economy/rulez/` — open logged-out, because the screen that most needs
it is the signup form, where nobody is signed in yet. **No screen retypes it.**
A rule stated in three places reads three ways within a year, and a rule people
are held to has to be one they were actually told.

The reason is the one the substance rule already gives: everything here is
counted per person — reach, ratings, referral rewards, the daily AI allowance,
one vote in a battle. A second account is a second helping of all of it, and
every one of those numbers stops meaning anything the moment it can be doubled.

### Enforcement is a deletion, so it is deliberately narrow

`apps/economy/dupez.py` is what `rulez.one_account`'s `enforced_by` names, and
that field exists so a rule cannot quietly become a wish: grep the key and you
find both ends. Four things hold it:

- **Nothing is inferred and acted on.** `signals_between` returns the FACTS two
  accounts share — same email, same email on a linked sign-in, same referrer —
  each labelled and weighted strong or weak. **Never a score.** A "78% likely
  duplicate" is the substance rule's exact failure case with an irreversible
  action behind it.
- **A member may only ask about their OWN other account.** There is no "report
  this person for having two" — that door gets used for something else inside a
  week.
- **The owner decides, except where the member can prove it.** Same email on
  both accounts is your own mess and you may close the other one yourself.
  Anything weaker is an `AccountClaim` and it waits. Refusals are written down
  and the claimant is told either way: a queue somebody's account disappears
  into without a word is worse than no queue.
- **Weak signals never group anybody.** Two friends who joined on the same
  invite are two people, and an accusation built out of a coincidence is worse
  than a duplicate nobody noticed.

### Closing one without signing in to it takes PROOF, and proof is not a percentage

Corey's bar: deleting a duplicate from the main account, without ever signing in to
it, needs better than 90% certainty it is the same person. This is that bar, and it is
deliberately NOT a probability. Nothing here is calibrated — there is no set of labelled
duplicates a "92% likely" could have been fitted against — so the number would be made
up to look like a threshold, behind an action nobody can undo, which is the first rule
of this file. What can be stated is the evidence, and **proof is a stricter bar than 90%:
the provider confirmed the same address on a linked sign-in of BOTH accounts**
(`dupez.has_proof`). Two accounts sharing a confirmed inbox share an owner.

- **`email_verified` defaults to False and only a confirmed sign-in sets it.** Existing
  identities start unverified, so until each member signs in with that provider again
  their linked address proves nothing and the close falls back to a claim. That is the
  safe direction: the cost is a few more claims, never a wrong deletion.
- **A claim is finished by signing in to the other account** (`DupeZVerifyView`), which
  is a better proof than any hint — they know both passwords. The response says
  `confirm_by_sign_in` with the username, and the client keeps the main account signed in
  on the device for the switch back.
- **An account that is not proven tied to yours is not shown in full.** `redacted_card`
  gives a handle and the reasons, never the email, balance or posts, so the screen cannot
  be used to read somebody else's account before closing it.
- **`PROOF_RULE` is the sentence the screen shows**, served with the list; nothing retypes
  it, same as `rulez`.

### A delete may destroy work. It may never destroy money.

`AccountDeleteView` has always wiped a wallet holding real cash without a word.
Survivable when it is your own account and your own decision; not survivable
here, where the account being deleted is usually not the one pressing the
button. So `delete_duplicate` **refuses** when money or royalties would be lost
and there is no account named to sweep them to, and the refusal states the
amount.

**Money and royalties sweep. Energy, SpinaZ, PromptZ and XP do not**, and that
line is the whole design: cash is the member's and destroying it is taking it,
but the game resources are exactly what a second account exists to farm.
Sweeping those would make the tidy-up the payout — three accounts, three lots
of onboarding, merged into one. A duplicate's game balance dies with it.

A swept balance writes a `Transaction` (`KIND_TRANSFER`, its own kind so it is
not totalled as revenue that only ever moved sideways), because a balance that
appears with no reason behind it is what LogZ exists to stop.

### It is not a BugZ report, and that was a real decision

BugZ's queue is **public on purpose** — "everyone sees the queue", so nobody
files the same thing twice. A claim names two accounts and the evidence tying
them together, so filing one there would publish which handles belong to the
same person, for every member who ever came forward under the rule that asks
them to. `AccountClaim` has its own owner-only queue, following
`moderation.ReportView`.

### What the old finder got wrong

`manage.py find_duplicate_accounts` could not find the case it existed for. It
queried `oauthidentity__email` — the reverse name is `oauth_identities` — so
that branch raised `FieldError` the moment a real cross-email duplicate
existed, meaning it only ever "worked" on a platform that had none. It also
looked for one OAuth identity on two accounts, which
`unique_together = ("provider", "provider_uid")` forbids. And `--notify`
printed to stdout and then said "✓ Notifications sent to N users" having sent
nothing.

It reports and stops now, off the same `dupez` detection the screen uses, so
the command and the screen cannot disagree about what a duplicate is.

## FunnelZ offers: springing a sale is fine, springing a FAKE one is not

FunnelZ has only ever MEASURED — `FunnelEvent` counts landing → try → register
for a visitor with no account, owner-only, and nothing acted on it.
`apps/economy/offerz_engine.py` is the other half: the promotions that reach a
member who is already here, arriving without being asked for.

The whole design is one distinction, and it is the substance rule with a price
tag on it. *Could a member get a good number without getting good?* reads here
as **could a member get a good deal without the deal being good?** A countdown
that resets on reload, a "was $50" against a price nobody paid, a "last 3
seats" that says 3 forever — each is decoration wearing a discount's clothes,
and each is found out by the first person who looks twice. Selling
subscriptions to musicians who have been sold to their whole careers, being
caught once is the end of it.

Five rules, and every offer answers to all five:

1. **Cost and gain up front**, in the resource emoji, on the control. A
   promotion is the one place it is most tempting to lead with the gain and
   put the price in the small print.
2. **A deadline that does not end is a lie.** `offers_for` drops an expired
   offer AND `redeemable` refuses it — both directions, because the client
   keeps whatever panel it already rendered, and an offer that still works
   after it "ended" teaches members every deadline here is theatre.
3. **Scarcity is counted, never claimed.** "3 left" comes from
   `founding_status()["remaining"]`, a real row count, or it is not said.
4. **It is TRUE when it is shown.** Every offer is computed from the member's
   own state at request time. Nothing is blasted, scheduled or aimed at a
   segment — a time-triggered promotion cannot answer this rule, because what
   made it true was the date rather than the member. `test_funnel_offers`
   asserts every `when` is a callable.
5. **Dismissible, and it stays dismissed** (`OfferDismissal`). An offer that
   comes back after being closed is not a promotion, it is an obstruction, and
   the member's only answer is to stop opening the app.

**Every CTA lands on the CONTROL, not the tab.** Each row carries
`tab` + `target` and the panel uses `goToSpot`. "Go to MembershipZ" is where a
funnel dies: the member arrives at the top of a screen they have never seen,
hunts, and leaves. That is the cross-pollination rule applied to marketing —
the difference between a funnel and a poster.

Three things that must not rot:

- **The context is built ONCE.** `_context` reads the wallet, membership,
  profile and counts in one pass; eleven offers each calling `wallet_for`
  would be eleven queries on a panel that renders in one. A `when` needing a
  twelfth query is a `when` to re-think, not a query to add.
- **A predicate that raises hides ONE offer, never the screen.** An offer
  panel that 500s because a single check met an edge case is worse than one
  promotion going unseen. Tested.
- **`prompt_walls` counts the WALL, never a successful run.** It is the only
  number a paid offer is sold at, so it has to be a fact — "they met the
  ceiling three times" rather than "they seem engaged" — and it ROLLS over a
  week, because a lifetime counter would keep selling to somebody long after
  they settled into a rhythm that suits them, which is rule 4 broken by
  arithmetic.

**The free door always sits beside the paid one.** `prompts_wall_no_spinaz`
exists so a member out of both AI and 🍥 is shown how to EARN some rather than
how to spend some they do not have — the ladder rule as an offer, and the two
are never shown together.

`FunnelOfferRedeemView` grants nothing. The offers are doors; the thing behind
each door keeps its own endpoint, its own price and its own checks, because a
redeem that granted things would be a second place every one of those prices
lives.

### The owner sees the offers that DON'T fire, which is the half that matters

`/offerz/funnel/` answers "what is true for ME", capped at three. Right for a
member, useless for whoever runs the platform: from inside that panel there is
no way to see an offer nobody has ever matched — which is exactly the
decoration this section warns about, and it was invisible from the only
surface that existed.

`GET /api/economy/offerz/catalog/` is owner-only and returns the whole list,
each row carrying:

- **`why`** — the reason the offer exists. It is written beside every offer in
  the code and, until this view, was served nowhere. A promotion whose reason
  lives only in a comment is one the next person rewords into something that
  no longer has one.
- **`live_for_me`** — whether the engine says it is true for the caller right
  now, so the owner watches it decide rather than taking it on trust.
- **`dismissed_by`** — and that is the ONLY count. A dismissal is an honest
  signal (somebody saw it and said no); "impressions" would need a write on
  every render and would turn a read-only panel into a tracking surface.

It lands in **FunnelZ**, beside the join-funnel measurement, because the two
answer the same question from opposite ends: the measurement says where people
stop and the catalogue says what the platform does about it. Split across two
tabs, nobody looks at both — which is the only way either number means
anything.

That gap was worth noticing on its own: the offer engine shipped with its only
surface living inside PostZ, so the feature had no tab, and the owner had
nothing to pin.


## The funnel could not see the step that was losing everybody

Thirty days: 103 landed, 13 opened the trial, **1 got a score**, 0 registered.
The offer engine, the founding seats, the zodiacs and the referral ladder are
all downstream of a number that is one.

Between `try_view` and `try_scored` there is a RECORDER, and it was one
unmeasured step. Nothing in `FUNNEL_KINDS` could tell a refused mic from a
take nobody sent from a take the coach failed — three problems with three
opposite fixes, indistinguishable from the only two rows that existed. Five
kinds now name them: `try_record`, `try_mic_denied`, `try_attach`, `try_send`,
`try_failed`. `try_failed` carries a `why` from a closed list of slugs, never
the sentence the visitor read — the reason decides what gets fixed, and free
text is how a table that holds no PII starts holding some.

*(The client-side half of that story is in the frontend's CLAUDE.md and is
worth reading: the four recorder events had been added four days earlier
under names this endpoint rejects as unknown kinds, by a commit that also
left `track` unimported — so the Record button threw before `getUserMedia`
and the trial recorded nothing at all. A closed set is right; a closed set is
also why a client typo measures zero instead of measuring wrong.)*

### It happened again, eleven times, and the omission is the half a closed set cannot catch

An audit of every kind the client fires against every kind this endpoint
accepts found **eleven** being POSTed and answered 400. Same silence as the
recorder events, for the same reason: `track()` swallows its own failure so a
measurement can never take a feature down, which also means a rejected kind
and a recorded one look identical from the client.

Five were wanted and are declared now — `onboard_habit`, `onboard_skip`,
`onboard_prefs`, `oauth_linked`, `oauth_link_fail`. They are the first kinds
here that describe what happens AFTER the account, which the funnel has never
been able to see: it ended at `register_success`, and an account that never
finishes onboarding is a row rather than a member. The other six were
engagement telemetry from signed-in members — notifications read, sound
preferences changed — and were deleted at the call site instead. This table's
promise is that a row is a browser with no account and is never joined against
Users; a member's settings panel has no business writing to it.

Three things hold it now:

- **Both closed lists are read, never retyped.** `_PROVIDER` is
  `provider_requirements()` — the one list of provider names — after the first
  draft typed the eight in and got it wrong immediately, listing `apple`,
  which that function has commented out. `_FREQ` is `Habit.FREQUENCY_CHOICES`.
  A funnel that accepts a provider no button can fire, or a cadence no habit
  can have, is measuring something that does not exist.
- **`oauth_link_fail` keeps the provider and drops the error text.** The client
  sends `linkErr.message`, which is whatever the server or the network said —
  free text, on the table that holds none, exactly as `try_failed`'s `why` is a
  slug rather than the sentence the visitor read.
- **The client mirrors this list in `src/funnelkinds.test.mjs`** and fails if it
  fires a kind the mirror does not hold. The two repos deploy independently and
  this endpoint decides; the mirror is what makes an omission visible from the
  side that would otherwise never see it.

`kind` is `varchar(20)`, and four of the five arrived longer than that
(`onboarding_preferences_confirmed` is 32). Django's system check refuses the
model, so the build fails rather than the column silently truncating — the one
loud failure in this whole story — and the names are terse now to match the
rest of the list rather than widening a column to fit one of them.

### Ambient keys, because a per-kind allowlist grows holes

`src` and `dev` are true of the VISIT, not of the step, so they ride every
kind via `AMBIENT` instead of being remembered per entry. That is not tidying:
`register_success` and `login_success` were shaped under the key
`"registered"`, which is not a kind, so **neither of them ever stored a
`src`** — the per-channel table's register column was structurally always
zero, and the one number a marketing spend is judged on could not be non-zero
however well a channel worked. Listing those two would have fixed those two
and left the next kind with the same hole.

`dev` is `phone` / `tablet` / `desktop`, **measured on the client from screen
width and `pointer: coarse`, never from a user agent** — the rule
`useScreenShape.js` already follows, and it matters more here than anywhere
else: the trial's first move is a browser mic dialog, and a permission cliff
on a handset is not one on a laptop. One number covering both hides whichever
is real.

### The three rates, and who was on the other end

`headline` pins landing → trial, trial → scored, scored → account above the
step rows, each with BOTH counts: 100% of two people is not a working funnel
and a bare percentage cannot say so. `pct` is `None`, never `0`, when nobody
reached the top of a step — a 0% against no visitors reads as a broken
product, and an empty measurement and a bad one need opposite responses.

`members` answers "who stayed" rather than "who visits", and is deliberately
NOT part of the funnel rows. A `FunnelEvent` is a browser with no account: it
has no age and no gender, and attaching either would break the model's own
promise that nothing there is joined against Users. So gender and age bands
are counted off `Profile`, and three rules hold it — the denominator is
ACCOUNTS (a `Profile` is created lazily, so counting those would drop members
who never went near a screen that makes one), `unset` is a row rather than a
rounding error, and an age is a band and never a date.

## The trial door's rate limit was wrong in both directions at once

An audit of the whole logged-out path, asking "what stops a stranger getting a
score", found the per-address ceiling doing the opposite of its job.

`TRIAL_PER_IP_HOURS = 24` meant **one free take per IP address per day**, and
an IP address is not a person:

- **Against an honest visitor it was far too tight.** Mobile carriers run
  CGNAT — a single IPv4 address fronts thousands of subscribers — so the first
  person on that carrier to try the door spent the free take for everybody
  behind it. The rest were told *"You've had your free take for today"* about a
  take they never had, on the one screen a stranger ever sees, and most
  strangers arrive on a phone. It is also unanswerable: there is nothing they
  can do about somebody else's handset.
- **Against an abuser it did nothing at all.** `client_ip` read
  `X-Forwarded-For[0]`, and each proxy APPENDS, so entry `[0]` is whatever the
  CALLER wrote. One header bypassed the entire limit. A control that stops the
  people it is not aimed at and not the ones it is, is not a control — and the
  module docstring cited it as the thing standing between us and a bill.

What actually caps the money is `trial_daily_cap()`, which refuses rather than
overspends. It always was; the per-IP rule just read like it.

So the count is keyed per **browser** (`TrialTake.anon_id`, the same
localStorage UUID the funnel uses), `TRIAL_PER_IP` is a loose backstop sized
for a shared carrier address and kept well under the global cap, and
`client_ip` counts hops from the RIGHT (`TRUSTED_PROXY_HOPS`, 1 for Render —
raise it if a CDN goes in front).

Four things not to undo:

- **A blank `anon_id` never matches anybody.** Private-mode browsers throw on
  localStorage and send `""`. Treating every one of those as the same visitor
  would shut the door on all of them at once. It is "unknown", not a match —
  which is also why the IP backstop stays rather than being replaced.
- **`address_busy` is its own refusal, with its own sentence.** The fix for
  one is an account and the fix for the other is us raising a ceiling, and the
  copy never phrases it as something the visitor did. It is also its own
  `try_blocked` slug, so the funnel can finally tell the two apart.
- **An unscorable take does not use up the free take.** The coach listened and
  there was no performance in the file — silence, room noise, the wrong upload
  — so the visitor spent a performance and got no number, and trying again
  with a real take used to answer "you've had yours". `TrialTake.scored` is
  what browser_done counts. The row is still written and still counts against
  the address and the global cap, because we paid for that model call either
  way and a call that left no row would be money spent off the books.
- **The per-IP ceiling must stay below `trial_daily_cap()`.** One address may
  never be able to spend the whole day's budget. There is a test.

### And the public stats endpoint had never once answered

`TrialPublicStatsView` queried `visitor_id` in four places. The field is
`anon_id`, so every request was a `FieldError` — a 500, from the day it
shipped. The client made it moot by asking for `/api/trial/public/stats/`,
which is not where it is mounted, so the call 404'd before it could reach the
500. Both ends broken, and silent, because the caller swallows the failure.

What it served was the bigger problem. It published the **join funnel's own
conversion rates to the people standing in the funnel** — rendered on the
trial door, under the heading "What members do", which at the numbers that
produced it reads *"Tried → Scored 5%"* and *"Scored → Registered 0%"*. That
is a measurement of how well OUR door works, not of whether the coach is any
good, and handing it to somebody deciding whether to try argues against
trying. The three rates belong in FunnelZ, where the owner reads them, and
FunnelZ already has them.

It serves counts now — takes scored, and how many instruments have a door.
Both true, neither a percentage anybody can be on the wrong side of, and both
go UP as the platform works. And it stays silent below `MIN_TO_SHOW`: "3 takes
scored" is worse than no panel, which is the same rule `pct: None` follows.

## A route is not the same as a door

`test_instrument_routes` pins that a scored profile in `instruments.py`
becomes a route. `apps/economy/trialdoorz.py` pins the layer above it.

`INSTRUMENT_APP_KEYS` mounts `/api/<key>/trial/` for **seven** instruments and
the front door linked **two**. GuitarZ, BassZ, KeyZ, DrumZ and ViolinZ each
had a working, scored, no-account coach that nothing on the internet pointed
at — and it was invisible from the funnel by construction, because a step no
visitor can reach never appears as a drop-off.

`GET /api/economy/trialdoorz/` publishes them, read off the URL conf rather
than typed into a list, and open logged-out for the same reason `rulez` is:
the screen that needs it is the one nobody is signed in on. Each door carries
what it scores, so a drummer can tell the place is for drummers — reading
"pitch, breath, range" they would correctly conclude otherwise.

`door_keys()` is also the funnel's `app_key` allowlist. It was the pair
`("singz", "rapz")` typed into `views.py`, so the day a GuitarZ door opened
its events would have arrived with the app dropped and read as no traffic at
all.

## PersonalitieZ: a declaration is allowed here precisely because it is not a score

`apps/economy/personalityz.py` is four axes — I/E, N/S, T/F, J/P — declared by
the member, stored as one four-slot code on `Profile.personality`, and
filterable from the one member search every screen uses.

The substance rule's test is "could a member get a good one without getting
good?" This never has to answer it, because **there is no good one**: an axis
has two sides and neither is better. That is the entire licence for the
feature, so three lines hold it and none may be crossed later for convenience:

- **It never touches a measurement.** No rating, median, skill level,
  leaderboard position or price moves because somebody typed a letter. It
  changes who you SEE and nothing about what anyone is CALLED.
- **Nothing is inferred.** It is not scored from posts, takes or message
  patterns. "We detected you're an Extravert" would be `directz_ai_rating`
  wearing a personality quiz — a number derived from activity and presented as
  a fact about a person. `test_personalityz` asserts no third writer exists.
- **Undeclared is a third state, everywhere.** `-` is not "average" and not a
  default. A member who answers two axes has given a complete answer to two
  questions, not an incomplete answer to four.

Four more things worth not undoing:

- **A code is read positionally.** "PFNI" is "INFP" backwards and reads as
  NOTHING, not as a reversal — a code that can mean two things is a filter
  that is silently wrong. The module asserts on import that no two axes share
  a letter, because that is what makes positional reading safe.
- **Junk never refuses a save.** An unrecognised letter becomes "hasn't said".
  A profile write must not 400 over one character, and a wrong letter silently
  kept is worse than a blank.
- **The undeclared never match a filter, and the searcher is TOLD.** A search
  for Introverts that returned everybody who said nothing is a filter that
  does not filter. But an empty grid has two completely different causes —
  nobody matches, or nobody has said — and on a field this new the second is
  almost always the real one, so `filter_reason` returns the count that was
  hidden and why. Letting somebody conclude "there are no Introverts here"
  from a field nobody has filled in is the emptiest kind of wrong.
- **One filter, in `MembersView`.** Not in a dating app of its own.
  `MembersView` IS the member search on this platform, so a filter added there
  is one CollabZ, BattleZ, VenueZ, MessageZ and VybeZ all get. A personality
  field that only worked in the dating screen would be the fourth copy of a
  profile filter within a year.

**Deliberately not called MBTI.** Myers-Briggs is somebody's trademark; the
four letters are in general use. This ships as four axes with plain-English
labels, no type nicknames and no personality descriptions — which is also the
honest scope, since we are storing what a member told us rather than
publishing a theory about them.

One writer, reached twice: `clean_code` is imported by BOTH `social.py`'s
`clean_profile_field` and `accounts/views.py`, per the two-writers note above.

## PersonalitieZ BadgeZ: sixteen badges for a declaration, paying nothing, exactly as private as the field

`apps/economy/badgez_personalities.py`, registered into `models.BADGES` beside the wave. One badge per declared
four-letter type (`personality_intj` … `personality_esfp`), art is Corey's sixteen neon figures. It is the badge
version of the line `personalityz.py` already draws: allowed because there is no good side to say.

- **Held while the member's own four letters spell the type, and for nothing else.** All four are needed ("IN--" holds
  none), nothing is inferred from posts or takes, and `effects` is `{"achievement": True}` (a test fails if it ever
  carries more). A badge that paid for a letter would be worth retyping.
- **It is exactly as private as the PERSONALITY field.** A chip saying "Architect INTJ" next to a personality set to
  Private is the setting doing nothing, so every reader that serves a badge to somebody else asks the field first
  (`drop_hidden`): `visibility.redact` (both member-card builders), the logged-out profile (`publicz`: only when the
  field is Public), somebody else's BadgeZ page and the holders list. The holders count follows `shared_by` (anyone not
  Private) and is never under the list. A fifth reader of badges must use `drop_hidden`.
- **No title** (`title: ""`). `badge_title` is public by default and wearable beside a name, so a title would publish the
  type of a member whose field is private. Traded away: it cannot be worn as a name tag.
- **`declared: True`, not `temporary`.** A temporary badge puts every holder in the hourly `refresh_badges` sweep, which
  would re-run every badge check for every member who has declared a type. A declared one is moved by a `post_save`
  signal on `Profile` (guarded on `update_fields`, swallowed) and `recheck_badges` takes it back when its check fails.
  Both are QUIET: the member changed their answer, nothing lapsed. One at a time (`ladder`).
- **The names are on Corey's art** (Architect, Logician, …). `personalityz.py` ships no type nicknames on purpose (they
  are somebody's trademark) and still ships none; this table is the one place they appear, so changing them is one edit.
- `badge_totals` counts all sixteen in its total though a member can hold one, as it already does for the Thorough ladder.
  Not changed here (an existing test pins the arithmetic); worth counting a ladder once if the number ever matters.
- **Open to teens, and discovery stays in an age group** (Corey: PersonalitieZ can be teen). The field, both tests and the
  badges have no age gate (only orientation is adult-only), and the member search is already age-grouped. The holders list a
  tap on a badge opens is not a search, so it was a cross-age directory: for these badges it lists only the viewer's own
  age group (`is_minor` equal). VybeZ, the dating surface, stays 18+ whatever the filter.
- `test_personalityz`'s "no third writer" guard now skips `test_*` files: tests set the column to build fixtures.

## ChallengeZ: BattleZ already had the call-out, so this is the defender's door and a way in from a post

The 7/28 audit said `battlez` was an empty app. It was an empty directory in the FRONTEND repo; the real BattleZ has
always lived in `apps/economy/battlez.py`. Check the code before trusting an audit line, and delete the line when it is
wrong — a "not built" note nobody re-checks sends the next reader to build something twice.

`apps/economy/callouts.py` adds the two things the call-out lacked, and nothing else:

- **A challenge can start from a post** (`post_id` on `battlez/challenge/`): the author is the opponent, the genre comes
  from the post, and `Battle.source_item` ("post:123") lets the row open the post again (`open_in`, cross-pollination).
- **The defender's filters** (`ChallengeFilter`, one row per member, `battlez/challengez/filters/`): genres, the same five
  exclusive ranges applied to the CHALLENGER, a mute list, a pause, and auto-accept. No row means open to everybody.
- **`battlez/challengez/`** is the one list: incoming (pending 1v1s aimed at you) and sent, each row stating what Accept
  costs (nothing) and what a decline refunds the challenger BEFORE either is pressed.

Four decisions, each with what it traded away:

- **The filter runs BEFORE the energy spend, so a refusal is free and says why.** There is no "declined bin" the challenger
  paid into. Traded away: a defender cannot see the challenges their filters turned away, which would have been a second
  inbox to read. If they want to see them they can widen the filter.
- **Paused and muted give the SAME sentence.** A mute that announces itself is a block with extra steps.
- **Auto-accept only ever follows a passed filter, and never fires while paused.** Accepting is a commitment, so it is off by
  default. `open_battle` is the one place the clock starts, shared by the manual accept and the auto-accept.
- **Nobody stakes anything on a battle** (Corey, January 2027). Spectators could back a side in 🍥 and split the pot; 🍥 pays for
  a membership, so the Microsoft Store can read that as real-world gambling, and nothing checked the bettor's age. The stake
  and money-vote addresses answer 410 with the reason, `0362` gave every open stake back, and `refund_wagers` returns any
  straggler at settlement. The Tiger's bonus now pays for judging. Entry fees (to the host, never a winner) are unchanged.
  The challenger's cost is `BATTLE_CALLOUT_ENERGY`, refunded on decline. The battle window is
  `BATTLE_WINDOW_HOURS` (48), not 24.

**Same instrumental, different tracks.** `Battle.instrumental_url` / `instrumental_title` carry one beat; each contestant
still enters their OWN track, so the two scores are measured on the same ground. Entries stay separate rows and the
scoreboard (judges' median, the opt-in coach reading) is unchanged — this adds a shared beat, not a new way to score. Nothing
checks that an entry was actually made over the beat; the label says what was asked, not what was verified, and the screen
words it that way.

## Deployment

**Both repos auto-deploy from `main`. Merging to `main` IS the deploy.**

- Backend is on Render with **auto-deploy ON**. A push to `main` builds and
  ships by itself — no Manual Deploy to press, and none to forget.
- **`build.sh` runs `migrate --no-input` on every deploy**, so a merge to
  `main` migrates production unattended. `render.yaml`'s `startCommand` runs
  gunicorn directly and never touches `start.sh`, which is why the build is the
  only reliable place to migrate. Nothing else runs it.
- **So develop on a branch, always.** The deliberate act is the merge, not a
  button afterwards. Anything sitting on `main` is either live or about to be.
- Frontend deploys itself too (Vercel / Cloudflare Pages), which means a
  frontend change can go live before the backend it depends on. When the UI
  needs a new endpoint, **merge the backend first** — the API may exist before
  anything calls it, but never the reverse.
- A failed build never replaces the running process, so a broken deploy leaves
  the previous version serving. There is nothing to roll back by hand.
- The tests run on SQLite and production is Postgres (see Testing below). With
  migrations now applying unattended, that gap is the one to respect: a
  migration touching field widths gets checked against real Postgres BEFORE it
  reaches `main`, not after.

**Corey's standing instruction: merge without asking.** Don't stop at a green
branch to request permission — verify it (the repo's own checks, and for the
backend the full suite plus a column-width check on any new migration), then
merge and push. The merge is still the deliberate act; the deliberation is the
verification, not a question. Backend first whenever a screen needs a new
endpoint.

**Corey's second standing instruction: apply your recommendation, don't ask.**
When you have weighed something and have a view, take it — the recommendation
IS the decision, and a question that hands it back unanswered wastes the
reasoning that produced it. Two things this does not license. It is not
permission to skip the weighing, and a recommendation still has to say what it
traded away, because the value of the judgement is checkable only if the cost
is stated with it. And it does not cover a choice that is genuinely not the
code's to make — a price, a name, whether a real credential gets stored — where
the honest move is still to lay the options out. If in doubt: decide, ship, and
say plainly what you decided and what it cost, so it can be reversed by
somebody who disagrees.


## KeyConnectZ voice: the tier buys how many, never whether

`keyconnectz.py` had already written the rule down: the wallpaper is Premium
because it is **decoration** and nobody loses a capability without it; translate
is free at every tier because **being understood is not a luxury.** Transcribe
and read-aloud are on the capability side of that line, twice over —

- Read-aloud is the second half of translate. Hand a Free member the Portuguese
  and charge them to hear how to *say* it and you have sold half a capability.
- Speech input is how you type when typing is the hard part. An access gate
  lands hardest on exactly the members it should be helping.

— so both are available at every tier and the **allowance** is what ladders:
`catalog.KEY_TRANSCRIBE_DAILY_CLIPS` (clips) and `KEY_SPEAK_DAILY_CHARS`
(characters). Clips for listening and characters for reading, because that is
the unit each action comes in; one unit covering both would be a number nobody
could check. `GET /api/economy/keyz/` publishes both, plus the ladder, before
either button is pressed.

**The device voice never reaches the server and is never metered.** The client
tries `speechSynthesis` first — it costs us nothing, so metering it would be
counting something we do not pay for in order to charge for it. `keyz/speak/`
exists for the languages a handset has no voice for, which is Yorùbá, Igbo,
Hausa and Amharic before it is anything else. That is the reason it is not sold
by tier: a gate there would mean English speakers hear their translation read
back free while Yorùbá speakers pay for the same sentence.

Two things that must not rot:

- **A failed run never spends the allowance.** An empty transcript or an empty
  voice returns 502 and writes no `KeyVoiceUse`, exactly as a failed Boss Take
  is not billed and a failed translation is not metered.
- **TTS needs its own model chain.** `responseModalities: ["AUDIO"]` against
  `gemini-2.5-flash` is a 400, not a fallback, so `MODEL_CHAINS["tts"]` is
  separate. Gemini answers with raw PCM (`audio/L16;codec=pcm;rate=24000`) and
  no browser will play that — the RIFF header goes on in `_wav()`, server-side,
  rather than in three clients that would each get it slightly wrong.

Like the coach's upload path, **the TTS transport has never run against
Google** — CI has no key. `tools/keyvoice_live_check.sh` is the check that can.

## WidgetZ: the tier buys WHERE a link opens, never whether

`apps/economy/widgetz.py` turns a link into one of four answers, and the split
is about **who wrote the URL being framed**:

- **player** — a provider with a documented embed endpoint. The id is read out
  of the member's link and the provider's own player URL is built HERE, so
  nothing a member types reaches the frame. Available at every tier for exactly
  that reason. `test_widgetz` pins it: a link with junk appended still frames
  the clean embed.
- **internal** — one of our own public addresses. Never framed; the client
  opens the real screen, which beats an iframe of ourselves at every tier.
- **page** — an arbitrary site framed whole. **StatZ, and only for a URL the
  malware scan cleared.** A page inside our chrome borrows our chrome's
  credibility, which is what makes a framed login form worth building for
  somebody who wants one; the scan is the floor and the tier is who we hand a
  general-purpose frame to.
- **outside** — everything else, in a new tab. **This is what keeps the ladder
  rule intact.** No member loses a link; every tier opens every link. A refused
  page widget returns the link with the reason attached, so a Free member is
  told what StatZ would have done rather than finding a control that quietly
  behaves differently from the one beside it.

### An unscanned link cleared nothing

`links.scan_available()` exists because `safe_browsing_check` answers "safe"
when it *cannot look* — the right answer for a click (we don't block a member
on our own outage) and the wrong one for anything treating a verdict as a
permission. With no scanner key, a page widget is refused for everyone, StatZ
included, with that as the stated reason.

Two quiet lies came out of building on it:

- `LinkClickView` set `counter.scanned = True` whether or not a scan ran, so a
  deploy with no key recorded every link on the platform as checked and clean.
  The docstring already said we never claim a link is scanned when it isn't;
  the column said we do.
- **The key was never readable.** `settings.SAFE_BROWSING_API_KEY` was fetched
  with a `getattr` default and never defined in `settings.py`, so it was "" on
  every deploy however the dashboard was set. No member link has ever been
  scanned, and there was nothing to notice — an unscanned link and a clean one
  both come back safe. `test_link_scan` now asserts the settings *exist*, which
  is the dullest test in the suite and the one that would have caught it.

### Set WEB_RISK_API_KEY, not SAFE_BROWSING_API_KEY

Google's terms put Safe Browsing v4 at "non-commercial use only — not for sale
or revenue generating purposes", and this platform sells subscriptions, so v4
is the wrong product here however well it works; it is deprecated besides.
**Web Risk is its commercial successor** — enable the Web Risk API on a Cloud
project with billing on, make an API key, restrict it to that one API. Free to
100k lookups a month, then $0.50 per 1,000.

`links.scanner()` picks: Web Risk when its key is set, Safe Browsing when only
that one is (a non-commercial deployment of this code is entitled to it), and
"" when neither. The two speak differently and the difference is easy to get
backwards — Web Risk's `uris:search` is a **GET** with the URL in the query and
an empty `{}` body meaning clean; v4's `threatMatches:find` is a POST with a
`threatInfo` document. Posting a v4 body at Web Risk is a 400, and a 400 comes
back from `safe_browsing_check` as "safe", so getting it wrong looks exactly
like a platform where nothing is ever flagged. `test_link_scan` pins the method
on both.

**And a stub cannot tell you the key works.** `tools/linkscan_live_check.sh` is
the check that can — it looks up a URL Google publishes as a known threat and
fails if the answer comes back clean. That direction is the whole point: a
scanner that says "clean" to everything passes any check that only ever asks
about clean things, and this failure mode is invisible from the app, because
`safe_browsing_check` answers "safe" on an error too. Run it after setting a
key, after rotating one, and after touching the scan.

### The sandbox pair that must never be granted together

`allow-scripts` + `allow-same-origin` lets a sandboxed frame remove its own
sandbox. `SANDBOX` has scripts and not same-origin, which is what makes a page
widget a viewer rather than a tenant. `allow-popups` is out too — a framed page
that can open a window is one that can open a window over ours.

### What cannot be detected, and is therefore said out loud

Whether a site permits framing is the site's call (`X-Frame-Options`,
`frame-ancestors`) and there is no way to ask ahead of time — from inside the
page a refused frame and a slow one are identical. So `may_refuse` travels with
the spec and the client keeps "open it in a tab" on screen, rather than a
detection we would have to invent and would get wrong.

## Uploads have to outlive a deploy, and there are two ways to make them

Render's web filesystem is part of the container, and the container is rebuilt
every time anything merges to `main`. With no bucket and no disk, `MEDIA_ROOT`
is a directory inside it — so **every track, video, cover and avatar any member
has uploaded is deleted by the next deploy.** The `Upload` rows are in Postgres
and survive, so the app carries on serving links to files that are not there:
the feed renders a player that 404s, and SingZ tells somebody their own take
"isn't on the server any more".

`storage_health.py` says so in the deploy log (`economy.W001`), in the running
service's log at startup, and in `GET /`. **A warning is not a fix.** Neither
option is a code change; both are wired, and **the disk is the one in force**:

- **A persistent disk — current.** `render.yaml` mounts `mcz-media` at
  `/var/mcz-media`, and `MEDIA_ROOT` + `MEDIA_DURABLE=1` sit beside it in the
  same file so the claim and the thing it claims cannot drift apart. No
  credentials and no external service. It pins the service to one instance,
  wants a paid instance type, and costs a few seconds of downtime per deploy
  instead of zero — that is the whole price.
- **A bucket** — `S3_BUCKET_NAME` + `S3_ACCESS_KEY_ID` + `S3_SECRET_ACCESS_KEY`
  (add `S3_ENDPOINT_URL` for R2). Scales, no instance pinning, needs an
  account. Setting these takes precedence over the disk, which can then go.

`MEDIA_DURABLE` is an assertion, not a measurement. A mounted disk is
indistinguishable from the container's own directory from inside the process,
so nothing but that variable will be taken as proof — anything short of it
(unset, empty, `0`) leaves the warning standing, because the cost of a false
"durable" is somebody's only copy of a take.

## A lost file gets written down, once, by whatever found it

The disk is mounted, so nothing new is lost. What was already lost is still
lost, and the app used to rediscover each one from scratch: the coach reached
for a take, got nothing, answered 410 — and forgot. The feed went on offering
a player and a "Coach it in SingZ" door for a file established as gone one
request earlier, and the next member to press it paid the same trip to learn
the same thing.

`Upload.missing_since` is where that goes now. Three rules about it:

- **Only something that WENT AND LOOKED may stamp it.** The coach's 410 path,
  and `manage.py reconcile_uploads`. A read path must never guess — "we could
  not play it" is not "it is not there", which is the exact mistake the Boss
  Take card made with an `<audio>` element.
- **Null means "no reason to think so", not "checked and present."** Nothing
  walks storage to serve a feed; 100 posts must not become 100 stat calls, or
  100 HEAD requests once uploads are in a bucket.
- **The row survives; only the bytes are gone.** It is the record of what was
  lost and the thing that lets a post name it. `storage_used_bytes` stops
  counting it, because charging somebody quota for a recording the platform
  lost is billing them for our own failure.

`crosspost.take_state_for` reads the size and the state off the same row in
**one** query for the whole feed (the query-count test holds that), so the post
carries `take_missing`/`take_kind`, PostZ replaces that player with the truth
and a way to re-attach, and every door that hands over a recording — the coach,
BattleZ — closes on the row instead of one jump away.

`manage.py reconcile_uploads [--write]` is the deliberate sweep, and the only
thing in the codebase that walks storage. It **clears** the mark for files that
came back, and a storage backend that cannot answer is never treated as a file
that is gone — marking on an unreachable bucket would tell every member on the
platform their music was lost, which is worse than the bug it exists for.

## The wallet primitives were a read-modify-write, in Python, with no floor

Every reward on this platform goes through three helpers, and all three looked
like this:

    w = wallet_for(user)
    w.spinaz = (w.spinaz or 0) + int(amount)
    w.save(update_fields=["spinaz", "updated_at"])

No lock, no floor, and the arithmetic done in the PROCESS rather than the
database. Two proven failures, neither theorised:

- **A lost update.** Two requests read the same row, each computes its own
  total, and the later write wins. Spending 50 twice from a balance of 100
  left **50** — one of the two spends simply vanished. Gunicorn runs two
  workers of four threads, so eight request threads can be inside this at
  once, and everything is in here: rating rewards, referrals, AdZ, OfferZ, the
  twenty-four zodiac bonuses, battle entries, collab escrow.
- **No floor.** `award_spinaz(user, -500)` on a balance of 10 left **-490**.

`_bump_wallet` does it with `F()` now, so the database does the arithmetic and
concurrent moves add up instead of overwriting each other. `select_for_update`
would also work and is what `collab.py` and `payouts.py` already use for the
paths somebody thought about — an F-expression is cheaper and needs no
surrounding transaction to mean anything, which matters because several
callers here are not in one.

### A spend is a different operation from a credit, and now says so

`spend_spinaz` is a CONDITIONAL atomic decrement:
`filter(spinaz__gte=amount).update(spinaz=F("spinaz") - amount)`. One statement
the database serialises, so a second spend racing the first loses and is told
so, and the balance cannot go under.

Both battle paths needed it. Each read the wallet, compared it to the stake,
and then spent in a SEPARATE statement — and a member is not obliged to wait
between the two. They answer 402 now rather than overdrawing.

Two properties worth keeping:

- **A refused spend writes no ledger row.** LogZ exists so a balance change
  has a reason behind it; a spend that did not happen must not appear as one.
- **A spend of zero or a negative is not a spend.** It returns None rather
  than quietly becoming a credit.

## A deal you were a participant in disappeared once the platform grew

`CollabDealsView.get` found them by fetching the **300 most recent deals
platform-wide** and filtering in Python. So a deal somebody else put you in
silently vanished from your screen once 300 newer deals existed anywhere —
the row stayed in the database, with whatever the escrow was holding still
held by it. It gets worse the better the platform does, which is the worst
property a bug can have.

`CollabParticipant` is the fix, and it is the same fix `PostContributor`
already is for a post — that docstring says it in four words: **JSON for
display, a table for lookups.** Deals never got one.

A `participants__contains` lookup would have been the obvious answer and is
not available: the suite runs on SQLite, production is Postgres, and that
lookup is Postgres-only. `offerz_engine._json_contains_works` already
documents this and answers it by skipping the query where the backend cannot
do it — right for an offer (a skipped offer shows nothing) and wrong here,
because it would mean a deal list that works in production and is untestable.
A table works identically on both.

Three things hold it:

- **It is DERIVED, not maintained.** A `post_save` signal reconciles the table
  from the JSON, so no call site can forget it — every writer already edits
  the JSON.
- **The signal is guarded on `update_fields`.** The release paths save with
  "participants" in their list and `maybe_auto_release` runs on every deal in
  the list view, so an unguarded signal would put two queries on every card of
  a READ.
- **It is swallowed, so it can drift, so there is a rebuild.**
  `manage.py rebuild_collab_participants [--write]`, dry by default and
  REPLACING rather than adding — same shape and same reasoning as
  `rebuild_partnerships`. Migration 0126 seeds it, because shipping the table
  without a backfill would have emptied the deal list for every participant:
  the exact failure the table exists to fix, caused by the fix.

### And both list screens were paying per row

    deals    42 queries for 40 deals     ->  1, at any length
    battles  123 queries for 40 battles  ->  6, at any length

BattleZ had three per card — the rating median, the entry count, and a
per-battle `exists()` asking whether I had entered. That last one is one
question about one member, and it was asked once per row.

## Two screens that re-poll, and every row on them cost a query

The feed re-polls every 30 seconds from every open tab, and VybeZ fires the
member search from three TEXT INPUTS. Neither is a page-load cost — they are
standing load that every idle member contributes to forever — so their query
counts are the ones to watch.

Both measured, both linear, both now flat:

    feed     108 queries for 50 posts    ->  11, at any length
    members  322 queries for 39 members  ->  15, at any count

**The feed**, three per-card counts: `shares`, `joins` and `rating`.
`_reactions_for`, the CollabDeal count and `take_state_for` beside them had
already been collapsed into one query each; these three were missed.

`joins` is the one worth remembering: it sits behind
`if p.visibility == "restricted"`, so **a feed of public posts measures two
N+1s and a real feed has three.** A benchmark built from convenient data hides
the case that costs.

**The member search**, six: two rating medians, a FaceZ rating join, a
membership read (no `select_related`), and the followers query **three
separate times** —

1. `follow_counts` counts them,
2. `social_sources` fetches the same rows again to build the "Music ConnectZ"
   reach source out of them,
3. `reach_median` rebuilds that entire source list from scratch, followers
   query and all, to take a median of a list its caller was already holding.

Three reads of one table, in one function, on every card. Each was locally
reasonable — `reach_median(user)` reads as a tidy one-liner — and the cost
only exists in the composition.

`worn_badges_by_user` and `Audience` directly above them were already batched,
which is the tell: somebody did this work and stopped at the two that were
obviously expensive.

### Two tests had the N+1 written into their expected value

`test_postz_collab` and `test_crosspost` each measure the feed's cost as a
DIFFERENCE between a short feed and a long one — the right shape, and why they
survived this at all. But both asserted **two extra queries per card**, and
each says why in its own words: *"the feed already does two per-card queries
(shares, rating median) that predate this change and aren't mine to fix
here."*

So the N+1 was found, documented, and pinned as expected cost. Both assert
**zero** now, which is also the only version that cannot rot: `== 2 per card`
goes green again the moment somebody reintroduces an N+1 of exactly the right
size, and `== 0` cannot.

A per-row cost noted in a docstring as somebody else's problem is a per-row
cost that never gets fixed. If a test has to describe a known inefficiency to
explain its own number, that number is the bug.

### What the batched versions must not quietly change

A batch that changes an answer is worse than the N+1 it replaced, so each has
a test beside the count test:

- **A missing key is None, not 0.** `.get()` on a batch dict returns None and
  the per-user helper returned None — which is luck rather than design until
  it is pinned. A fake rating ends the question; an empty one invites a real
  one.
- **`follow_edges_for` returns the SETS, not four numbers.** friends is the
  mutual set and fans is one-way, so handing back counts would mean doing that
  arithmetic in two places.
- **The single-card callers keep working with nothing batched.** A public
  profile and a member modal render one card, and one card's six queries is
  not worth a batching call site — so `batched=None` falls through to the old
  path, and there is a test that it still does.

## Nothing stores a storage URL — `/api/economy/media/<id>/<name>` does

The app **writes the URL it hands out into the database**: `uploadWork.js`
uploads a blob, takes the `url` that comes back and puts it in `Post.media_url`,
the post's `items`, a collab deal, a battle entry. It stays there for the life
of the post.

Harmless while uploads sit on a local disk. It stops being harmless at exactly
the moment somebody fixes the paragraph above — a bucket hands out **signed**
URLs (`S3_QUERYSTRING_AUTH` defaults on, `S3_URL_EXPIRE` an hour), and freezing
one into a post means the track goes silent sixty minutes after it is posted.
Worse: every one of those columns is `max_length=500` and every writer
truncates to it, and a signed URL is routinely longer than that — so the stored
link would have been cut in half on the way in and been wrong from the first
second. **The fix for losing everyone's music would have shipped as a new way
to lose it.**

So `_upload_dict` hands out `/api/economy/media/<id>/<filename>` and that is
what gets stored. It resolves the address freshly on every request: a new
signature each time on a bucket, the plain media path on disk. Two things about
its shape are load-bearing and neither is decoration:

- **The filename is last, and there is no trailing slash.**
  `upload_behind()` and `take_bytes_for()` find the `Upload` behind a post by
  the *tail* of its URL, because `MEDIA_URL` differs between disk, Render and a
  CDN and a whole-URL comparison matches in exactly one environment. Ending the
  route with the stored basename keeps every one of those lookups working; a
  trailing slash makes `rsplit("/", 1)[-1]` the empty string and they all miss,
  silently, with the coach no longer finding the take on a post.
- **It is unauthenticated, like the `/media/` route it replaces.** `<audio src>`
  sends no `Authorization` header, so auth here would break the thing it exists
  for. The id and the filename must agree, which is what stops the id range
  being walked for a list of everybody's filenames.

## BodieZ is its own Android app, and it opens its own site

`android/` builds two apps from one project (`mcz` and `bodiez` Gradle flavors,
one CI run, two bundles). The decision worth keeping is what BodieZ OPENS:
**the BodieZ-only web build on its own host** (`npm run build:bodiez` in the
frontend, `bodiez.musicconnectz.net`), never `/bodie` on musicconnectz.net.

The first draft pointed at `/bodie`. It would have been the whole Music ConnectZ
app in a different icon — the profile, orientation, substance-use and
attractiveness-rating screens that make the main app a Data safety question, and
the Premium purchase flow that makes it a Play Billing one — with a listing that
said "a workout log". The shell that avoids all of it already existed in the
frontend; the Android app wraps that.

Two things that follow, both easy to get backwards:

- **Chrome verifies a TWA against the host it launches into**, so each app needs its
  own `assetlinks.json` on its own host. This backend's route and `TWA_*` variables
  are Music ConnectZ's; BodieZ's file lives in the frontend repo
  (`standalone/bodiez/public/.well-known/`). A draft served a second package from
  here — it would have verified nothing and had somebody set Render variables and
  believe it worked.
- **A number in a store listing is a tier number in copy.** "60 of 90 exercises are
  seated or lying" is quoted in `play/bodiez/listing/` (frontend) and goes stale the
  day the library moves. `tools/count_adaptive_exercises.py` prints the current
  figures; re-run it before every release.

**The Android workflow had never run.** A step's `if` cannot read `secrets`, so GitHub
refused to parse the file ("Unrecognized named-value: 'secrets'") — 630 runs, every
one failing before a step started, which reads as a flaky build rather than a dead
one. Nobody could have pressed "Run workflow" and got a bundle. Fixed by routing the
secret through the job's `env`. If a workflow "fails" instantly with no steps listed,
read the parse error before blaming the build.

`test_android_kit` holds what can be held without an Android SDK: distinct
packages, per-app `asset_statements`, resource references that resolve, art at the
sizes Play wants. Gradle itself only runs in CI.

## Deleting an account has to delete what it uploaded, and the policy is a claim about this code

`user.delete()` cascades the ROWS, and a Django `FileField` never deletes its bytes
when its row goes. There was no `post_delete` signal, no cleanup package and no sweep,
so every track, video, photo and avatar stayed on the disk (or in the bucket) after
the member was gone — while the privacy policy and the delete-account page both said
"your uploads" were deleted. `Face` images and avatars are pictures of people.

`apps/accounts/erasure.py` is the one way to delete an account now, and all four doors
use it (`MeView.delete`, `UsersView.delete`, `AccountDeleteView`, `dupez.delete_duplicate`).
Three decisions in it are the ones to keep:

- **Files are found BEFORE the delete** (afterwards the rows that name them are gone) and
  **removed AFTER it commits** (a rolled-back delete must not leave rows pointing at files
  somebody already removed).
- **A storage error is logged, never raised.** The member asked to be deleted and the rows
  are gone; a bucket having a bad minute is not a reason to 500 and leave a half-deleted
  account for somebody to retry by hand.
- **The models are found, not listed.** Any model with a `FileField` and a CASCADE
  foreign key to the user. A SET_NULL row is kept, so its bytes are kept too (a `Face`
  that merely TAGS the member survives them). A fifth door that calls `user.delete()`
  directly would bring the bug back, which is why a test reads the source of all four.

### Deleting cancels the billing first, and refuses if it can't

The ids that let anyone cancel a subscription live on rows that cascade away
(`Membership.stripe_customer_id`, `last_payment_ref`, `AutoTopUp`), so a delete that
ran first left a card billed monthly by an account nobody could reach. The member
found out from their bank. `apps/economy/stripe_cancel.py` runs BEFORE
`user.delete()`, from `erasure.delete_user`, and all four doors get it for free.

- **A failure refuses the delete (502, `CancelFailed.detail`).** The alternative is a
  deleted account still being charged, which is the worse outcome and the one this
  exists to prevent. Nothing is lost by refusing: the member retries. The screen, the
  web page and the privacy policy all say "if it can't be cancelled, the account is not
  deleted", so changing this means changing four places together.
- **Cancel is immediate, with no refund of the rest of the paid period.** There is no
  account left to hold the benefit for the remainder, and every screen says so before
  the button. Proration is a product decision; this is the version that is true today.
- **The membership row cannot be trusted to remember, and the first version of this
  trusted it.** Every Checkout creates a NEW Stripe customer (none passes `customer=`)
  and the webhook OVERWRITES `stripe_customer_id` / `last_payment_ref` with the newest.
  So Premium followed by StatZ — a path MembershipZ offers — leaves two live
  subscriptions on two customers and one row naming one of them. Review ran exactly
  that through the real webhook: the delete cancelled StatZ, succeeded, and Premium
  kept billing. The unit test beside it put both subscriptions on ONE customer, a
  state this app's checkout cannot produce, and passed for the wrong reason.
  `StripeSubscription` is the append-only ledger the webhook writes once per
  subscription (`stripe_cancel.remember`), never overwritten, and `cancel_for` reads it
  alongside the membership and auto-top-up rows and then LISTS every customer any of
  them names. `LedgerTests` drives the two-customer case through the real webhook and
  the real delete; dropping the `remember` call turns it red.
- **A payment that lands after the account is gone is cancelled on sight.** A Checkout
  stays payable for hours and its `checkout.session.completed` then names a deleted
  user; the webhook used to answer 200 with nothing to attach it to. It calls
  `cancel_orphan` now, and a failure there answers 5xx so Stripe retries — the opposite
  of every other branch, because a 200 here is a subscription that bills forever.
  Residual window: a payment that completes INSIDE the few seconds of someone's own
  delete pass. Not closed; it needs the member to pay and delete in the same breath.
- **`manage.py backfill_stripe_subscriptions [--write] [--cancel-orphans]`** is the
  past. The ledger starts empty, so a member who upgraded before it existed still has
  an unnamed subscription, and accounts deleted before the cancel existed may have
  subscriptions still billing. Stripe's own Checkout Sessions carry the member's id, so
  the command reads them, writes the missing ledger rows, and LISTS live subscriptions
  of deleted accounts; `--cancel-orphans` ends them. Dry by default, and cancelling is
  its own switch. It needs the live key, so it can only be run where that is set — it
  has been tested against a fake, never against Stripe.
- **A customer another account also references is never swept.** `stripe_customer_id`
  is not unique, and cancelling "every subscription on this customer" for a customer a
  second member also uses would bill-stop a stranger. Shared customers are skipped and
  logged. `dupez.delete_duplicate` cancels the TARGET's billing before the money sweep
  and passes `billing_stopped=True`, so the cancel happens once and a refusal leaves the
  duplicate untouched. It then re-reads the cash: the pass is seconds, an auto-top-up
  invoice paid inside it credits the wallet, and a figure read before would sweep
  nothing and delete the credit.
- **It fails closed on its own misconfiguration.** Ids on file and no
  `STRIPE_SECRET_KEY` refuses (billing may exist and nobody can reach it); no ids and
  no key is a dev box and passes. `resource_missing` is "gone" only when Stripe is not
  saying a similar object exists in the other mode — a test key asked about a live id
  answers the same code, and reading that as success would make a wrong key look like a
  platform where every delete works and nothing is cancelled. Every acceptance is logged.
- **A refusal after a partial cancel says so.** Stripe's own webhook downgrades the plan
  the moment a subscription ends, so a member refused after part of it went through
  sees Free. `CancelFailed.detail` adds that sentence only when something was cancelled.
- **One budget (`BUDGET_SECONDS`, 15) over the whole run, and the number is measured.**
  A per-call timeout is not a per-call bound: `requests` applies it to each socket
  operation and the SDK retries once after a pause, so an 8s setting was measured at
  16.5s per stalled call, and the budget is only checked between calls. At
  `CALL_TIMEOUT_SECONDS` 4 a stalled call measured 8.5s, so the worst pass is about
  24s, inside the 30s `api.js` waits. `test_the_whole_pass_fits_inside_the_wait_the_screen_allows`
  pins the arithmetic; if the client's wait moves, so does that test.
- **The Django admin is a door too, and was the fifth.** The stock user admin calls
  `user.delete()`: no cancel and no file purge. `accounts.admin.UserAdmin` routes single
  deletes through `delete_user` and says why on a refusal; bulk delete is removed, since
  Django reports "Successfully deleted N" from the selection size whatever happened to
  each account.
- **Not done:** the Stripe *customer* and its saved card are left in Stripe (we cancel
  billing, we do not erase the payment record), and `AutoTopUpCancelView` still flips
  `active=False` when its Stripe call fails (which is why the inactive row is still
  checked). Both are in the frontend's `play/bodiez/README.md`. Also unreviewed:
  subscriptions attached to a Subscription Schedule.
- **Pre-existing, found by the review, now fixed:** DupeZ's self-serve close counted
  `oauth_email` (the same address on two linked sign-ins) as strong proof while
  `OAuthLinkView` stored whatever address the provider returned without knowing whether
  the provider verified it — so one member could set an unverified address on their own
  sign-in and close another member's account. `OAuthIdentity.email_verified` is recorded
  at link and sign-in time (`_provider_vouches`) and `has_proof` counts the address only
  when it is true on BOTH accounts. See "Closing one without signing in to it" above.

**What deletion still does not do, on purpose or by omission:** it does not pay out
money (the screens say so), and a member's own transaction history cascades with them.
The second contradicted a sentence in the privacy policy for as long as the policy
existed. If the LLC needs to keep financial records for tax, that is an
anonymise-don't-cascade change, and the policy changes with it.

The BodieZ paragraph in `public/privacy.html` (frontend) was checked claim by claim
against this repo before it went live; "we do not show it to other members" needed an
exception for the workout summary a member posts or sends themselves, and
"three movement answers" was five.

## Hashtags: the count is the member's, and a platform sets a default and, where one is reported, a hold

Sentence ConnectZ's post and caption, the promo post and caption made from a coach result, and a BodieZ workout's
writer all take a hashtag count and now a platform (`hashtag_platform`: `x`, `ig`, `tt`, `fb`, `yt`). The table is
`apps/economy/hashtags.py`. The writers' GETs and a coach's progress serve it as `hashtag_platforms`, so a screen never
types a number.

- **The count is the member's.** A platform sets only the default a blank box means. It holds the writer to a `limit`
  only where a platform is reported to enforce one: Instagram 5, YouTube 15. X, TikTok and Facebook have advice and no
  limit, so nine hashtags on X is nine. The platform never refuses a count the member picked.
- **A held count says why.** `hashtags.note` says "Instagram takes up to 5 here." and the screen shows it under the
  piece. A count is never changed without a reason the member can read.
- **The writer is asked for the platform's count, and the reply is held to it.** `hashtag_line(n, platform)` names the
  platform and asks for one-word tags, because a hashtag cannot hold a space on any of them. `fit_hashtags` trims a
  miscount to the first `n`, which are the most relevant. The response's `hashtags` carries `asked`, `got`, `platform`
  and `note`, so the screen never claims a number the text does not have.
- **No platform, nothing changes.** Without one, `hashtags` keeps its old shape, the prompt keeps its old line, and a
  platform sent with a kind that takes no hashtags (a poem) is ignored.
- **These numbers are claims from secondary sources.** The Instagram reports are dated December 2025 to January 2026.
  The other platforms' guides are undated in the results or from 2026. None is a platform's own help page, and those were
  not reachable when this was written. Instagram's 5 is the most-cited figure, but some reports say 3 and some say 30,
  which is why its default is 3, the number that is safe under both. The YouTube 15 rule and "the first three show above
  the title" are repeated by guides and were not checked against YouTube's own help. Check each number against the
  platform before changing one.

## The database is on Neon, and DATABASE_URL is the DIRECT address

Production moved from Render Postgres to Neon on 2026-12-06 (project "Music ConnectZ",
AWS us-east-1 like the Render web service, Postgres 18, data on the `import` branch, database
`neondb`). It was copied with Neon's Import Data Assistant while the web service was suspended.
The old Render database was kept as a fallback; nothing should point at it.

**Use the direct address, never the `-pooler` one.** Neon's pooler is PgBouncer in
transaction mode: it does not support `WITH HOLD` cursors (what Django's `.iterator()` uses
under autocommit) and it hands session settings such as our startup `statement_timeout` to
the next client. The app keeps a few persistent connections and needs none of the pooler.
`music_connectz/dbconfig.py` adapts if a pooled address is pasted anyway (server-side cursors
off, no startup timeout, a warning at boot) so the site does not break, and
`test_dbconfig` pins it. `pg_dump` must use the direct address too (Neon's own docs).

Render's health check (`/`) touches no database, so after any change to DATABASE_URL a
"Live" deploy proves nothing: check a route that reads the database (`/api/economy/public/browse/`)
or log in.

## Testing

- The suite runs on SQLite by default, but production is PostgreSQL, and
  **SQLite ignores varchar length**. A column-width bug is invisible locally.
  For anything touching field widths, run against a real Postgres:
  `DATABASE_URL=postgres://... python manage.py test`
- Member-authored text answers to the **tier's character limit**, never to a
  column width. Use `catalog.over_char_limit(text, tier)`.

## The coach's ceiling is a judgement now, not a transport limit

`vocalcoach.MAX_MB` was 14 because the take was base64'd into the
`generateContent` body and that request caps at 20MB. It is **200MB** now, and
the reason matters: big takes are uploaded to Google's Files API first
(`gemini_files.py`) and read by URI, which takes 2GB a file, free. So the
number is no longer "what fits in a request" — it is a judgement about what one
take IS, and it can move (`COACH_MAX_MB`) without anyone re-deriving base64
overhead.

- `INLINE_MAX_MB = 14` still governs the inline path and still has to stay
  under the 20MB request cap. `test_vocalcoach` pins that separately now.
- Small takes still go inline on purpose: one round trip, nothing to clean up.
- The switch is built so a Files API failure can never be worse than the old
  behaviour — that is the property that made it shippable without being able to
  reach the live API from CI.
- **The ceiling is per-member now.** `vocalcoach.cap_for(user)` returns the
  smaller of MAX_MB and the member's own `upload_mb`, plus whose limit that is.
  While the coach's cap was 14 it was under every tier and the app could say
  "this isn't your tier's limit" and always be right — which is why
  `max_mb_is_tier_limit` was a hardcoded False. At 200MB a Free member (100MB)
  is bound by their tier, so the flag is computed and the copy follows it.
  Read the cap ONCE per request and pass it down (`coach_cap`), like the price:
  it reads the membership row, and the feed's query-count test catches a
  per-card read.

## 853 seconds on a spinner: the failure where nothing failed

A member sent a 3:05 take and watched **"Scoring your take… 853s"**. No error,
no 500, no dropped connection, nothing in any log. **Every single component was
doing exactly what it was configured to do.** That is what makes this worth
writing down at length — it is the failure mode that no amount of error
handling catches, because nothing errored.

### The arithmetic

    Files upload            timeout=300
    wait_active poll        40 tries x (20s GET timeout + 1.5s sleep)  = 860
    generateContent         timeout=300  PER MODEL, and the chain has four
    ------------------------------------------------------------------------
    one request could legally run for              2360s = 39 minutes

**853 is `wait_active` one tick from the end of its own worst case.** The
member was sitting in that loop, and the loop was bounded by a TRY COUNT while
each try carried a 20-second timeout on a request that fetches a one-line
status document.

Every one of those numbers is defensible alone. 300s for an upload is right —
a big take over a slow link is still a take. 40 polls is right — video is
transcoded after upload and takes a while. The bug is that **nothing added
them up**, and the sum is what the member experiences.

### The thing that was supposed to stop it, and why it didn't

`render.yaml` says `--timeout 120`. That reads as a request timeout. It is not.

`--threads 4` selects gunicorn's **gthread** worker, and its main loop is:

    while self.alive:
        self.notify()                      # "I am alive" to the arbiter
        self.wait_for_and_dispatch_events(timeout=1.0)

It calls `notify()` **every second regardless of whether a request thread is
blocked**. `--timeout` is the arbiter's check for a stale heartbeat, so with
gthread it bounds an *idle or wedged worker*, never a slow request. A thread
can block on `requests.get` for as long as its own timeouts allow and the
arbiter never notices.

So the config that looks like it bounds a request bounds nothing, and it looks
correct in review. That is the part to remember: **`--timeout` means different
things to different gunicorn workers, and the one we run is the one where it
does not mean what it says.**

### And the client had no timeout at all

`api.js` had no `AbortController` and no `signal`. `fetch` with no signal waits
as long as the other end is willing to. So even if everything above had been
fine, a hung proxy would have produced the same spinner.

### What now stops it

- **`apps/economy/deadline.py`** — ONE budget for the whole run
  (`COACH_BUDGET_SECONDS`, 100s), made at the view and passed down. Every leg
  asks `remaining()` and can never get more than is left. Per-call timeouts
  answer "how long may this ONE call hang"; nobody was answering **"how long
  may this member WAIT"**, which is the only number a person experiences.
- **Running out is an ANSWER**, a 504 with a sentence and a next move, and
  nothing is billed. `Expired` carries the member-facing text because the
  catch site is usually not the one that knows what they were doing.
- **The poll is bounded by the clock, not the count**, and its status GET has
  a 5s timeout instead of 20 — it reads one line of JSON, it is not a
  transfer.
- **The client has a bound too**, deliberately LONGER than the server's, so a
  server that answers in time is always the one that decides and the client
  only fires when nothing answered at all.

### The general rule this leaves behind

**A timeout on a call is not a budget for a request.** If a request makes N
calls, its worst case is the SUM, and nobody reviewing any single line will
see it. Anything a member waits on gets one deadline, made where the request
starts, passed down — and every timeout below it is a cap on that, never an
addition to it.

The corollary is the one that bit here: **a number that only goes up is not
progress.** It cannot distinguish "working" from "hung", which is the single
thing the person watching needs to know.

## The coach's live path has one check, and it isn't a test

`gemini_files.py` (the Files API upload) and `gemini.MODEL_CHAINS` (the model
fallback) both shipped **without ever running against Google.** CI has no key
and neither does a dev box, so every test of them stubs `requests` — which pins
the protocol we BELIEVE in and cannot tell us we believed the wrong thing.

`tools/coach_live_check.sh` is the check that can. It walks the real upload,
the ACTIVE poll, a `file_data` generateContent and the delete, in the same
order and with the same headers as the code, and it generates its own ~29MB
take so nothing has to be found first:

    GEMINI_API_KEY=... ./tools/coach_live_check.sh

Run it after touching the upload path or the chain, and after a key rotation.
It costs one generateContent call. A stubbed suite going green is not evidence
the transport works; this is.

## A profile in `instruments.py` is not the same as a route

`INSTRUMENT_APP_KEYS` in `music_connectz/urls.py` is the ONLY thing that turns
an instrument's scored profile into `/api/<key>/coach/`, `/api/<key>/trial/`
and a SkillZ tree. Adding an instrument to `instruments.py` — dimensions, a
caveat, `prompt_for()` support — does not by itself make it reachable.

That gap held for a while: guitarz, bassz, keyz, drumz and violinz had full
profiles, and `prompt_for("drumz", ...)` was tested and correct, while
`INSTRUMENT_APP_KEYS = ["singz", "rapz"]` meant every one of those coaches
404'd. `test_instrument_routes.py` pins both directions now — every key in
`INSTRUMENTS` is in `INSTRUMENT_APP_KEYS`, and the coach/trial/SkillZ routes
actually resolve for each — so a future instrument added to one list and not
the other fails a test instead of shipping a coach nobody can reach.

## A limit that stops a member doing anything is not a limit, it's a door out

`catalog.py` and `models.py` hold about a dozen ladders, and the audit that
produced this section found three of them answering "nothing" to somebody on
the day they arrived. The rule they broke is the one to check every new limit
against:

**A tier limit says how MUCH, how OFTEN or how FAST. It may never say whether.**
A member who cannot do a thing at all does not upgrade — they leave, and they
leave believing the app is broken rather than that it is paid.

The three, and what each looked like from the inside:

- **`PROMPT_ALLOWANCE["free"]` was 1** — one AI run a day across the coach, OCC,
  DirectZ and every Gemini surface combined. The ANONYMOUS trial door hands a
  stranger the same one (`TRIAL_PER_IP_HOURS`), so registering bought literally
  nothing on the axis people arrive for. The audit raised it to 3, Oct 2026 set 4 (below), and Corey's Nov 2026 numbers set 3.
- **Passive Energy was `reach_median // divisor` with no floor**, and
  `reach_median` is 0 until an external account is VERIFIED — so the app
  published "⚡ regenerates hourly at reach ÷ tier", showed a new member their
  rate, and the rate was 0. `ENERGY_FLOOR_PER_HOUR` is the floor; reach still
  decides how fast it goes, the floor decides that it goes.
- **PromptZ could be bought with cash and nothing else.** Every free way to earn
  here — rating, referring, AdZ, OfferZ, OnboardZ — pays in 🍥, and 🍥 could not
  reach the AI. `catalog.SPINAZ_PER_PROMPTZ` is the door (10:1 then; Corey moved it to 1000:1 as a 🍥 sink); cash stays the
  fast lane and the subscription stays the shortcut.

And the inverse failure, in the same audit, which is what makes the first one
affordable to fix:

- **The allowance capped the COUNT and not the PRICE.** `charge_ai_usage` let a
  free daily prompt cover whatever the run cost, and the run's cost is the
  member's own engine choice — so StatZ's 10/day on Fable (15c) was $45/mo of
  model spend against a $15/mo subscription, while the margin comment beside
  `PROMPT_ALLOWANCE` reasoned at the 3c floor and described a ladder that did
  not exist. `DAILY_PROMPT_MAX_CENTS` is what one free prompt is worth. Dearer
  engines are paid for, which is what PromptZ is for.

So, when adding or moving a limit:

- **State it in a unit the member can check** — clips, characters, runs a day,
  MB. `KEY_TRANSCRIBE_DAILY_CLIPS` and `KEY_SPEAK_DAILY_CHARS` are two numbers
  rather than one on purpose.
- **A number that gates a capability needs a floor, not just a formula.** Any
  ladder derived from something a new member cannot have yet — reach, ratings,
  followers, history — starts at zero for everyone who has just arrived, which
  is precisely the audience it is supposed to be recruiting.
- **Anything metered by a cost must cap the cost, not only the count.** Or the
  ladder is whatever the most expensive path happens to be.
- **Check the free tier against the logged-out door.** If the anonymous trial
  gives as much as an account does, the account is not a step up, and the
  signup form is a wall in front of nothing.
- **Never lower a live limit without a plan for the members already over it** —
  the `TIER_LIMITS` note says this about storage and it is true of all of them.

### The free daily prompts are 3 / 6 / 12 (Corey's call, Nov 2026)

`PROMPT_ALLOWANCE` is Free 3, Premium 6, StatZ 12 (Oct 2026 was 4 / 7 / 12). The ceiling, for a member who
spends every free prompt every day at `DAILY_PROMPT_MAX_CENTS` (3c): $2.70/mo for
Free, $5.40 of Premium's $7, $10.80 of StatZ's $15 — and $10.80 against a founding
month's $10.50, so a founding member who maxes it daily costs a little more than they
pay. At the coach's ~2.75c a take the YEARLY founding seat ($105/yr, $8.47/mo after
Stripe) is $1.43/month short for a member who maxes it daily — 50 seats, so ~$72/mo at
worst, platform-wide. `test_pricing` pins those gaps. Typical use is far below the ceiling; this is written down so the next move is
made knowing it. Every screen reads the numbers from `/api/economy/tiers/`, and the
tests read the constant, so moving it again is one line.

## Nothing in this project was rate limited, including the login door

Not configured in settings, not applied to a single view. `/api/auth/login/`
took **25 wrong passwords in a row** and answered 400 to every one, and would
have taken 25 million. Registration had accepted the literal string
`password` until the same audit fixed it, so every account that signed up with
a top-100 password was one script away.

`apps/accounts/ratelimit.py`. Two decisions shape it and both are lessons from
elsewhere in this codebase:

- **It counts FAILURES, not requests.** DRF's own throttles count every call,
  which means a member who signs in successfully all day slowly runs
  themselves out of budget, and a suite that logs in a hundred times starts
  failing for a reason unrelated to what it tests. A good password clears the
  bucket. The limit is invisible to everybody who is not guessing.
- **It is keyed BOTH ways, and neither alone.** The trial door's lesson,
  applied before it could bite again: an address is not a person. Keyed only
  on IP it punishes everybody behind a carrier's CGNAT for one stranger's
  typos; keyed only on the account it does nothing about somebody walking a
  list. So the ACCOUNT limit is tight (8) and the ADDRESS limit is loose (40),
  and only failures ever count.

A successful login clears the account's bucket and **not** the address's — the
account has proven who it is, the connection has proven nothing, and one real
login among a run of guesses is exactly what a successful guess looks like.

The address comes from `economy.clientip`, for the reason that module exists:
**DRF's own `get_ident` uses the WHOLE `X-Forwarded-For` string when
`NUM_PROXIES` is unset**, so an attacker varying that header gets a fresh
bucket per request and the limit stops nobody. There is a test that spoofs a
different prefix on every attempt and asserts it still gets a 429.

Counts live in Django's default LocMemCache and gunicorn runs two workers, so
they are PER WORKER — the real limit is about double what is written. Fine for
what this is (a scripted guesser hits it either way), and the reason the
numbers are not tuned finer.

### What the login and OAuth audit found working

Worth recording, so the next person does not re-derive it. Login resolves by
username OR email, case-insensitively on both. The OAuth link flow refuses a
tampered pending token, a token minted for a different provider, an identity
another member already holds, and a replay of a spent token — each with the
right sentence. `oauth-config` reports per-provider readiness rather than
enabling a button the exchange cannot finish.

One thing deliberately NOT changed: login says "No account matches that login"
and "Incorrect password" as separate messages, which is username enumeration.
Usernames here are already public (every profile is), so the enumeration it
allows on a handle is free anyway, and the specific message is what tells an
honest member they typed the wrong email rather than the wrong password. A
generic "those don't match" would cost real signups to protect something the
public profile route already gives away.

## A username had THREE writers and one rule, applied by none of them

The same audit, run on the signup flow. `check-username/` carried a real
handle rule — `^[a-zA-Z0-9_]{3,20}$` — and was the only thing that had one. It
sat behind `IsAuthenticated`, so the single screen that needs it (the signup
form, where by definition nobody is signed in) could not call it, and nothing
did. Meanwhile:

- **`RegisterSerializer` had no rule at all.** It is a plain `Serializer`
  rather than a `ModelSerializer`, so Django's own `UnicodeUsernameValidator`
  never ran, and `create_user()` does not call `full_clean()`. The field was
  `CharField(max_length=150)` and nothing else.
- **`MeView.patch` had the regex typed out a second time**, with no reserved
  list — so a Premium member could rename themselves `admin`, `support` or
  `official`. Impersonation, behind a paywall.
- **`_unique_username` (the OAuth path) allowed `.` and `-` and 140
  characters**, so a provider display name of "bob.obrien" made an account the
  form would refuse.

Every one of these registered, and each was a real account:

    "a/b"                 public profile 404s — no screen could address them
    "who?"  "hash#tag"    their own ?ref= invite truncates at the ? or #
    "<script>x</script>"  goes wherever a handle goes
    "@everyone"  "."      reads as a mention; is a path segment

`apps/accounts/usernames.py` is the one rule now and all three import it.
`_unique_username` SANITIZES rather than refusing, because an OAuth sign-in
must not fail over an apostrophe in somebody's display name — that is a wall
in front of the easiest door we have.

`manage.py audit_usernames` names whoever is already over the line, because
"never lower a live limit without a plan for the members already over it"
applies to a handle too. It has **no `--write`**: a username is the address
other members type and the invite link they share, so renaming somebody
without asking breaks every link anybody ever made to them.

### The password rule was enforced on the weaker end

`AUTH_PASSWORD_VALIDATORS` has been configured since the project was started.
`passwords.py` runs them on a RESET. **Registration ran `min_length=8` and
nothing else** — so you could sign up with the literal string `password`, and
then be refused that same password if you ever tried to change to it. Held
forever, and the only way to find out it was not allowed was to try to stop
using it.

### And the Premium handle change had never once worked

`changed.append("username")` fed `Profile.save(update_fields=...)`, and
`username` is a **User** column — so it raised "fields do not exist in this
model" and 500'd, one line AFTER the handle had already been saved. The rename
worked and reported failure: the member sees an error, tries again, and is
told the handle is taken by themselves. `first_name`/`last_name` hit this
exact trap and were given their own `named` list; this one was missed.
Anything on User gets its own save and never goes in `changed`.

## Five modules each had their own copy of "whose request is this"

`trial.py`, `postz.py`, `links.py`, `adz.py` and `dupez.py` each carried the
same four lines, and all five were wrong the same way:

    fwd.split(",")[0].strip()      # the entry the CALLER writes

Each proxy APPENDS the address it saw, so a request arriving with its own
`X-Forwarded-For: 1.2.3.4` leaves our proxy as `1.2.3.4, <real>`. `[0]` is
whatever the sender invented — and every one of the five is a control that
reads it:

- **`postz`** mints 🍥 per "distinct authenticated user + IP", and its own
  comment says the cap exists "so rotating IPs / accounts can't farm it".
  Rotating IPs was one header.
- **`links`** pays +5 ⚡ per genuine visit, capped per address per day.
- **`adz`** pays per ad view, capped per address per day.
- **`dupez`** records the address an account SIGNED UP from, and two accounts
  sharing one is a duplicate signal — spoofable in both directions: hide your
  own second account, or put somebody else's address on your signup and raise
  a flag against them.
- **`trial`** gated the one free no-account take.

`apps/economy/clientip.py` is the one reader and counts hops from the RIGHT
(`TRUSTED_PROXY_HOPS`, 1 for Render alone, 2 with a CDN in front).
`test_clientip` walks the tree and fails if any module reads the header
itself, because a sixth copy is how this comes back.

**Nothing keyed on an address should be a hard "one per address" rule.** Too
few trusted hops over-trusts the caller; too many reads one of our own proxies
and collapses every visitor onto a single address. It is a ceiling or a
signal, never the only control — which is the same conclusion the trial door
reached from the other direction.

## The signup screen was the tenth place a tier number lived

`Register.jsx` had "3 scored takes/day", "5 scored takes/day", "2x faster
Energy" and both referral amounts typed into its copy, because
`PublicTiersView` served upload/storage/char limits and **not the allowance
every join screen actually sells on**. It serves `daily_prompts` and
`energy_per_hour` now, plus a `join` block with the welcome and referral 🍥.

Two things that came out of writing it down:

- **The "2x faster Energy" claim was wrong for its own audience.** The
  reach-derived rate is `reach ÷ divisor` (10 free, 5 premium — 2x), but reach
  is 0 until an external account is VERIFIED, so anybody reading a signup page
  is on the FLOOR: 2 and 6 ⚡/hour, which is 3x. The copy understated the thing
  it was selling.
- **`SIGNUP_WELCOME_SPINAZ` is paid on every registration and was named on no
  screen.** The gain half of the cost/gain rule, and the half that gets
  forgotten — a reward found out by accident is a coincidence, and a
  coincidence changes nobody's behaviour.

"Advanced analytics" and "Priority support" were also on the Premium card and
**neither exists anywhere in this codebase**. A signup page selling two
features that were never built is the substance rule with a price attached.
Both gone.

## A profile field has two writers, and only one of them used to clean

`POST /api/economy/profile/` wrote every name in `social.PROFILE_FIELDS`
**straight off the request body** — `setattr(p, f, d[f])`, with `substances`
the single exception — while `PATCH /api/auth/me/` normalized the same fields
properly. Two writers for one column, one of them a passthrough.

That is where `"{'name': 'Independent Artist', 'emoji': '🎤', 'skills': []}"`
came from: a persona reached the profile as the **printed form of a dict**,
58 characters, which fits under the 60-character cap a persona name is
truncated to — so it was stored whole and served back verbatim, and the
member's own card rendered machine noise where a persona should be.

**It broke quietly, and that is the part worth remembering.** Every consumer of
`profile.personas` guards with `if not isinstance(persona, dict): continue` —
postz's skill pricing, questz's rate check, occ_suggest, social's rate range
and experience metric, publicz's public card. Those guards are correct and are
why nothing ever 500'd. They are also why nobody noticed: a member in this
state saw no error, just a persona that read as noise, their priced skills
silently absent from what a post costs, their experience metric blank, and
their public card one persona short. **Nothing to report, so nothing got
reported.** A defensive `continue` over member data hides the corruption it
protects you from — so the guard belongs in a normalizer that repairs, not at
each call site that skips.

Three more things rode in through the same gap:

- **`links` was unvalidated**, and it is rendered as `<a href>` on the member
  card *and* on the logged-out public profile. A stored `javascript:` there is
  executable on a page a stranger can open — React warns about one and puts it
  in the DOM anyway.
- **Nothing capped a list**, so a profile row could be made arbitrarily large,
  and that row is serialized into every member card and search result.
- **`birthday` skipped the zodiac recompute and the explicit-voice revocation**
  that the same edit performs on `/api/auth/me/`. The read path re-applies the
  age gate (`test_voice`), which is why that one was contained rather than
  exploitable — but a second writer that forgets what the first one does stays
  contained by luck.

So:

- **`apps/economy/personaz.py` is the one shape.** `clean_persona`, `clean_link`
  and the `personas_of` / `links_of` read helpers live together, and
  `accounts.views` imports the same `clean_persona` rather than defining a
  second one. A field with two endpoints gets one cleaner, not two.
- **Repair on read, not only on write.** Fixing a writer does nothing for what
  it already wrote, and a member stays broken until they happen to save again.
  `socialData.js` already says this about localStorage; it is just as true of a
  column. Links especially: a refused URL must not be one un-run command away
  from being served.
- **`manage.py repair_profiles [--write]`** is the sweep that makes the
  read-side repair stop being needed. Dry by default, like `reconcile_uploads`,
  and it NAMES each link it refused rather than binning it silently.
- **Recovery parses, it never evaluates.** `ast.literal_eval` handles literals
  only, so a persona name cannot become code execution on a profile save.
  A name that merely looks like a dict is kept as typed.

## The score card: the number first, then what is working, then what to do about it

`apps/economy/scorecard.py` is the card a member reads after a take. The coach's result and every history
row carry it as `card`, built AFTER the second pass so its praise and fixes are the words the member sees.

- **The number is not made there.** `vocalcoach.strength_weighted_exact` makes it: the parts sorted best
  first and weighted by squared rank, so the strongest part drives it and the weakest barely moves it. It is
  never above the best part. A harder lean was considered and not built: it would give "strong across the
  board" (8 on the scale) to a take with two great parts and four ordinary ones.
- **The badge is the Thorough ladder**, `thoroughz.TIERS`, on the same thresholds (6.9 💯 … 9.9 💎), read off
  the EXACT number. It is the same art as the routine badges (`badge_<key>.jpg` and `_mark.jpg`). A take at 7.5
  is Decent, as a routine at 7.5 is.
- **Strengths** are the parts at 7 or over (clearly above ordinary), the top two. **Work on** is the parts under 7,
  the weakest two. Nothing under 7 gives "Polish" on the lowest strength, never an invented weakness. Nothing at 7
  or over names the best part so far.
- **The advice is curated**, not generated: `ADVICE` holds one exercise per scored part, with a memory aid on
  flow, timing, story, rhyme and lyric clarity (the lost line, the off beat). A test holds `ADVICE` to exactly
  the scored parts in both directions. Breath opens BreathZ; every other part opens its drills.
- **Style Match is never a strength or a weakness** (closeness to a style, not how well it was done), and
  mainstream never counts (`NEVER_COUNTED_EXTRAS`). A reference listen gets praise only: nothing in it is
  advice to the listener.

## Tier limits live on the server

`apps/economy/catalog.py` is the source of truth for char limits, upload and
storage sizes, and prices. The frontend reads them from
`/api/economy/limits/`. Never hardcode a tier number in UI copy — that is how
the "20 free prompts" figure drifted into nine places.

---


### Corey's fixed numbers — do not change without him saying so

- **StatZ character limit: UNLIMITED.** Never a number. It was set to 5,000
  for a day and Corey reversed it with "never change statz char limit from
  unlimited". `test_limits.test_statz_is_unlimited` and the two
  `test_bio` no-ceiling tests pin it.
- **Premium: $7/mo, $60/yr.** "dont change premiums price from 7/60".
  `test_pricing.test_the_published_numbers` pins it.

A tidier ladder, a margin argument or a "consistency" pass is not a reason
to move either. Ask him first.

## RapZ judges five dimensions of the take, plus the register it detects

A rap take is scored on **Flow 🌊, Timing ⏱️, Breath 🫁, Clarity 🔍 and Delivery 🔥** — dimensions about how the verse sits rather than what it says. That is deliberate. The model hears the performance; scoring on what makes a rap *good* is a conversation between the member and their listeners.

But the blueprint listed "Writing Score 📝 — rhyme density, structure, originality, punchlines, storytelling depending on style" as a core dimension alongside the five, and it was never built. It still isn't, because **lyricism depends on genre** — an old-school rapper cares about wordplay while a mumble-rap artist is after texture, and the same words score 2/10 in one style and 9/10 in another. A score derived from FORM rather than HEARD CONTENT would trip the substance rule — "could a member get a good one without getting good?" — and the answer would be yes, every time a member fills the Storytelling box without saying anything.

So `lyrics: True` opts the member IN. The model watches the bars roll and reads them, same as it does for SingZ. A member working on flow has the choice: send it to be judged on the performance and ignore the words, or opt in and ask for both. A take that scores high on lyricism but low on flow learns the member's writing is stronger than their delivery, which is real information.

The five dimensions are served at `/api/rapz/coach/` the same way SingZ serves its five — the model scores each, and nothing cascades.

### Register is always there; it is just finally visible

A rapper's register has been detected in the lab since before this app shipped — the screenshot of a rap take reads "your range reads Bass, D2 to B4". But RapZ had no `ranges` field and no `range_label`, so a take that arrived with a detected register had nowhere to go. The screen could not say what it heard.

It is visible now, under the label "Your register" and the same eight vocal range classes SingZ uses. A member who took both SingZ and RapZ gets told the same range by the same model — because pitch is pitch — and can learn whether their singing register and their rapping register match. **No choice to hide it, no tier gate to mute it.** The information was always there; now it goes somewhere.

### Rap styles: one list, never two that disagree

A rapper picks a style — Boom Bap, Trap, Drill, Cloud Rap, Lyrical, Storytelling, Freestyle, Melodic, Double-Time, Old School, Conscious, Mumble — and the coach scores how close the take comes to the form the member is aiming at. It is served from `apps/economy/instruments.py` so the style the member picked and the style the coach knows about are one list, not two that drift.

The model answers as a number and prose: "your delivery is methodical, which is closer to old-school than Trap" travels with a 0-100 score. Neither the number nor the prose alone is complete; a number with no reason is decoration, and prose with no number cannot trend or recommend. Both together answer what the take does RIGHT now rather than inventing a fixed rating.

### Every dimension serves its own purpose

- **Flow 🌊** — the pattern and rhythm of the verses. Is the cadence locked?
- **Timing ⏱️** — does the take align with the beat?
- **Breath 🫁** — is breath control visible in the performance?
- **Clarity 🔍** — can the words be understood?
- **Delivery 🔥** — does the take connect? Is it energized?

Each one is something a TAKE can show — which is why "Consistency, Health and Goal Match" live on the progress screen instead. A single verse shows whether a rapper's timing is improving; a week of verses shows whether they are developing as a performer.

### Style Match — now every instrument has this

The blueprint listed Style Match among RapZ's core scores and it was served only as prose (`style_fit`) — the number nobody could trend, nobody could recommend from, and the history never reported on. A rapper who was getting better at their chosen style had no way to know it was working.

Style Match is **added for every instrument** now, not only RapZ, because every take carries a genre. The substance rule says a score derived from FORM is not a score. Style Match is derived from HEARING — does this drum take SOUND like the drill record it is aiming at? — and it is the same question whether the instrument is drums or rap. The prose stays (an explanation is not decoration). The number is new and it is there to move.

Style Match is sent from the same call that scores the five dimensions; it is not a sixth dimension but rather what the model already hears when it listens for those five.

---

## Every scoring dimension must have a description served nearby

A member sends a take to the coach and gets back a score. The number means nothing without knowing what it measures. **Every dimension — Flow, Timing, Clarity, Consistency, Intonation, Groove, anything the coach scores — must have a short, honest description that lives in the endpoint alongside the score.**

`apps/economy/instruments.py` holds all of them: `_VOCAL`, `_RAP`, `_FRETTED`, `_KEYS`, `_DRUMS`, `_BOWED` and `STYLE_SCORE` are dictionaries mapping score keys to their labels. A member looking at "Flow 🌊 — 7/10" without knowing what flow IS has a number with no meaning, and a number a member cannot check or understand teaches them nothing about their performance.

**Three rules about these descriptions:**

1. **They live in ONE place.** If a dimension is scored, it is defined in `instruments.py`. If `prompt_for()` in `vocalcoach.py` names a dimension the endpoint does not declare, or vice versa, that is a test failure — `test_instrument_routes` pins both directions. A client that knows a dimension the server does not is the change that makes a screen show a blank score.

2. **They must be SHORT.** "Flow 🌊" is complete; "Flow 🌊 — the rhythmic pattern and cadence of your delivery including how you sit on the beat" is what a hover tooltip says, not what a label is. The label reaches the screen; keep it to one or two words plus the emoji. The expanded explanation lives in the coach's own caveat (the text that says what one take CAN show) or on a help screen that is ONE click away from the score.

3. **They are HONEST about what a single take shows.** The caveat says it: "Flow, timing, breath, clarity and delivery are what one take can show. Consistency, health and goal match come from your history, not a single clip — they're on your progress screen." A member who sees "Consistency — 4/10" without that sentence believes they are inconsistent after one take, which is false. `_HISTORY_CAVEAT` is that sentence, and it is the same for every instrument, because the rule is the same: a single clip is a snapshot, a week is a trend.

A take endpoint that adds a dimension without updating `instruments.py` ships silently — the frontend has no label for it, so it renders blank. A coach that drops a dimension does the opposite. Both are invisible failures because a score with no description is just a number, and a member staring at a missing score has nothing to report — they assume their take was not scored. `test_instrument_routes` guards this: every key in `INSTRUMENTS[key]["scores"]` + `STYLE_SCORE` is the exact set the coach is asked to produce, in the exact order, with no additions and no removals.

### This is also why the coach response stays structured

`_score_dict()` in `vocalcoach.py` returns a dictionary with one key per dimension. The response is NOT a free-form text description ("Your flow is good, your timing is tight, your breath control...") because a free-form response cannot be *scored* — nothing in it can be trended, compared, recommended on, or added to a history. A dimension must be:

- A **number** so it can trend
- A **key in the dictionary** so the frontend can find its label
- A **field in EVERY response**, always, never optional — a missing dimension reads as a zero or a failure

The prose explanation stays (Style Match includes it), but it rides ALONGSIDE the score, never instead of it. Both are necessary: the number moves, the text explains what moved.

---

## The overall score had no instruction for how it relates to the facets under it

Corey sent a verse in and got a 5/10 — "you've got the bones and the emotional honesty down, clean up the tongue stumbles on your fast lines" — for a song that human listeners on RepostExchange had just rated 9.7. Not a bad coach and not a lying one: the read was accurate, the fixes were real, and the prompt's own `THE SCALE` correctly anchors 5 as "solid, ordinary, nothing broken." The problem was one level up. `"score": <overall 1-10 integer, or null if unscorable>` asked the model for a number and never said how it should relate to the `"scores"` dictionary sitting right next to it in the same response. Nothing wrong was computed — nothing was computed at all. The model was left to invent its own combining rule, and the rule it reached for by default reads exactly like a technical instructor's: one facet that's rough sets a ceiling on the whole take, because that is how grading usually works when nobody says otherwise.

That is not how an actual audience hears a song. A listener does not average five sub-scores and does not get capped by the weakest one — they remember what landed, and one rough facet (diction blurring on the fast bars) does not erase a real hook or a performance that connects. `ScaleIsAnchoredTests` above already fixed this exact shape of bug once, for the bands themselves — an undefined "1-10" defaulted to a released-record reference and told every developing artist to quit. This is the same failure at the layer above the bands: an undefined "overall" defaulted to weakest-facet grading and told a member their best verse yet was ordinary.

`prompt_for()` now says explicitly, right where the bands end: the overall is not an average of the dimensions and never the weakest one, a carrying strength (the hook, the emotion, the energy) may outweigh one fixable rough facet the way a real listener would let it, and the weak facet belongs in `"fixes"`, not in the number. The floor is named too, on purpose — a take that is shaky **throughout** still scores low, because this is a calibration fix, the same kind `ScaleIsAnchoredTests` was: the number still has to move because the performance moved. It is not licence to inflate a take that has nothing carrying it, which is the same guard `test_it_did_not_become_a_licence_to_flatter` already holds one section up, and `OverallIsNotTheWeakestFacetTests` holds this one to the identical standard — a take shaky throughout is still told so.

RepostExchange's 9.7 is not the target to hit, and the fix does not chase it: that number comes from an exchange platform where reciprocal rating is the norm, which is exactly the kind of number the substance rule warns about — a score a member can get without the song being good. What the fix corrects is real and independent of that comparison: an AI coach that could not tell "ordinary" from "strong take, one habit to fix" was measuring the wrong thing regardless of what any other platform said about the same song.

---

## Two more calibration bugs, found the way the last one was: Corey scoring his own takes

Same complaint as the section above, sharpened: the trial door was costing signups on two separate axes, and the fix for neither is a floor.

**1. Medium was still landing low.** `ScaleIsAnchoredTests` had already moved the reference point off a released record — 5-6 was "solid, ordinary, nothing broken," and the docstring is correct that this fixed the undefined-anchor failure. But "5 is normal" is still a low number to see after a real attempt, and a visitor deciding whether to make an account reads a 5 as "below average" whatever the caveat beside it says — nobody's mental model of 1-10 puts the midpoint at "good." **The bottom of the scale did not move.** 1-2 and 3-4 are exactly what they were: a real attempt that is mostly getting away from someone still scores there, and there is still no floor under it. What moved is where ORDINARY lands — 5-6 became 5-7, and the anchor line now reads "6 is normal" instead of "5 is normal." A developing artist's solid, unremarkable take reads as a 6 or 7 now, not a 5, and a rough one is exactly as rough as it was.

**2. Nothing set the model's temperature.** Every scoring call ran at Gemini's default sampling temperature — tuned for creative variety, because that is what the API is FOR most of the time. A coaching score is the opposite kind of task: it is a judgement, and two calls against the same take should land close to the same number, or the coach reads as inconsistent rather than calibrated. `vocalcoach.COACH_TEMPERATURE` (0.3, env-overridable the same way `MAX_MB` is) pins it down. Low enough that the same performance gets the same read twice; not near-zero, which tends to make the prose repetitive rather than making the JUDGEMENT any more consistent — degenerate output is not the same thing as a stable one.

Both bugs shared one root: nothing in the original prompt or request body told the model HOW to be consistent, on the number or on the scale it lived on, so it filled the gap with its own defaults — a released-record reference for one, a creative-writing temperature for the other. `ScaleIsAnchoredTests` and the new `TheScoreIsAJudgementNotACreativeTaskTests` pin both so neither drifts back.

---

## The trial had no way back, so a stranger who scored once was gone

The trial asked for nothing — no account, no email — so it had nothing to
come back through, and the coach's real value is the CHANGE between two takes,
which needs a second visit by definition. `apps/economy/retake.py` is one
field under the score: the score and drill emailed now, a reminder to send
the same take again on day 3 and day 7, then nothing — and that schedule is
stated before the button.

- **The claim token is the proof.** Only a scored trial take can arm one,
  which ties the abuse ceiling to the trial's own caps; one inbox takes at
  most `PER_EMAIL_PER_DAY`.
- **No `EMAIL_HOST`, no field.** The console backend is not a send. `ready`
  is published and the screen renders nothing without it; the endpoint
  refuses rather than answering "sent".
- **Days count from the latest take** (`rearm_for`), joining stops it
  (`stop_for_member` — the emails pitch the no-account door), and a failed
  send never advances a stage. The stop link follows `ParcelUnsubscribeView`:
  GET asks, POST stops, plus RFC 8058 one-click headers.
- `send_retake_reminders` rides the hourly habit cron, which now gets the web
  service's SMTP variables. **Set `EMAIL_HOST` (and friends) on the web
  service or none of this is visible** — that is by design, not a bug.
- `RetakeReminder` is the one trial table holding PII, because the visitor
  typed it into a field that says what it is for. It is never joined to
  `FunnelEvent`; the funnel gets `try_email` and the returns arrive as
  `src=retake_d3` / `retake_d7`.

## BodieZ: what a body can do is a filter, and the muscle rating is progress

**Accessibility is stored per exercise and decided in one place.** Every
`BodieZExercise` carries `positions` (where it CAN be done: standing, seated,
lying, kneeling, floor), `needs_arms` and `needs_legs`. `bodiez.accessible()`
is the only rule, and `GET /bodiez/exercises/` returns **every** exercise with
an `accessible` flag for the caller — hidden rows are still served, because an
old session names lifts the member can no longer pick. A member's answers live
in `BodieZAccess` (`seated_or_lying_only`, `arms_ok`, `legs_ok`; three answers,
not one "disability" switch). Unusable legs implies seated/lying: a standing
exercise is a leg exercise whatever muscle it is filed under.

Untagged means **needs everything** (default `standing`, both limbs): a new
exercise nobody classified is hidden from a restricted member rather than
offered to somebody who cannot do it. `test_bodiez_access` fails if a library
row has no known position, or a muscle a seated member can reach has nothing
for them (Glutes had no exercise at all until migration 0177).

**The Thorough rating — a lift, a routine and a muscle, 1 to 10 (Corey's call).**
"Thorough" is the word for every rating here (see COREY_VOICE.txt, PART 8b).
It replaced a progress-only 10/6/3 that said whether a lift went up and nothing
about how completely it was trained. Read off FINISHED sessions in the last 28
days, arithmetic and not a model: **days trained** vs 8 (40%), **working sets a
week** vs a target (35%; 6 for a lift, the bodymap's 10 for a muscle) and, once
a lift has two sessions, **up/held/down against the member's own earlier best**
(25%, dropped and the rest re-weighted before then so a new lift is not marked
down for having no history). `thoroughness()` is the one formula.
- A **lift** is rated from its own sessions; a **muscle** from every session that
  touched it; a **routine** is the mean of its lifts' ratings with a lift never
  logged in the window counting as 1, so a routine half done reads as half done.
  `None`, never 0, when nothing in scope was logged in the window.
- **The substance rule, said out loud:** days and sets are effort and this number
  now includes them. That is a deliberate reversal of the earlier "never from how
  much was done". It is why the label says *thorough* (how completely it is
  trained) and never "good" or "strong", why the caveat is on the same card, and
  why the progress part stays: a muscle hit daily that goes nowhere cannot reach 10.
- Routines carry `coach_rating` / `coach_why` / `coach_exercises` on
  `GET bodiez/routines/`; muscles carry them on `bodymap/` with each lift's own
  `rating`.

Migration 0177 also wired seven clips that were uploaded to `ctkoth/mcz-media`
but pointed at by nothing. Their filenames contain spaces, so `demo_url` is
percent-encoded rather than the file renamed in a repo this one does not own.

## SubstanceZ: frequency is a declaration, and the member's own setting still wins

`apps/economy/substancez.py` owns the substance list, the frequency scale
(`rarely` < `sometimes` < `often` < `daily`) and the cleaner, and serves them at
`GET /api/economy/substancez/` — ProfileZ, the SubstanceZ app and VybeZ read that,
nobody retypes it. Each step carries a plain-language `hint` ("most weeks") so
"often" means one thing. A legacy `yes` (picked before frequency existed) is kept
as `yes` and never rounded into a frequency; unknown substance keys are dropped.

**Every reader goes through `visible_substances(p, viewer, audience)`**, which
applies the adult wall in BOTH directions and the member's VisibilitieZ setting
(`substances` is PRIVATE by default). An adversarial review of the first cut
found five places that skipped one or both, and each was reproduced:

- `card["use_frequency"]` and `use_freq` were added after `redact()` ran, so a
  private declaration's frequency was readable — all eleven keys in one call
  returned the whole row.
- The avoid filter (`substances=` + `substance_max=`) is a frequency oracle:
  stepping `substance_max` up one band at a time reads a declared frequency off
  who appears. It sits inside the adult wall now, a minor's row reads as empty,
  and a hidden declaration reads as undeclared (so being filtered out can never
  tell a searcher someone uses X).
- `_profile_full` added `substances`, `birthday` and `location` AFTER the card
  was redacted, so `GET /members/<username>/` served them to every signed-in
  member, minors included. It redacts the finished card now. This one predates
  frequency; frequency just made what leaked finer.
- The tile counts and the member list disagreed (5 over a list of 4) because
  counts ignored visibility. Counts read through the same helper now.

**Open to members by default (Corey's call).** `visibility.DEFAULTS["substances"]`
is `member`, so the SubstanceZ app and the avoid filter have people in them
without each member having to find a control. It is still adult-only in both
directions whatever the setting says, and a member can narrow it to private or an
audience at any time. **Moving a default is retroactive**: `Profile.visibility`
stores only deviations, so an unset row follows the default, including rows
written when the label said Private. Migration 0188 therefore pins every member
who had ALREADY declared substances and made no visibility choice to `private`
— an explicit override — so nobody's existing declaration opens without them
choosing it. Everyone who declares from now on gets the new default. It is
one-way on purpose: a reverse could not tell its pins from a member's own
choice, and un-pinning someone's private declaration cannot be undone.

**Corey then opened the pinned ones too — migration 0189, and only the provable
pins.** A pin (`["private"]`) is byte-identical to a member choosing Private after
the default moved, so "open everything that is private" would override real
choices. They differ in one place: 0188 wrote its pins with
`save(update_fields=["visibility"])`, which leaves `Profile.updated_at` alone,
while every normal write (the profile PATCH, the profile POST) saves it. So a
`["private"]` row whose `updated_at` is not later than the moment 0188 was applied
(read from `django_migrations`) has not been saved by anybody since the pin and is
provably one; 0189 opens those by removing the override (they follow the default)
and tells each member in-app. Anything saved since is ambiguous and stays private
— the error that cannot be taken back is overriding someone's own decision. It
uses `.update()` so the cutoff is not moved and a re-run finds nothing. With no
0188 timestamp it opens nothing. Pinned members who have since edited their
profile are therefore still private; opening *those* would need either their own
say-so or accepting that some explicit choices get overridden, and is not done.

**Choosing a field's default must REMOVE its stored override.** `clean_visibility`
drops a value equal to the default (the row records choices), and the PATCH merged
what survived — so a field once moved off its default could never come back: the
"Members" button answered 200 and changed nothing. With the default moved and
every earlier declarer pinned to private, that would have been a dead control for
exactly those members. `visibility.merge_visibility` is the writer now (default →
pop the override; junk → no change) and `accounts/views.py` uses it. This bug
predated SubstanceZ and applied to every field.

**Sober by choice is a tile, not a footnote.** `metricz` serves it as a real
option (`key: "sober"`) beside the eleven substances: counted, listed under
`uses=sober`, in `mine`. It is a claim, so it carries no frequency, never
satisfies a frequency filter, is not in the profile editor's substance list, and
follows the `sober` field's own visibility setting (member by default) rather
than `substances`'. A hidden sober member is not counted, as a hidden
substance is not.

Known drift, accepted: rows saved under the old two-step scale keep their
`sometimes`/`often` and now read under the defined scale (see the module docstring
for the cost and the one-line migration if it is ever judged wrong).

**Do not add a card key derived from a profile field without naming it in
`visibility._DERIVED`, and do not add keys to a card after `redact()` runs.** Both
are how the setting quietly does nothing.

### And a migration conflict took the deploy down once

Two sessions each added "the next" migration (two `0178`s). Each was fine alone;
together `migrate` refuses ("Conflicting migrations detected") and the deploy
fails after a green merge. `test_migration_graph` now fails on more than one leaf.
Run `makemigrations --check` after pulling main, before pushing — the fix is
`makemigrations --merge`.

## RoutineZ: where a routine came from never decides whether it can change

`BodieZRoutine.source` (`member` / `coach` / `session` / `trial`) is a LABEL
for the routine list, never a permission — every routine goes through the same
PATCH. A client may only claim `member` or `coach`; `session` is set by
`sessions/<id>/routine/` and `trial` by `create_trial_split_routines`.

- **A logged workout is editable after the fact.** `PUT sessions/<id>/sets/`
  replaces a FINISHED session's sets through `clean_set_rows`, the one
  validator `sessions/past/` also uses. Rows that come back with their `id` keep
  their measured rest; every rewritten weight is marked `converted_from_lb` so
  the pounds fix never converts a number typed in the current unit. Only a
  backfilled workout's date can move — a live one's time was measured.
- **A workout becomes a routine** (`routine_from_session`): one row per lift,
  sets = how many were done, target = the TOP set, never an average.
- **Routine titles are cut to 80** on both writers. SQLite ignored it; a
  whole-body Coach title ran past the column and would have 500'd on Postgres.
- Migration 0190 added 96 everyday lifts the library was missing against Jefit
  (barbell/dumbbell/cable upright row, Arnold press, chin-up, hip thrust…). No
  barbell RDL — 0178 made the one RDL a dumbbell lift. The listing counts moved
  with it; re-run `tools/count_adaptive_exercises.py` before a release.

## Sentence ConnectZ: three kinds that are claims about a person, and a brief that can hold one

The writer gained **resume, cover letter, poem and bio** so it can be a product on its
own (the frontend's `standalone/sentencez/`). Each kind now declares what a screen needs
to say about it — `voice`, `hint`, `style_label`, `invents_nothing` — and the screen
renders it, so a kind added here is usable without a client release.

- **Whose voice is declared, not assumed** (`voice_of`). Lyrics, captions and posts stay
  K-Oth's register; essays the academic one; **everything else is plain**. Putting a
  resume in anybody's house voice makes it not the member's, and the legal kinds were
  already plain for the same reason. The original kinds keep exactly the voice they had
  (`test_the_original_kinds_keep_the_voice_they_had`).
- **A document that claims a history may not invent one** (`NO_INVENTION`, on resume,
  cover letter and bio). A resume is a claim about a person, and a model filling gaps
  with plausible employers and dates produces something that looks finished and is false
  — the substance rule with a job application attached. Anything the member did not say
  becomes a visible `[BRACKETED]` blank, and `FILL_NOTE` on the finished piece says to
  fill them. A poem carries no such rule: nothing in it is a claim.
- **The brief has its own ladder** (`catalog.WRITER_BRIEF_CHARS`: Free 3,000, Premium
  6,000, StatZ unlimited). It was the tier's post limit, 400 characters on Free, and at
  400 a resume is not harder for a Free member, it is impossible — a tier says how
  MUCH, never whether. The brief is material the writer works FROM (a work history, the
  sources an essay must cite), not published text, which is why it is not
  `over_char_limit`'s. It only ever raises what the writer accepted, and what a run can
  cost is still capped by `DAILY_PROMPT_MAX_CENTS`. **A recommendation, Corey's to move:**
  the 3,000/6,000 are judgements, not measurements. StatZ stays unlimited, as ever.
- **The royalty is unchanged and still only fires on an explicit attach** (`UseIn` in
  Music ConnectZ). The standalone has no DistributeZ, CollabZ or BattleZ, so it neither
  asks for nor states one, except a line on lyrics saying the royalty applies if the
  member later takes the piece to the music platform.
- **`SentenceWork.kind` is `varchar(16)`**; `cover_letter` is 12. A longer kind name
  would be invisible on SQLite and a 500 on Postgres.
- **Nothing identifying is sent to Google**: the request body is the prompt (our
  instructions and the member's text) and a temperature. The privacy policy says exactly
  that, and says Google processes it under its own terms — it makes no claim about what
  Google does with it, because nothing here can check one.

## Supersets: the Coach chooses, the member always may

Two lifts done back to back, rest after the pair. **Linking two rows of a
routine by hand is free at every tier** — a superset is an order of work, and a
tier that could say whether somebody may do two exercises in a row would be the
ladder rule's first counter-example. What is gated is the Coach CHOOSING the
partner (`statz_trial.FEATURES["coach_pairing"]`, `POST /bodiez/pair/`), which is
StatZ's, or the free hour's. Same shape as the framed-page widget: a capability
on top of a thing everybody already has, which can switch off again without
taking anything the member made. A routine the Coach already paired stays paired.

`apps/economy/superset.py` offers two pairings and the member picks, because
they are different ideas: **compound + isolation** (one muscle: bench press then
fly) and **push + pull** (opposing muscles: bench press then row). Both are
offered rather than one chosen for them. Compound-then-isolation is the one that
builds a muscle; push-pull is the one that saves time without costing reps, and
which is better depends on whether the member is short of minutes or short of
volume.

Four things hold it:

- **Every fact is declared, never inferred.** `superset_table.TABLE` says, per
  library exercise BY NAME, compound or isolation and push or pull. By name
  because ids differ per database (the library is made by migrations). A lift
  not in it — a member's own custom exercise, cardio, a hold — is never paired,
  and a custom exercise NAMED like a library lift is still not classified by its
  name (`test_a_custom_exercise_named_like_a_library_lift…`). `test_superset`
  fails when a library exercise has no entry, so a lift added by a migration
  without being classified is a red test, not a Coach that quietly ignores it.
- **The partner is always something the member can do.** `bodiez.accessible` is
  the one rule and the equipment they said they own is respected. It adds at most
  one row per lonely lift and says which it added; the client marks it "added by
  the Coach" so a pairing can never silently grow a routine.
- **It is idempotent and leaves hand-made pairs alone.** Running it twice changes
  nothing the second time; a pair somebody made is not re-made, and a stale label
  is dropped rather than guessed at. Routine rows are raw JSON, so the pairing is
  a `group` label (A, B, C…) on two ADJACENT rows; `valid_groups` is the one
  validator and `src/supersets.js` mirrors it so the two cannot disagree about
  what a pair is.
- **A sample never changes the tier.** `has_statz` is the real tier; the free hour
  only widens what `feature_tier` answers while it runs.

**Rest alerts are client-only and gated by the same state.** Nothing about them
costs a resource, so there is no server meter; `statz_trial.state` is what the
screen reads. The sample ending locks the control and says so with a notification
if the member has already let the site notify them (it never asks for permission
itself — the rest-alerts control does, because that is when someone has a reason
to say yes). **A locked phone pauses a web page and nothing a page can do prevents
that.** Keeping the screen on keeps the rest clock running and the notification
covers switching to another app; the copy says exactly that rather than promising
a timer that survives a pocket.

## The portfolio: links ladder, and a ceiling that is said rather than applied

A member's `links` are their portfolio — the tracks, videos, pages and shops that say who
they are — and they are the one thing on a profile a visitor came for. They had a flat
**silent 50**: `clean_profile_field` cut the list there and answered 200, so somebody who
pasted 60 saw a clean save and ten of them gone. `catalog.TIER_LIMITS["profile_links"]`
is the ladder now (**Free 25, Premium 100, StatZ unlimited**). StatZ is unlimited rather than 12, because 12 would sit below Premium's 100. It is **a recommendation,
Corey's to move**.

- **Generous at the bottom on purpose.** The work is the reason anybody visits a profile,
  and a tier that rationed it would be rationing the thing the platform exists to show.
  It ladders because rows are not free — the list rides the full-profile payload and the
  public page (never the member CARD, which carries no links) — not because links are a
  luxury. A tier says how MUCH, never whether.
- **Said, not applied.** `ProfileView.post` judges the list BEFORE writing anything and
  refuses with the number (`links_limit`, `links_count`) and a sentence the screen shows
  unreworded — like the bio, so one over-long list cannot lose the rest of the edit.
- **Nobody loses a link when the number moves** (`links_over_cap`). The ceiling is the
  tier's or what the member already holds, whichever is MORE: somebody holding 50 on a tier
  that now says 25 keeps all 50, can reorder and remove them, and cannot add until they are
  under. A list no longer than the stored one can never be refused.
- **The cleaner's own bound is not a tier** (`LINKS_CEILING`, 1000): it only limits the work
  one request can ask of `clean_link`. What a member may HOLD is `links_over_cap`.
- **The owner is told the ceiling before adding anything**: `links_limit` (what they may
  hold now) and `links_tier_cap` (their tier's own number) ride their own profile payload and
  nobody else's. The ladder for every tier is already in `tiers` from `/limits/`, so a screen
  can say what the next tier holds without typing it.
- `POST /api/economy/profile/` is the only writer of a profile's links. **Nothing mounted in
  the frontend could call it** until `PortfolioLinks.jsx` — the feature had a reader on three
  screens (card, public profile, widget board) and no way to make a link.

## Plays on Music ConnectZ from the embedded SoundCloud player

`apps/economy/embedplays.py`, `EmbedPlay` (migration 0195, additive). A play is a
member who listened 30 s (`EMBED_PLAY_MIN_SECONDS`) through heartbeats clamped to
the wall clock (as `record_listen`), once per member per post per day; the author,
a second account in the same browser (`anon_id`), more than 5 counted plays on a
post from one address a day, and non-SoundCloud embed indexes do not count. Pays
nothing. Served as `mcz_plays` on a post, batched in one query and skipped when no
post in the batch frames SoundCloud. **No rebuild command**: the count is derived
from `counted` rows, not a stored counter, so it cannot drift. Labelled "on Music
ConnectZ" and never mixed with SoundCloud's own number. Never run against a real
SoundCloud widget (no access from CI).


## Credits buy outcomes, and the list is enforced (Corey's rule)

**Every credit spent buys something tangible, shareable, understandable, lucrative,
braggable or learnable.** `apps/economy/credit_outcomes.py` declares, per spending
module: the resource, what it buys in one sentence, which of the six outcomes it
delivers, where the thing can be USED (`lands_in`), and either a `free_way` or an
honest `no_free_way`. `test_credit_outcomes` walks the source, finds every module that
calls a spend primitive (`charge_ai_usage`, `_bill`, `spend_spinaz`,
`charge_skill_energy`, `_spend_energy_up_to`, or an energy decrement) and fails if one
is undeclared — its first run found `collab.py` spending Energy on starting a deal and
saying nothing — and fails when a declaration outlives the code. `GET
/api/economy/creditz/` publishes the list.

A spend also points at what it bought: `Transaction.ref` ("take:12", "sentence:4"),
set with `link_spend` AFTER the thing exists (nothing is charged for an empty answer,
so the ledger row is written first). `logz_outcomes.outcomes_for` resolves a page of
rows to the rating, the report and the file in two queries, filtered by owner so a
forged ref reads as nothing. Only the coach and Sentence ConnectZ link so far; the
other spenders are declared but their rows carry no `ref` yet.

**The file is not always kept, and the ledger says so.** A take recorded in the coach is
scored and not stored; the recording exists only when it came from a post or journal
entry, or the member posted it. Keeping every take would change what the privacy policy
promises and what storage costs — the owner's decision, not a default.

## Coach history is where the member's work becomes shareable

- `TakeScore.read` keeps the coach's read (verdict, strengths, fixes, practice, exact
  score, HookZ, FeelZ) — never the lyrics it transcribed. `overall` is the number the
  member was SHOWN; it used to be the plain mean of the dimensions, so the history
  disagreed with the score they had just been given.
- `takescorez.exports_for` is the one list of doors out of a past take: share, post,
  message, journal, drills, breath, the lyric writers, a battle — each with what it does
  and what it costs before it is pressed. `coaching()` is the board: wins, strengths,
  alerts and problem areas, worded by the server, each problem with its free way and,
  for a lyric dimension, the paid writer.
- **Lyric fixers** (`sentencez.FIXERS`): punchlines, hooks, rhymes, imagery, story beats,
  fresh angles — five suggestions per run, each with technique and why, ranked by what
  members rate highest only once a technique has `MIN_RATINGS_TO_RANK` ratings (else in
  the writer's order, and it says so). Every one is a saved `SentenceWork`, so the
  existing K-Oth royalty applies to the part a member keeps. HookZ and FeelZ count in
  the overall, strength-weighted; both are absent, never 0, when a take has none.
- **Shares are minted server-side from stored data** (`share_take`, `ShareWinView`) and
  never from a request; the card shows the number the member saw (`score_exact`), says
  who made it only if they DECLARED it (`ScoreShareHumanView`), and gives the reasons
  behind the score. `ScoreShare.views` counts opens of the public page.
- `breathz.py` is free breath training: patterns, minimums and the daily XP cap are the
  server's; sessions earn XP for turning up and never move a rating (a timer cannot
  measure a breath — the coach's Breath score is the measure, read back beside it).
- `whyz.py` says why a member is here with THEIR proof, and never a number it cannot back.

## Age groups, keeping takes, challenges and listener reasons

- **No adult-to-minor contact** (`models.may_contact`, symmetric): DMs, calls and member
  search stay within an age group. The LessonZ comments already stated this as "the ScoutZ
  rule" and nothing enforced it for DMs or search until now. Unknown ages count as adults
  (matching `is_minor`). **Collabs and battles across ages are still open** — the stated
  policy in `adult_only_reason` ("posting, collabs, BattleZ… stay open") — and that, plus
  any romantic or "dating" surface for under-18s, is the owner's call; the recommendation is
  that InfernoZ (listed as "projects & dating", not built) and VybeZ's dating filters are 18+.
- **Keep this take** (`takekeep.py`): opt-in per take (`keep=1`), stored as an ordinary
  Upload under the existing quota, never charged, and a take that does not fit is still
  scored with `kept_note` saying why. The privacy policy changed with it.
- **The weekly challenge** (`challengez.py`) is derived from the ISO week alone — one prompt
  per coach for everybody — and a shared card carries the week only when the take answered
  it. **Listener reasons** (`ItemRating.reason`) reach only the performer
  (`listener_reasons`), kept apart from `listeners_for`, which feeds the coach's prompt.

## A SpinaZ is worth one cent, and what a visit pays follows from that

Corey's valuation: **1 🍥 = 1¢.** Every minting constant reads as cash from that, which is
the only way "limit the earn so it doesn't inflate" has a number to check. A members-only
(restricted) post paid its author **300 🍥 per engaged member** — $3.00 for somebody staying
five seconds, and at `JOIN_REWARD_DAILY_CAP_PER_AUTHOR` (500) that is up to $1,500 a day
from one account. `RESTRICTED_JOIN_REWARD_SPINAZ` is **150** now (Corey's two options were
300 and 150; this is the recommendation, reversible in one line). **The
bigger exposure, since fixed:** `JOIN_MIN_ACTIVE_SECONDS` was 5 and the per-author cap 500,
so the worst case was $750 a day per author. They are 30 s and 40 now (see "A prompt costs ⚡
by tier"), which is $60.

## A past take writes its own promo post, and the brief is the server's

`takescorez.TakePromoView` (`/api/<key>/take/<id>/promo/`; GET = price, POST = run) mints the
take's public share link, then runs the SAME writer Sentence ConnectZ uses (`sentencez.write_piece`,
extracted from `SentenceView.post` so there is one run, one price, one "a failed run is not
charged") with a brief built by `promo_topic` from what the coach stored — score as shown,
verdict, two strengths, the link. Nothing in the request reaches the brief. The writer is told
to use only those facts and to say "human-made, AI-scored" only when the member declared it on
the share. The door (`promopost`, second after share) carries its price like every paid door;
standalone shells never offer it (no writer in their listing or data-safety answers).

## A coach result can be written up in Sentence ConnectZ, from the take's own facts

A fresh coach result carries `exports`, and its one door is **Write about it in Sentence ConnectZ**
(`takescorez.writer_door`). The writer opens with the take's facts already loaded, the member may
add an angle, and pressing Write is the only charge. It is the same writer, the same price and the
same "a failed run is not charged" as the promo post, so the two cannot disagree about what a take
costs to write up. The history row offers the same door after "Post it".

- **The facts are `take_facts`, and nothing else.** The score, the genre and style, the coach's
  verdict and two strengths, all read from the stored read. `promo_topic` builds its brief from the
  same function. `test_takescorez` pins the promo brief word for word, and the refactor was checked
  byte for byte against the original across twelve takes, because a reworded promo would have
  changed every post already written.
- **The request names a take and nothing about it.** `POST sentencez/` with `take_id` goes to
  `writer_from_take`, which reads the take by id and owner, refuses a take with no score (409) and
  any kind but `post` or `caption` (400). A `score`, `topic` or `genre` in the body is ignored, so a
  client cannot make a take read better than the coach scored it.
- **The angle is the member's own words, and the only words they add.** It is whitespace-collapsed,
  cut at `WRITER_ANGLE_MAX` (400, served as `take_angle_max`), stripped of its `<<<` and `>>>`
  delimiters, and passed as data. The rule that mentions an angle appears only when one was given:
  a rule asking for an angle nobody gave tells the writer to look for something that is not there.
- **No share link is made.** A promo post carries the public share page, which is free and made
  once. A writer run from a take makes none, because minting a public card as a side effect of
  writing a post would publish something the member did not ask for. The writer is told not to add
  a link.
- **Reference listens and radar reads never get the door.** A reference listen returns before
  `takescorez.record` runs, and a radar read records nothing, so neither has a `TakeScore` to point
  the writer at. `test_scorecard` pins the reference case.
- **The piece keeps its take.** It is saved with `inputs.promo_take`, the key a promo post uses, so
  LogZ opens onto the take and shows how its link is doing when one exists.
- **The facts ride in the door.** `carry.facts` is what the writer will be given, so the Sentence
  screen can show it before anything is pressed, the way the price is.

## ViewZ results, and the audit of everything StatZ is the difference for

`viewz.post_results` / `ViewPostResultsView` (`/views/post/<id>/`), `ViewMineView` (`/views/mine/`):
numbers for everybody (views, people, stayed %, came-back %, live now, what visitors did), by-day
history, and — only `has_statz` — each viewer as a track with one clip per visit (start, end,
seconds). `stayed` = visits of at least `MIN_VIEW_SECONDS`; `came back` = people with more than one
separate stretch; neither is video retention and none is blended into a score. Share-link opens are
`ScoreShare.views`; who opened is not recorded, so none is claimed. A promo post's LogZ row carries
`results` (opens, read at request time).

**`statz_trial.DRIVERS` is the audit**: every StatZ difference, `sampled` or not, with `why_not` for the
ones the free hour cannot honestly switch off (a saved voice, a cloned voice, a code sandbox, a
visibility setting other members see, tier limits). `test_statz_drivers` walks the source: a module that
calls `has_statz`/`feature_tier` and is not named fails, and the sampled rows must be exactly `FEATURES`.
The state also publishes `also_in_statz` and `warn_at_seconds` (600, 60) for the screen.

## Takes leave as files, and a take points at where its results are

`GET /api/<key>/take/<id>/download/?format=txt|json` and `/api/<key>/takes/export/?format=csv|json`
answer `{filename, content_type, text}` (the screen makes the file, because a plain link cannot
carry the login header). Own takes only; a take with no stored read says so rather than inventing
one; an unmeasured dimension is a blank cell, never 0; a CSV cell that starts like a formula
(`= + - @`) is made a literal because a verdict is model text. `progress(limit=)` lists ten by
default and `?takes=all` (capped at `ALL_TAKES_CAP`) lists the rest — the history used to stop at
ten with no sign of the others.

The doors out of a take, audited (`exports_for`): share, promo post, **Instagram caption** (same
server-built brief, kind `caption`), draft in PostZ, message, journal, drills, breath training, the
lyric fixers for weak dimensions, enter a battle (post-sourced takes), **see how its link is doing**
(ViewZ, once a link exists) and **download**. Not offered, on purpose: improving the member's own
WORDS in Sentence ConnectZ from a take — the coach never stores what it transcribed, so there is
nothing honest to send; the fixers write new lines for the weak dimension instead.

ViewZ post results also carry `sources` and `devices` (counts for everybody; "direct" is a visit with
no `?src=`) and **ActionZ** (`action_log`, StatZ): every rating, comment, like, share, members-only
join and message from the post, newest first, with `via_page` (did they also open the post's page).
Link opens still have no per-source split — `ScoreShare.views` is one counter, and recording a
source per open would be a new table.

## The StatZ sample: a first hour, then fifteen minutes every 24 hours

The one-time hour was the whole of what a member could learn about StatZ, and it could burn before
there was anything to look at (ViewZ is worth checking again after a post is promoted). The FIRST
sample ever is `FIRST_TRIAL_MINUTES` (60); every later one is `TRIAL_MINUTES` (15), once every
`TRIAL_COOLDOWN_HOURS` (24) measured from the last window's START (the clock is UTC, and a calendar day
would hand a New York member a fresh window at 7pm). No schema change: the one `StatzTrial` row is
re-armed with a conditional update so two presses at once cannot open two windows. A press while a
window runs returns that window (200, not a second one). `state()` publishes `minutes`,
`last_minutes`, `first`, `next_at` and `seconds_until_next`. Nothing the sample unlocks changes: it
only widens `has_statz`/`feature_tier` while a window runs, and the `DRIVERS` audit's reasons for what
it does not cover still hold. **A recommendation, Corey's to move:** hour-then-15 rather than either
alone; the cooldown is one constant.

`ViewMineView` also carries ActionZ across all of a member's posts (`action_counts` for everybody,
`action_log` for StatZ — fetched once for the whole list, tested to cost the same queries for one post
or many) and `sources`/`devices` over every post.

## Dating is 18+, collabs are open at any age (Corey's calls)

`MembersView` refuses a minor when the request names the VybeZ surface (`?vybez=1`) — 403 with
`VYBEZ_MINOR_REASON`. The gate is on the SURFACE, not the search, because that endpoint is also how
CollabZ, BattleZ, VenueZ and MessageZ pick people. Orientation (`attracted_to`, `asexual`) was already
adult-only both ways. Collabs and battles across ages were an open question and are now decided: open
(`test_a_minor_and_an_adult_can_make_a_collab_together`). What is NOT opened: a direct message or call
between an adult and a minor (`may_contact`) — the recommendation was and is that a collab does not need
one. A close-in-age exception ("teens may date adults within 5 years") was considered and rejected: it is
a rule about when an act is a crime, not a safety rule for introducing strangers, and ages here are
self-entered. Teens may still see each other as friends and collaborators; a ±2-year band for minors
(so a 13 and a 17 cannot reach each other) was recommended and is **not built**. InfernoZ's dating half,
when it exists, refuses minors the same way.

## Cross-age messages inside a collab: consent is the acceptance, not the naming

Corey: adults and minors may message each other inside a collab, and call when the adult is on
StatZ. `models.may_message` / `may_call` are `may_contact` plus `collab_link(a, b)`: a shared deal
that is not released/refunded/cancelled and that **both have accepted**.

- **Being named on a deal is not consent.** `CollabDealsView.post` lets the starter name any member,
  so "both are on a collab" would let an adult open a channel to a minor by creating a deal. The
  starter has accepted by starting (`accepted_at` stamped on their entry); everyone else presses
  accept (`POST /collab/<id>/accept/ {accept}`), and may withdraw at any time. The participant list
  is rebuilt from a whitelist on create, so a request cannot carry someone else's `accepted_at`
  (`test_a_starter_cannot_forge_somebody_elses_acceptance`). The accept view locks the row: fund,
  deliver and release rewrite the same JSON column and a stale save would un-fund a stake.
- **Blocks still win**, checked before the age rule. The channel closes with the work.
- **Calls need BOTH members on paid StatZ** (tier statz/debug — the free hour does not count,
  anybody can start it), on top of the accepted collab. Corey's call; first read as "the adult on
  StatZ", corrected to both. Reversible in `may_call`. A lapse closes the call door again.
- Everything else stays age-grouped: member search, direct messages with no shared collab, calls.
  VybeZ (finding a date) is 18+ regardless.

## 18+ ID checks end in a stated success or failure

`IdentityCheck` is one row per Stripe Identity session: status (`verified`, `failed`, `under_18`,
`unreadable`, `canceled`, or open) and the reason (Stripe's code, worded by `identity.REASONS`).
The old flow set a boolean on a pass and did NOTHING on any other ending, so a member who scanned
three times could not tell whether it worked — a failed scan, a genuine ID that proved under 18 and a
DOB that could not be read back were all silent.

- `GET /identity/` serves `last` as `{result: success|failure|pending, detail, reason}`, plus
  `attempts_left_today` and `can_start`. Success is never worded as pending, failure always names why.
- **After success a new scan is refused** (`already: true`, no Stripe session created — a check is
  paid for). After `MAX_FAILED_PER_DAY` (3) non-passes in 24h it is refused with the last reason.
  An open session is reused for 30 minutes rather than duplicated.
- **The webhook is not the only route**: GET and POST first retrieve any open session from Stripe
  (`refresh`), so a deploy without the identity events subscribed still reports. If members say the
  badge never appears, check the endpoint is subscribed to `identity.verification_session.*`.
- A final result is never overwritten by a late event, and a session only applies to the row's own
  member (`metadata.user_id` must match the row).

## Hashtags in the writer: asked for, ordered, and held to

`sentencez.clean_hashtags` reads the member's number (None = did not say, 0..`HASHTAG_MAX` 30; junk is
"did not say", never a refusal) for the `post` and `caption` kinds, on the screen's POST and on a take's
promo POST. The prompt asks for exactly N, together on the last line, most to least relevant, and no
filler tags. **The model is not trusted to count:** `fit_hashtags` trims the TRAILING all-hashtag block to
the first N (the most relevant, by the prompt's own ordering); a tag inside a sentence is part of the
sentence and stays. Fewer than asked is reported as `hashtags: {asked, got}`, never padded. The caption
kind's built-in "5-10 hashtags" yields to the number so the prompt never holds two instructions.

## Ratings move royalties by (median − 5) × 10%, and the AI coach can count — if the member says so

`royaltyfactor.py`. Corey's formula: royalties change by the median rating minus 5, times 10% — each
point above 5 adds 10%, each below takes 10% off. **5 pays the base rate, 10 pays 150%, 1 pays 60%**
(`PIVOT`, `STEP`; written as ".10%" in the instruction and read as 10% per point, because 0.10% would
move a payout by half a percent at most and could not make "bad ratings get less" true — reversible in
one constant). Never zero, and neutral until `MIN_RATERS` (5) people OUTSIDE the credits have rated: an
unrated track is not a badly-rated one.

1. **The track:** the median of outside ratings scales what the post earns per play
   (`accrue_playlist_royalties_for_date`). Said before the payout: `GET /royalty/ratings/` serves the rule
   and each post's factor and why; RoyaltieZ shows it.
2. **The skills:** each credited person's share is scaled by the same formula applied to their rating in
   the skill they brought (`skill_haircut`, from `skills_for_post`; the name predates the formula — it is a
   bonus above 5), averaged over those skills so bringing five does not multiply one bad one five times.
   **Never twice:** a post from a deal whose pot was already re-cut by contribution rating
   (`basis == "rating"`) has had each person's rating applied once already. Nothing is redistributed — a
   factor below 1 is money not paid, not money moved to someone else.

**This formula pays a bonus, so rating is now worth gaming.** The guards are the design: only outside
raters count, the median (one rater cannot move it), five of them before it moves anything, and a rating
needs the listen the rating endpoint already requires. Worst case is +50% on a track whose five-plus
outside raters all gave it a 10 — which is exactly the ring a rating-for-rating exchange would build, so
watch `rating_adjusted_posts` in the accrual summary. An earlier draft had no bonus above 7 for that reason;
Corey's formula has one and this is the cost of it.

**The AI coach as a skill voice is OPT-IN** (`Profile.coach_counts_for_skillz`, off by default,
`POST /skillz-coach/ {enabled}`). On, the median of the member's last `COACH_WINDOW` (10) takes for the
matching instrument (`COACH_SKILLS` maps persona-skill names to coaches — one list, extend it there)
joins their listener ratings as `COACH_VOTES` (2) votes, only once there are `MIN_COACH_TAKES` (3) takes
behind it so one lucky take cannot carry it. **It cuts both ways and the note says so before the toggle
is pressed** — a weak run lowers the rating as surely as a strong one raises it. Listener ratings stay
the majority. `ratez.skills_of` shows `coach` detail on a blended rating so a number is never
unexplained. `skill_rating_median` itself is untouched (it is called per card; the blend costs a
profile read, so it lives in the royalty and own-skills paths only).

Known gap, Corey's to decide: a post with credited contributors and **no** deal is split in equal
shares, then each share takes its skill haircut — so a weak skill earns less but the money is not moved
to the stronger one.

## Lilith's call-to-action routines: Lilith ticks them, the member cannot

**A routine or task can name a VERIFIED action** (`action` + `goal`; `lilith_actions.py`). Lilith keeps
it herself, from rows the platform already writes when the thing really happens — a `TakeScore`, a
`Post`, a `Message`, an `ItemRating`, a `BodieZSession`, a freestyle `Post`, a `BattleEntry` — and the
member has no button for it (`409` from the old tick endpoints, with "2 of 3 so far"). A typed tick is
unverified; a row is a performance that happened. That is what makes the streak the "you cannot backdate
a habit" claim made literal: only rows created AFTER the routine existed count (`sweep_routine`).

- **The audit** is the catalogue: ~40 actions (every coach's scored takes, drills, practice sessions,
  breathing, posts, freestyle posts, journal entries, Sentence ConnectZ pieces, instrumentals, videos,
  mixes, releases, playlists, uploads, messages, ratings, comments, shares, score cards, follows, invites,
  collabs, battles, freestyle/cypher battles, lesson bookings and offers, workouts). `test_lilith_cta`
  reads every one against a fresh user, so a renamed field is a red test, not a routine that never ticks.
  NOT verifiable, on purpose: profile edits (`updated_at` moves for reasons that aren't the member's work),
  listening/reading (a tab left open), and anything like "was kind" — those stay ordinary self tasks.
- **Cadence.** `LilithRoutine.cadence` = daily | weekly | monthly; a streak counts PERIODS (days, ISO weeks
  Mon–Sun, calendar months) and keeping twice in one period is one keep. Rungs per cadence pay the same
  20 / 50 / 150 🍥 (+⚡): daily 7/30/100, weekly 4/12/26, monthly 3/6/12 — fewer ticks to farm and longer
  real time to earn, which is the point.
- **Catch-up.** The sweep walks the periods since the last keep, so a board not opened for a week does
  not break a run the member actually kept. It runs on the board read (a write on a read: there is no
  cron, and it is idempotent).
- **A milestone is once for life per starter/title, not per row.** `keep_routine` checks a stable ledger ref
  (`ms:<template-or-title-hash>:<cadence>:<rung>`) — before this, deleting and re-making a routine re-earned
  the rung. Custom routines are keyed by a hash of the title, so renaming is the only way round it (known,
  small: 20 🍥 per 7 real days per routine, capped by the tier's routine ceiling).
- **Starters** (`lilith_starters.py`) are names + descriptions + the control they open + the cadence, served
  in the board and added by `POST /lilith/starters/ {kind, key}`: the content is the SERVER'S, a request
  cannot set `action` or `app_key` (a task's `source=platform` decides what it pays). Only
  `INSTRUMENT_AWARE` starters take the coach the member names. One "record a take" task and one daily
  routine are GENERATED per coach (`take_<app>`, `daily_<app>`), so a rapper's streak is RapZ takes and a
  SingZ take cannot keep it. Rap pack: Off the Top (freestyle post, weekly), Sixteen on Paper (Sentence
  ConnectZ, weekly), Cypher Night (freestyle/cypher battle, monthly).
- **Suggestions** (`lilith_suggest.py`) rank from three honest signals and say WHY in a sentence: the
  persona (what they declared), the instrument (their scored takes, else their declared skills through the
  role table), and the records (a habit waiting to be a streak at 3+ in 14 days; a gap — takes but no
  posts, posts but no ratings, ratings but no messages). It only suggests; nothing is added until tapped.
  Counts are cached 10 minutes per member.

## Roles next to a persona: what a member's skills say they ARE

`personaz.artist_roles` / `role_pairs`: an Independent Artist is shown as "Independent Artist · 🎤 Rapper,
🎶 Singer, 🎸 Guitarist"; a Designer as "· 🖌️ Illustrator, 🎯 UI/UX Designer"; the same for videographers,
producers, mix engineers, ghost writers, developers, actors, dancers, mimes, directors, managers and A&R
scouts. DECLARED skills only (never inferred from takes or ratings), derived on READ by `personas_of` and
dropped by `clean_persona` on any write, so a stale copy cannot be stored. A stint is stored under its key or
its label, so a key matches as a whole run of words and the LONGEST key wins ("bass_guitar" is a Bassist
although "bass", the voice, is inside it; "trapeze" is not a Rapper). `ROLE_COACH` maps a role to its AI
coach, which Lilith reads to point a rapper at RapZ. Rated skills are deliberately not used: reading them
would put a query on every member card, and `personas_of` costs none.

## LookZMaxZ: sectors for adults, server arithmetic, and a shop no model can write into

`apps/economy/lookmaxz.py` + `lookmaxz_view.py` (`/api/economy/lookmaxz/`, `.../shop/`, `.../markets/`) extend
AttractivenessZ and inherit all of its lines: **18+ verified (Stripe Identity), self-attested photo, presentation never
identity, nothing stored.** The adult wall covers the free parts too (shop, body, markets) — the framing is the risk, not
the price.

- **Sectors:** face (hair, facial hair, brows — what a barber can change, never face shape), skin, teeth (never alignment),
  styling, and **body, which is read from BodieZ progress and never from a photo.** A body shape is the clearest trait no
  one can change by Tuesday; scoring one from a picture is how a looks app becomes an eating-disorder app.
- **The model scores factors; the server does the arithmetic.** Sector = mean of scored factors, overall = mean of the
  asked-for photo sectors, photo quality shown apart. A factor the photo does not show is None, never guessed. Undeclared
  sectors/factors from the model are dropped (`clean_reply`).
- **`FACTORS` is what/why/how per factor, one place.** The prompt is built from `what`, the screen shows all three before a
  photo, and `test_lookmaxz` fails if a declared factor has no entry or an entry has no factor.
- **Nothing a model wrote reaches a link.** `PRODUCTS` is the server's catalogue, chosen by which factor scored under
  `WORK_BELOW`; categories not brands; every sector states when to see a professional. No affiliate tag, said on screen.
- **The tier buys WHERE you shop, never whether.** Everybody: Amazon, eBay, Walmart, in that order. StatZ (real tier, not
  the sample — `statz_trial.DRIVERS` `shop_markets`, `sampled: False`) saves their own list in `LookmaxPrefs`, the only
  thing stored. Templates: https, exactly one `{q}`, public host (no IP literal, localhost, credentials), capped at 8,
  repaired on read, query percent-encoded. A lapse keeps the saved list and serves the defaults.
- **Billing:** one price per reading, billed only after a readable result; unreadable or nothing-scorable is free.
- **Found on the way:** `vocalcoach.gemini_mime` is the audio/video list and has never held an image, so AttractivenessZ
  answered "can't read image/jpeg" to every real photo — its tests mock the rating, which is why nothing noticed.
  `attractivenessz.gemini_image_mime` is the fix; both modules use it. Like the coach and TTS transports, **the photo path
  has never run against Google** (CI has no key).

## Lilith: moving, Trash and recommendations

`POST /lilith/move/` moves a task between buckets or into/out of daily/weekly/monthly routines, or to Trash and back.
Finished tasks are immovable and a moved entry never mints (task XP once per task, milestone rungs once per starter via the
stable `ms:` ref); a routine changing cadence restarts its run and the response says so. Trash is `trashed_at`, excluded from
ceilings, sweeps and ticks, and purged after 30 days on a board read. Recommendations come from `lilith_suggest.signals`
(profile completeness, personas, ever-posted/shared/collabbed, collabs waiting, last take) — computed from the member's own
state at request time, cached ten minutes, each with a `because` so none is unexplained.

## Inclusive principles, exclusive standards — set by the member (Corey's principle)

Freedom of choice, discourage bureaucracy: the platform is inclusive, the bar is the member's. Every metric that can
be a range already is (`gates.py`: rating, price, attractiveness, age, km) and the member search, gated deals,
battles, lessons, venues and message reach all evaluate them from one spec. **A range is exclusive, and a member's
own switch beats it**: `Membership.attractiveness_public` was honoured by the rating endpoint only, so the community
attractiveness number still rode every search card and could be read off by stepping a range one band at a time.
`models.attractiveness_shown_medians` is the one reader the gate, the card and the rating response use now, and a
hidden score is "no value" — which an active range treats as out. Do not put an approval queue in front of something
a member can set for themselves. The AI LookZMaxZ readings are NOT a filterable metric and never will be: nothing
about them is stored (so there is nothing to filter), and a self-attested photo is not proof enough to rank people on.

## Posting a take, and what a low FeelZ is told to do

`takescorez.TakePostView` (`/api/<key>/take/<id>/post/`) makes a PostZ post from one of the member's own takes through
`postz.create_post` — one creation path, so the daily submission cap, sanitising and zodiac hooks are the composer's.
The score and read come from the stored take and the share token (never from a body); the recording is the kept upload by
its stable address. **Playable by link means kept**: an unkept take posts without media and `GET` says so first. The
member ticks score / feedback / recording separately; score + feedback together carry the coach's read card, either alone
goes as plain text because the card cannot show half of itself. Note `VISIBILITIES` is `("", "members", "private")` —
public is the EMPTY string, and "public" is refused.

**HookZ and FeelZ on the row** (`extras_of`): labelled, with the reason, the emotion, and `counted` — whether each was
inside the overall the member was shown (stored on the read as `hook_counted` / `feelz_counted`; older takes carry
neither and say nothing). Both are strength-weighted into the overall like any dimension, never a 0 when unjudged.
**`feelz_tips`** exist only for a FeelZ under `FEELZ_TIPS_BELOW` (7) whatever the model sent — a 9 with a to-do list is a score
contradicting itself — each `{kind, label, what, why, how}` with kinds server-owned (`FEELZ_TIP_KINDS`; an invented kind
becomes delivery). **`mix_tips`** are separate and not score-gated: a vocal can be buried on a take whose overall is fine.
They are `{helps: clarity|feelz|both, what, why, how}`, about the mix and never the performance, and the prompt says to
return none when the vocal sits well. Mic/room tips say what kind of change, never a brand.

## A shared rating carries every metric, and a history share is as full as a live one

An audit of what the coach produces against what a share carried found the history thinner than the live result: a take's stored
read kept the verdict, strengths, fixes and a few numbers, but not where the member is (`now`), what they aim at (`goal`), the style
read, the song score and its reason, the next drill, or HookZ / FeelZ with their reasons — so a card or post made from the history
said less than the screen the member had just seen. `read_of` keeps them now, `share_payload` passes them with `extras` (HookZ /
FeelZ rows, cleaned once by `extras_of`) and `mix_tips`, and `scoreshare.clean_extras` / `clean_mix` re-clean on the way OUT to a
stranger's page (whitelisted keys, caps) because a stored row is read for years. `coachshare._KEEP` / `read_view` carry the same to a
post's read card, and `render_card` draws "HookZ 8 · FeelZ 4 · longing" — numbers and emotion only; the tips stay on the page.
**An older share link is filled in, never replaced** (`share_take`): only keys it lacks are added, so a declaration (`human`), a recap or
a challenge already on it survives. Cards are cached a day, so a refilled one reaches the picture on the next day's fetch.
**Not shared, on purpose:** the take's file (only a post can carry a kept recording), the transcribed lyrics (never stored), and the
member's listener reasons (the performer's alone).

## Inspiration: your take against a song you want to sound like

`matchref.py`, `POST /api/<key>/match/` on every coach (named Inspiration, first for RapZ). Two files: the take and a
reference; the reference is never kept (no Upload row, Files API copy deleted) and nothing is saved as the member's — no
TakeScore, share, XP or rating, because a gap to someone's record is not a measurement of the member. `closeness` is how
near the SOUND is, never good/bad. EQ regions are server-owned (`EQ_REGIONS`) and said to be heard, not measured. Lyrics
come back as a DIRECTION for Sentence ConnectZ, never the reference's words (prompt forbids quoting). One standard AI
price, stated on GET before the button; a failed run is not charged. Never run against Google (CI has no key).

## Interests, brands and strengths: intuition is allowed, as a suggestion with its reason

Corey asked for VoiceZ to pick up the brands and interests a member mentions in
speech, and for the app to be intuitive about what they imply — a designer who
draws is probably dexterous, a designer who does song covers is probably creative
and observant. The obvious version breaks the substance rule in its first line:
a trait derived from a hobby is "a number derived from activity and presented as a
fact about a person", which `personaz` and PersonalitieZ both refuse by name. So
the intuition is kept and the claim is not:

- **`interestz_table.RULES` IS the intuition.** Every suggestion is one row — who,
  which interests, which trait, and the reason in a sentence. It is read before the
  member decides and can be argued with and changed by a person. No model guesses a
  trait from a pile of interests; that would be a conclusion with no reason behind it.
- **A strength is a suggestion until the member says "that's me".** Then it is theirs
  (`declared_strengths` on the persona, a closed list), shown as declared, and
  **nothing reads it as a measurement** — no rating, skill level, median, price or
  search rank. `test_interestz` fails if a second module reads `declared_*`.
- **The scan is a closed list.** Words are matched against `INTERESTS` and `BRANDS`,
  so sensitive territory (health, faith, politics, orientation) cannot be picked out
  of a transcript: the list can only find what is on it.
- **Speech arrives as text.** The keyboard's voice-clip door (`keyz/transcribe/`,
  already metered and priced before the mic) turns a clip into words; `interestz/scan/`
  reads those words and writes nothing. The transcript is not stored — only what the
  member picks. That adds no audio path and nothing new to disclose about speech.
- **A brand is a thing a member likes.** It unlocks nothing, is shared with nobody and
  is not an ad-targeting profile. If that ever changes, the privacy policy changes first.

CharacterZ has hobbies too (`Character.hobbies`, migration 0223, a JSON list). They are
short tags bounded like a persona's interests (`characterz.clean_hobbies`, 20 of 40
characters, repeats folded), declared by the member, and `prompt_block` hands them to the
dialogue writer as flavour inside the same defanged data block as the rest of the
character — a hobby cannot close the block. A character gets the interests picker only:
no brands and no strengths, which are claims about a real member's own work. The persona
picker lives in a persona's bio and interests editor.

## A finished session says what changed since the last one

`session_summary` carries `vs_last` (`bodiez._vs_last`): the same totals for the member's previous
finished session, the signed change in volume (with a percent), sets, reps and — only when BOTH lengths
were measured — duration, and per exercise `top_delta_kg` / `volume_delta_kg` on its row of `exercises`.
Arithmetic over logged sets and nothing else.

- **Like with like.** A routine is compared with the last run of the SAME routine (`basis: "routine"`);
  a routine with no earlier run, or an ad-hoc session, with the last session that had anything logged
  (`basis: "last"`). Push day against a leg day would be noise, and the screen says which it did.
- **None, never a made-up number.** No earlier session → `vs_last` is None ("starting mark"). Last
  time's volume 0 (all bodyweight) → no percent. A lift done last time and skipped now is named in
  `not_repeated`; one new this time has no `vs_last` row. A workout typed in afterwards has no
  duration to compare.
- **A drop is not "worse".** Lighter can be a deload; the screen shows direction and does not colour it
  as a failure. Only a RECORD (heaviest, most reps at a weight, biggest session) gets the trophy, and
  those are unchanged — they compare with every earlier session, not only the last.

## Inspiration: either side can already be on the platform

`matchref.MatchReferenceView` takes, per side, a file OR an id: the take as `take_post_id` /
`take_upload_id` / `take_journal_id`, the reference as `reference_post_id` / `reference_upload_id`. They
go through the coach's own `_take_from_post` / `_take_from_upload` / `_take_from_journal` (via `_Fields`,
which presents the prefixed fields as the plain ones), so view rights (`can_view_post`), own-uploads-only,
size-from-the-row and the "recording is gone" 410 are the coach's rules and not a second copy of them.

- **The reference can be ANY post the member may view** — that is the "famous example". It is read for
  the comparison and never kept (no `Upload` row, Files API copy deleted), nothing is written on the
  post (`_save_to_post` is not called) and its author is not notified. The response names the post and
  its author in `sources`; nothing else about it is sent.
- **A post on either side costs `coach_post_energy` ⚡, once.** Same figure as coaching a post, served
  on GET (`post_energy_cost`, `post_note`) so the screen states it before the button, checked BEFORE the
  model runs (402 with the shortfall), spent only after a usable result. Files, FileZ uploads and
  journal entries cost no ⚡. **A recommendation, Corey's to move:** without it Inspiration would be a
  ⚡-free way to put other people's posts in front of a model, which the post-coach deliberately is not.
  Every AI run still takes its own ⚡ (`_take_ai_energy`, see "A prompt costs ⚡ by tier") on top.
- A journal entry is take-only: a diary page is not "another artist's finished record". The same post
  on both sides is a 400.
- **Never run against Google** (CI has no key), like the rest of the coach's transport.

### Inspiration links: YouTube can be heard, Spotify and SoundCloud cannot

Either side may be `take_url` / `reference_url`. Only a **YouTube** link works: Gemini watches a public video
from its address (`file_data.file_uri` + `video_metadata`), so nothing is downloaded or stored here, and
`classify_link` rebuilds the address from the 11-character id alone (reusing `widgetz._player_for`, so
lookalike hosts and appended junk never reach the model). The coach reads `LINK_WINDOW_SECONDS` (4 min) from
the link's `?t=` / `?start=` (default 0) — a whole album upload must not be the price of one comparison —
and is told it is hearing a section.

**Spotify and SoundCloud are refused up front, with the reason, and nothing runs.** They serve a player and never
the audio, so there is nothing to hear; having the model "review" a song from its title would be invented detail,
which is the substance rule's failure case. `GET` publishes `link_sources` (the sentence per provider) and
`link_note` so the screen says it as the member pastes, not after the press. A link costs no ⚡ (only a post does).
A video Gemini cannot open (private, age-restricted, removed) answers 502 `link_unreachable`, uncharged.

**Never run against Google** — the YouTube-URL input is Gemini's preview feature and CI has no key, so the request
shape is pinned by tests and unverified live. Check it once with a real key before relying on it.

## SessionZ: every past session, editable, with the ones that need a look said plainly

`GET /api/economy/bodiez/sessions/log/` (`BodieZSessionLogView`) is every FINISHED session, newest first, paged
(`limit` ≤ 100, `offset`), searchable (`q`: a routine's title or a lift's name), bounded by `since` / `until`
(YYYY-MM-DD), fetchable singly (`id`), with lifetime `totals`. The plain `sessions/` list stays the newest 50 with
the open one mixed in, because Today needs exactly that; SessionZ is where somebody goes to find a log from last
spring, so this one has no ceiling. Each row is the editable session (sets with ids, so an edit keeps measured rest)
plus its own `volume_kg` / `reps` / `duration_seconds` and `check`. Yours only, by the query; the cost is constant in
the number of sessions (a test pins it).

- **`check` is facts about the row, worded for the member, never a correction.** Nothing logged → "add what you did,
  or delete it". A LIVE session that ran ≥ `LEFT_OPEN_HOURS` (4) → "probably left open, so the length may not be the
  workout's; the sets are what count". A workout typed in afterwards has no measured length, so it is never flagged for
  one. `check=1` narrows the list to these. The fix stays the member's.
- Editing and deleting use the endpoints that already existed (`sessions/<id>/sets/` PUT, `sessions/<id>/` PATCH and
  DELETE); this only lists. An edit recounts records, BodyMap and goals, as before.

## The Plan rating: a coach-made routine is built to its checks — it is NOT stamped a 10

Corey asked that a routine the coach makes or edits get a 10, and that an edit show how the score changes and why.
Taken literally that is the substance rule's exact failure: the routine rating that exists, **Thorough**
(`bodiez.thoroughness`), is read off sessions the member actually trained and is None until there are some, and a flat 10
stamped on a plan nobody has trained is a number that measures nothing — *could a member get a good one without getting
good?* So the two asks are met with a DIFFERENT number about a different thing (`routine_plan.py`): the **Plan** rating,
the routine AS WRITTEN against rules that are written down, each shown passed or failed with the lift that decided it.

- **Five checks, score = 10 × passed ÷ judged (one decimal):** `reps` and `sets` inside the goal's range (`GOALS`, each with its
  citation; sets within ±1), `order` (compound before isolation, from `superset_table`'s declared mechanic — the app's own
  rule, said to be uncited), `access` (the server's own `accessible` flag) and `repeats`. A check that cannot be judged (no goal,
  nothing to compare) is LEFT OUT, never passed; an empty routine has no score, not a 10 and not a 0.
- **The Planner builds to the checks, so its routines read 10.** `source: "coach"` on create runs `polish` (big lifts first;
  reps and sets to the NEAREST edge of the goal's range — the smallest change that passes, never a number of the Planner's
  choosing) and returns what it changed in `polished`. A routine made by hand is scored as written and never rearranged.
  That a coach-made routine usually reads 10 is a statement of what it was built to, not of how good it is for anyone — said
  in the caveat served with it (`PLAN_CAVEAT`), which also says Thorough is the other number and where it comes from.
- **An edit says how the score moved and why.** `PATCH` returns `plan_change` ({before, after, change, checks[{label, was, now, why}]},
  `why` naming the lift); `POST routines/plan/` is the same arithmetic read-only, so Fit to equipment and "Let the Planner fix this"
  show "Plan 7.5 → 10, because Bench Press: 3 → 8 reps…" BEFORE anything is saved, and `polish: true` returns the Planner's list.
- **Only what the Planner can fix, it fixes** (order, reps, sets). `access` and `repeats` are the member's to resolve: reported
  as "still yours to fix", never silently deleted or swapped. Weights and every other field are untouched.
- **Found on the way:** the board (`routines/` cards are drawn from `bodiez/board/`) never carried `coach_rating`, so the Thorough
  line on a routine card read "not rated yet" for everybody. Both ratings ride the board now, in a constant number of queries.
- Never feeds a skill level, leaderboard, price or anything else — it only labels a routine.

`session_summary` carries `routine_id` (None for a custom session, and None once the routine is deleted) so the ended-session card can
offer "Improve this routine" and LAND on that routine; a routine that no longer exists offers nothing rather than a dead door.

## Supersets while logging, the end-of-session report, and pairing when creating or improving

- **A session's supersets are PAIRS of lift ids** (`BodieZSession.superset_pairs`, migration 0230), ANY two lifts, because a logged workout has no
  adjacent rows the way a routine does. `clean_pairs` is the rule (two distinct lifts, each in at most one pair, every id a lift this member may
  use — refused with the reason, never half-kept); `prune_pairs` is the one place a pair is dropped on purpose: a live session may pair a lift it
  has not logged yet, finishing ends that pair, and taking a lift out of a finished workout takes its superset with it.
- **Saving a session as a routine keeps them** (`pair_session_rows`): the second lift moves to sit directly under the first and the pair gets the
  routine's own `group` letter — what the designer's "Superset with…" makes. With no pairs the routine is exactly what it was before.
- **`POST sessions/<id>/routine/ {"update": id}` updates the routine the workout came from** (`merge_session_into_routine`): lifts done take the
  session's sets, reps and TOP-set weight; lifts SKIPPED are kept as they were (skipped is not deleted); lifts done that the routine lacked are
  added; the routine's own order is never reshuffled; the session's supersets apply on top. Only the session's own routine can be updated from it.
  The answer is the same `plan_change` an edit returns, so "Plan stays 10" / "7.5 → 10" says how it moved.
- **`report` on the summary is FACTS, not a score** (`_report`): `completion_pct` = sets done on the routine's lifts ÷ sets it planned (a lift
  done more than planned counts as planned; extras are reported apart), against the routine AS IT IS NOW; None for a custom session, which has no
  plan to complete. Rest = the server-measured gap between sets against the goal's own `rest_seconds`. It is effort, never named or used as a
  rating (XP and badges may reward effort; ratings and skill levels may not), and the screen says so beside it. `vs_last.report`,
  `completion_delta` and **`routine_changed`** (the routine was edited after that session, so the comparison says its lifts may differ) make "compare
  with the last session of the same / edited routine" literal.
- **Pairing when creating or improving**: `pair_mode` (`compound_isolation` | `push_pull`) on `POST routines/` (source `coach` only — a hand-made
  routine is never rearranged), on `POST routines/plan/` with `polish`, and in Fit to equipment. Same two pairings, same gate as `bodiez/pair/` (the
  Coach CHOOSING is StatZ's or the free hour's; hand-linking stays free); a member without it gets `pair: {blocked, detail, upgrade}` and the routine is still
  built or polished, never refused. Pairing runs BEFORE the Planner's fix, so a partner it ADDS is brought inside the goal's range and the Plan survives.
- **The Plan's `order` check judges a superset pair as one unit** (a pair with a big lift in it is a big lift), so a push-pull pair of a curl and a row is not
  "a curl before a row".

## Thorough 💯: a badge ladder on the Thorough rating, worn on posts, collabs and venues

`apps/economy/thoroughz.py`. Corey's rungs on a member's Thorough rating (the mean of each lift's Thorough rating over the
last 28 days — `bodiez.lift_thoroughness`, the one formula, never re-scored here): **6 💯 Thorough** (anything above 5),
**7 🥈 Decent, 8 🥇 Legendary, 9 🌟 Supreme, 10 💎 Perfect**. The emoji are his placeholders; `icon` stays empty until art.

- **They are BADGES** (five keys in `models.BADGES`, `ladder: "thorough"`), so the per-badge privacy switch, the member card's
  worn badges, titles and lapse notices all come for free. Each check is true at its own rung only, so **one is held at a
  time**; `recheck_badges` evaluates every check first and a rung given up while still on the ladder is revoked QUIETLY —
  climbing is not announced as a lapse.
- **Temporary**: the window is 28 days, so the mark must be able to fall. It moves when a session FINISHES (hook in the
  session PATCH, swallowed) and `manage.py refresh_badges` (hourly cron, holders of any temporary badge) takes down a mark nobody trained for.
- **`MIN_LIFTS` (3)** distinct lifts in the window or no rating: one lift trained hard is real and narrow, and "Perfect"
  for it would say more than the evidence does. Cost: a member who only ever does one lift gets no badge.
- **Pays nothing** (`effects: {"achievement": True}`, tested). It is effort plus a progress leg — a badge may reward that;
  a rating that paid would be worth faking.
- **Worn on UGC**: posts carry `author_mark` + `contributor_marks`, deals `marks` {username: mark}, venues `host_mark`.
  Each is ONE batch per list (`marks_for_posts` / `marks_for_deals` / `marks_by_username`, two queries) and two for a single
  row; the feed's query count is pinned flat. Only `visible=True` badges are read, so a hidden badge leaks nowhere.
- **The group** is `GET /api/economy/thoroughz/`: "Thorough 💯", members by rung, the group's newest viewable posts on top,
  and the caller's own rating, rung and what the next one takes. It is derived from the badge, not a GroupZ list anybody keeps.

## InventoryZ: the profile inventory, rated piece by piece and in total

Corey asked for an inventory on ProfileZ where members post equipment, instruments and clothes and get rated on each and
in total. **The inventory already existed** (`Profile.inventory`, `social.clean_inventory`, edited in profile fields,
searchable in GenreZ), so `apps/economy/inventoryz.py` adds ratings on top and nothing else — a second place to list gear
would be two lists that disagree. `clean_inventory` gained a `clothing` kind and an optional `photo` (our own media address
or https only, so nothing typed becomes a `javascript:` URL on someone else's screen).

- **A piece is rated through the one rating path** (`social/rate/`) on `gear:<owner id>:<slug of name>`: same scale, edit
  window, rater reward and cap as a post. The name is the identity because the cleaner folds repeats; **renaming starts its
  ratings again**, and the editor says so. `post_interaction_block` refuses the owner rating their own kit.
- **Individual** = median + count per piece, None until rated. **Total** = median of every rating across the CURRENT pieces,
  None until `TOTAL_MIN_RATINGS` (3). A removed piece's ratings are not shown or counted.
- **It is taste, not measurement**, and `RATING_NOTE` says so on screen: it never feeds a skill, royalty, price or search rank
  (`test_inventoryz` fails if another module names a `gear:` key). Three queries however many pieces.
- `GET /api/economy/inventoryz/?username=` carries `rating_reward` (the gain, before the rating) for a viewer and
  `edit_in` / `rename_note` for the owner. The flat 100-piece ceiling is the existing one, kept flat on purpose.

## BadgeZ wave one: a badge per coach, royalties said out loud, and five stickers made real

`apps/economy/badgez_wave.py`, registered into `models.BADGES`. Named in Corey's voice — a Z where an s would be (High
NoteZ, Hot BarZ, Royal RatingZ, Cut RoyaltieZ) — except Thorough, which he wants plain. His emoji are the placeholders,
worn inside a neon medal (`tools/make-neon-badges.mjs`, frontend) until his `badgez.<name>.jpg` art is committed.

- **The audit found five effects promised on screen and read by nothing**: Collaborator's +5 submissions and "needs list
  first", Straight Shooter's waived stake, the discovery boost (read by the hardcoded key "sexy") and Bug Hunter's +50 🏷️.
  All real now (`submission_cap_for`, `collab.stake_for`, `MembersView` reads the effect, `grant_badge` pays the grant
  once) except needs-first, which had no list to sort and was dropped from the note. **`test_badgez_wave` fails when any
  badge effect has no reader outside the catalogue** — a badge that only looks nice is a sticker.
- **A badge per coach (all eleven)**, temporary: `HOT_TAKES` (3) takes the coach scored `HOT_SCORE`+ (8) inside
  `HOT_DAYS` (30). The coach LISTENED, so nobody gets one without the takes getting good. The perk is
  `ai_energy_off_pct` (−10% ⚡ per AI run each, capped at −50%), applied inside `ai_energy_cost` — the same function that
  prices the run on screen — so the discount is on the button. It lands on the take that earns it (`takescorez.record`).
- **The royalty pair reflects the formula, never a second copy of it.** Royal RatingZ 💰 while a track's factor is ≥1.2;
  Cut RoyaltieZ ✂️ while one is under 1.0 — five-plus OUTSIDE raters, read in two queries for the member's last 50 posts.
- **A penalty (`penalty: True`) is hidden by default, worded as applying, and "lifted" when it goes.** It must come out of
  a record somebody ELSE settled. No-show and dispute penalties are NOT here: nothing records a no-show, and a dispute is
  opened by one side of a deal — a penalty either could fire would be a weapon one member aims at another.
- **Tapping a medal opens everybody wearing it** — `GET /api/economy/badgez/holders/?key=`, visible badges only.
- `manage.py refresh_badges` (was `refresh_thorough`) re-checks holders of ANY temporary badge hourly.

## SuperfanZ 🫶: an artist's top fans, counted from what they did, paying nothing

`apps/economy/superfanz.py`, `GET /api/economy/superfanz/?username=`. Badges say who is good; nothing said who is
THEIRS. An artist's top `TOP` (3) fans over `WINDOW_DAYS` (30), from acts on that artist's posts: a play heard to the end
1, a rating 2, a comment 2, a share 3, with `MIN_POINTS` (5) before anybody counts.

- **Pays nothing**, so a second account farming fan status buys nothing. The one perk is attention: **a superfan's comments
  pin first on that artist's posts** (`SocialView._payload` reads `top_ids`, each comment carries `superfan`).
- **A fan can leave every list**: `superfan` is a VisibilitieZ field (members by default); private hides them everywhere and
  they still see their own standing (`you`: points, superfan, `to_top`).
- **The age wall, blocks and missing profiles**: a viewer sees fans in their own age group only; blocks either way drop a fan;
  a fan with no Profile row yet (made lazily) takes every default rather than being skipped — the bug the first test found.
- Points are cached 10 minutes per artist (five queries to build). It is a count of acts, never a rating of a person.

## Mix ConnectZ raises a vocal that sits too low (VocalZ)

The engine is the frontend's (`src/mastering/master.js`); this repo keeps the settings a saved master remembers.
`mixz.clean_settings` keeps `vocal` (`"auto"` or 0–6 dB), `vocalLevel` (±12 dB) and `vocalFile` (whether a separate vocal
was mixed in — never the file, the same rule as the reference).

## VideoZ: the editor is the frontend's; this repo holds one StatZ row

VideoZ (frontend `src/apps/VideoZ.jsx`, `src/videoedit/`) is a multitrack editor that runs on
the member's device — nothing renders here, and an export reaches the server only as an ordinary
`uploads/` POST when the member presses Save, under the tier's storage caps. **Lip-sync** (a photo's
mouth following a voice) is StatZ: `statz_trial.FEATURES` / `DRIVERS` row `lipsync`, sampled, with
no server module because the gate is client-side like `rest_alerts` — it spends nothing of ours, and
a video exported during the sample is the member's, like a routine the Coach paired. It follows the
SOUND (loudness and tone), not the words: there is no speech or face model, and the screen says so.
Real AI lip-matching would need a provider, a key and a price — Corey's call, not built.

## InVenTorieZ: worth and an AI read, on the inventory that already exists

`inventoryz.py` grew two things, both on `Profile.inventory` rather than a second list:

- **Worth** (`clean_value`, called from `social.clean_inventory`): `price_cents` OR `price_level` 1-10, never
  both (an exact price wins). A level is the member's own ranking, so `value_summary` adds prices and counts
  levels beside them. Who sees it is `visibility` field `inventory_value`, MEMBER by default — a price list
  beside "kept at home" on the logged-out page is a burglar's shopping list. Every reader that serves
  someone else goes through `inventory_shown` (the member card, `publicz`, the inventory view); a fourth
  reader that reads `p.inventory` directly leaks prices.
- **The AI's read** (`ai_rate`, `InventoryAIView`): Gemini looks at the OWNER'S OWN uploaded photos (never a
  typed address, never someone else's upload — `_photo_bytes`) and rates condition, care and fit for purpose
  (wardrobe: put-together). The prompt forbids price, authenticity, sound and comments on people; a piece
  with no photo is never rated, because rating a name would invent the thing measured. One price per run
  (up to 8 pieces, plus the kit together), charged only when something came back rated. Readings are KEPT
  in `InventoryAIRating` (about a thing, not a person — unlike LookZMaxZ) and hidden until the owner shows
  them; a newer photo marks a reading as older. Like member ratings, it never moves a skill, price, royalty
  or rank. Never run against Google (CI has no key).

## A Radar read: the coach on somebody else's post, counted as nothing of yours

Corey: let members put others' work on their radar. The coach always accepted any post the member could VIEW, and
`_save_to_post` already kept the score off a post that was not theirs — but the run was still recorded as the
member's own take: a `TakeScore` in their history, XP, the skill blend, a share card under their name. Somebody
else's performance in your record is the substance rule's failure case (a good number without getting good).

`vocalcoach._radar` is that path now: a post the member does not own is read like a reference listen
(`reference=True`, no fixes pass) and NOTHING is written — no TakeScore, share, XP, streak or post write-back. It costs
what coaching any post costs (the post's ⚡ plus one AI prompt, both on the door before the tap, neither charged on a
failed read). `crosspost.destinations_for` labels the door "📡 Radar read in X" with `radar: true` and says what it
is not. Your own posts are unchanged: still "Coach it", still kept on the post. `test_crosspost` pins both.

## Coaches score reels by link — YouTube only, and the reel apps are told how instead

`vocalcoach` takes `link` beside a file, post, journal entry or upload. `take_link` reuses `matchref.classify_link`
(the YouTube address is REBUILT from the video id, Shorts included, `?t=` kept, a `LINK_WINDOW_SECONDS` window), and
`score_take(link_part=…)` sends that part instead of uploading anything. Instagram, Facebook, TikTok, Snapchat and Threads
give out a page and a player, never the file, so `REEL_SAVE` answers 400 BEFORE anything runs, naming the app and saying to
attach the member's own saved reel (video takes already work). A link in My take is the member's declaration, the same trust
an attached file gets; with `reference` it is a reference listen. `TakeScore.source = "link"`, `ref` = the canonical address.
A 502 for a link says it must be public, and nothing is charged. `test_coach_links` pins all of it.

## LookZMaxZ takes social image links, and anybody's photo gets Inspiration, never a score

`imagelinks.py` fetches a photo by its IMAGE address from the social apps' own image hosts only (a fixed list, so a member
can never point this server at an address of its choosing), https, no redirects followed, streamed to the reading's byte
ceiling, image content-types only, kept nowhere. A post or profile PAGE is refused before anything runs with how to copy the
image address. `LookmaxZView` reads `photo_url` when no file came, AFTER every free refusal.

Corey also asked to allow other people's photos. **The 1-10 reading stays self-only**: rating a stranger's face from their
Instagram is the harm the feature's lines exist to prevent, and a link makes it one paste. `LookInspireView`
(`/lookmaxz/inspire/`, `lookmaxz.inspire_look`) is what anybody's photo gets: the cut, facial hair, brows and styling described
and how to get them; the prompt forbids any number, any word on the person's face, skin, teeth, body, age, ethnicity or
attractiveness, and guessing who they are; `clean_inspiration` keeps only the four declared parts as text. Adults only, priced
like a reading, not charged when nothing is described. `test_lookmaxz_links` pins the host list, the refusals and the no-score rule.

### Inspiration rates both takes and compares them (Corey's ask)

`matchref` asks for every dimension AND an overall for the take and the reference, on one stated 1-10 scale so the numbers
compare, each overall with a one-sentence reason (`_clean_overall`: both or none). `compare()` is the server's subtraction —
per dimension `gap` (take − reference) and `leads`, counts, the overall gap, and the closest and widest dimensions — so the
model rates and never does the arithmetic. Still nothing saved: no TakeScore, XP or skill rating, because a rating of somebody
else's record and a gap to it are not measurements of the member.

### Inspiration says what is better and worse, drills toward the reference, and prices the lyric rewrite

Corey: rate both, say what is better or worse, advise with drills, and offer Sentence ConnectZ to move the
lyrics toward the reference. Each dimension carries the model's one-line `why` (what separates the two there);
`compare` adds `better` (take ahead, biggest lead first) and `worse` (reference ahead, widest gap first) —
still the server's subtraction. `drills` (`clean_drills`, at most `DRILL_MAX` 4) are performance practice, each
`targets` one of THIS coach's dimensions or it is dropped (a drill for a dimension nobody scores has no number
to show it worked), sorted widest gap first, minutes clamped 1-30. Free to do. The member endpoint also serves
`lyrics_door` (`lyrics_door()`): Sentence ConnectZ's writer with the direction in the brief, its standard price
(`crosspost.coach_price`, read AFTER the comparison's bill so "free today" is true) and royalty note on the door.
The reference's words are still never carried; the trial door gets no `lyrics_door` (no account, no writer).

### Which track is which — to the model and on the screen

Each recording goes to Gemini announced by name: `TRACK A — THE MEMBER'S OWN TAKE (titled "…")`, the file, `END OF
TRACK A.`, then the same for `TRACK B — THE INSPIRATION`. Order alone used to carry it. The prompt ties every "take"
key to A and every "reference" key to B, and the reply opens with `heard`: one sentence per track saying what the model
actually heard (both or None, `_clean_heard`). The screen shows it under each track, so a swap is something the member
can see. An uploaded file's own name is its title (`_Slot.title`). `tools/inspiration_live_check.py` is the live check:
it makes two clips that cannot be confused (slow/low against fast/bright, via Gemini TTS), runs the real `run_match`,
runs it again with the files swapped, and fails unless the `heard` lines follow the files. **It has not been run yet:**
no `GEMINI_API_KEY` in the session that wrote it.

### Every lyric factor is compared before the writer opens

Corey: compare all the lyric factors with scores, like the rest of Inspiration ("inspiration punchlines +3"), with
"improve yours" opening Sentence ConnectZ. `_lyric_factors()` is the coach's own five writing scores (`LYRIC_SCORE`)
plus HookZ and FeelZ, and every one has a Sentence ConnectZ fixer (`FIXER_FOR_DIM`), so no row can carry a door to
nothing. Only coaches that rate lyrics ask for them (`profile["lyrics"]`). A drum take has no words to score.
`clean_lyric_scores` keeps both numbers or drops the row; `lyric_compare` is the subtraction; `lyric_doors` gives
every row an "Improve yours" fixer door with that factor's scores and reason in the brief, priced by `coach_price`.
The reference's words are never carried. The trial gets the rows and no doors.

### Delivery, factor by factor (SingZ and RapZ)

Corey: add delivery for SingZ and RapZ. `_delivery_factors()` is the coach's own FeelZ tip kinds (delivery, diction,
projection, phrasing, dynamics, pacing, intention) minus mic & gear and room, which are production and stay in "eq" /
"how_to". Both tracks are scored on the same scale with the reason and `how`, one step to practise
(`clean_delivery_scores`, same both-or-dropped rule as lyrics). Only coaches with words ask for it. The doors are free to
open: a new take in the coach's own recorder (`bosstake-mic`; its price is on Send), and BreathZ for projection, because
that is breath support first.

### Mix diagnosis, factor by factor (every coach)

Corey: a diagnosis of the mix factors. `MIX_FACTORS` has seven: balance, tone balance, punch & dynamics, loudness,
stereo width, reverb & space, and clean signal. Each is scored for both tracks with what separates them and `how`, the
move. Every coach asks, because every recording is mixed. It is said to be heard, not metered. Mix ConnectZ measures
for real. `mix_doors` lands each factor on the control that moves it: VocalZ for balance on a voice coach, DynamicZ for
punch, the main settings for tone, loudness and width, and Arsenal's reverb for space, since mastering does not add
space. **Clean signal has no door**: nothing here can unclip a take, and a door to a tool that cannot fix it is a dead end.
All are free (on device). The client hands Mix ConnectZ the member's own track when it has an address (`mixCarry`).

### Fix my lyrics: the member picks the factors, and it is still their song

Corey: let members pick which factors Sentence ConnectZ rewrites, so if it is punchlines it only improves punchlines,
keeping as close to the member's lyrics as practical — the same song with its faults fixed. The fixers write five new
lines to choose from; the `revise` kind (`KINDS["revise"]`, "Fix my lyrics") EDITS the member's own lyrics instead.

- **Only picked factors** (`clean_revise_factors`: fixer keys or coach dimensions, junk dropped, at least one or a 400
  before anything is priced). `REVISE_RULES` says to keep story, sections, order, slang and voice, change only lines weak
  on the listed factors, use the fewest words, keep syllables within two and the end-rhyme sound, and copy every other
  line back exactly. The lyrics go in as delimited DATA.
- **The member's voice, not K-Oth's**: `plain`, not in `CREATIVE_KINDS` (no house voice, no samples, no custom voice).
- **The server checks the claim** (`parse_revision`): a change survives only if it names a picked factor and quotes a
  line that IS in the member's lyrics, and `kept_lines` / `total_lines` are counted here, never taken from the model.
  Unreadable means 502 and not charged.
- **What is stored is only the changed lines**, and the royalty follows them (`revise_share`, line by line from the stored
  before/after pairs): one fixed line in a long song is a small share, and a change the member reverted counts nothing.
  Word-by-word matching was tried first and credited shared words like "my", so it is not used here.
- Inspiration serves `revise_door`, pre-picked with every factor the inspiration leads on (widest gap first) and carrying
  the comparison's reasons as notes. The member changes the picks on screen.

### Flow for RapZ, Clarity for every coach, the mix by process, and Mix it like the inspiration

Corey's asks, applied to Inspiration. **Delivery is per coach** (`_delivery_factors(app_key)`): RapZ leads with **Flow 🌊**
(how the bars ride the beat), SingZ keeps the voice factors, and every instrument coach gets **Clarity 🔍** (every note
defined, not smeared), so every coach has a delivery table. A voice factor sent for a guitar is dropped. **The mix is
named by the process that fixes it**: EQ, Compression, Stereo width, Reverb & space, Clarity & separation, plus balance,
loudness and clean signal. EQ, clarity and stereo land on Mix ConnectZ's `mixz-match` section; compression on DynamicZ.
**`match_mix_door`** opens Mix ConnectZ with the member's track and the inspiration both loaded, on Match reference.
What it states it does is what Mix ConnectZ does: it matches EQ (tonal balance) and loudness; compression and width are
controls the member sets; reverb is Arsenal's. A YouTube inspiration has no audio file to hand over, and the door says so
(`with_reference: false`) rather than implying a match.

### Writing, factor by factor — every coach, in its own terms

Corey: add the instrument writing factors to the other coaches. `WRITING_BY_APP` scores how each track is WRITTEN — the
parts chosen, not how well they are played — for both tracks, judged against the genre. Five shared ideas (hook,
harmony, arrangement, feel, space) are worded per instrument: a guitar's riff and chord choices; a bass's hummable line
and note choice; keys' figure, voicing and hands; drums' signature beat and **sound & tuning instead of harmony**;
violin's line and double-stops; one wind set for flute, sax, clarinet and trumpet (line, note choice against the chords,
entrances, time feel, breath). SingZ adds Melody and ad-libs & harmonies beside its lyrics; RapZ adds cadence switches and
ad-libs. The module asserts on import that every coach in `INSTRUMENTS` has a set, because the first draft covered seven
of eleven and only the test noticed. **Doors are the coach's recorder (free to open)**: Instrumental ConnectZ has no
hand-off and cannot take a part brief, so there is no writer door for an instrument part rather than a button to nowhere.

## LookZMaxZ shares: the person in the reading decides, from a snapshot the server signed

`lookshare.py`. Corey wanted to show a woman her score; rating a photo someone else uploads stays self-only, so the
invite (`GET lookmaxz/invite/<handle>/`, open logged-out) sends HER to get her own, and only she can share it. A reading
answers with `share.reading`, a `signing.dumps` of `snapshot()` (photo sectors' numbers, verdict, working, caveat — no
photo, no Body, no opt-in sectors) valid for a day; `POST lookmaxz/share/` accepts nothing else, and only from the user
it names, so a share cannot carry a number the coach did not give. `LookShare` is the one stored copy (migration 0232):
viewable by her, the member she names (who must be a verified adult, and is notified), or any verified adult when she
names nobody; she deletes it to take it down, and every "not yours" answers the same 404. `to_user` CASCADEs so a
deleted recipient can never turn a named share into a link share. Free; nothing is charged.

### Asking another member to approve a reading, and posting your own

`lookask.py` (`LookRequest`, migration 0233). Corey asked to score other people; the version built is consent-first: the
requester names a verified adult member and uploads a photo of them, NOTHING is read until that member sees the photo and
approves ("this is a photo of me"), and then the reading becomes their `LookShare` to the requester. The photo is held only
while pending (`EXPIRE_DAYS` 7, swept on every read) and deleted on any decision; the requester pays only for a reading that
came back; one pending request per pair and `MAX_PENDING` (5) per requester; a block either way refuses; a decline gives
the requester no reason. `LookSharePostView` lets ONLY the person in a reading post it to PostZ through `create_post`, with
text built from the stored snapshot (`post_text`) — a request body never reaches it.

### The photo behind a LookZMaxZ reading can be shown — opt-in, and always the owner's upload (Corey: no exception)

`keep_photo` on a reading stores the photo through the coach's `keep_take` (same per-file and storage limits; a photo
that does not fit is still read) and signs its id into `share.reading` (`"p"`), so a share can only ever show the photo the
reading was made from. `show_photo` on a share puts `photo_upload_id` on the stored payload; `view_of` serves it as
`photo_url` (never the id) and goes blank the moment the member deletes the upload. `photo` on a post attaches it as image
media. On an approval request `show_photo` keeps the photo as the SUBJECT's upload, in her storage, instead of deleting it.

## Two free trial takes per browser, and the second one says what moved

The coach's value is the change between takes, and one take can never show a change. So `TRIAL_PER_BROWSER` is 2 (env-overridable). The POST answers with:
- `previous`: this browser's earlier scored take on the same coach, as {score, change, at}.
- `takes_left`.

The address backstop and `trial_daily_cap()` are unchanged, so the most the door can spend in a day has not moved. Each extra take costs one model call (about 3¢).

`PublicTiersView` now also serves, per tier, `wav_bits` and `profile_links`. At the top level it serves `statz_features` (labels from `statz_trial.FEATURES`) and `statz_sample`. With these, the trial's "what an account adds" panel reads every claim from here.

## SessionZ rows say how much of the plan was done, and never a made-up number for a custom session

`_log_row` now carries `done_pct`, which is the end-of-session report's own `completion_pct` (sets done on the routine's lifts over the sets it planned). The list and the ended-session card therefore cannot disagree. It is `None` for a custom session: with no plan there is nothing to have completed, and 0% would read as a failure. It is effort, not a rating. The routine's Thorough rating is read from the routines board on the client, and the screen labels it as the routine's rating now, not this one session's.

## A set logged on the wrong lift is taken back where it happened

`DELETE /api/economy/bodiez/sessions/<id>/sets/<set_id>/` (`BodieZSetDetailView`) removes ONE set, and only from the OPEN session, then renumbers that lift's remaining sets so the next one logged cannot repeat a number. A finished session is still edited through `PUT .../sets/`, which keeps the rest clock and the records honest in one place. Without this the only way to fix a slip on the live logger was to finish the workout and open SessionZ.

## FileZ says a lost file is lost, instead of drawing a player that sits at 0:00

A member's FileZ was mostly players frozen at 0:00 / 0:00 and read as "corrupt". They were not
corrupt: the `Upload` rows survived the era when every deploy rebuilt the disk and the bytes did
not, so the list drew a player for a file that was not there. There is nothing to repair, and
"corrupt" sends somebody looking for a fix that does not exist.

- **`_upload_dict` serves `missing` / `missing_since`** — a column, never a lookup. The list view
  still never asks storage (`test_listing_never_asks_storage`), per the rule above that a read path
  must not walk it.
- **`POST /api/economy/uploads/check/`** (`uploadcheck.py`) is the member's own press of
  `reconcile_uploads`: it goes and LOOKS (`storage.exists`) at the caller's own files (capped at
  `LIMIT`), stamps the absent, clears the ones that came back, and marks nothing when storage cannot
  answer (`unreadable`). Nothing is deleted. It is free.
- **Not recoverable from here.** A file whose bytes are gone stays gone; the screen says to upload it
  again. A lost file does not count against storage (`storage_used_bytes`), already true.

## Whether a disk is durable is measured where it can be, and an upload is only accepted if it landed

"There is no way to ask the filesystem whether it survives a deploy" was half true, and the half
that was false cost members their recordings. Two things can be checked, and now are:

- **A disk is a mount point.** `storage_health.is_mounted(MEDIA_ROOT)` (the path or any parent
  short of "/"). On Render, `MEDIA_DURABLE=1` over a directory that is not mounted is NOT believed:
  `ephemeral: true`, `kept_by` says a disk is declared but nothing is mounted, and `economy.W001`
  fires with that reason. A cannot-tell answer counts as mounted, so a real disk is never called a lie.
- **A canary file survives deploys or it does not.** `touch_canary()` writes `.mcz-canary` in
  MEDIA_ROOT at startup (O_EXCL, two workers) and later starts report `canary.survived: true` and when
  it was first written in `GET /`. No database is touched. It proves survival only from the SECOND
  deploy on; `survived: false` with an old `since` on a service that has been up is wiped storage.
- **`POST uploads/` answers 201 only for a file in storage at the size sent** (`_stored_intact`);
  otherwise 503, the row is removed and the member is told nothing was kept or charged. A write that
  landed nowhere used to answer 201.

What none of this can do: bring back bytes that are gone, or protect against losing the disk itself.
A bucket (`S3_*`) is the only real second copy.

## Moods: how it made you feel, beside the karma vote — a reaction, never a measurement

`apps/economy/moods.py` is the list (❤️ love, 😂 funny, 😲 shocked, 🤔 curious, 😢 sad, 😡 hate), `MoodReaction`
(migration 0234) holds one per member per item, `POST /api/economy/social/mood/ {item, mood}` sets, changes or clears
(`""`), and `GET social/` serves `moods: {list, counts, mine}` in two queries. "Like" is deliberately NOT a mood — it is
the karma up-vote, and two likes would be two answers to how many people liked something.

- **Pays nothing and moves nothing.** No rating, median, royalty factor, skill, price or rank reads a mood, and
  `test_moods` fails if any module outside `moods`/`models`/`social` names one. Nothing to farm.
- Only registered kinds and visible posts can be reacted to; your own work cannot (403, same sentence style as a like);
  an unknown mood is a 400, never guessed. The maker is told on the FIRST reaction, not every change.
- **Merge the backend before the frontend:** the bar calls `social/mood/`, and an older server simply draws no picker.

## A prompt costs ⚡ by tier: Free 10, Premium 6, StatZ 4 — and the audit that set it

`models.AI_ENERGY_PER_PROMPT` is what one AI run takes, times the engine's base
(`AI_ENERGY_BASE`: Haiku and every unnamed run 1, Sonnet 2, Opus 4, Fable 8), less any
coach-badge discount, taken UP TO what is held and never refused. `ai_energy_cost` is the
one function, so `/ai/energy/` and every button that prices a run show it with no client change.

Corey first set 4000 / 400 / 40. An audit of every resource-moving number then found that
4000 was ~83 days of Free regeneration (2 ⚡/hour): one prompt emptied any Free wallet, and
everything that REFUSES short of ⚡ — a cold DM (2), coaching a post (10), a submission pack
(30), a boost (40) — was out of reach for the rest of the day for anyone who used the AI at
all. A tier deciding whether, not how much. He applied the recommendation: 10 / 6 / 4, sized
so four free prompts (40 ⚡) fit inside a Free day's regeneration (48). `test_tier_costs` pins
that inequality, not just the numbers, and that a higher tier never pays more.

Four more numbers moved in the same pass, all his calls on the audit's recommendations:

- **The coach-take ⚡ is flat at 2** (was 2 / 6 / 20, StatZ paying ten times Free for the same
  take), for the reason `COACH_POST_ENERGY` was already made flat.
- **Free daily prompts no longer cover Fable.** Every engine is charged 1 PromptZ, so the price
  fit the allowance everywhere and a StatZ member's 12 free prompts could all be Fable.
  `daily_prompt_covers(cost, engine)` now also reads the engine's real model fees for a typical
  message (`catalog.engine_typical_cents`, ~2k tokens in / 500 out, from `AI_MODELS`' list
  prices): Haiku 0.45c, Sonnet 1.35c, Opus 2.25c are covered, Fable 4.5c is not. A run with no
  engine (the coach, the writer, Gemini surfaces) is judged on its price alone, as before.
- **The members-only join reward needs 30 seconds and caps at 40 joins a day** per post and per
  author (were 5 s and 100 / 500). At 150 🍥 and 1 🍥 = 1¢ that is $60 a day per author, down
  from $750. The SoundCloud-import copy said the cap was in 🍥; it is joins, and says so now.
- **Not moved: 🍥 → 🏷️ at 1000:1.** It prices a prompt at $10 of 🍥 against 0.8¢ in cash, and
  that is Corey's deliberate sink; the audit only recorded the cost.

**Three bugs the audit found, fixed.** Coaching a post, a Radar read and Inspiration with a post
checked the fixed post ⚡, billed the run (whose ⚡ is taken up to the balance), then spent the fee
from what was left — on an empty wallet it failed silently and was still reported as paid. The fee
is spent first now (`test_the_post_fee_is_paid_even_when_the_run_takes_everything_else`). The
trial's "as a member" line now counts the take's ⚡ as well as the prompt's. And comments that
described numbers since moved were corrected.

## Moving uploads to a bucket does not move the files — `copy_media_to_bucket` does

Setting `S3_BUCKET_NAME` + keys changes where the app LOOKS for a key like `uploads/12/take.wav`, not where the
bytes are, so the files already on the persistent disk would read as lost the moment the bucket went on.
`manage.py copy_media_to_bucket [--write] [--source DIR]` copies every file any model's FileField names from the
disk into the storage now in force, **keeping the key exactly** (no row changes), **never overwriting and never
deleting** (the disk stays the second copy until a person drops it), dry by default, and reporting files not on the
source as already lost. Run it once after the S3 variables are live, then `reconcile_uploads --write`.

## DawZ: what is built is said here, and what a VST is

`dawz.py` lists eight DAWs (Corey's six plus Fruity Möbius and Witchcraft). `BUILT` maps the ones that
exist to the tab that opens them (Arsenal only, for now) and the catalogue serves `built` + `tab`; an
unbuilt one still takes a vote. They share ONE engine in the frontend (`src/daw/`), so a DAW is a
workflow, not a codebase. `PLUGIN_NOTE` is the answer to "VST": a native desktop plugin cannot run in a
browser or the TWA, outside web plugins would run with the member's sign-in, so only built-in effects
ship and outside plugins wait for the Windows app. Nothing about a DAW session reaches this server — the
frontend keeps it on the device until the member saves a bounce to FileZ.

## "Skills used on this" offers only skills the member has LEARNED

A post's skills are rated for its author (`skills_for_post`), so the picker used to let a member
tick any skill in the catalogue and a rating then landed on a claim they had never made. The picker
now reads `GET /api/economy/ratez/skills/` (`ratez.declared_skills`): the caller's own PersonaZ
skills and nothing else, each with the rating median and the posts that gave it.

- **The rating is not a second formula.** It is `skills_of` (`skill_rating_median`, plus the opt-in
  coach blend), so the number matches every other screen. `None` and count 0 when unrated, never 0.
- **Work is read from `SkillRating.item_id`**, so a link only ever points at a post that produced a
  rating. A deleted post or one the member cannot open is dropped from the links (rating rows are not
  deleted with a post, so the median can still include it — the links never invent work). Capped at
  `WORK_PER_SKILL` (5), most-rated first, with `work_total` saying how many were left off.
- **Own only, no `username`.** It is a list to pick FROM. `open_in` points an empty list at PersonaZ.
- **Not enforced on the write path, on purpose.** Posting, BattleZ, VenueZ and CollabZ still accept any
  skill name: OCC runs, the SoundCloud import, collab-slot credits ("Designer") and ~a dozen tests post
  names that are not profile skill keys. This closes the door on the screen; closing it in `create_post`
  would be a separate change with those callers to migrate. A profile skill's `name` is the picker's key.
- **Ratings stored under a name that is not a profile skill key** (older posts, collab slot names) are
  not shown here: having been rated is not the same as having learned it.

## A skill's start AND stop can be a YEAR: members know the year, not the day

A member who "started rapping at 16" knows the year and nothing finer, and the same goes for "stopped in
2013", so PersonaZ and ProfileZ offer "Just the year" beside each date. It is stored as a flag on the stint:
a year-only START is that year's 1 January (`precision: "year"`) and a year-only STOP is that year's 1 JULY
(`end_precision: "year"`). `personaz.clean_persona` keeps each flag only on its own day, so a request cannot
make a real date approximate, and cleaning is stable so the repair sweep leaves it alone. Every date parser
keeps working unchanged.

The stop is mid-year because a stop can fall anywhere in the year: 1 January would drop a start and stop in
one year to zero days ("no start date"), and 31 December would overstate every stint. The start stays 1
January (already shipped; it can never be in the future). The cost: a year-only date can be off by up to a
year, which the word "about" carries, and the two conventions differ (a stint from "2000" to "2010" counts
1 Jan 2000 to 1 Jul 2010, ten and a half years, shown "about 10 years").

`GET /api/economy/ratez/skills/` serves `learned_precision` (`"year"`, `"day"`, `None` when undated) for the
earliest stint, `last_played_precision` for the latest stop, and `approximate` (any date on the skill is a
year only). The screen then says the year and "about N years", never a month or a day nobody gave.

## The funnel's headline is same-browser, and a trial can say whether anyone touched it

`FunnelSummaryView.summary` used to divide one step's unique count by another's, which is a rate only when the second
group is inside the first. It was not: phones arrived straight on a trial link and desktops landed, so "landing -> trial"
read 39.3% across two crowds and "scored -> account" read "1 of 0". Every headline row's `to` is now the browsers in
`from` that ALSO did the next step (`same_browser: true`), and `direct_trial` counts trial opens that never saw the
landing page. The per-step rows and `pct_of_base` are unchanged.

- **`try_engage`** (`how`: tap | scroll | key) is the first real input on the trial screen. The "touched" rate also
  counts the recorder steps, so visits from before it shipped are not read as idle.
- **`shell`** is ambient (web, inapp, android, android-old, desktop, desktop-old; junk dropped) and `shells` splits by it.
- The client sends nothing for a self-declared bot, so counts from before that change include crawler renders and
  counts after do not. A window spanning the change mixes the two.

## The DAWs are free; their features ladder (Corey's rule)

Every DAW opens at every tier. What a tier buys is HOW MUCH of a feature, never whether the DAW
exists. The numbers are the platform's own (`imagez_layers` on `/limits/`: Free 3, Premium 6,
StatZ unlimited): tracks per session, VST effects per track, stems sent to Mix ConnectZ, and
`tone_presets` (`tonez.py`: a member's saved effect chains). **Automation is StatZ's**:
`statz_trial` feature `daw_automation`, sampled, client-side like the ImageZ erasers. A lane drawn
during a sample stays in the session and keeps playing and bouncing; only drawing and writing lock.

## Releases a month are the same numbers (Corey, Nov 2026)

`releasez.PER_MONTH` is Free 3, Premium 6, StatZ 12 tracks a calendar month (a release is one
track), replacing 1 / 5 / 10. StatZ was unlimited until Corey's Nov 2026 numbers. `quota_for` adds `next_unlimited` only where the next plan has no number; none does now, so a refusal names StatZ's 12 (a None in `next_per_month` alone could not say that). LabelGrid is the planned distributor API; until
then a submission still goes to the owner's queue, as `HOW_IT_WORKS` says.

## Lilith adds tasks by herself on StatZ, from personas and activity (Corey's call)

`lilith_auto.py`: on StatZ (or the sample, `statz_trial` feature `lilith_auto`), Lilith adds up to `PER_DAY`
(3) tasks a day before the board is drawn, chosen by the same engine as "Lilith suggests"
(`lilith_suggest.suggest`): `PERSONA_TASKS` (a Designer gets Image ConnectZ, ImageZ, MangaZ and FaceZ tasks),
`TASK_GAPS` (what they made and the next app it opens in: pictures → a manga page → a cut in VideoZ), and the
existing profile and activity gaps. Every one is a VERIFIED task (new actions `image_made`, `picture_saved`,
`manga_page`, `face_made`, `video_saved`, read off real rows), `source="auto"` (XP only, never 🍥 — automation may
not mint), and carries its reason in its note. A task the member trashed, or did in the last `REST_DAYS`, is never
re-added; the open-task ceiling still holds; `LilithAuto.on` switches it off (on by default). Below StatZ the
suggestions are the same and the member adds them.

## Anime ConnectZ: a plan, then shots that are Video ConnectZ clips (`animez.py`)

`AnimeWork` (migration 0242) holds an editable shot plan from the member's CharacterZ cast; rendering turns each shot
into an ordinary `VideoWork` through `videoz.start_render` (new kind `anime`), so every shot is priced, held, refused
and refunded by the clip code. The plan is billed like a MangaZ script (only for a usable plan). Render refuses UP
FRONT when the wallet cannot cover shots × the clip price, starts `CONCURRENT` (4) shots and the rest as earlier ones
finish (on each GET), then joins what landed with ffmpeg stream copy (re-encode only if refused), keeping the model's
voiced dialogue. A client can never assign a render to a shot (PATCH clears `work_id`/`failed`).

- **Formats** use DirectZ's names with honest lengths: PromptZ 1 shot, ReelZ 2-8, EpisodeZ 6-24 (a chapter), MovieZ
  24-60 (a scene). Full-length works are pieces joined in the frontend's AnimeZ.
- **`anime_shots`** on `TIER_LIMITS` is Free 3, Premium 6, StatZ unlimited (to the format's ceiling); a format whose
  minimum is above the tier's number is served `allowed: false` with the sentence why.
- **Cost exposure, said plainly:** every shot is one Veo render at `price_cents()` (1 PromptZ by Corey's call, BELOW
  what the provider charges — see `videoz.DEFAULT_PRICE`). A 60-shot MovieZ scene is 60 subsidised renders.
  `VIDEO_CONNECTZ_CENTS` raises the per-shot price without a code deploy.
- Never run against Veo (CI has no key); `test_animez` pins the plan cleaning, the ladder, the up-front refusal, the
  concurrency and the join with stubs.

## LadderZ: every tier gate in one list (`ladders.py`, `GET /api/economy/ladders/`)

Each row READS the constant that gates the thing (`TIER_LIMITS`, `PROMPT_ALLOWANCE`, `MASTERING`, releases, Lilith,
OCC, Sonday, `features.FEATURES`, the StatZ features), so the table MembershipZ draws and the gate cannot disagree.
`test_ladders` fails when a `TIER_LIMITS` key, a plan feature or a StatZ feature has no row, and when a row's tab is
not a real tab. Count rows carry `coreys_numbers` (Free 3 / Premium 6 / StatZ 12, true; false where StatZ is unlimited or a named exception) so the limits
that differ are visible in one place; moving any of them is Corey's call, not this list's. Open logged-out; `mine` says
which column is the caller's.

## Lilith routines and Sonday boards are 3 / 6 / 12 (Corey, Nov 2026)

`lilith_taskz.tier_limits` routines and `sonday.BOARDS` are Free 3, Premium 6, StatZ 12 (Corey's numbers;
`routines_full` is the one comparison). Premium routines dropped from 12 and Sonday Free rose from 1. A
ceiling only refuses a NEW routine or board: anybody already over keeps every one, running and editable.
Sonday's quota serves `next_tier` / `next_per_tier` so the screen states the next plan's number.

## EQ bands are the tier numbers (Corey, Nov 2026)

`TIER_LIMITS["eq_bands"]` is Free 3, Premium 6, StatZ 12, for TrackZ's channel strip and every DAW's EQ effect
(the frontend's `src/eqbands.js` is the one band model; 32 is the engine's bound). The low cut is a filter, not a band.
Applied on the device, like tracks per session; an EQ over the count keeps playing every band. `tonez.clean_chain` keeps
an EQ insert's `bands` (known type, finite f / gain / q, at most `MAX_BANDS`), so a saved tone keeps every band it had.

## Album mastering and saved channel strips: Mix ConnectZ against eMastered (Nov 2026)

`TIER_LIMITS["album_songs"]` is Free 3, Premium 6, StatZ unlimited — how many songs one album master brings to one
loudness and tone (the frontend's `src/mastering/album.js` does the work on the device; nothing is uploaded or charged).
`tonez.KINDS["strip"]` is a TrackZ channel strip preset (`clean_strip`: low cut, EQ bands, compressor; the shape here,
the ranges in the frontend's `strip.js`), with its own 3 / 6 / 12 room like every other kind.

## Songs per album are the tier numbers + 5, and Premium may write in its own voices (Corey, Nov 2026)

`album_songs` is Free 8, Premium 11, StatZ unlimited (Corey: the tier numbers plus five). `CUSTOM_VOICE_LIMITS` is
Free 0, Premium 6, StatZ 12 (Corey, Nov 2026; the owner's tier is None, and `custom_voice_limit` returns `VOICES_MAX`, 50, for it, so comparisons stay `>=`, and
VoiceZ serves `voices` and `unlimited`, the latter true only for the owner's tier). Corey's voice and the built-in voices stay every tier's. Before this, Premium was 0 and
StatZ 20; nobody loses a voice.

## Mix ConnectZ AI listen (`mixz_ai.py`, `GET/POST mixz/ai/`)

The eMastered headline: the AI hears ~90 s from the middle of the song, picks its genre from `GENRES` and adjusts that
genre's preset with at most six moves from `MOVES`, each with a reason. Keys outside the list are dropped and values
are clamped to the engine's own ranges (the frontend's `cleanSettings` clamps again). The genre presets themselves are
free and served on GET beside the price. Billed only after a readable answer (`_bill`, daily prompt first); the clip is
inline in the one request and never kept; nothing is mastered until the member presses Master it. Never run against
Google (CI has no key) — the request shape is the KeyConnectZ transcriber's, which takes inline audio the same way.

## Lilith and Leemy: the platform's two character voices (Corey, Nov 2026)

`voicez.CHARACTERS` — **Lilith** 🌙 (an INFJ teenage girl, the planner of the Lilith app: quiet, perceptive, idealistic,
gently honest; age-appropriate and never flirtatious) and **Leemy** 🐒 (an ESTJ ring-tailed lemur from Madagascar:
organised, direct, practical, "Tails up!"). Each is a built-in voice written the way a member writes one (bio, dials,
personality, phrases) and resolved with `voice=character(key)`, so it goes through the same delimited block, `FRAME`
(no slurs, no sexual content, never a real person) and PARADIGM-last as a custom voice (`Resolved.has_voice`). The
personality reaches the prompt as plain axis words, never "INFJ"/"ESTJ". They are presets on all three surfaces and,
like every built-in voice, every tier's — writing your OWN voice is what Premium and StatZ buy.

### Voices are heavily based on the four letters (Corey)

`voicez.LETTER_STYLE` turns each declared letter into concrete writing behaviour (E talks it through with "we", I says
less and means it, S names the specific thing, N reaches for the bigger picture, T leads with cause and effect, F with
why it matters to the member, J decides and plans, P offers ways in), and `PAIR_STYLE` adds the line for NF, NT, SJ and
SP. `personality_lines` puts all of it in every voice's prompt — Lilith, Leemy, every member's own voice and every
CharacterZ character — in plain words, never the code or a type name. VoiceZ serves `letter_styles` so the form shows what
the letters will do before the voice is saved. Behaviour only: it never changes a number, a score, a price or a fact.

## A live BodieZ session can stay on screen over other apps; the tier buys how OFTEN (Corey, Nov 2026)

`apps/economy/bodiez_float.py`, `BodieZSession.floated_at` (migration 0243, additive). A member keeps the session they are
logging running on screen while other apps are open (the client holds BodieZ mounted and draws a bar). **Free 3, Premium 6,
StatZ 12 sessions a rolling 24 hours** (`TIER_LIMITS["bodiez_float"]`, Corey's numbers (Nov 2026) for
"how many times used", reversible in one line; it has a `ladders.py` row).

- **A tier says how often, never whether.** The session, its rest clock and its beep run in BodieZ at every tier; past the
  number the session is untouched ("open BodieZ and it is where you left it") and the refusal says nothing was charged.
- **A session counts once.** The count is rows with `floated_at` set in the last 24h, not a counter, so nothing drifts; the
  set is a conditional `update(floated_at__isnull=True)`, so two presses at once set it once, and a press on a session already
  kept is free (`already`). Switching it off and on again is the device's, never a second use.
- **Rolling, not a calendar day**, for the reason `StatzTrial` gives (a UTC midnight is early evening in New York).
- **Stated before the press**: `GET /bodiez/float/` serves `limit/used/left/next_limit/ladder/cost` and the open session's
  `{id, floated}`; `POST /bodiez/sessions/<id>/float/` is the press. Only a live, non-backfilled session of your own.
- **Costs no ⚡ 🍥 🏷️** (a test fails if the module names a spend primitive), so `credit_outcomes` has nothing to declare.

## Gemini reads, Claude answers, and the plan caps which Claude (Corey, Nov 2026)

No Claude model takes audio, so **Gemini does the reading** (it hears the take, `vocalcoach.score_take`) and **Claude writes
the answer** (`coach_think`, the second pass). Claude is now the member's own engine — `Profile.ai_model`, the same choice the
OCC / ModelZ picker sets — capped by the plan: **Free picks Haiku or Sonnet, Premium reaches Opus, StatZ reaches Fable**
(`catalog.AI_MODELS[*]["tier"]`). A member who never chose gets the best their plan reaches; a pick above the plan falls back
to that; a logged-out trial is a Free member who has not chosen, so Sonnet, as before.

- **One resolver, three readers.** `coach_think.coach_engine(user)` is read by the run, by the bill and by the price stated
  before the press (`crosspost.coach_price`, the coach GET's `free_today` and `think`), so they cannot name different engines.
  `think.engine` on a result names the Claude that WROTE the answer and is absent when none did (no key, timeout, refusal):
  that take is billed as a plain run, never at the dearer engine's rate.
- **The models are the current generation**: Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2 at list prices ($0.10/$0.50, $2/$10,
  $4/$20, $8/$40 per MTok). None of them takes `temperature`, a forced `tool_choice`, a prefill or a thinking budget; nothing
  sends them. Haiku 5.5 thinks by default and the thinking counts against `max_tokens`, so its two 300-token calls (VoiceZ
  preview, OmviardZ) send `AI_MODELS["haiku"]["short"]` (thinking off at low effort). `COACH_THINK_MODEL` is now an operator
  override, blank by default; `coach_upgrades` stays pinned to Sonnet (it is not the member's answer).
- **The price follows the engine through rules that already existed.** The take is still 1 🏷️. A free daily prompt covers it
  only when a typical message on the engine is within `DAILY_PROMPT_MAX_CENTS` (`daily_prompt_covers(cost, engine)`): Haiku,
  Sonnet and Opus are covered, **Fable is not**. The run's ⚡ is engine base × tier (Haiku 1, Sonnet 2, Opus 4, Fable 8).
  LadderZ has an `ai_engine` row.

**Cost exposure, said plainly — the price is Corey's call, not changed here.** The coach's Claude pass is ~4.5k tokens in and
at most 2,500 out (thinking + answer, effort `low`):

    engine   typical (1.5k out)   worst (2.5k out)   charged
    Haiku    ~0.1c                ~0.2c              free prompt or 1 🏷️
    Sonnet   ~2.4c                ~3.4c              free prompt or 1 🏷️      (as before)
    Opus     ~4.8c                ~6.8c              free prompt or 1 🏷️
    Fable    ~9.6c                ~13.6c             1 🏷️ (no free prompt)

So a Premium member coaching on Opus with all 7 free prompts a day costs ~$10/month at typical length against $7, and every
Fable take loses ~8-9c. **Recommendation, not applied:** bill Opus and Fable takes on their real usage
(`ai_run_charge_cents`, which agent runs already use) and state that estimate before the press. Not run against Anthropic: CI
has no key; `tools/coach_think_live_check.sh` can.

## Pricing what costs real money near its cost (Corey, Nov 2026 — the margin audit)

Membership is profitable at normal use; the losses were three places priced far under cost. Corey said "do 1 and 2,
your numbers", so these are recommendations he approved, reversible in `catalog.py`:

- **A video clip is `VIDEO_CLIP_PROMPTZ` (250, about $2)**, per shot for stitched and Anime ConnectZ pieces. It was 1
  PromptZ (~0.8¢) against a Veo render costing very roughly $1-6, so any tier with bought PromptZ could cost hundreds.
  `VIDEO_CONNECTZ_CENTS` still overrides it without a deploy. Check Google's bill before moving it.
- **A generated picture is `IMAGE_PROMPTZ` (5, ~4¢)**: Image ConnectZ and MangaZ panels (`_bill(cost=...)`); a MangaZ
  script stays a prompt. ImageZ cut-out is already metered on real tokens.
- **Opus and Fable coach takes cost `ENGINE_PROMPTZ` (6 and 12) and the free daily prompts never cover them**
  (`daily_prompt_covers` refuses them; Haiku and Sonnet stay covered). Premium on Opus every day was ~$10/mo of model
  fees against $6.50 kept. `crosspost.coach_price` and the coach GET read `engine_cost`, so the price is on the button.
- **Not touched, on purpose:** Premium's $7/mo and $60/yr, and StatZ's unlimited character limit. Both are Corey's fixed numbers, and neither is where the money goes. The ladders are Corey's Nov 2026 numbers, read from `catalog.py`.
  Still open: StatZ storage (100 GB) on Render's disk costs ~$25/mo if filled; a
  bucket (R2) is the fix and needs Corey's account.

## The onboarding bonus pays for rows, not for the screen's word

`complete_onboarding` grants the +150 🍥 +50 ⚡ only when `onboarding_progress` finds a scored take, a post and
`ONBOARD_RATINGS` (3) ratings given; otherwise the view answers 409 with what is left. It used to grant whenever the
client POSTed. Members who already claimed keep it. The GET serves `progress` and `first_take` (not on `/me`, which has
a query budget every page load pays).

## Small things worth knowing

- `public/browse/` (`PublicBrowseView`): logged-out browse of PUBLIC posts, newest first, never a known minor's, no
  member search. The "by link, not by browse" rule at the top of `publicz.py` is superseded by Corey's ask, narrowly.
- `mixz/stage/`: StatZ gain staging + stereo field from measurements and a brief; no audio sent; bass/drums held centre.
- `imagez/rate/`: a picture's craft scored with why and how. **It never rates anybody's looks**, at any age — Corey asked
  for attractiveness for every age including teens and it was refused (harm, and the Families-policy commitment).
  LookZMaxZ stays adults-only, own photo. Do not add a looks dimension here.
- `glow_colors` (3/6/unlimited) ladders the neon colour picker; `daw_stage`, `daw_align`, `daw_mixcheck` are sampled
  StatZ features (client-side gates).
- Forgot-password is rate limited (3 emails per account, 20 per connection, 15 min) and a limited account answers
  exactly like a sent one, so the limit cannot enumerate accounts.
- Production cookies are Secure and HSTS is one day with no preload (`settings.py`); raise it once the whole domain is https.

## ID checks that never ended, and a profile photo judged as a photograph

**Stuck checks.** `identity.refresh` used to skip any check older than two days, so one that ended while the webhook was not listening (or
never reached it) stayed "still checking" for weeks, and a stale `processing` row also made POST answer "pending" instead of starting a new
check. Now every open check is re-asked of Stripe whatever its age (newest five); a session Stripe no longer knows (`resource_missing`) is
closed; a link nobody finished in `STALE_STARTED_HOURS` (48, the link's own life) is closed as abandoned; `_result` tells the three open
states apart — `pending` (Stripe is working), `needs_you` (the member has not finished) and `stale` (a "processing" check older than
`STALE_PROCESSING_HOURS` (3), with how long) — and only a recent processing check holds the door to a new one. A stale one is still
refreshed, so if Stripe ever finishes it, it counts (it is deliberately NOT marked cancelled, because a cancelled row ignores a late pass).
`StuckChecksTests` pins all six.

**`imagez/rate/` with `purpose: "profile"`** judges a profile photo as a PHOTOGRAPH: `PROFILE_DIMENSIONS` are framing, light, background,
sharpness and colour; the prompt forbids any comment on the person's face, body, weight, age, expression or looks; `clean` returns
`overall: None` (a number beside a face reads as a score on the face) and the caveat says so. Any age may use it for that reason. It is
priced like any one-picture read and not charged when unreadable. It is the safe answer to "feedback on my profile photo"; rating anybody's
looks remains adults-only, own photo, in LookZMaxZ. Never run against Google (CI has no key).

## Attractiveness is a filterable ADULT metric, and the wall now covers the READ side (Corey, Nov 2026)

Corey wants attractiveness as a filterable metric for artistic presentation, adults only. It already was one (`gates.py` `attract`, the
community median on cards, VybeZ / Social ConnectZ / gated deals), and the WRITE side already refused a minor as rater or target
(`AttractivenessRateView`, `ProfileRateView`, `FaceRateView`). The hole was the READ side: a rating row that existed for somebody who is now a
minor (written before the wall, or before a birthday was set) was still served on their card, filterable and used to class them.
`minor_user_ids` (one query, `profile_is_minor`: a stated teen birthday, never an unknown age, and a verified 18+ outranks a typed birthday)
is now subtracted in `attractiveness_shown_medians` and `attractiveness_stats`, which feed the card, the gate, ThuroZ / SeXi and every
other reader. And a searcher who is a known minor has `attr_min` / `attr_max` ignored in `MembersView`: the range is an adult's standard to set.
The member's own switch (`attractiveness_public`) still hides their number from everybody. Unknown age counts as adult, as everywhere else.
`test_attractiveness_adults_only` pins all of it. Still not built, on purpose: any rating of a minor's looks, by people or AI.

## Steps from Health Connect: a native screen, a token, and a number that pays nothing

`apps/economy/healthsync.py`, `HealthLink` + `StepDay` (migration 0245). The Android app is a Trusted Web Activity, i.e.
Chrome, and neither a web page nor Chrome can read a watch or Health Connect — so `android/app/src/health/` is a small
**native** screen (`HealthLinkActivity`) compiled into the **bodiez flavor only** (the main app dropped it on Dec 27, 2026: BodieZ isn't in its first Play release). The others ship none
of it and do not declare the permission (`AndroidScopeTests` holds that). It asks for exactly one permission, `READ_STEPS`.

- **Pairing, not logging in.** BodieZ shows a code (`health/pair/`, 8 characters, ten minutes, single use); the phone swaps it
  for a long token (`health/link/`, open logged-out because the phone has no login; wrong codes are counted per connection,
  8 per 15 minutes). Only the token's hash is stored. The phone sends days with `X-Health-Token` (`health/steps/`).
- **Aggregate, so a phone and a watch are not double counted.** The app asks Health Connect for its per-day aggregate. A day with
  no record is left out, never sent as 0 (not recorded is not zero steps). The server drops junk rows rather than clamping them
  into a believable number (negative, over 200,000, or outside the last fourteen days).
- **It pays nothing and moves nothing** — no XP, 🍥, ⚡, rating, badge, level or leaderboard. A device-reported count the server
  cannot check is the first thing anyone farms by shaking a phone. `test_steps_are_read_by_nothing_else` fails if another module
  names `StepDay`. Private to the member; account deletion cascades; **Unlink deletes every day** and kills the token.
- **No weight, no reps.** No watch can sense what is on a bar. Reps and weight stay what the member logs; a future rep
  *suggestion* would never be saved without a tap.
- **Not compiled or run here.** There is no Android SDK in this environment, so the Kotlin and the Gradle wiring were written
  carefully and checked only by reading and by the tests above. Build `assembleBodiezDebug` in CI and try it on a phone with
  Health Connect before relying on it. Play will also want a Health Connect permission declaration, and the Data safety form and
  privacy policy must name step data (the frontend's `play/bodiez/` and `public/privacy.html`).
- The app now declares `INTERNET` in those two flavors (the native screen makes its own request); the TWA still needs none.

## The voice paradigm is definable, per voice (Corey's eight sections)

`voicez.py` serves sections 0-7 as dials: principle, stance (six), mechanics (contractions plus five), structure (two), the
register switch (off / infer / personal / academic), negative constraints, working behaviour (four) and the self-check. Each
carries `group` and `group_label` so a screen draws the section, and `VoiceZ.jsx` and `CharacterZ.jsx` render whatever is served.

- **Switches, never free text.** The lines are ours, from closed lists; a member-typed rule would be a second place a prompt can be
  injected. Everything defaults OFF, so no voice that existed before changes by a word (`ParadigmDialsTests` pins it).
- **Academic never licenses an invented source.** It cites only what the member supplied and says so when nothing was supplied. A
  citation made up to fit is the substance rule's worst case.
- **Parsed surfaces do not get them.** `_custom_prose` (the coach, DirectZ) is JSON-shaped; structure rules there would risk an
  unparseable take. `tone_lines` (the writer, OCC) and a character's `prompt_block` do.
- A voice's paradigm sits UNDER the platform's four rules and FRAME, which are appended last and cannot be switched off.

## A profile's CoachZ best score opens the take behind it (`coachbest.py`)

`GET /api/economy/coachbest/<username>/<app_key>/` is what tapping a "CoachZ best score" row opens: the highest-scored
take on that coach (overall, then the exact score, then one with work to open, then newest), the work it scored when the
viewer may open it, and the coach's read built the post-read-card way (`share_payload` → `coachshare.read_view`).

- **Gated by the member's own `coach_best` setting**, the one that already decides whether the number is on their card.
  The read is the reason behind the number, so it travels with it — **a widening, said plainly:** members whose setting
  shows their best scores now also show the coach's feedback on those takes. VisibilitieZ's label says so. Hidden and
  "no take" answer the same 404.
- **The work is only ever something the viewer could already open**: a post through `can_view_post` (the post the take
  was coached from, or one the member made carrying its read), or a YouTube take's public address. A recording made in
  the coach, a FileZ file or a journal entry is never handed to anybody else; only the owner sees their kept file.
- Nothing from a request reaches it; the paid gear advice (`upgrades`) and transcribed lyrics are not served. Free.

## Auto-trim a lift you moved on from — Free 3, Premium 6, StatZ 12 a day (`bodiez_autotrim.py`)

Logging a set on one lift trims any lift left part-done to the sets done (3/5 reads 3/3), today only. The WHEN is the
frontend's (`src/autoTrim.js`: never between superset partners, never over a target set by hand); the NUMBER is here, Corey's
tier numbers (`TIER_LIMITS["bodiez_autotrim"]`, a LadderZ row): lifts trimmed FOR the member a rolling 24 hours. Trimming by
hand is free and uncounted at every tier — the tier says how often it is done for them, never whether. `BodieZAutoTrim` is one
row per (session, lift), so a lift counts once a session; `POST sessions/<id>/autotrim/ {exercise_ids}` answers `granted` /
`refused` and a refusal writes nothing and says how to trim by hand. Spends no ⚡ 🍥 🏷️. The routine is never touched and **the
end-of-session report still counts the routine's plan** — a completion number every session trims itself to 100% of would stop
measuring anything. It was briefly a StatZ-only sampled feature; that row is gone (a limit is read from the tier, never the sample).

## StatZ counts are 12, and the named exceptions (Corey, Nov 2026)

Corey's call: wherever a StatZ count is a number, it is 12. There are two kinds of exception, each named below with its reason. Each is a recommendation for Nov 2026 and reversible in one line. The numbers live in `catalog.py` (`TIER_LIMITS`, and the separate tables its header lists) and reach the screens through `/api/economy/limits/`, `/tiers/` and `/ladders/`.

- **The ladder rule.** Wherever Premium and StatZ are both numbers, StatZ holds strictly more. `test_ladders.StatZLadderRuleTests.test_statz_is_strictly_above_premium_wherever_both_are_numbers` pins it. Sizes (characters, MB, storage) and booleans are not counts and are excluded. Unlimited (`None`) is above every number, so where 12 would not clear Premium's number, StatZ is unlimited instead.

- **Unlimited (`None`)**, where 12 would sit below Premium's number or would cut the work the feature exists for:
  - `profile_links`: Premium 100. It was 300 at HEAD.
  - `soundcloud_import`: Premium 25.
  - `imagez_layers`: the same count is the number of DAW tracks, and a real session passes twelve.
  - `imagez_fonts`: unlimited already. Twelve would cap a font list StatZ could use in full.
  - `album_songs`: a deluxe album can pass twelve tracks, and a cap of twelve would split one album across two masters.
  - `anime_shots`: a MovieZ scene is about sixty shots. Twelve would be 96 seconds.
  - `clean_modes`: there are three ways to choose. Twelve would be a number nothing can reach.
  - `glow_colors`: unlimited already. The palette has 12 colours, so twelve would match it today and lock out any colour added later.

- **A number that stays**, where StatZ already held more than Premium and 12 would fall below Premium's number:
  - `embeds_per_post` 999 (Premium 15).
  - `widgets_open` 40 (Premium 12, so 12 would tie it, and a tie is not a ladder).
  - `KEY_TRANSCRIBE_DAILY_CLIPS` 300 (Premium 60) and `KEY_SPEAK_DAILY_CHARS` 100,000 (Premium 20,000).
  - `OCC_PROJECTS` 200 (Premium 20) and `OCC_PROJECT_FILES` 4,000 (Premium 400).
  - `lilith_taskz` `active_tasks` 1,000 (Premium 250). The owner's tier also falls through to 1,000.
  - `models.SUBMISSION_DAILY_CAP` 50 (Premium 15).

- **Keep the data.** A number moving never deletes anything. Each gate counts what the member already holds and refuses only a new one. `characterz` refuses a create once a member's `Character` rows reach `limit_for`, and `social.links_over_cap` lets a member keep every link past a ceiling while refusing additions.

- **Refusals read the same numbers.** `catalog.higher_tiers_keep(read, tier, verb, unit)` builds wording such as "Premium opens 6 a day, StatZ opens 12 a day" from the gate's own read, and says "as many as you like" only where the tier above is unlimited. `panez` uses it.

- **Energy on `/api/auth/me/`.** `MeView.get` passes the tier it already read into `energy_rate_per_hour(request.user, tier=...)`, so the membership row is read once. `accounts.tests.test_me_does_not_fan_out_queries` holds the whole request to ten queries or fewer.

- **Known gaps, reported and not fixed.**
  - `mangaz.MAX_CHARACTERS` is 10, and a page's cast is `min(facez_faces, 10)`. StatZ therefore gets 10 characters on a page, not 12. Premium gets 6 there, so the page ladder holds. The bound is the drawing's consistency, and raising it is Corey's call.
  - `characterz.CHARACTER_LIMIT` is Free 3, Premium 10, StatZ 12. Premium's 10 does not follow the 6 used elsewhere. It is flagged in the code and was left as it was.
  - `models.SUBMISSION_DAILY_CAP` (Free 5, Premium 15) and the OCC Premium values (20 and 400) are off Corey's rung and were left as they were.
  - The logged-out trial is `models.TRIAL_PER_BROWSER` = 2 a browser, unchanged from HEAD, and it is the frontend's "non-member 2". `TRIAL_PER_IP` (25) and `TRIAL_TAKES_PER_DAY` (200, a platform-wide pool) are abuse and cost ceilings, not tier numbers.

## Arsenal's Pro Tools edits are a few times a day, on every plan (Corey, Nov 2026)

`dawpro.py`, `DawProUse` (migration 0257), `GET/POST /api/economy/dawz/pro/`, `TIER_LIMITS["daw_pro_runs"]` = Free 3, Premium 6,
StatZ 12 in a rolling 24 hours, with a LadderZ row. Counted kinds are a closed list: consolidate, freeze, commit, crossfade, cuthits,
ripple, conform (Beat Detective's Conform to grid), warp (warp markers or Warp to grid, Elastic Audio), pitch (its own day). The edits run on the member's device; the server only holds the number, so this is a plan's shape, not a security boundary.
**A finished edit counts, a failed one does not** (the screen POSTs after success). **Never counted:** Unfreeze, Heal, Undo, Rec Safe,
Solo Safe, Spot, jumping to a hit — reversals, safety and navigation must never be gated. Costs no ⚡ 🍥 🏷️.

## Keep this take starts ticked on Premium and StatZ (Corey, Nov 2026)

`GET /api/<key>/coach/` serves `keeps_by_default` (Premium, StatZ and the owner tier true; Free false). The screen reads it rather than naming plans, and a
choice made on that device (`mcz_keep_take`) always beats it. Nothing is stored unless the screen sends `keep=1`, so the server's rules are unchanged
(storage cap, "a take that does not fit is still scored", never in a standalone shell). It is a CHANGE to what the privacy policy promised ("by default we
do not store the recording"): `public/privacy.html`, `play/apple-review-notes.md`, ReportTake's comment and RecentTakes' sentence changed with it.

## MembershipZ says what the plan did this month (`planmonth.py`)

`GET /api/economy/planmonth/`: takes the coach scored in 30 days (per coach, and which coaches have the three a month card needs), included Opus takes
used, Pro Tools edits and pitch changes, storage in use against the plan's number. Every figure is a count of rows that already exist; nothing is
estimated or a model's opinion, and it changes no price or score. It deliberately does NOT rebuild the per-coach month card (`takescorez.recap`,
`recap/share/`) — that already existed, inside each coach's progress panel with nothing pointing at it; this names which coaches have one so the
member can open it.

## Thorough forecast: more sessions raise it, more lifts cannot

Corey asked for the coach to add exercises until a routine's Thorough rating is as high as it goes. It cannot, by
construction: a lift in the routine that was not logged in the window counts as 1 (`routine_coach_ratings`), so adding
lifts only drags the mean down. Stamping a 10 would be the substance rule's failure; the answer is the forecast.
`GET /api/economy/bodiez/routines/<id>/thorough/` (`thorough_forecast`) is `thoroughness()` itself run on "K more
sessions": each on a new day, the routine's own planned sets per lift, shown twice, weights HELD (tops out at 9, the
progress part is worth 0.67) and every lift going UP (the only way to a 10). It also serves `top_at` (first K that reaches
10 going up, or None), and the caveat says the window is still the last 28 days and that adding lifts does not help.
Free, read-only, own routines only. `test_bodiez.ThoroughForecastTests` pins that it agrees with the rating it starts from.

## Brolic is BodieZ's rating; Thorough is only the title from 6.9 (Corey)

Every user-facing string for the lift / routine / muscle rating says **Brolic** (`RATING_CAVEAT`, `coach_why`, the AI read,
`PLAN_CAVEAT`). Code names (`thoroughness`, `coach_rating`, the `thorough` key) are unchanged on purpose: renaming keys would
blank a live client. **Thorough** stays the badge-ladder name and means 6.9 or more and nothing below it
(`thoroughz.title_for(exact)`); routine rows carry `coach_exact` and `coach_title`. COREY_VOICE.txt PART 8b still says
"Thorough is the word for every rating" and is now out of date for BodieZ.

`GET bodiez/routines/<id>/add-lifts/` (`add_lifts_preview`) is the add-exercises preview. A lift never logged counts as 1, so it
lowers Brolic; a lift the member already trains carries its own rating and can raise it, so those come first. The pick stays
inside the muscles the routine already works, fewest-covered first, accessible lifts only, nothing repeated. Each option is run
through `routine_plan.polish`, so its Plan score and `exercises` list are exactly what Apply (the routine PATCH) saves.
Read-only and free; `test_bodiez.AddLiftsPreviewTests`.

### The Brolic badges now pay Corey's royalty formula, gated on outside raters (Corey, Dec 2026)

Corey: apply the royalty bonus to each badge by its score. Each ladder rung carries `royalty_bonus_pct` = (floor − 5) × 10%,
the same `royaltyfactor.curve`: **Thorough 6.9 = +19%, Decent 7.5 = +25%, Legendary 8.9 = +39%, Supreme 9.4 = +44%,
Perfect 9.9 = +49%** (`test_thoroughz` derives them from `TIERS`, so a moved floor fails). The bonus is added to a credited
person's share in `accrue_playlist_royalties_for_date`, after the rating factor and the skill haircut
(`royaltyfactor.with_badge_bonus`), and **only on a track `MIN_RATERS` (5) people outside the credits have rated**
(`post_factor(...)["applied"]`). That gate is the answer to this file's older "a rating that paid would be worth faking",
which this REVERSES for these five badges: the number is self-reported training logs, so the gate is the only thing between a
logged session and a payout. It is read from the held badge (`badge_effects`), never stored, so a lapse takes it with it.

- **It is ADDED to the track's rating factor, not multiplied** (Corey asked for the cap): a track's multiplier is
  `factor + pct/100`, at most 1.5 + 0.49 = 1.99, under `BADGE_STACK_MAX` (2.0). Multiplying would have reached 2.24. The bonus
  is `pct` of the share as it would be at the base rate (`with_badge_bonus(..., factor)`), so it still scales with the
  credited person's skill haircut. Watch `badge_bonus_cents` in the accrual summary.
- It is new money (a bonus, not a redistribution), so the platform pays it. It never touches Energy, SpinaZ or price.
- A hidden badge still pays: the bonus reads the held badge, not the visible one.
- Served: `GET /royalty/ratings/` carries `badge_rule` and `badge_bonus_pct` (the caller's own).

## Parts of a track: rated one by one, paid one by one (Corey, Dec 2026)

`postparts.py`, `PostPart` (migration 0260, additive), `GET/PUT/DELETE /api/economy/postz/<id>/parts/`. The author splits a
track into named parts (Verse, Chorus...), says who made each, and listeners rate each part as `part:<id>` through the ordinary
`social/rate/` path, as well as rating the whole track. The royalty then follows the parts:

- **The pot is split across parts by length** (equally when any part has no times), **each part's slice moves by ITS OWN
  outside median** (`royaltyfactor.curve`, once `MIN_RATERS` outsiders have rated it), and the slice is split equally between
  the people credited on that part. **A part nobody outside has rated follows the track's rating**, so a half-rated track is
  never half-paid.
- **A part's own rating REPLACES the track's for that part, it does not stack** (the same reason a rated collab split skips
  `skill_haircut`: paying one listening twice). A track with parts skips the per-skill haircut for the same reason.
- **The Brolic badge bonus is per part**, gated on that part's outside raters (or the track's while the part has none),
  added to that part's factor like everywhere else.
- **Who may rate**: not anyone credited anywhere on the track (`post_interaction_block`), plus the track's own listen
  requirement and unlock. Credited people are never "outside", so they cannot lift their own part.
- **The structure locks once any part has been rated** (409), so credits and cuts cannot be changed after the room has judged
  them. Credits can only be people already credited on the track (author + contributors); empty means the author.
- `parts_n` rides every post (one batched count per list). A track without parts pays exactly as before; the whole-track
  path is untouched. **Not decided here:** a part's slice never moves between parts (no redistribution), and the original
  author's cut on a cover still comes off the pot first. `test_postparts` pins all of it.

### Parts need 3 raters, and the AI coach counts as 3 (Corey, Dec 2026)

`postparts.PART_MIN_RATERS` is 3 (the whole track still needs `royaltyfactor.MIN_RATERS`, 5: only parts were asked about). The
AI coach counts as `COACH_VOTES` (3) raters for a part when a credited member who let it count (`coach_counts_for_skillz`, the
same opt-in as skill ratings, because it can lower a rating) has a coach reading of THIS track (`TakeScore.ref == "post:<id>"`,
their latest). The coach's score is added to the people's scores as three copies before the median is taken, so it adds to
people and never replaces them, and **it alone satisfies the minimum**. It is the coach's score for the whole take, not for the
part alone, and the screen says so. A part with its own rating is paid by it whether the track is rated higher or lower
(`PartBeatsTrackTests`); a part with too few raters follows the track. The badge bonus gate is the same: the part's own count.

## The Play bundle is THIS repo's Android build, and it builds again (Dec 2026)

There were two `.aab`s. The frontend's Capacitor workflow published one labelled "for uploading to Google Play" that Play refuses
on two counts: it was signed with the DEBUG key, and it targeted API 34. It no longer makes one. The Play bundle is `android/` here
(the Trusted Web Activity, four flavors), the build that was designed for Play (`GOOGLE_PLAY.md`).

- **Every Android run since Nov 20 failed** before producing anything: `androidx.health.connect:connect-client:1.1.0` (the steps
  screen) needs AGP 8.9.1+ and compileSdk 36, and the project was on 8.7.2 / 35. It is AGP 8.11.1, compileSdk 36 and targetSdk 36
  now (36 is also what Play requires of uploads from Aug 2026). Gradle 8.14.3 was already new enough.
- **The steps screen had never compiled**: `AggregateGroupByPeriodRequest` takes `timeRangeSlicer`, not `timePeriod`. There is no
  Android SDK in these sessions (dl.google.com is unreachable), so CI is the only compiler: dispatch the workflow on the branch
  (`gh api -X POST repos/ctkoth/music-connectz-backend/actions/workflows/android.yml/dispatches -f ref=<branch>`) before merging.
- **Every bundle so far was unsigned** (the run printed "Bundles are unsigned"). Signing needs the four `ANDROID_*` secrets in
  `GOOGLE_PLAY.md` section 4 — an upload key only the owner can make and store. When they are set, a build from `main` publishes the
  signed bundles to the `aab-latest` release (`MusicConnectZ.aab`, `BodieZ.aab`, `IntelligenceZ.aab`, `SkillZ.aab`); unsigned ones are
  never published there. The frontend's desktop ".aab" link points at that address.

## CI ran on Python 3.11 and the code stopped importing there

`dawpro.py` used a nested same-quote f-string (`f"...{"pitch changes" if ...}..."`), valid from Python 3.12 only. Production runs
newer and was fine; CI runs 3.11, where `urls.py` failed to import, so **CI was red on every push from Nov 30** and no test ran there.
Fixed by moving the expression to its own line. CI stays on 3.11 on purpose: it is the floor that catches this. A red CI on main is a
signal to read, not background noise.

## BodieZ lift progress, an estimated max, and tape measurements (Dec 2026, against Jefit)

`bodiez_lifts.py`. `GET bodiez/lifts/` lists the lifts a member has logged (one grouped query); `GET bodiez/exercises/<id>/progress/`
is one lift over its FINISHED sessions (newest `MAX_SESSIONS` 200), per session: sets, reps, volume, the top set and an **estimated
1-rep max** (Epley, weight × (1 + reps ÷ 30)), plus the bests. A one-arm lane is its own series (`?side=`); somebody else's custom
exercise is a 404.

- **The e1RM is an estimate and is labelled one** (`E1RM_RULE`, served): only from sets of 1 to 12 reps (`E1RM_MAX_REPS`), never from a
  bodyweight set, None when no set qualifies. It sits beside the heaviest set actually lifted, never in place of it. It is arithmetic
  on logged sets, so it measures what was lifted, and it is not used by Brolic, a badge, a record or anything that pays.
- **Measurements** (`BodieZMeasurement`, migration 0261, additive): eight tape spots (waist, chest, hips, neck, upper arm, forearm,
  thigh, calf), stored in cm (5-300, one decimal), shown in inches when the member's unit is lb (the frontend converts). Private to the
  member, never rated or compared, **never turned into a body-fat figure or a weight** — the same line LookZMaxZ draws on body shape.
  Deleting one is the member's; account deletion cascades. Progress photos were deliberately not built: a photo of a body is the
  most sensitive thing this app could hold, and nothing about it is needed to see a waist get smaller. The privacy policy,
  `delete-account.html` and `play/bodiez/data-safety.md` (frontend) name measurements.
- Free; nothing is spent or earned. The plate calculator and the % table are the frontend's (`src/liftMath.js`), on the device.

## Warm-up, drop and to-failure sets: a label the member gives, and a warm-up measures nothing

`BodieZSet.kind` (migration 0262, additive, `varchar(7)`; the longest key, `failure`, is 7): `""` working, `warmup`, `drop`,
`failure`. `bodiez.SET_KINDS` is the list and `SET_KINDS_NOTE` the rule, both served on GET `bodiez/exercises/`. Set on the live
POST, on a past or edited workout (`clean_set_rows`, which returns a 6-tuple now), and relabelled on the open session with PATCH
`sessions/<id>/sets/<set_id>/` (only the label moves). Nothing infers a kind.

- **A warm-up is left out of everything that MEASURES, and kept in the session's totals.** Out: records (it neither sets one nor is
  the bar to beat), Brolic and the Thorough badge (`lift_thoroughness` and `muscle_coach_ratings` drop it, so the badge, BodyMap,
  the LookZMaxZ body card and the AI muscle read follow), plan completion (`_report` counts working sets and serves
  `warmup_sets`), lift progress and the estimated max, goal bests, the progression read, "last time" (which the weight box opens
  on) and the AI's history. In: session volume, sets and reps, because the weight was lifted. That is why it is filtered in the
  two shared rating functions rather than at a dozen query sites: a new reader of those gets it free.
- **Drop sets and sets to failure are working sets.** They are labels for the member and the AI read (`_set_text` says them).
- **A mislabelled set can only take a set OUT of a measurement, never put a weight in one** — the safe direction for a label anybody
  can set. `test_bodiez_set_kinds`.

## Shared routines: publish one, browse and copy others' (Jefit's community routines)

`bodiez_shared.py`, migration 0263 (additive: `BodieZRoutine.published_at`, `copied_from`, source label `shared`). **Not the share
CODE** (`bodiez.BodieZRoutineShareView`, a signed 30-day code one person pastes into ImportWorkouts) — that stays. This is the list:
`POST/DELETE bodiez/routines/<id>/publish/` (GET serves `SHARE_NOTE`, which the screen confirms before publishing),
`GET bodiez/routines/shared/?q=&muscle=&goal=&sort=popular|new`, `POST bodiez/routines/shared/<id>/copy/`.

- **What is shown is said first**: handle, title, note, lifts with sets and reps. **Never weights** — a weight is a fact about the
  author's body, not a plan for anyone else — and never the author's own custom lifts (counted as `left_out`, named on screen).
  A superset whose partner did not come across loses its label (`valid_groups`).
- **Same age group, blocks both ways** (`may_contact`'s wall: a known minor sees minors' routines, everyone else adults'). The list
  reads the newest `SCAN` (500) published routines and filters in Python, because "is a minor" is `profile_is_minor`, not a column.
- **"Copied by N" is derived** (distinct OTHER members whose routine's `copied_from` points here) and ranks the list; it pays
  nothing, so a second account moving it buys nothing. Every row carries `report: routine:<id>` for the moderation queue, because
  a title and a note are text a stranger reads.
- A copy is the copier's own routine, private until they publish it; taking the original down or deleting it leaves every copy.
- **Found on the way:** the share-code redeem (`BodieZRoutineRedeemView`) copies the author's `weight_kg` rows as they are. Left
  alone: a code is handed to one person on purpose (a coach to a student), unlike a public list. Free; nothing is spent.

## Parcel Primate wave 1 (against Mailchimp): drafts, schedules, templates, preview, clicks by people

`parcel.py`, migration 0264 (additive; existing campaigns get `status="sent"`, `sent_at=created_at`). The module
docstring has the rules; the short form:

- **A draft holds nothing; a scheduled send holds its place** in the week (`quota_for` counts sends by `sent_at` plus
  everything waiting), so nobody can schedule past their week and find out when it silently does not go. Moving a
  scheduled send needs no second place.
- **Scheduled sends go out at the hourly cron** (`send_scheduled_parcels`, added to the cron's startCommand) **or when
  the sender opens Parcel Primate after the time** (`send_due(user)` on GET). A conditional update claims each row, so
  the two can never send one twice. A send that throws goes back to the drafts with `fail_note` and a notification.
  Up to an hour late, and the screen says so before the button.
- **Results are people who clicked, never opens.** Links in DMs and emails go through `parcel/c/<signed lid.uid.via>/`:
  one `ParcelClick` per person, link and door, then a redirect to the URL the campaign stored (signed and pointing at a
  row, so not an open redirect). Links in the public post are left as typed. The sender sees counts only. Email
  scanners can inflate email clicks, which the served `clicks_note` says. The privacy policy names this.
- **Templates are `TIER_LIMITS["parcel_templates"]` (3 / 6 / 12, LadderZ row)**; saving over a name is always allowed.
- **The preview is built by `dm_text` / `email_text`, the functions the send uses.** Links in scheduled sends point at
  `API_PUBLIC_URL` (the cron has no request). Tested on SQLite and Postgres (`test_parcel_wave1`).

## Parcel Primate wave 2: segments of your followers, and an A/B subject line that only names a winner it can back

`parcel.py`, migration 0265 (additive: `subject_b`, `variant_counts`). The docstring has the rules; the short form:

- **Every segment is a slice of FOLLOWERS** (`_segments`): new (followed in the last 30 days), commenters (commented on your
  posts in the last 30 days), collaborators (on a collab deal with you, not cancelled). Following is the consent a campaign
  rests on, so a commenter who does not follow is in no segment. **No "people who clicked last time" segment**: messaging
  exactly the people a click revealed would undo "numbers, never who". Labels and meanings are served as `audience_info`.
- **A/B splits the DMs and emails, never the post** (it has one title, A). `variant_of` is a hash of campaign and person, so
  it is about half each, fixed, and stores no per-person row; `variant_counts` is how many each went to. Post-only + B is a
  400. A B equal to A is dropped. Free at every tier.
- **The verdict is a two-proportion test at 95%, after `AB_MIN_EACH` (30) people each** (`ab_verdict`): "too few to tell",
  "no clear difference" or "Subject X is ahead". Never a winner from a gap chance would make, and nothing is sent to the
  winner automatically. `AB_NOTE` says all of this before the box is ticked.

## Sonday wave 2: a card carries both ends of its span, and an undated card is never given a day

`SondayCard.start_date` (migration 0266, additive, a DateField). The Table, Timeline and Calendar views are the frontend's. The
server holds the dates, refuses a span that ends before it starts, and serves the four views with their rule (`VIEWS`, `VIEWS_NOTE`
on `sonday/meta/`).

- **A start after the due date is refused, never swapped.** Swapping would put a date on the card that the member did not type.
  A PATCH that names only one end is checked against the stored other end (`_clean_card_fields(..., card)`), so moving the due date
  before an existing start is refused too. Clearing the start frees the due date.
- **No date is a state, not a default.** A card with neither date has no place on a timeline or calendar, and the screens list it
  under "No date". A due date alone is one day. A start alone is an open bar.
- **Unparseable dates are a 400**, including ones that only look like dates (2026-13-40). Before this, `parse_date` raised on those
  and the error surfaced as a 500.

## Sonday wave 3: automations — a rule acts for its author, and a rule never sets off a rule

`sonday_auto.py`, `SondayAutomation` + `SondayAutomationRun` (migration 0267, additive), `GET/POST /sonday/<id>/automations/`,
`PATCH/DELETE .../<rid>/`. WHEN a card is added, moves into a column, is due today or is overdue, DO one thing: tell someone on the
board, move it, colour it, or set its due date N days out.

- **Closed lists, checked against THIS board** (`clean_rule`): a column of the board, a person on it, a colour from `COLORS`, 0-365 days.
  No typed rules. A move-into-the-column-it-just-landed rule is refused.
- **Automations are StatZ's (Corey's rule)**, for whoever the rule acts for: its author. Without StatZ (or the sample) it RESTS — kept,
  listed with the reason, and it runs again when StatZ is back. Pausing and deleting are free; restarting needs StatZ and makes the
  restarter the author. `statz_trial` feature + driver `sonday_automations`.
- **Never a chain.** `on_event` compares every rule with the column the PERSON moved the card to (`origin`), not the column the previous
  rule left it in; what a rule does is logged with its id and fires nothing. Found by a test: re-reading the card after rule 1 made rule 2
  match and loop.
- **A notification reaches only people on the board**, checked when made and when fired.
- **Date rules fire once per card per due date** (`SondayAutomationRun`, unique); swept by the hourly cron (`run_sonday_automations`,
  in `render.yaml`) and whenever the board is opened. Calendar day is the server's (UTC), said on screen. The create is in its own
  `atomic()` so the duplicate is an answer, not a broken transaction.
- Spends and earns nothing (a test fails if it names a spend primitive); at most `MAX_PER_BOARD` (25) rules, the engine's bound, not a tier.

## Sonday wave 4: a board's own fields, and notes that can @mention — closed kinds, the owner's plan, one sentence for "can't be reached"

`sonday_fields.py`, `SondayField` + `SondayComment` + `SondayCard.field_values` (migration 0268, additive),
`GET/POST /sonday/<id>/fields/`, `PATCH/DELETE .../fields/<fid>/`, `GET/POST /sonday/cards/<id>/comments/`,
`DELETE .../comments/<cid>/`. The board read carries `fields`, `field_quota`, `field_summary` and `people`; a card carries
`values` and `comments_n` (one batched count, and the board read costs the same for one card or many — pinned).

- **Six kinds, closed** (text, number, pick-one, person, yes/no, date), checked against THIS board: an option from the list, a person
  ON the board, a finite number under 10^12, a real date. The kind is fixed once made — changing it would reinterpret every stored value.
- **How many is the board OWNER's plan** (`FIELDS`: Free 3, Premium 6, StatZ 12, a LadderZ row). An editor on a StatZ member's
  board does not lift a Free owner's ceiling, and over the ceiling every field stays; only a new one is refused.
- **A value the field no longer accepts is not served, never remapped** (a person who left, an option taken away). The stored value
  stays until somebody edits it. Deleting a field prunes its values, so an old id can never be read as a new field's.
- **The summary is the server's arithmetic and says how many cards it covers** ("2 of 3 cards · total 12.5"), so a total of three
  numbers is not read as the board's.
- **A mention reaches only people ON the board, and everybody who can't be reached gets the SAME sentence** — not on the board and
  blocked read identically, so a note can't be used to learn who is a member or who has blocked you. At most `MAX_MENTIONS` (10) are
  told per note; the author is never told. An email address is not a mention (`(?<![\w.])@`).
- **Notes go with their author** (CASCADE) rather than leaving a name-less thread; editors and owners write, viewers read, the author or
  the board's owner deletes. There is no edit: a note that changed after somebody was told about it is a different note. Spends and
  earns nothing (a test fails if the module names a spend primitive).

## Sonday wave 5: forms that make cards, a dashboard that counts them, and the people list fixed

`sonday_forms.py`, `SondayForm` + `SondayFormEntry` (migration 0269, additive), `GET/POST /sonday/<id>/forms/`,
`PATCH/DELETE .../forms/<fid>/`, `GET/POST /sonday/forms/<token>/` (the fill), `GET /sonday/<id>/dashboard/`.

- **A form is a link.** Anyone signed in who holds the token answers a few questions and a card lands in the column the
  board chose (the first column if none, or if that column was deleted). The questions are a CLOSED list of targets — title,
  details, due date, or one of the board's own fields — and **a person field is never one** (it would ask who is on the
  board). The title is always asked and always required. A required yes/no must be ticked (`must_tick`). A question whose
  field was deleted is dropped from what is served and counted in `questions_dropped`, never guessed at.
- **ONE sentence for every way a link can fail** (`CLOSED`, 404): unknown token, switched off, deleted board, blocked either
  way with the owner, or `may_contact` false (no adult-to-minor channel). A link cannot be used to learn which boards exist,
  who blocked whom or who is under 18. Rotating the token (`rotate: true`) is how a link that got around is killed.
- **Cost and gain are on the screen before anything is sent** (`cost`: free, and your username goes with it; `failed`: a
  refused answer sends nothing). The owner's username is shown to the submitter, so they know who receives it.
- **Two abuse ceilings, which are not plan numbers**: `PER_PERSON_DAILY` (5) answers per person per form in a rolling 24h
  and `PER_FORM_DAILY` (100) in total, counted under `select_for_update` so two presses at once cannot both pass. The owner is
  notified of the first `NOTIFY_FIRST` (5) answers a day only. A card from a form fires the board's "added" automations like
  any other, and its activity carries `details: {via: "form"}`.
- **How many forms is the board OWNER's plan** (`FORMS`: Free 3, Premium 6, StatZ 12, a LadderZ row). Over the count every
  form stays; only a new one is refused. Owners and editors manage forms; a viewer gets 403 and a stranger 404.
- **The dashboard is arithmetic, never a score.** The date buckets PARTITION the cards (finished + overdue + due this week +
  due later + no date = total, and `partition_total` is served so a reader can check). "Finished" is the one assumption and it
  is stated in `dates.rule`: a card in the board's LAST column when it has two or more (a one-column board has nothing
  finished). Server date (UTC), said so. Created and moved counts are rows that exist (`moved` from the activity log, deleted
  cards excluded); each field figure says how many cards it covers. No velocity or productivity number: that would be a
  completeness metric dressed as a measurement. A member's by-person breakdown of a person field is for members only.
- **The wave-4 gap, closed.** `people` (the board's usernames) and person-field values were served to anybody who could
  open a PUBLIC board. `Ctx.for_user` gives a stranger no names: the board read, the card list, a single card, the
  comments' people list and the dashboard all go through it. Members (owner, editor, anyone invited, viewers included)
  are unchanged. `board_dict` without a ctx now names nobody, so a new caller fails closed.

## Parcel Primate wave 3: sequences — a welcome that goes to each new follower by itself, and only to people who chose to follow

`parcel_sequences.py`, `ParcelSequence` + `ParcelSequenceRun` (migration 0270, additive), `GET/POST /parcel/sequences/`,
`PATCH/DELETE .../<id>/`, `POST .../preview/`, `GET/POST .../stop/` (the recipient's link). Mailchimp's automations:
WHEN somebody follows you, send step 1 (now or N days after), then up to two more.

- **It acts for its owner, so it is StatZ's** (Corey's rule), `statz_trial` feature + driver `parcel_sequences`. Making one
  and turning one on need StatZ or the sample; one made in a sample is kept and RESTS when it ends (state `resting`, with the
  reason, and it runs again when StatZ is back). Pausing, editing and deleting are free at every tier.
- **Only people who follow AFTER it is turned on.** `enabled_at` is the line, and turning it off and on moves the line, so
  nobody who followed while it was off gets a stale welcome later. Following is the consent; nothing reaches back.
- **Enrolment is derived from the follow table** (`enroll`), not from a signal, so no call site that makes a follow can forget
  it. One run per person per sequence for life (unique), so unfollowing and following again does not restart the welcome.
- **Every step is rechecked when it GOES** (`process`): still following, neither blocked, `may_contact` (the age wall), and not
  more than `STALE_HOURS` (48) late. Otherwise the run stops with its reason (`unfollowed`, `blocked`, `age`, `lapsed`). A welcome
  two weeks late is not a welcome, so a step is never sent late to catch up.
- **At most once.** The step is claimed (the run moves on) BEFORE it is sent, by a conditional update, so two sweeps or a crash
  can never send one twice. Cost: a step whose send then failed is lost rather than repeated. `sent` records the steps that
  actually went and the screen counts those, never the ones planned. An email step to somebody who has not turned campaign email
  on goes nowhere and is not counted.
- **The person who gets it can stop it.** Every DM ends with a signed one-click stop link (GET shows a button and changes
  nothing, POST stops this sequence for this person: scanners open links). Email carries the same List-Unsubscribe every
  campaign email does and goes only to people with `campaign_email` on. Same sentence for a bad token, 400.
- **Counts, never names.** `stats` is enrolled / active / done / stopped (by reason) / sent per step. Who is on it or stopped
  it is not served. Links in a sequence are left as typed and not counted (a campaign's click counts hang off the campaign row;
  a second table was not worth it for wave 3) and the note says so.
- **It does not use the weekly campaign count** and spends nothing (a test fails if the module names a spend primitive): it can
  only reach somebody who just chose to follow, and at most `MAX_STEPS` (3) messages each, once. The 12 sequences a member may
  hold (`MAX_SEQUENCES`) is the engine's bound, not a tier number, and that is why there is no LadderZ count row; the StatZ row
  comes from `statz_trial.FEATURES`.
- **Editing the steps re-times whoever is waiting** (`_retime`): their next step is due at joined time + the new day; a person who
  has nothing left is finished.
- Runs hourly (`run_parcel_sequences` in `render.yaml`) and when the owner opens the screen, so a step goes up to an hour after
  its time, and the note says so. Tested on SQLite and Postgres.

## Parcel Primate wave 4: merge fields that are facts the reader already shows, and groups that can only be narrower than "followers"

`parcel.py` (`merge`, `merge_problem`, `ParcelGroup` / `ParcelGroupMember`, migration 0271 additive), `GET/POST /parcel/groups/`,
`GET/PATCH/DELETE /parcel/groups/<id>/`, `GET /parcel/followers/?q=`. The campaign GET carries `groups`, `group_limit`,
`groups_note`, `merge_fields` and `merge_note`, and each group is also a key in `audiences` and `reach` (`group:<id>`).

- **Three fields, all of them things the reader already shows**: `{username}`, `{following_since}` (month and year, off the
  `Follow` row, or the run's `joined_at` in a sequence) and `{sender}`. No first name, no place: those sit behind a member's own
  visibility settings, and a sender who follows them has not been given leave to print them in a message under their own name.
  Adding a field is a change to `MERGE_FIELDS`, and the question to answer first is "does every reader already show this to
  everyone?".
- **Filled in per reader at send time** in the DM, its notification, the email subject and the email body, in campaigns AND
  sequences. The preview is filled in with a real reader of that audience (`sample_reader`) and says which, so it is the send;
  with nobody to show, or in a sequence (whoever follows next is not here yet), it uses the stand-in "sam" and says it is an example.
- **A public post has no single reader**, so `{username}` / `{following_since}` in a campaign that includes the post are refused
  with the reason (`merge_problem`). `{sender}` is fine there and is filled in.
- **An unknown field-shaped word (`{first_name}`) refuses a send or a schedule, and a sequence save**, instead of reaching
  thousands of people with its braces on. A draft may hold it. Braces that are not a lowercase word (`{A, B}`, `{1}`) are never touched.
- **A link with a field in it is not counted**: it differs for every reader, so there is nothing to count.
- **A group is a list the sender picks by hand, only from current followers** (a non-follower and a blocked person read the same
  in `refused`). It is reached only while the person still follows and no block stands (`_group_ids`), so it can only be narrower
  than "followers" and consent is never widened. `held` and `reachable` are both served so a shrunken group says so. The member is
  not told; the sender's label is theirs alone, and it cascades with either account.
- **Another member's group is "not yours"** (404, and an invalid audience on a send), never "forbidden".
- **How many groups is the plan's** (`TIER_LIMITS["parcel_groups"]`: 3 / 6 / 12, owner unlimited; LadderZ row). Over the count every
  group stays; only a new one is refused. A group holds at most `MAX_GROUP_MEMBERS` (500), the engine's bound, said in `refused`.
- Spends and earns nothing (`SpendsNothingTests`). `ParcelCampaign.audience` is `varchar(16)`; `group:` plus nine digits fits.

## Parcel Primate wave 5: results over a window, and a file of them — counts of people, a "best" that is a fact, and no net follower claim

`parcel.py` (`_report`, `report_for`, `ParcelReportView`, `ParcelExportView`), no migration: everything is derived from rows that
already exist (`ParcelCampaign`, `ParcelLink`, `ParcelClick`, `Follow`, the sequence runs). `GET /api/economy/parcel/report/?days=7|30|90|all`
and `GET /api/economy/parcel/export/?file=csv|json&days=…` (answers `{filename, content_type, text, count}`; the screen makes the file).

- **The window is a closed list** (`REPORT_DAYS`); anything else is 30. A draft or scheduled campaign is not a result. Free, spends nothing
  and writes nothing (`test_parcel_wave5` fails if the block names a spend primitive or a write).
- **Counts of people, never who.** Totals, a bucket per day (a week) or per week (longer, every bucket present so a quiet week is a visible
  zero), every campaign with its doors, reached, clicked and per-link counts. No open rate, same as `CLICKS_NOTE`.
- **`pct` is None, never 0, when there is nothing to divide** — no tracked link, or nobody reached. A link nobody clicked is a real 0.0.
  `reached` is the larger of messaged and emailed (a DM goes to the whole audience, an email to some of it), so it is how many different
  people had a link put in front of them. The totals' rate sums only the campaigns that carried a link.
- **"Best" names a fact, not a verdict** (`best`, `BEST_NOTE`): the highest click rate among campaigns that reached at least
  `BEST_MIN_REACHED` (30) people and carried a link; None otherwise. It says in its own note that it is which was clicked most, not which
  was best written, and that one send is not a trend. Cost: a small list of sends rarely names one.
- **Followers gained is `Follow.created_at` in the window and nothing more.** Unfollows are hard deletes, so there is no net figure and the
  served note says so; a follow is never credited to a campaign (no attribution exists to back it).
- **Sequences are all-time counts** (`stats_for`), labelled as such: a sequence runs for as long as it is on, so a window would mislead.
- **The export is not the screen's fifty.** The screen lists `REPORT_CAMPAIGN_CAP` (50) and says how many more; the file carries the window
  up to `EXPORT_CAP` (500). Formula-safe cells through `takescorez._csv_safe`, the one implementation (a subject is member text). An
  untracked campaign leaves the click cells blank rather than 0. Nobody's username or address is in either file.
- **The file parameter is `file`, not `format`.** DRF reads `?format=` itself and answers 404 to a renderer it does not have (csv).
- Each row carries `open_in` back to the composer (cross-pollination); the screen lands on `parcel-compose`.

## BudgetZ wave 1: fix a line, bring a bank's file in by hand, take it all out, and see this month against last

`budgetz.py`, no migration (everything rides the existing `BudgetLine`). `PATCH budgetz/line/<id>/`, `POST budgetz/import/`,
`GET budgetz/export/?file=csv|json&month=YYYY-MM|all`, `GET budgetz/compare/?month=`, and `q` / `category` / `kind` on the
main GET. Free at every tier and spends nothing (a test fails if the module names a spend primitive); only the Stripe bank
link is StatZ's, as before.

- **A line you typed is yours to change in full; a line that ARRIVED keeps its amount, date and direction.** Bank, CSV and
  Music ConnectZ lines can be re-filed (category) and re-noted, nothing else (400 with `ARRIVED_NOTE`). A total that no longer
  matches the bank is not a budget, and the bank sync used to file every line under "Other" with no way to fix it. A move into a
  month already at `MAX_LINES_PER_MONTH` is refused.
- **CSV import always previews first** (`dry` defaults true; only `dry: false` adds). The preview names how many were read, how
  many are new, how many are already in, the money in and out, the first eight lines as parsed, and which way the signs were read
  (`negative_is_expense`, one switch). A bank that writes spending as positive numbers is caught before 400 lines are filed
  backwards. Rows it could not read are counted and named (`rejected`, first 20) — never dropped quietly.
- **A re-import never doubles, and two real $4 coffees stay two.** `ext_id` is a hash of date, signed amount and note plus the
  row's count within the file. Cost, said on screen: a line you delete comes back if the same file is imported again, the same
  as a bank line.
- **Dates**: ISO is read as ISO; anything else as US month/day/year (shown in the preview so a wrong guess is visible). Years
  outside 1990..next year are refused. Columns are found by name (date; amount, or debit and credit; description; category), so
  there is no mapping screen. A header row is required. 500 KB and 2000 rows per import, said when exceeded.
- **Export is the import's own columns**, so a file leaves and comes back. A cell that starts like a formula is made a literal
  through `takescorez._csv_safe` (a note is text from a bank). Stored text is NOT altered on import, only on the way out. The
  parameter is `file`, not `format` (DRF answers 404 to `?format=csv`).
- **Compare is subtraction, and `prev` is None when last month has nothing in it** — a comparison against an empty month is not a
  comparison. Categories are ordered by the size of the move, either direction. The note says higher is not good or bad.
- **Search narrows the lines, never the totals.** In / out / left are the month's whatever is being looked for; the response says
  how many lines matched out of how many.

## BudgetZ wave 2: bills and pay that repeat — declared once, posted when due, and the tier buys not having to press

`budgetz_rules.py`, migration 0272 (additive: `BudgetRule`, `BudgetRulePost`, `BudgetPrefs`). `GET/POST budgetz/rules/`,
`PATCH/DELETE budgetz/rules/<id>/`, `POST budgetz/rules/<id>/post|skip/ {on}`, `POST budgetz/rules/post-due/ {month}`,
`PUT budgetz/rules/auto/ {on}`. The module docstring has the rules; the short form:

- **A rule is a declaration and makes nothing by itself.** "Rent, $900, monthly on the 1st." No rule is ever suggested from what a
  member spent, and no amount is guessed; a bill nobody declared is not here. A line exists only when the member posts an occurrence
  (one press, free) or, on StatZ, lets it post itself.
- **What is still due is arithmetic**: the declared amounts of this month's occurrences that are neither posted nor skipped, and
  `left_if_posted_cents` = the month's left with each posted at its declared amount. The note says "if each one is posted at its
  amount". A rule's amount is never the real bill, so a posted line (source `rule`) is editable in full (`PATCH line` treats `rule` like
  `manual`, not like an arrived bank line) and the rule is not changed by editing a line.
- **Handled is remembered** (`BudgetRulePost`, unique by rule and date). A deleted posted line stays deleted and a skipped occurrence is
  never posted; without it, auto-posting would bring back every line a member removed on the next open. Two presses at once post once
  (the ledger row is the lock, inside the same transaction as the line). A full month refuses and leaves no ledger row.
- **Only what is due is posted** — dated on or before the server's UTC today. A later occurrence is not money spent, so posting it
  would make left read lower than it is. Auto never posts a future month.
- **Auto-posting is StatZ's** (Corey's rule: what acts FOR a member). `can_link` (the real tier, not the sample — like the bank link,
  so `statz_trial.DRIVERS` has nothing to name) gates turning it ON; turning it off is always allowed. It runs when the member opens
  BudgetZ (a write on a read, swallowed so the screen can never fail on it). A lapse keeps the rules and the setting and rests, and
  `auto_note` says so ("rests until you have StatZ again").
- **A day a month doesn't have is that month's last day** (the 31st in April is the 30th); weekly rules fall on a weekday (0 Monday).
  Deleting a rule keeps every line it made. At most `MAX_RULES` (50) rules, the engine's bound — not a tier number, so no LadderZ row.
- Spends and earns nothing (`FreeTests` fails if the module names a spend primitive). Tested on SQLite and Postgres.

## A fresh coach result offers "Post it" first, the same door the history row has

Before this the result's `exports` carried only the writer's door, and "Post it — score & feedback" (`takescorez.post_take_door`, kind
`post_take`) lived only on the history row — so a member who had just scored a take and wanted to put it somewhere had to leave the result
and find the take in the history. `vocalcoach` now puts that door FIRST in `exports` when the take was scored (`overall` is not None), then the
writer's. It is the history's own door, not a second one: free, the member ticks what goes in, one of the day's submissions, and its note says
before the press whether the recording goes with it (a take is playable by link only when it was kept). A reference listen and a radar read still
record nothing, so they have no take to post and get no door — a post of somebody else's performance, scored under the member's name, is not built.

## "Not me": a past take can be left out of the member's own scores (`TakeScore.not_mine`)

Corey: past scores can be marked not-me so they don't affect his score. `whose is this file?` (the reference listen) covers a take BEFORE it is scored;
this covers one already in the history, and the fresh result too. It is a **declaration** — nothing can tell whose voice is on a file — and it is reversible.

- **One flag, one default manager.** `TakeScore.objects` is `_MyTakes` and skips `not_mine=True`, so the history, total, personal best, trend, coach-best row,
  skill blend, month card, badges and Lilith's verified actions all leave the take out together, without a filter in each query somebody could forget.
  `TakeScore.everything` is the unfiltered manager, used only by the way back (`TakeMineView`, `left_out`) and by cascades (which use the base manager anyway).
  A left-out take is a 404 to share, post, promo and download, because those look it up through `objects`.
- **Nothing is deleted** (`migration 0273`, additive). `POST /api/<key>/take/<id>/mine/ {mine: bool}`; a junk answer is a 400 (a first draft read "maybe" as
  "not mine"). Progress serves `left_out` and `left_out_note`; every row's `exports` and a fresh result's carry the `not_mine` door with `NOT_MINE_NOTE`.
- **What it does NOT undo, and says so before the press:** XP, 🍥 and ⚡ already paid for the take stay paid (clawing them back would be a second ledger
  for a declaration); posts already made from it stay. Its public card **stays up but stops naming the member** (`ScoreShare.user` is cleared, and restored on
  put-back) rather than being deleted, because a post's read card is read from the share by token.
- **Cost:** a member could mark a bad take "not me". That is the same trust as "Whose is this file?" and as every declared-human claim here, and it only ever
  removes a take from THEIR measurements — it can never raise a score. Spends and earns nothing (a test fails if the code names a spend primitive).

## "Is this you?": a take in a far-off range asks, and never assumes (Corey: use intuition, and ask)

Corey: if a member posts a take in a different range, assume it is not them and ask. The intuition is kept and the assumption is not — the same line as
"Interests, brands and strengths": **a suggestion with its reason, never an action.** `takescorez.range_check` returns a question; nothing is excluded on a guess.

- **There has to be a usual first** (`usual_range`): the range the member DECLARED (`InstrumentProfile.confirmed_range`, their word, kept apart from every
  measurement), else the class most of their last `USUAL_WINDOW` (12) takes with a heard range were in — only once there are `USUAL_MIN_TAKES` (4) of them and one
  class carries `USUAL_SHARE` (60%). With neither there is no baseline and no question. An instrument with no ranges (a drummer) never asks.
- **Only a clear gap asks** (`RANGE_GAP`, two classes on `VOCAL_RANGES`' order). The coach's reading of a range is parsed from prose and neighbouring classes are its
  noise; two apart is a different voice. Tune the number there, not at a call site.
- **The take counts until the member answers.** Corey's words were "assume it's not them"; this does the ask and not the assumption, because a genuinely high day
  silently dropped from a history on a guess the member never saw is worse than one extra tap while the result is on screen. Cost: someone who ignores the question
  keeps the take counted. It is on the fresh result (`range_check`) and on the history row (served per take, the baseline read ONCE per list — a test fails on a
  per-row query), so it can be answered later.
- **The answers are the existing ones.** No = `POST take/<id>/mine/ {mine: false}` (Not me); Yes = `{mine: true}`, which also sets `TakeScore.range_ok` (migration 0274)
  so the same take is never asked twice. The question's `note` says it is a guess, not proof, and what each answer does.

## BudgetZ wave 3: trends over months, and rollover on a category limit

`budgetz.trends` / `GET budgetz/trends/?months=3|6|12&month=` and `BudgetLimit.rollover` + `rollover_since` (migration 0275, additive). Free at every tier,
arithmetic over the member's own lines, no score and no advice, and it spends and earns nothing (a test fails if it names a spend primitive).

- **Trends are plain addition, month by month**: each month's in / out / left and every category's spending per month, one grouped query however many lines
  (pinned). Every month in the window is present, so a quiet month is a visible zero. An average is only over months that had lines (`active_months`): a month
  with nothing entered is not a month of spending nothing. A junk window is six. The note says more or less is not good or bad.
- **Rollover is the member's declaration per limit**, and it starts from the month it is turned on (`rollover_since`), never reaching back into months nobody asked
  about. What is not used of the limit is added to next month's; **overspending is NOT taken off** (a bad month does not become a debt in the next one); a month with
  nothing spent carries the whole limit; it looks back at most 12 months. `carried_cents` and `available_cents` are on every category row and `over` is measured against
  what is AVAILABLE, so a category is not flagged over for spending money it had carried in.
- **Cost, said on screen:** limits have no history, so past months are measured against today's limit — change a limit and what was carried recomputes.
- **The limit endpoint grew a flag, not a behaviour**: `PUT budgetz/limit/ {category, amount?, rollover?}`. `rollover` alone toggles the flag and needs a limit to exist; an
  amount alone leaves rollover as it was; junk (`"maybe"`) is a 400 rather than a guess; a body with neither is a 400 (it used to clear the limit silently).

## JournalZ wave 1: several journals, and stars

`Journal` + `JournalEntry.journal` / `.starred` (migration 0276, additive), `GET/POST /journalz/journals/`, `DELETE /journalz/journals/<id>/`,
`?journal=main|<id>` and `?starred=1` on the list and the export, and `shelves` on the list read.

- **A journal is a shelf, not a lock.** Visibility stays on the entry, private by default, so making a journal can never widen anything. Filing
  and starring are the author's housekeeping: `entry_dict` serves `journal` and `starred` only to the author, never to somebody an entry was
  shared with.
- **The main journal is not a row.** An entry with no journal is in it, so no entry needed a backfill, and `journal` is `SET_NULL`: deleting a
  journal files its entries back in the main one and says how many moved. Nothing a member wrote is deleted by tidying shelves.
- **How many is the plan's** (`TIER_LIMITS["journals"]`: Free 3, Premium 6, StatZ 12, beside the main one; a LadderZ row). Over the count every
  journal stays and stays editable; only a NEW one is refused, with what the tiers above hold read from the same number the gate reads.
- **A shelf that is not yours is a 400 before anything is written**, including on an edit, so the rest of that edit does not save either. A junk
  `?journal=` is a 400 rather than "everything", which would read as if it held everything. Names are cleaned, unique per member
  (case-insensitive, a DB constraint as well as a check) and never "Main journal".
- **Stars are not a rating.** Nothing reads a star but the filter, the export (a ⭐ and the journal's name) and the account export, which now
  carries both columns (it is a data right: an export that dropped the filing would hand back a flatter diary than was written).
- **Found on the way: the journal Export had never worked.** The button sent `?format=md`; DRF reads `?format=` itself and answers 404 to a renderer
  it does not have, so the view never ran. The parameter is `file` now (the Parcel and BudgetZ exports already learned this); `?format=md` is pinned
  as a 404 in a test so nobody "fixes" it back.

## A read of somebody else's track can be posted, and a "not me" take still can

A member scored a video of a singer on Reddit to show the singer, marked the take "not me" so it would not touch their scores — and then could not
post it: "Post it" answered "Not found." and "Post with the coach's read" failed. Both were this file's own rules working against the reason the member did it.

- **A left-out take is postable** (`TakePostView` reads `TakeScore.everything`; `coachshare.share_for` accepts the card that `set_mine` detached from the
  member's handle, proved from their own take row, never from the token alone). It posts as **a read of somebody else's track**: the description opens
  with `NOT_MINE_POST_LINE`, the card names no performer, and the door's note says so before the press. Posting measures nothing of theirs — the take
  is still out of every score. Sharing it AS THE MEMBER'S (`share/`) stays shut, because that card would name them.
- **`share_take` writes through `everything`.** `objects` skips a left-out take, so `.update(share_token=…)` silently saved nothing and the next call
  minted a second card; a left-out take's card is minted with no user.
- **A reference listen, a Radar read and a linked video get "Post this read"** (`readpost.py`). They are still recorded as nothing of the member's, so
  the door carries a SIGNED SNAPSHOT (score, verdict, what it does well, where it came from) bound to the member and the coach, good for a day, and the
  post is built from that token alone — a request cannot carry a score the coach did not give. The GET previews the exact text; the POST goes through
  `postz.create_post` like every post (one of the day's submissions).
- **What it deliberately does not do:** carry the other person's recording, or tag them. A stranger's work next to a number is allowed; notifying them
  about it on a member's behalf is not ours to do. A PostZ source is named and a YouTube source linked (rebuilt from its id), nothing more.
- **The upload's storage `raise` is a 503 now.** `UploadsView.post` answered only a write that landed nowhere; a backend that RAISED (full or unmounted
  disk, a bucket refusing the write) escaped as a bare 500 — "Something went wrong on our side" on the post button, nothing logged. It is the same
  honest 503 ("nothing was kept or charged") and the cause is logged. **That was the likely cause of the 500 in the screenshot, not a reproduced one:**
  the failing step had no "your file is uploaded" suffix, so it was the upload; production logs would say what the storage actually raised.

## Other's work: a "not me" take is served as a full, labelled row — and still counts for nothing

Corey: show other people's scores in the history so they can be opened again, labelled "other's work", and don't affect the score.
`takescorez.other_takes` returns the member's left-out takes as `take_row`s with `other: true`, `other_label` ("Other's work") and
`other_note`, as `other_takes` on progress. They are never in `takes`, `total_takes`, `personal_best`, the trend or any rating — those
read `TakeScore.objects`, which skips `not_mine`. `pb` and `range_check` are forced off. Only `OTHER_WORK_DOORS` (draft a post, message,
journal, post it, download, link results) are served, plus a `mine_again` door; share-as-mine, the promo writers, the lyric fixers and the
"is this you?" question are about the member's own performance and are not. The download of a take reads `everything`, so a read of somebody
else's work can be kept as a file. `left_out` stays for older clients.

## JournalZ wave 2: a calendar, counts, and a tag manager — and words written is not counted

`journalz_insight.py`, no migration (it reads and rewrites rows that exist). `GET journalz/calendar/?month=YYYY-MM[&journal=]`,
`GET journalz/stats/[?journal=]`, `GET journalz/tags/`, `POST journalz/tags/`. Free at every tier, own entries only, and a junk `month` or
`journal` is a 400 rather than "this month" or "everything".

- **A dot is a count, never a verdict.** The calendar gives `{day, count, starred}` and `prev` / `next` (the nearest other months that have
  any entry, so history is walkable without paging through empty ones). Stats are tallies of what happened — entries, days kept, the mood the
  member PICKED (an entry with no mood is `mood_unset`, not "OK"), tags typed, the current and **longest streak** (days turned up).
- **Words written is deliberately not counted**, and a test fails if the module computes a body length: it is the cheapest number in a diary to
  produce without writing anything worth reading, and a figure built on it teaches padding. Same line as "Nothing scores a journal entry".
- **The tag manager is preview-first.** `POST` with `dry` absent or true only COUNTS (`entries`, `shared`, `merged`, plus a `summary` sentence);
  `dry: false` applies. A rename never grows an entry's tag list (an entry that already has the target keeps one copy), so the tier's
  tags-per-entry ceiling cannot be crossed by a merge. It does NOT set `edited_at`: a label changed, not the words, and an entry shared as a post
  must not read "edited" for housekeeping. Delete removes the word only. Shared entries change too, and the preview says how many.
- `GET journalz/tags/` is every tag, uncapped; the list view's own `tags` stays the top 40.

## RequirementZ: what a poster asks of whoever joins (Corey's name), and RankZ as a minimum

A post, deal, room, battle or lesson carries `gates`, and the screens call the set **RequirementZ**. `gates.py` is still the one
spec and `failing_gate` the one judge, so every door that ever had a range enforces the new ones with no code of its own.

- **Nine things can be asked, two kinds.** Ranges on a number (skill rating, skill price, attractiveness, age, distance, and a
  **RankZ minimum**) and three CHOICES (`CHOICE_KEYS`): `gender` (any of `man` / `woman` / `nonbinary`), `personality` and `skills`.
  A searcher's own standards are the same spec under that name; only a poster's carries the three choices.
- **RankZ is a minimum only, read from the rung a member WEARS** (`thoroughz.marks_for`). Hiding the badge, or having none, is no
  value, so a rank minimum leaves them out. Attractiveness is the opposite (opt-outs pass) because that number is what OTHERS think of
  a member; a rank is what they earned and chose to show. `classz.rank_state` tells the member what hiding costs.
- **PersonalitieZ is asked by MIX.** A mix is `{axis: letter}`, AND across axes (`E and J`), and a requirement is met by ANY mix
  (`E and J, or I and P`). One letter is "all Extraverts", four are a whole type, both letters of one axis constrain nothing, and a
  blank mix is dropped so it can never widen `E and J` into everyone. In the app it is PersonalitieZ, not MBTI (trademark; see
  `personalityz.py`).
- **A skill type is a persona, a skill group or one skill, any number of them, met by ANY.** The tree lives in the CLIENT
  (PersonaZ's catalogue), so a group arrives with the skill keys it covers and the server judges those. Skills are compared as
  `personaz._skill_token`s because a member's stint is stored under its key or its label ("acoustic_guitar" or "Acoustic Guitar 🎸");
  a persona by key or name. A specific skill is NOT met by a neighbour in its group; a group is met by any skill in it, including the
  member's "Any …" claim. The poster's `label` is kept only so a refusal can name the choice.
- **The one rule for the choices, and it is the safe one: no value is out, and a hidden field is never read to let somebody in.**
  A member who has not said, or who shows the field to less than all members (private, or a friends/fans/PartnerZ audience, which
  counts as hidden because the poster is not known at the door), cannot meet it. Otherwise setting "woman" then "man" and watching who is
  refused would read a hidden gender. `test_requirementz` pins that a hidden gender fails EVERY value. `requirementz.stand` says it to the
  member, per field, where they set it.
- **Gender had no way to be declared in the live app** (only the unmounted `src/mcz2/` had a control), so a gender requirement would
  have refused everybody. ProfileZ's profile fields now carry it (chips, optional, blank stays blank). Stored values were written three
  ways ("Male", "man", "Non-Binary"), so `gender_key` reads letters only. **Found on the way:** `clean_profile_field` cut gender at 120 for a
  24-wide column, which SQLite hides and Postgres refuses; it cuts at 24 now. Anything outside the three keys is no value, and VybeZ's
  `genders` filter still compares the raw string (not changed here).
- **A refusal names the requirement** (`gates.refusal`: "You're outside this one's RequirementZ — gender: woman or non-binary.") and
  costs nothing. The standards-side wording (reach, challenge filters) is unchanged.
- `GET /api/economy/requirementz/` serves the lists and the member's own standing; nothing is typed in a screen.

## App guides: the cards that say what an app is speak in a voice the member picked, and who writes it decides what it costs

`voicez.SURFACES["guide"]` ("App guides", migration 0277) is the fourth surface beside coach, writer and OCC, so it shows in
VoiceZ with no screen change. Five choices: Standard (the member's own slang / emoji / explicit switches), then the platform's
four characters **Corey, Lilith, Leemy and Polly**, then any voice the member made.

- **The four characters are written by hand** (frontend `appAboutCharacters.js`, one line per app per voice): free at every tier,
  no model, nothing to charge. Polly is a twelve-year-old INFP polar bear cub — a child character, so her bio says no swearing, nothing
  romantic or sexual, nothing frightening, not a therapist, and her cards have no explicit line. Lilith is sharpened as emotionally
  intelligent and intuitive, Leemy as observant (a sensing voice: what he can see and count before an opinion). All three are in the model
  prompt too (`CHARACTERS` bios and signature phrases), so the coach, writer and OCC sound the same on every surface. Explicit is the
  member's switch and only ever reaches Corey's card copy, never a character the voice rules keep clean.
- **A member picks which of the four they have** (`VoicePrefs.my_characters`; None = all four, which is what everyone had before).
  It changes what the pickers OFFER, never what is taken: removing one sends the surfaces that spoke in it back to their default
  (`reset_surfaces`, as deleting an own voice does), Standard and the member's own voices are never removed, and choosing one that is
  not added is refused with the reason. `characters` in the VoiceZ state is the list the screen draws.
- **A voice the member MADE has no hand-written lines**, so one card is reworded by AI (`GuideRewriteView`, `voicez/guide/`) only when
  they press a button whose price is on it: a daily free prompt or −🏷️, the model's Haiku price, never automatic. It is kept
  (`GuideRewrite`, one per voice and app) so it is paid for once; editing the voice (`voice_stamp`) or the plain wording (`source`)
  makes it stale and it is shown plain and offered again, not served wrong.
- **The model may not change a fact.** `check_rewrite` refuses a reply that adds, drops or changes any number, has angle brackets, is
  missing a field or runs past ~2.2× the original; a refusal is a 502 that says the member keeps the standard card, and **nothing is
  charged**. The four-rules block is stripped from this one prompt on purpose (it is written for replies that quote prices and offer next
  steps, which a description must not grow). The cost line is never voiced in any voice.
- Premium and StatZ only for own voices, as everywhere (`can_use_custom`); a free member can still choose all four characters.
- Never run against Anthropic from here (CI has no key); the tests stub `_client`. Driven in a browser: unticking two characters,
  the picker narrowing to Standard / Corey / Lilith / Night Owl, and the write button stating its price and why it is off when the key is absent.

### Corey is the default before anybody picks, and the four are everybody's (Corey, Dec 2026)

- **The App guides surface defaults to Corey** (`SURFACES["guide"]["default"]`, and it is first in the picker), for a member who has
  never picked, a stored choice that went stale and a logged-out reader alike. Standard (the member's own slang / emoji / explicit
  switches) is still offered, second. The screen assumes Corey too until the server answers, so a card never flashes one voice then another.
- **Corey, Lilith, Leemy and Polly are every member's by default** (`my_characters` None = all four) and are shown in CharacterZ as
  `from_us` (`characterz.from_us`): not rows, nothing made per member, never counted against `CHARACTER_LIMIT`, and cannot be edited or
  deleted. Each carries the type its art shows (`PRESETS[...]["type"]`: Corey ENTJ, Lilith INFJ, Leemy ESTJ, Polly INFP). Corey's type is
  display only: his model voice is still the founder preset, never a `CHARACTERS` entry, so nothing about how the coach, writer or OCC
  sound for him changed.
- **"Tier numbers decide how many voices" is the own-voice number** (`CUSTOM_VOICE_LIMITS`: Free 0, Premium 6, StatZ 12, which is
  already the 3 / 6 / 12 shape with Free's 0 being Corey's Nov 2026 call). The four are on top of it for everyone. A first draft limited
  the platform's four by tier (Free 3); the instruction to default all four to everybody superseded it, so Free holds four, not three.
  If Free should write voices of its own, that is `CUSTOM_VOICE_LIMITS[TIER_FREE]` and a line in the ladder test, and it is Corey's to move.

### Free writes voices in place of ours: four places in all (Corey, Dec 2026)

"Give free the 4 I made; if they make a voice they have to give up a voice." Free used to hold none of their own
(`CUSTOM_VOICE_LIMITS[free]` 0). It is **4** now, and the number is a ceiling rather than the rule: the rule is
`voicez.slots_state` — the four we made and the voices a Free member writes **share four places**, so writing one means
leaving one of Corey, Lilith, Leemy or Polly out first. Premium and StatZ are unchanged: all four of ours and their own on
top (6 and 12), so a paid plan still buys more voices and Free buys the same four with a swap.

- **The refusal says what to do** (403, `give_up: true`, the member's own counts in `shared`), on create and on the preview
  that would cost a model run for a voice they have no place for. The state carries `limits.shared` ({slots, kept, own,
  room}), `shared_note` and `give_up`, so the screen states the swap BEFORE the button (cost/gain), never after.
- **Putting one of ours back needs a place** (`my_characters` PATCH, 403 with `put_back_sentence`); taking one out is always
  allowed and deleting one of theirs frees the place. Nothing is ever deleted by either move.
- **A lapse pauses, never erases** — as before, now measured in places: a member who falls from Premium with more voices
  than fit (`kept + own > 4`) has `can_use_custom` false, so their voices rest and the VoiceZ screen says so, until they
  leave enough of ours out or delete some. Paid plans have no places (`shared_slots` is None).
- Tests: `FreeSharedPlacesTests` and the Free cases in `test_voicez`.

## Engine prices are 1 / 2 / 3 / 4, in PromptZ and in ⚡ (Corey, Dec 2026)

Haiku costs 1 PromptZ a run, Sonnet 2, Opus 3, Fable 4 (`catalog.ENGINE_PROMPTZ`, which `AI_MODELS[*]["cost_cents"]` and
`engine_cost` read, so the coach, OCC chat and every engine-priced surface agree). The ⚡ a run takes is the tier's number times
the SAME ladder (`models.AI_ENERGY_BASE` 1 / 2 / 3 / 4): Free 10 / 20 / 30 / 40, Premium 6 / 12 / 18 / 24, StatZ 4 / 8 / 12 / 16.
It was 6 / 12 PromptZ for Opus / Fable and 1 / 2 / 4 / 8 ⚡.

- **Who reaches what is unchanged:** Free Haiku and Sonnet, Premium up to Opus, StatZ all four, so Fable is StatZ's alone and a StatZ
  member may pick any rung (`test_engine_ladder`). A pick above the plan falls back.
- **The free daily prompt still covers Haiku and Sonnet only** (`ENGINES_NOT_FREE` = Opus, Fable), one prompt per run whatever its
  PromptZ price: Sonnet used to cost 1 and now costs 2 when paid for, but a Free member's three free prompts are still three
  Sonnet runs. Charging Sonnet two FREE prompts would have halved what every Free member already has; that is Corey's to ask for.
- **Cost exposure, said plainly:** 1 PromptZ is about 0.8¢, so Opus (~4.8¢ a typical coach take) is priced near 2.4¢ and Fable
  (~9.6¢) near 3.2¢ — below cost, a subsidy on the dear end, and lower than the 6 / 12 the margin audit set. Opus takes included
  in a plan (`opusincluded`) are unchanged. Move a price in the one dict.

## Promote a post: RepostExchange's exchange, run only on what this platform saw happen (Corey, Dec 2026)

`promoz.py`, `PromoCampaign` + `PromoPayout` (migration 0278, additive), `GET/POST/DELETE postz/<id>/promote/`,
`GET promoz/open/`, and a `promo` key on every post. RepostExchange's idea is that attention is a currency; its weakness is that a
SoundCloud repost cannot be checked, so its credits are a promise. Here the same exchange runs on rows this platform writes.

- **A transfer, never a mint.** The promoter's budget leaves their wallet at the start (`spend_spinaz`, conditional) and every payout
  is a conditional decrement of `left`, so the 🍥 a listener earns is one a promoter put in. Unspent budget comes back when the
  campaign is stopped, spent, past `PROMO_DAYS` (14, swept when the owner looks, no cron) or its post is deleted
  (`pre_delete`). `close()` is the one place a refund happens and only the press that flips `status` pays it, so a payout racing
  a refund fails its own conditional update.
- **What pays: a 30-second listen (1 🍥) and a comment of 20+ characters (2 🍥), once each per member per campaign.** Listens
  come from `ListenProgress` (a file) and `EmbedPlay.counted` (a SoundCloud embed), both already clamped to the wall clock.
  Corey's defaults had listen 1 / rating 2 / comment 2 (SuperfanZ's weights); **ratings are NOT paid, deliberately.** A track's
  royalty moves by up to 50% on the median of five outside ratings, so paid ratings would let a promoter buy their own royalty
  factor. The 1 ⚡ a rating already earns is unchanged. Reversible by adding `rating` to `PAY`, with that in mind.
- **Who is paid:** never the author or anybody credited, never across the age wall (`may_contact`), never outside the campaign's
  genres (`member_genres`, exclusive) or RequirementZ (`gates.failing_gate`), at most `PROMO_DAILY_EARN_CAP` (40) 🍥 a day per
  member and `PROMO_PER_IP_DAY` (5) paid actions per address per campaign a day. `on_action` swallows everything, so a listen or
  a comment succeeds whether or not it paid.
- **Cost and gain before the press:** `GET postz/<id>/promote/` states the budget range, what each action pays and that unspent
  budget returns; the post card carries `promo` (what listening and commenting pay, what is left, whether THIS viewer may earn and
  why not in the server's sentence). A start that is refused (range, balance, private post, already running) costs nothing.
- **Feed cost:** one extra query per page (`promos_for`), two more only when a campaign exists on the page.
- **Not built, on purpose:** paying for SoundCloud reposts (unverifiable), reposting on a member's SoundCloud account, a platform
  cut (0% for now), and a credit pack for 🍥 (it is earned, not sold).
- **The answer says what was paid.** `social/comment/` and the `listened` heartbeat return `promo_paid` (🍥) when a promotion actually paid for that call, and omit it otherwise, so a screen reports the fact rather than the hope (`test_promoz`).
- **A comment is held, then paid if it stands — the answer to "people will type nonsense to farm" (Corey, Dec 2026).** A listen is
  the wall clock's and pays at once. A comment is only text, so `_pay` reserves its 🍥 out of the campaign's `left` straight away
  (`PromoPayout.state = "held"`, `release_at`, `comment_id`; migration 0282) and `release_due` pays it `HOLD_MINUTES` (10) later **only
  if the comment is still there**. It never pays when it is not a comment (`comment_problem`: under 3 words, under 8 different
  characters, or the same member already wrote exactly that), when it was removed, or when the promoter **declines** it
  (`POST postz/<id>/promote/decline/`; their 🍥, their call). A declined or removed payout is `void` and its 🍥 go back to the campaign
  if it is still running, else straight to the promoter (a closed campaign already handed back its `left`; `void_held` does the same
  when the post is deleted) — so a held amount is never lost and never minted. A void row still blocks a second try
  (`unique_together`), so deleting and re-commenting is not a retry.
  **No model judges comments, on purpose:** a Haiku call per comment is about 0.1¢ against 2¢ paid, but a plausible sentence is trivial
  to generate, so a judge stops honest short comments and not farmers; time, repetition and an owner with money at stake are what is
  hard to fake cheaply. A promoter who declines everything is visible: the card carries `comments_declined` / `comments_total`.
  `release_due` runs from the hourly cron (`release_promo_payouts`, in `render.yaml`) and from every promoz screen, so no state needs a
  schedule to move. Held counts toward the daily 40 🍥 ceiling; void does not. The comment answer carries `promo_held` (never
  `promo_paid` for a comment) and `promo_why` when a comment was refused for not being one.



## SpinaZ pays for a membership, at 100 🍥 = $1 — a period, never a subscription (Corey, Dec 2026)

`apps/economy/spinaz_membership.py`, `Membership.tier_until` (migration 0287, additive), `GET/POST /api/economy/membership/spinaz/`. The rate is
`catalog.SPINAZ_PER_DOLLAR` (100), the 1¢-a-🍥 valuation the economy is already read in; `spinaz_for_cents` rounds UP so no price rounds in the
member's favour. Plans: Premium and StatZ by month (30 days) and year (365), StatZ lifetime, and the Founding 50's three plans.

- **A period, not a charge.** `tier_until` is the date it ends; `membership_for` puts the member back on Free the moment it passes (a conditional
  update, so racing requests lapse it once and a renewal that landed meanwhile is never undone), and the hourly `expire_spinaz_memberships` sweeps the
  readers that do not go through it. Nothing can bill anybody again.
- **The Founding 50 is a discount 🍥 can pay.** The founding plans are on offer while a seat is left and claim it, race-safely (the seat count is read
  under `select_for_update`, in the same transaction as the spend and the grant, so a failed grant never leaves 🍥 taken). A member who already holds a
  seat pays the founding price on every StatZ plan, which is what a founding rate is. Premium has no founding price. Like the card version, a seat stays
  claimed when a period lapses (`founding` is a seat, not a status).
- **Never stacked on a plan billed another way.** A card subscription (no `tier_until`) or a lifetime seat is refused with the reason, not silently
  doubled. Going down while paid time remains is refused; going up starts now and the days left are not credited, said before the press
  (`replaces_days`). At most three years ahead (`MAX_AHEAD_DAYS`).
- **Not refundable, and it never opens the 10-day card refund window** (`last_payment_*` is untouched). A card checkout that later succeeds clears
  `tier_until` (webhook and refund paths), or a stale 🍥 date would downgrade a paying member.
- **Cost exposure, said plainly.** 🍥 are earned, so this makes a plan earnable. Premium a month is 700 🍥 and a founding StatZ month 1,050. The members-only
  join reward (150 🍥, 40 joins a day per author, $60 a day) and referrals (300 🍥 each, 10 a month paid) are therefore cash-like, and the daily caps are
  what bound it. Corey's call; watch `Transaction` rows with `app_key="membershipz"`.
- Tested in `test_spinaz_membership` (25: the rate, the period and its end, stacking, up/down, card plans refused, the cap holding with the last seat
  going to one buyer, a spend that cannot be made granting nothing).

## FunnelZ `after_account`: what happens past "account created"

`views._after_account` adds time to value (median minutes, scored and waiting counted apart), came back (accounts at least 7 days old seen at least 7 days
after joining, off `Membership.last_seen`), invited (a `Referral` row) and on a paid plan today. One query for the window, no new tracking, counts of
accounts and never who, `pct` None when nobody was eligible. Invites SENT are not recorded, so it is a share of joins and not a viral coefficient.

## The owner gives resources and moderates content, with a reason, a record, and the author told (Corey, Dec 2026)

`apps/economy/owner_grant.py` (`POST/GET owner/grant/`) and `apps/economy/owner_moderate.py` (`GET/POST owner/moderate/`, `ModerationAction`,
migration 0288). Both are owner-only on the SERVER (`is_owner`); a screen hiding a button is a courtesy, not the lock.

- **A gift costs the owner nothing and says so.** Energy, SpinaZ, PromptZ and money are created for the member, each with its own ledger row written
  in the same transaction ("Gift from @owner: <message>", `app_key="ownergift"`), and the member is notified with the message. **XP is refused with
  its reason**: progress is effort, and a gifted amount would be progress nobody made (the substance rule; ratings and skill levels the same). One gift
  is bounded per resource (`CEILING`, $1,000 of cash) as a typo guard, and a fractional or non-numeric amount is refused rather than rounded: a gift
  quietly rounded is one nobody typed (a test caught `1.5` becoming 1).
- **Moderation has no time limit, because a report has none.** The owner edits or removes any comment, post, or a profile's PUBLIC text at any age. A
  **private message opens only once somebody has reported it** (`message:<id>`), so this acts on a complaint and cannot browse conversations.
  Profile edits cover name, headline, bio, location and the like; what a member DECLARED about themselves (substances, orientation, birthday, gender,
  personality) is not rewritten by the owner, and deleting a whole account stays the existing Delete account.
- **A reason is required and the author is told it, never who reported.** An edit is never silent: the earlier text stays in `edit_history` with
  `by: "owner"` and `edited_at`, and comment and message payloads carry `edited_by_owner` so it reads "edited by the platform owner" instead of being
  passed off as the author's own edit. Every action also writes a `ModerationAction` (the full `before`, the `after`, the reason) that outlives the content
  and the member (the user links are SET_NULL). Acting resolves the reports on the item; dismissing changes nothing and tells nobody.
- **The privacy policy should say it**: a reported message can be read and removed by the platform owner. That is a claim about this code, so check it before
  `public/privacy.html` is changed, and change it together with any widening of what is reachable.

### A redacted comment must not serve the text it was redacted from

`owner_moderate.public_history` is what other members are served as `edit_history` (comments in `social.py`, posts in `postz.py`): a moderation entry
(`by: "owner"` on a comment, `moderated: True` on a post) says THAT it was edited and when, never what it said. The original stays in the entry and in
`ModerationAction.before` for the record, but `edit_history` used to be served whole to every viewer, so a comment redacted for abuse was one request from being
read again. A message's history is served only to its sender, and an author's ordinary edits are untouched. The privacy policy's sentence "the original is kept
and not shown" depends on this, so change them together.

## JournalZ wave 3: prompts and templates — a list people wrote, chosen by the date, and a skeleton that carries no sharing

`journalz_prompts.py`, `JournalTemplate` (migration 0294, additive), `GET journalz/prompts/[?category=]`, `GET/POST journalz/templates/`,
`DELETE journalz/templates/<id>/`. Day One's prompts and templates, free at every tier and spending nothing.

- **Prompts are a closed list in code (32, six categories), never a model's guess.** "Today's prompt" is `PROMPTS[date.toordinal() % len]`: the same for
  everybody and derived from the date alone. **Nothing a member wrote picks one** — choosing by mood, tag or word would be a diary being read to
  decide what to say to its author, and a test fails if the module's code names `JournalEntry` or `journal_entries`. A junk `category` is a 400, not "all".
- **A prompt is text the member copies into their own entry.** It is not stored on the entry, not counted and not scored: no "prompts answered", no
  streak of them, no badge (a test asserts `JournalEntry` has no `prompt` field). An entry that began as one is an ordinary entry, which is the
  same rule as "words written is not counted": a number on how many questions somebody answered teaches answering questions.
- **Keys are stable.** Add to the end of a category; never reword a prompt into a different question under the same key.
- **Starters are code (7: check-in, three good things, weekly review, practice log, gig debrief, songwriting scratchpad, dream log)** — free, every tier,
  never counted. A member's own template is a row: name (40), title (160), body, tags. **It holds text only** — no people, place, attachments or
  visibility — so an entry made from it is private like any other and a template cannot widen what is shared (a test posts the sneaky fields and
  asserts they are not kept).
- **`journal_templates` is 3 / 6 / 12 (owner unlimited), a LadderZ row.** Over the count every template stays and stays editable and deletable; only
  a NEW name is refused, with what the tiers above keep. **Saving under a name you already have always updates it** (case-insensitive, at any count), as
  Parcel Primate's templates do. A starter's name cannot be taken (it would be two things called the same).
- **The body answers to the tier's character limit (`over_char_limit`)**, because a template becomes an entry's body: one the member could save and
  never use would be a trap. Tags go through `clean_tags` at the tier's tag count.
- A body or title is required (an empty template starts nothing). Deleting a template touches no entry — nothing links an entry to the template it
  started from. The list costs the same queries for one template or many (pinned).

## Every count is on the rung now: Free 3, Premium 6, StatZ 12 (Corey, Dec 2026: "journals… and everything")

JournalZ's four per-entry numbers (`JOURNAL_LIMITS`: attachments, tags, people, entries a day) were 1/4/10, 5/20/60, 3/10/12 and
3/10/12. They are 3 / 6 / 12 now, and so are the containers that had been kept off the rung and written down as gaps:
`widgets_open` (4/12/40), `custom_groups` (1/5/12), `embeds_per_post` (3/15/999), `OCC_PROJECTS` (3/20/200),
`characterz.CHARACTER_LIMIT` (3/10/12) and `SUBMISSION_DAILY_CAP` (5/15/50). The older "numbers that stay" notes for those were
Corey's call to make, and he made it.

- **A number only ever refuses a NEW one.** That was already the rule for every gate above; what was missing was JournalZ's edit
  path, which re-cleaned an entry's tags, people and attachments to the plan's number on every save, so lowering Premium from 20
  tags to 6 would have deleted 14 tags the next time anybody fixed a typo in the title. `journalz.held_cap` is the fix: an edit
  may keep what the entry already holds (the plan's number, or what it has, whichever is more), can trim, and cannot grow past it.
  `test_journalz_tiers` pins all of it, including that nobody over the per-day number loses an entry.
- **`JOURNAL_MAX_ITEMS` is 12**, the engine's bound on attachments, because StatZ is promised 12 and 12 against a bound of 10 is a
  number nothing reaches. The owner's tier keeps its older, larger numbers (never below StatZ).
- **LogZ's "keep in JournalZ" door writes an entry, so it keeps the entries-a-day number too.** It had no check at all.
- **LadderZ names all four** (`journal_tags` and `journal_people` were missing from the table).
- **What stays off the rung, on purpose, and why** (each is volume or cost, not a count of things a member makes):
  `profile_links` (25/100/unlimited: the portfolio is why anybody opens a profile), `soundcloud_import`, `album_songs`
  (Corey's tier numbers + 5), `OCC_PROJECT_FILES` (files inside one project), Lilith's open tasks, the voice clips and characters
  read aloud (`KEY_*`, `COACH_SPEAK_*`: each is money), `coach_opus_monthly` (5, a model-cost number) and `PARCEL_PER_WEEK`
  (1/7/12: it is how many times a member may message their followers, and tripling Free's would be a reach decision).
  Moving any of them is one line; they are listed so the next reader knows they were looked at.

## Part credits: who made which part of ANY work, said by the owner and confirmed by the member named

`apps/economy/partcredit.py`, `PartCredit` (migration 0295, additive), `GET/POST /api/economy/partcredit/`, `GET /partcredit/work/<app>/<work>/`, `POST/DELETE /partcredit/<id>/`.
Corey: parts should be labelled by their makers so CollabZ and BattleZ (and the coach) know who did what, and not only for DAWs. So a credit names an **app** (`APPS`: dawz, videoz, imagez, mangaz,
post, collabz, battlez, other) and the client's id for the **work**, plus a **part** key and a closed **role** (made, played, wrote, produced, mixed, sang). The server never reads the work; a DAW
session lives on the owner's device, another app keeps its own, and the server holds plain strings. `session` in a request body is still read as the work of a DAWs session, for older callers.

- **Naming is not consent.** A credit is `pending` until the NAMED member answers, the same rule as a collab deal. Only `accepted` ones mean "who made this": `partcredit.accepted_for(app, work)` is the one reader
  other apps use. They may change their answer whenever they like (the owner is told only of the first); the owner may remove a credit whenever they like.
- **It moves nothing**: no rating, royalty, price, rank, ⚡ 🍥 🏷️ or XP (`test_partcredit` fails if the module names a spend primitive). A confirmed credit is a statement, and anything that wants to PAY from it must
  say so on its own screen first. Do not let a credit alone redirect money: anyone can name a friend.
- **The age wall and blocks refuse with ONE sentence** (`CANT`), so a credit cannot be used to learn who is under 18 or who has blocked whom. Unknown username is its own 404 (usernames are public).
- **Bounds are the engine's, not a tier's**: 8 names a part, 40 waiting at once, 40 a day, so it cannot be a way to spam a member with notifications. Free at every tier.
- **Lilith** has a verified action, `credit_confirmed` ("Get a credit on your work confirmed"): rows where the caller is the OWNER and the other member accepted. Naming alone never counts (it is one request, free to
  farm); it takes somebody else's answer. Effort XP only, like every verified action.
- Not built yet: CollabZ filling a deal's participants from a work's confirmed credits, BattleZ showing them on an entry, and the coach reading them. `accepted_for` is the seam for all three.

## Lilith wave 1: a checklist inside a task, and a due date that has to be a date (against Things)

`lilith_checklist.py`, `LilithCheckItem` (migration 0296, additive), `POST lilith/tasks/<id>/checklist/ {text}`,
`PATCH/DELETE .../checklist/<item>/ {text?, done?}`. The board and every task row carry `checklist`, `check_done`,
`check_total`, `due_day` and `overdue`; the board's limits carry `checklist_lines`. Free at every tier; nothing is spent or earned.

- **A checklist line pays nothing and finishing them does not tick the task.** Ticking stays the member's press (and Lilith's, for
  a verified task). A line that paid, or a task that ticked itself, would make "split the chore into twelve" a wage, the faucet
  `test_lilith_taskz` exists to shut. A test fails if a line moves a wallet or writes a `LilithPayout`.
- **How many lines is a per-task volume, off the 3 / 6 / 12 rung on purpose** (like the files inside one OCC project): Free 12,
  Premium 24, StatZ 48 (`MAX_LINES`, a LadderZ row, the owner's tier reads StatZ's). The ceiling only refuses a NEW line (402, with
  the number); nothing already there is taken back, and an over-ceiling task can still tick, edit and delete its lines.
- **A due date is parsed, never stored raw.** `due` used to be written as whatever string arrived, so a junk value was a 400-less
  write and a 500 on the next read. `clean_due` takes a date or an ISO time, refuses junk and years outside 2000-2100 with a 400, and
  clears on blank. A date-only value is kept at noon UTC so no time zone can move it to the day before; `due_day` is that day.
- **`overdue` is a fact about an OPEN task**: the day has passed and it is not finished or trashed. A finished or trashed task is
  never late, and no date is never late. It is the server's UTC day, as Sonday's is.
- The board reads every task's lines in one prefetch (query count flat, pinned). `CalendarZ` already read `due`, so a date set here shows there.
- Not built, and why: repeating tasks (that is what routines are), reminders (nothing here sends a notification on a schedule),
  and a "when" date separate from the deadline.

## Lilith wave 2: a When date and tasks that repeat — both only bring a thing to attention, and a copy nobody typed mints nothing (against Things)

`lilith_when.py`, `LilithTask.start` / `.repeat` / `.from_repeat` (migration 0297, additive: a DateField and two defaulted columns), `start` and `repeat` on task create and PATCH,
`when` on the board. Free at every tier; neither moves a rating or a price.

- **When is not a deadline.** `due` says what is late; `start` says when a thing begins to matter. A task with a future start is parked in Upcoming, and the board read
  moves it to Today on the day (`release_due`, one conditional update, idempotent). A start of today goes straight to Today. The day is the server's UTC day, as lateness is.
- **Only a task parked in Upcoming is ever moved.** A member who put it in Someday or Anytime keeps it there; nothing drags it back every read. Moving a task INTO Upcoming
  on or after its start day clears the start and says so (`start_cleared`), because the next read would otherwise undo the member's own move. An explicit `bucket` in the
  same PATCH always wins over the placement. No date is a state of its own and is never given one.
- **Repeat is daily, weekdays, weekly or monthly, and ticking makes the next one** (`spawn_next`): on its schedule from the task's start, else its due day, else today; never in
  the past (a weekly task done late still lands on its own weekday) and never more than one. The copy waits in Upcoming, keeps the checklist (undone) and the tags, and the
  deadline moves by the same number of days. A monthly repeat on the 31st lands on the last day of a shorter month and stays there; this drift is accepted and said on screen.
- **A copy pays no 🍥, ever** (`from_repeat`): the first task was typed and pays as every typed task does; a copy nobody typed is automation, and the blueprint's boundary is that
  automation may not mint. XP still counts (effort, not currency), and the row's `pays` says `spinaz: 0` BEFORE it is ticked. Tested: the first tick pays its coin and the copy's pays none.
- **Only a task the member wrote repeats.** One that points at a verified action (or any non-`self` source) is refused with the reason: a routine counts the periods it was kept, which
  a chain of identical tasks could not. Same wall on create and PATCH.
- **How many repeat at once is Free 3, Premium 6, StatZ 12** (the routines' rung; the owner is unlimited; a LadderZ row, `lilith_repeating`; `repeating_tasks` in the limits and
  `when.repeat_limit` on the board). Over the count only a NEW repeat is refused (402, `at_limit`); every repeating task keeps going, can change cadence and can be turned off.
  Trashed and finished tasks do not count.
- **The tick is claimed atomically** (`complete` now does one conditional update on `done_at`), so two presses at once pay once and make one copy. This tightened an existing race for
  every task, not only repeating ones. A copy that fails to be made is swallowed and never undoes the tick (tested).
- **Not built:** reminders (nothing here sends a notification on a schedule; it needs the hourly cron and the notification path), Things' headings and projects, an "after completion"
  repeat (next one counted from the day it was ticked rather than from the schedule), and an end date for a repeat.

## Lilith wave 3: a reminder on a task — it only tells, once per day it names, in the member's own time, never late (against Things)

`lilith_remind.py`, `LilithTask.remind` / `.remind_hour` / `.reminded_for` (migration 0298, additive, also adds the `task_reminder` Notification kind), `remind` and
`remind_hour` on task create and PATCH, `reminders` in the limits, `when.reminds` / `reminding` / `remind_limit` / `remind_note` on the board, and the hourly
`manage.py send_lilith_reminders` (appended to the cron's `startCommand` in `render.yaml`). The nothing-on-a-schedule gap wave 2 recorded: the hourly cron and the
notification path already existed (habit reminders), so this is the same machinery pointed at a task.

- **It only TELLS.** An in-app notice, and a push for anybody who allowed them (`push.KINDS["task_reminder"]`, default on, opens `/lilith`). It pays nothing, moves nothing
  between lists and ticks nothing. A reminder that did any of those would be an automation acting for the member, which is StatZ's; telling somebody about their own
  task is not, so it is free at every tier and works on any task, including a verified one.
- **Three modes: its When day (`start`), its due day (`due`), the day before it is due (`before`)**, at `remind_hour` (0-23, default 9) of the MEMBER'S local day
  (`push.tz_of`, their `push_tz`, else US Eastern like habit reminders). Dates are calendar days they typed, so they are compared with the local day, not the server's
  UTC day that lateness and the When release use. Said on the control.
- **It fires from its hour onward on the target day and never on a later one** (`due_now`). A missed hourly run is caught up the same day; "due today" read tomorrow is a lie.
  `reminded_for` is claimed by one conditional update BEFORE the notification is made, so two cron runs or two workers send one. Cost: a failed send is lost rather than repeated.
- **It needs the date it is about.** A start reminder needs a When date, the others a due date; setting one without is a 400 with the reason, not a reminder that silently never
  fires. If the date is cleared afterwards the reminder RESTS (kept, `remind_day` is None, the row says it needs a date) and fires again when a date is back.
- **Changing the mode or the hour clears `reminded_for`** ("tell me at 10 instead" works today); a save that touches neither never re-fires. Toggling is the member's own
  notifications and bounded by `TASK_DAILY_CAP` (6 pushes a rolling day, counted apart from the 6-ish general allowance and the habit cap, so a busy week of tasks cannot silence messages).
- **How many tasks carry one at once is the rung** (Free 3, Premium 6, StatZ 12, owner unlimited; LadderZ row `lilith_reminders`). Only a NEW reminder is refused (402, `at_limit`);
  every one already set keeps firing and can change mode or hour. Finished and trashed tasks do not count.
- **A repeating task's copy carries the reminder** (`spawn_next` copies `remind` and `remind_hour`, not `reminded_for`), so "every Monday, remind me at 8" survives the tick.
- Not built: a reminder at a clock time on a task with no date, several reminders on one task, snooze, and reminders for routines (a routine's streak already says when it is due).

## Lilith wave 4: a repeat can end, and can be counted from the day you tick it (against Things)

`lilith_when.py`, `LilithTask.repeat_after` / `.repeat_until` (migration 0299, additive), `repeat_after` / `repeat_until` on task create and PATCH, and `repeat_after`, `repeat_until`, `repeat_last` on every task row.
Things' "after completion" and "end repeat", the two gaps wave 2 listed.

- **They only shape WHEN the next copy lands.** `repeat_after` counts it from the day the task was ticked (`step(today)`), so a late tick pushes the next one later: "water the plants 3 days after I last did". The default is
  unchanged: on the schedule, never in the past, on the task's own weekday. Neither setting makes a second copy, and a copy still pays XP and no 🍥.
- **`repeat_until` is the last day a copy may land on.** A next one on that day is made; one after it is not, and the tick answers `repeat_ended` ("That was the last one…"). `repeat_last` says so on the row BEFORE the tick
  (`ended()`, the same arithmetic `spawn_next` uses), so the last press is not a surprise. A failed copy is never reported as the end (the answer says it only when `ended()` is true).
- **They belong to a repeat** (`apply_refine`): asking for either with no repeat is a 400 with the reason, and turning the repeat off puts both back to defaults. A save that names neither leaves them alone, and a copy carries both.
- **The end must be a real day that has not passed** (`clean_until`: year-month-day, 2000-2100, not before the server's UTC today). Blank clears it. Free at every tier; the ceiling on how many tasks repeat is unchanged.
- Not built: headings and projects, a repeat count ("10 times"), and moving a repeat's schedule from the task itself rather than by ticking.

## Lilith wave 5: projects — a name for a group of tasks, two counts, and the work stays when the name goes (against Things)

`lilith_projects.py`, `LilithProject` + `LilithTask.project` (migration 0300, additive), `GET/POST lilith/projects/`, `PATCH/DELETE lilith/projects/<id>/`, `project` on task create and PATCH, `projects` on the board and `limits.projects`.

- **A container, nothing more.** It pays nothing, ticks nothing and never moves a task between lists. Finishing every task in it does not finish it: "done" is the member's press, for the reason a checklist finishing does not tick its task.
- **Progress is two counts** (`tasks_done`, `tasks_total`, Trash left out), never a percentage or score: a percentage of a list the member chose the size of is a number made good by splitting tasks.
- **How many OPEN projects at once is the rung** (Free 3, Premium 6, StatZ 12, owner unlimited; LadderZ row `lilith_projects`). Only a NEW one is refused (402); a member over the number keeps every one and can rename, finish and delete. Finishing frees
  a place; reopening past the number is refused.
- **Deleting keeps the tasks** (`SET_NULL`). **A task is in at most one project, and only one of the member's own**: a foreign or missing id is one sentence, and another member's project is a 404 to edit, so ids cannot be probed. A repeat's copy stays in the project.
- Not built: headings inside a project, ordering tasks within one, and areas above projects.

## Lilith wave 6: a repeat can be counted — "10 times" only ends a repeat, and the nearer limit wins (against Things)

`lilith_when.py`, `LilithTask.repeat_times` (migration 0301, additive, null), `repeat_times` on task create and PATCH, `repeat_times` on every task row.

- **It is how many times it comes up in all, this one included.** Each copy carries one less, and ticking the one that reaches 1 makes none and says so (`end_sentence`: "it was set to repeat a set number of times"). `repeat_last` is true on that task BEFORE the tick, so the screen warns first. It combines with an end date: whichever limit comes first ends it.
- **Only an ending.** It never makes a second copy and never pays (a copy still pays no 🍥); it belongs to a repeat (asking for a count without one is a 400, turning the repeat off clears it, a copy carries it).
- **Junk is refused, never rounded**: a whole number 1-365 (`MAX_TIMES`, the engine's bound, not a tier's), blank clears.
- Not built: a count that restarts, headings inside a project, ordering within a project, areas, priority.

## Lilith wave 7: headings inside a project — a section label, never a list of its own (against Things)

`lilith_projects.py`, `LilithHeading` + `LilithTask.heading` (migration 0302, additive), `POST lilith/projects/<id>/headings/`, `PATCH/DELETE lilith/headings/<id>/`, `heading` on task create and PATCH, `heading` / `heading_name` on every task row, and `headings` (with `tasks_done` / `tasks_total`), `headings_note` and `headings_max` on every project the board serves.

- **A label and nothing else.** It pays nothing, ticks nothing and a task under it keeps its own list (Today, Upcoming…). Counts only, never a percentage, like the project.
- **At most `MAX_HEADINGS` (12) a project, and that is the engine's bound, not a rung**: it is volume inside one project, like checklist lines inside a task. Only a NEW heading is refused (402); every heading stays.
- **A task keeps its heading only while it is in that heading's project** (`settle_heading`): moving it to another project or out of one clears it. A heading of another project or another member is one sentence ("No such heading."), and another member's heading is a 404 to edit, so ids cannot be probed. A heading with no project is refused with the reason.
- **Deleting a heading keeps its tasks** (SET_NULL: they fall back under the project); deleting a project takes its headings and keeps the tasks. A repeat's copy stays under the heading.
- On create a heading is read only together with a `project`; a heading alone is ignored there (PATCH reads it against the task's own project).
- Not built: reordering headings (they sit in the order they were made), ordering tasks within a project, areas above projects, priority.

## Lilith wave 8: areas above projects — a label, on the same rung, and nothing is taken back (against Things)

`lilith_projects.py`, `LilithArea` + `LilithProject.area` (migration 0303, additive, SET_NULL), `POST lilith/areas/`, `PATCH/DELETE lilith/areas/<id>/`, `area` on project create and PATCH, `areas`, `areas_note` and `areas_limit` on the projects read, `limits.areas` on the board.

- **A label and nothing else**: pays nothing, ticks nothing, moves no task. Deleting an area keeps every project and task in it.
- **How many is the rung** (Free 3, Premium 6, StatZ 12, owner unlimited; LadderZ row `lilith_areas`, same constants as projects). Only a NEW area is refused (402); a member over the number keeps all of them and can rename and delete.
- **A project is in at most one of the member's own areas.** A foreign, missing or junk id is one sentence ("No such area."); another member's area is a 404 to edit, so ids cannot be probed. Blank clears it.
- Not built: tasks directly in an area (without a project), ordering of areas (they sort by name), reordering headings, ordering tasks within a project, priority.

## Lilith wave 9: headings can be reordered — one step at a time, and the order is the member's (against Things)

`lilith_projects.py`, no migration (`LilithHeading.position` already existed and ordered every read). `PATCH lilith/headings/<id>/ {"move": "up" | "down"}` swaps a heading with its neighbour and renumbers the project's headings 0..n-1, so ties from older rows are settled by the first move. A move at an edge changes nothing and still answers 200 with the list; anything but up or down is a 400; another member's heading is a 404. A label only: free, pays nothing, touches no task. Not built: ordering tasks within a project or a heading, ordering projects and areas (they sort by name and open-first), priority.

## Lilith wave 10: tasks in a project can be put in your own order (against Things)

`lilith_order.py`, `LilithTask.position` (migration 0304, additive, default 0), `PATCH lilith/tasks/<id>/ {"move": "up" | "down"}` answers `{order: [ids]}`, and `position` rides every task row.

- **A label and nothing else**: free, pays nothing, ticks nothing, never moves a task to another list, project or heading.
- **A move swaps with the neighbour in its GROUP** (same list, project and heading, open, not in the Trash) and renumbers the group 0..n-1. An edge move is a no-op that still answers 200; junk is a 400 ("Move a task up or down."); a finished or trashed task is a 400; another member's task is a 404.
- **Never-moved rows (all 0) fall back to the board's own order** (`done_at, due, -created_at`, then id), so the first move acts on the rows exactly as the member sees them. The first draft tied on id and a move on a screen showing newest-first jumped rows (found by driving it, now a test).
- Not built: ordering projects and areas (they sort by name), tasks placed directly in an area, priority.

## Lilith wave 11: a task directly in an area — a label, and a project's task reads the project's area (against Things)

`LilithTask.area` (migration 0305, additive, SET_NULL), `area` on task create and PATCH, and on every task row `area` (the EFFECTIVE area id), `area_name` and `area_direct` (true only when the task itself holds it).

- **Only a task with no project takes an area itself.** A task in a project sits in the project's area, so asking for both is a 400 with the reason (`IN_PROJECT`), and putting a task in a project clears a direct area it held (the project decides). Taking it out of the project lets it take an area again.
- **A label and nothing else**: free, pays nothing, ticks nothing, moves no list. Deleting an area keeps the task (SET_NULL). Another member's or a junk area is "No such area." (400).
- `_task_dict` reads `project__area` and `area` in the board's one query (`select_related`), so the board costs the same however many tasks have one.
- Not built: ordering projects and areas (they sort by name), priority (Things has none, so it is not "against Things").

## Incognito: an anonymous post fails CLOSED, and the crawl test is what keeps it true

`apps/economy/incognito.py`, `Post.anonymous` (migration 0307), feature `incognito` (Premium). Other members see "Anonymous"; the
server, moderation and the owner still know the author. It is anonymity from members, not from the platform, and the screen says so.

- **`Post.objects` EXCLUDES anonymous posts** (`VisiblePostManager`); `Post.everything` does not. About 120 places query posts and
  110 read an author, and nobody can keep an audit of that true as code is added, so the default is "not there". A path nobody
  thought about (a share card, a sweep, a search, an export, royalties, a profile's post list) simply cannot see one. Forward
  foreign keys (`comment.post`) use the base manager and still resolve it, so check any new code that walks from another row to a post.
- **The opt-ins are few and listed**: the feed (author masked), delete by the author or owner, rating/commenting/reacting in
  `social.py` (the author's own comments read "Anonymous", and nobody is shown as their fan), owner moderation, and the author's own
  storage count. `test_incognito.OPT_INS` names the files; the test fails if another file uses `Post.everything`.
- **`test_no_route_serves_the_post_beside_its_author` crawls every GET route as another member** (ids and usernames filled in) and
  fails if the post's title appears in a response that also holds the author's name. Its first run found a real leak: a card's
  `destinations` ("Radar read of @author", `carry.author`). Add a route that can serve a post and the crawl covers it.
- **It carries nothing that points back**: `incognito.strip` removes skills (a skill's rating is the member's), coach read (its
  share card names them), derived-from, price, gates and playlist consent, and turns a members-only-join into public. No
  contributors, so no credits, royalties, or promotion. No edit afterwards (delete and repost).
- **Limits the member is told before the press** (`NOTE`): what they write can name them, a media file's own name is theirs, and
  posting time can be correlated. Not covered: the per-tab and "everywhere" modes the listing mentions. This is per post.
- Deleting an account still cascades its anonymous posts (a foreign-key cascade does not go through the manager).

## Two-factor sign-in, and the labels that said "not built"

`apps/accounts/twofactor.py`, `TwoFactor`, `/api/auth/two-factor/`: opt-in TOTP (RFC 6238) for the PASSWORD sign-in; Google/Apple
sign-in rely on the provider. A code works once (`last_step`), eight recovery codes are stored hashed and shown once, disabling needs the
password and a code, and a correct password does not clear the failure bucket while 2FA is on (so codes cannot be guessed past the limit).
Mood, InfernoZ, BoardZ and PickConnectZ were flagged "not built" in `logicz.py` / `occ_spec.py` while mounted: a stale flag tells members
not to look for a feature that is there (`test_logicz_truth.StaleFlagsTests`).

## OCC's last tabs (`occ_more.py`)

Code editor (`occ/files/`), Output / Console (`occ/console/`), Search (`occ/search/`), TellZ (`occ/tellz/`, Premium) and GitZ
(`occ/gitz/`, StatZ). All own rows only. The editor refuses a NEW file past the tier's count and keeps every existing one. **GitZ is local:
branches and commits over a project's files, each also an `OccTask`; there is no remote and no push**, because a push needs somebody's credentials
and nothing here stores one. Switching branch refuses to overwrite uncommitted changes unless `force`.

## Skill contracts on a CollabZ deal: agreed percents, moved by each skill's rating on the song

`apps/economy/skillsplit.py`, `CollabDeal.skill_split`, `GET/PUT /collab/<id>/split/`. The starter writes one row per skill
(skill, member, percent; whole percents adding to exactly 100) and everyone SIGNS by accepting the deal; a change takes every
signature but the starter's away. Signed, it decides the song's royalty in `accrue_playlist_royalties_for_date` ahead of parts
and the per-skill haircut: each row's percent × `royaltyfactor.curve` of that skill's rating ON THIS SONG (social item
`skill:<post>:<skill>`, `MIN_RATERS` outside raters; anyone credited or on the deal never counts), else the member's own skill
rating, else the agreed percent; then scaled back to 100% so the song's money stays with its makers, with no row under `FLOOR`
(half) of its agreed percent. A row whose member is not credited on the post earns nothing. ReleaseZ refuses a song with a split
until everyone has signed. Unsigned changes nothing. Recommendation, Corey's to move: the half floor.

## The PickConnectZ dock holds the tier's number of apps: Free 3, Premium 6, StatZ 12 (Corey, Dec 2026)

`TIER_LIMITS["dock_apps"]` (None for the owner's tier, a LadderZ row). It is how many apps the dock at the foot of every page holds in
all: the member's own pins, their most-used apps and their last-used one. The split is the client's and on the device (the frontend's
`dockSlots.js`); the server serves only the total. It replaces `imagez_layers` as the pin number, which made StatZ's dock unlimited.
A member holding more pins than their new plan has pin spots keeps every one; only a new pin is refused.
## Lilith wave 12: areas and projects can be put in the member's own order (against Things)

`LilithArea.position` and `LilithProject.position` (migration 0306, additive), `PATCH lilith/areas/<id>/ {"move": "up" | "down"}` and `PATCH lilith/projects/<id>/ {"move"}`, both answering the whole `serve()` payload. One helper, `lilith_projects.move_among`, swaps with the neighbour and renumbers 0..n-1.

- **A label and nothing else**: free, pays nothing, ticks nothing. Never-moved rows (all 0) keep the order they always had (areas by name; projects open-first then name), so the first move acts on what the member sees.
- **Projects move only among OPEN projects**; a finished one stays put (400, "reopen it to move it"). Junk way is a 400; another member's row is a 404.
- Not built: dragging, ordering tasks across a project's headings, a clock-time reminder on an undated task, several reminders on one task, snooze.

## Buy Energy at 80% — Energy only, never SpinaZ (Corey, Dec 2026)

`energy_buy.py`, `GET/POST /api/economy/energy/buy/`: 100 ⚡ costs 80¢ from wallet money, flat on every plan, whole hundreds
from 100 to 10,000 a purchase. One conditional update takes the money (a short balance moves nothing and writes nothing), and
both halves are in LogZ. **Corey: "don't sell SpinaZ for less, only Energy"** — SpinaZ has no purchase path at all, and a test
fails if this module mints it. It does not stack with a top-up: adding funds already grants ⚡ by plan (`ENERGY_TOPUP_MULT`
1x / 2x / 4x per cent), which beats 80¢ per 100 on Premium and StatZ, so the quote serves both and the screen says so.
Free's top-up rate is 100 ⚡ a dollar against 125 here. Moving the price is `CENTS_PER_100`.

## SentenceZ: a delete is a Trash, and a note keeps earlier versions under the plan's number (Corey, Dec 2026)

`apps/economy/worksaves.py`, `WorkSave.trashed_ms` and `WorkVersion` (migration 0310, additive). The kept-work table already held a note per row; two things were missing from it as a note app:
a delete that could be taken back, and a way back to an earlier draft. Both are `sentencez` only (`TRASH_APPS`, `VERSION_APPS`); every other app's delete is still a hard delete.

- **DELETE moves to the Trash** (`trashed_ms`, 200 with `purge_at`); `?forever=1` is the hard delete; `POST works/<app>/<wid>/restore/` takes it out. Trash past `TRASH_DAYS` (30) is removed when the owner next
  lists (no cron). A trashed note does not use the live `MAX_WORKS_PER_APP`; restore is refused (409) if the live list is full. A late autosave of a trashed note updates it but does not resurrect it.
  The Trash is bounded (`MAX_TRASHED`, 100): the 101st moves the OLDEST trashed one out for good and the response says `purged_oldest`. That is a deliberate trade: an unbounded Trash is a loop of create-and-trash.
- **Versions are made by the server from the work's own saves, never from a request body.** On a PUT that changes the data, if the newest version is at least `VERSION_EVERY_MS` (20 min, SERVER clock) old, the
  state being overwritten is kept as an automatic version. `POST …/versions/ {label}` saves the current state by hand; saving what is already the newest answers `saved: false`. `GET …/versions/<id>/` is the
  full data, `DELETE` removes one, `POST …/versions/<id>/restore/` puts it back.
- **How many are kept is `TIER_LIMITS["note_versions"]`: Free 3, Premium 6, StatZ 12, owner unlimited** (a LadderZ row). The oldest AUTOMATIC version rolls off to make room; **a version the member saved by hand never
  rolls off for an automatic one** (the automatic one is skipped instead), and a hand-made one at a full plan of hand-made ones is refused with "delete one first" and what the tiers above keep. This is a rolling window,
  so it is the one place a count here removes something by itself: said on the screen before anything is pressed (`note`), and why a hand-saved version is protected.
- **A restore can be undone.** What is there now is kept as a version first ("Before restoring"), and the restored work's stamp is its own `updated_ms + 1`, which is on the CLIENT's clock: a device whose clock is
  behind the server must not have its very next autosave refused as older. Version spacing uses the server clock; the work's stamp never does.
- Account deletion cascades versions (FK). Free at every tier; spends and earns nothing.
- **Cost, said plainly:** each version is a copy of the note's JSON (up to 1 MB), so 12 versions of a large note is up to 12 MB per note on StatZ. The 50-note cap bounds it; if it ever matters, store diffs.

## SentenceZ: pin, folders, tags and search of what is INSIDE a note (Corey, Dec 2026)

`worksaves.py`, `WorkSave.pinned` / `.folder` / `.tags` (migration 0311, additive), `PATCH works/<app>/<wid>/meta/ {pinned?, folder?, tags?}`,
and `q`, `folder`, `tag`, `pinned` on `GET works/?app=sentencez`. The list also serves `folders`, `tags` (each with a count), `folder_limit`,
`folder_note`, `tags_per_note` and, for a search, `matches` ({wid: a short run of the member's own words}).

- **Organising is its own write.** Pin, folder and tags go through `meta/`, never the autosave PUT, so a keystroke can never put a folder back and a
  folder change needs neither the note's text nor its stamp. A test saves after organising and checks nothing moved.
- **A folder is a label, not a table.** `folder` is a string on the note (case-folded: "album" files into "Album"); the folders a member has are the
  distinct names on their live notes, so deleting the last note in a folder is how a folder goes away and there is nothing to drift. Trashed notes do
  not count toward the number.
- **How many folders is the rung** (`note_folders`: Free 3, Premium 6, StatZ 12, owner unlimited; a LadderZ row). Only a NEW folder name is refused
  (402, with what the next plans keep); filing into one you already have is always allowed, and anybody over the number keeps every folder and may
  empty, rename-by-refiling and use them. Said BEFORE anything is pressed (`folder_limit`, `folder_note`).
- **Tags are off the rung, on purpose**: they are volume inside one note (`TAGS_PER_NOTE` 6 of `TAG_MAX` 24), like checklist lines inside a task.
  Cleaned, never refused (a `#`, blanks and repeats are dropped).
- **Search is plain words over the title, tags and the note's own text, every word somewhere**, never a pattern, done in Python over at most
  `MAX_WORKS_PER_APP` (50) rows rather than in the database (a JSON `icontains` is not the same on SQLite and Postgres, and the suite runs on SQLite).
  A body hit carries a snippet; a title or tag hit has none. Only `data.text` is read (plain text), never the HTML. Nothing leaves the account.
- Pinned notes lead the list, newest first inside each group. Pinning is free and pays nothing; none of this feeds a rating, price or rank.

## SentenceZ: [[links]] between notes, by title, carried along when a note is renamed (Corey, Dec 2026)

`worksaves.py`, no migration. `GET works/sentencez/<wid>/links/` answers `out` (each `[[Title]]` in the note's plain text, once each in order, with the
member's own note it names or `wid: null`) and `back` (the notes whose text links to THIS note's title).

- **A link is a title, resolved when read.** Nothing is stored beside the text, so there is no index to drift and a deleted or trashed note simply
  stops resolving (Trash notes are not live). Matching ignores case and spacing; two notes with one title resolve to the first. A link to a title with no
  note is a visible "no note has this title yet", never an invented target.
- **A rename carries the link** (`rewrite_links`, called from the autosave PUT when the name changed): every `[[old]]` in the member's OTHER live notes' `text` and
  `html` becomes `[[new]]`, the other note's stamp moves by one so a device copy cannot silently outrank it. The note's own text is left alone. Cost, said plainly:
  the name comes from the title or first line, so retyping a title mid-word rewrites links as it goes, and a link to a name another note ALSO took will follow
  whichever note you renamed. Plain string work over at most 50 rows; no versions are made for the notes rewritten.
- **Only your own live notes, one app** (`META_APPS`); another member's note is a 404 and a journal id is a 400. Free, spends nothing, feeds no rating.

## SentenceZ: a note as a link, or as a post (`notes_share.py`, migration 0312)

`NoteShare` (one per note, a snapshot), `GET/POST/DELETE works/sentencez/<wid>/share/`, `POST works/sentencez/<wid>/post/`, and the open page `GET notes/s/<token>/`. The writing coach already reads the open note on the SentenceZ screen, so that door is not rebuilt here.

- **Nothing in a request body reaches what is published.** Title and words come from the member's stored note; a test posts forged `title` / `text` and asserts they are ignored.
- **A link is a COPY of the plain text**, taken when Share or Update is pressed. Editing the note changes nothing a stranger reads until Update (`stale` says so). Pictures and tables are not in it: a public page of them would need its own safe renderer. The token is random, not the note's id.
- **It ends with the note**: a trashed note's link answers the same 404 as an unknown token (restoring the note brings it back), deleting for good cascades, and taking the link down is always allowed. Open logged-out, and the page carries the author's handle: the screen says both before the press.
- **How many live links is `note_links`: Free 3, Premium 6, StatZ 12, owner unlimited** (a LadderZ row). Only a NEW link is refused (402, "every one of them stays up", with what the next plans keep); Update is never refused, and a member over the number keeps every link.
- **A post is the ordinary path** (`postz.create_post`, text only: the title and the words as the description, visibility the member's). It is free and, having no media or score, is not one of the day's submissions. It is refused BEFORE anything is made when the note has no title or words, holds more than the post's 4,000 characters or the plan's character limit (the sentence has the number); a post is never silently cut. StatZ's unlimited character limit is untouched.
- **Not built:** reporting a shared note (a public page of member text is a moderation surface; the owner's moderation tools do not yet reach `NoteShare`), view counts per day, and a share that carries pictures.

## Lilith pays engagement automatically: standing daily rewards, a popup that says why (`lilith_engage.py`, migration 0313)

Corey: most members never open Lilith or write a task, and 🍥 now buys a membership, so using the platform should earn toward upgrading with nothing to set up. Two things changed, and one old rule was deliberately reversed.

- **Standing daily quests** (`lilith_engage.QUESTS`) exist for every member with no enrolment: score a take, make a post, rate 3 posts, write a journal entry, log a workout, 5 🍥 each. Each is one of `lilith_actions`' verified actions, so a ROW this platform wrote proves it; cheap-to-fake ones (a message to a second account, a typed comment) are left out. Paid once per quest per local day (`LilithPayout` kind `daily_engage`, ref `eng:<key>:<date>`, claimed under a row lock).
- **The hourly `manage.py sweep_lilith`** (in `render.yaml`) pays them the hour they happened for every member seen in the last two days, whether or not Lilith was opened, and ticks every verified task and routine the same way (`lilith_taskz.sweep_for_everyone`). Opening Lilith runs the same sweep, so the screen is never behind the popup. The board serves `engage` (each quest with its 🍥, progress, `earned` and `open_in`) so the gain is stated before it is earned.
- **One ceiling, `ENGAGE_DAILY_MAX` = 200 🍥 a day**, shared by the quests and the verified tasks (a quest that would pass it is skipped, never part-paid). At 1 🍥 = 1¢ that is $2 a day, about 6,000 🍥 a month. **Corey raised each reward from 5 to 50 🍥 (Dec 2026)**, so four of the five quests a day fill the ceiling and a StatZ month (1,500 🍥) is earnable in about a week of full use. That is real money out: watch `LilithPayout` kinds `daily_engage` and `verified_task`. **A recommendation, Corey's to move**, and the cost exposure is real: it is cash-like because 🍥 buy plans. `PLATFORM_TASK_SPINAZ` (50) and its 5-a-day count move with it.
- **Reversed: a VERIFIED task now pays** (source `platform` WITH an `action`), 5 🍥, where the old rule said the action "already paid" so the task paid nothing. A platform task that only names an app has no action, is proven by nothing, and still pays nothing (`test_a_door_that_only_names_an_app_pays_nothing`). Lilith's own auto-added tasks (`source: auto`) still mint nothing: automation does not tick them, the member's own action does, and those are the quests.
- **Told, with the reason** (`Notification` kind `lilith_done`, in `push.KINDS`, so a member can mute it): "Lilith paid you +50 🍥 for what you did today: make a post." The frontend shows it as a popup that opens Lilith.
- **Not built:** per-hour latency below the cron (an action is rewarded up to an hour later, the popup says "within the hour"), a rung for streaks of quest days, and reading `Membership.last_seen` as "active" (a member who acts without their last-seen moving is picked up the next time they open the app).

**Comments and messages now earn too (Corey, Dec 2026):** two more standing quests, `comment` and `message`, 5 🍥 each (the other five pay 50), once a day each and inside the 200 🍥 ceiling. They were left out first as cheap to fake; Corey's call is engagement first, so a second account can earn at most 10 🍥 a day this way. Tighten (distinct recipients, a minimum length) if it is ever farmed.

## Locked lines and feedback in Sentence ConnectZ: the member's words are data, and a lock is enforced after the model answers (Corey, Dec 2026)

`sentencez.py`: `locked` (a list of lines, Fix my lyrics only) and `feedback` (every kind). Both ride in the prompt as delimited DATA (`LOCKED LINES`, `THE MEMBER'S OWN DIRECTION`) with the delimiters stripped, so neither can close its own block or switch off a rule, the reply format or the other.

- **A lock is not a request, it is checked.** `clean_locked` keeps only lines that are really in the member's lyrics (once each, `LOCK_MAX_LINES` 60). After the writer answers, `parse_revision` drops any change whose `before` is a locked line, PUTS BACK a locked line the writer altered when it kept the song's shape (same number of lines), and **refuses the run (502, not charged) when a locked line is missing and cannot be put back**. A change is also dropped when its `after` is not in the returned lyrics. The result carries `locked_lines` so the screen can say how many were held.
- **Feedback is the member's direction** (`clean_feedback`, `FEEDBACK_MAX` 600): "darker, keep the chorus short, no slang". It is honoured as far as the rules allow, never above them. Stored on the work as `inputs.feedback`. A take's promo and the writer-from-a-take path do not take it (their brief is the server's own).
- Served on GET: `feedback_max`, `lock_max`. Free: the price of a run does not change. `test_sentencez_locks`.

## The owner sees where each signed-in member goes (`memberpath.py`, Dec 2026)

`MemberStep` (migration 0314; also `TakeScore.posted_post`): one row per thing a SIGNED-IN member did: `join` (where they came from), `tab` (an app opened), `download` (apk, exe, exe-portable, aab). `POST memberstep/` is the member's own, and drops junk without an error; `GET owner/members/path/?days=&user=` is owner-only (`is_owner`, 403 otherwise) and serves every member with `joined_from`, last seen, tab counts, downloads, and one member's ordered trail.

- **Separate from the anonymous counts on purpose** (`tabopens.py` stays anonymous). **Navigation only**: no content, message or search. The privacy policy (frontend) says so, and a member's deletion cascades the rows. Rows are capped 300 a member a day and deleted after 90 days (swept when the owner reads).
- **`join` is written once and only for an account under 30 minutes old**, so nobody can rewrite where they came from and the client cannot invent a history for an old account. Accounts before this existed read "unknown", never a guess.
- **A take remembers its post** (`TakeScore.posted_post`, a plain number so a deleted post cannot touch the take); `take_row` serves `post_url` so the take can open and share the post it became.
- Logged-out downloads are not recorded (no member to name). `test_memberpath`.

**Each step also says which kind of screen it was on** (`MemberStep.device`, migration 0354): phone, tablet or desktop, measured by the
client's `deviceShape()`, never a user agent. Anything else is stored blank, and so is every step before Dec 29 2026. It stays on this
owner-only record; the anonymous funnel's `dev` is still never joined to a member. The privacy policy names it.

## PoliticZ: a declared stance, private by default, and never readable through the search (Dec 2026)

`politicz.py`, `Profile.politics` (migration 0315), `GET /api/economy/politicz/`, `?politics=` on the member search. ReligionZ's shape (closed list, leaf key stored, `""` = hasn't said, junk clears and never refuses, both profile writers use `clean_politics`), with two deliberate differences, both because a political opinion is among the most sensitive things a member can state:

- **Private by default** (`visibility.DEFAULTS["politics"]` = PRIVATE). A default that publishes it would be a disclosure by accident.
- **The search is not an oracle.** `MembersView` matches a stance only for a member whose setting lets THIS viewer see it (`can_see`), so a hidden stance never appears as a filter result. `test_politicz` pins it. A card never carries a hidden stance (`redact`).
- Pays nothing, moves no rating, skill, price or rank, and nothing is inferred from posts or follows.

## Reminders for new members, and a notice when somebody posts (Dec 2026)

- **`welcome_nudges.py`** (kind `welcome`, migration 0316, hourly `send_welcome_nudges` in `render.yaml`): accounts 20 hours to 14 days old, not onboarded, not seen in the last 3 hours. The next step they have not done, read from rows (persona, a `TakeScore`, a `Post`, three `ItemRating`s), in OnboardZ's order; at most one reminder every 12 hours (`GAP_HOURS`), each step at most twice and the second no sooner than 48 hours later, a closing "come back" note from day 4. The cadence was a day and was raised (Corey: constant notifications are what made Temu stick). **The cost, said plainly:** more reminders mean more mutes; push for this kind is on by default and quiet hours still apply.
- **`newpost_notify.py`** (kind `newpost`, migration 0317): every post announces itself in-app to every other member, **push off by default**; public and non-anonymous posts only; never across the age wall or a block; a posting spree collapses to one unread entry per author for 6 hours; over `BROADCAST_MAX` (500) members it goes to followers only. The author gets "Your post is live". Every row's `item_id` is `post:<id>`, which the bell turns into a button. Swallowed, so a post never fails on it.
- Neither pays or costs anything (a test fails if they name a spend primitive). A member can mute either kind in notification settings.

## Notices for everything members make, reminders about their profile, and email beside the bell (Dec 2026)

- **`newpost_notify.announce_item`** is the one announcer: a public post, an open battle, a venue night and a public playlist tell every other member in-app with a target (`post:|battle:|venue:|playlist:<id>`) the bell turns into a button; the author is told too ("Your … is live"). **A collab deal tells only the members NAMED on it** (`to=`): a deal holds money. Push for kind `newpost` is OFF by default; never across the age wall or a block; one unread entry per author per kind-prefix per 6 hours; above 500 members it goes to followers only.
- **`welcome_nudges.py`** (kind `welcome`): the getting-started steps (OnboardZ's order: persona first), a persona reminder for six months (`PERSONA_DAYS` 183, one a fortnight after week two, capped), and then, to day 30, the optional profile parts one at a time and each ONCE: PersonalitieZ, LanguageZ, NationalitieZ, birthday (ZodiacZ), ReligionZ, PoliticZ, PreferenceZ, SubstanceZ, HealthZ. Only what is still empty is asked; PreferenceZ and SubstanceZ are adult-only so a known minor is never asked (`is_minor`; unknown age counts as an adult, as everywhere). Each text says it is optional and never claims a privacy setting the code lacks.
- **Email beside the bell** (`_emit`, `UserPreferences.welcome_email`, migration 0318): the same reminder by email where `EMAIL_HOST` is set and the member has an address and has not stopped it; one-click `welcome/stop/` (GET asks, POST stops) and List-Unsubscribe in every message; `welcome/email/` is the member's switch. **Religion, politics, preferences, substances and health are NEVER emailed** (`NO_EMAIL`): an inbox is shared, forwarded and synced in ways a bell is not. The owner is told when somebody joins (`tell_owner_of_new_members`).
- Pays and costs nothing. **The cost, said plainly:** more reminders mean more mutes and unsubscribes; every kind is mutable.

## Welcoming a new member is rewarded, and only when it was a real exchange (Corey, Dec 2026)

`welcome_reward.py`. Corey: new members are the focus, so anything done with them is the best reward. It pays a welcomer `REWARD` (10 🍥, a cent each, Corey's to move) when (a) the new member REPLIES to a message the welcomer sent first (`on_reply`, hooked in the DM send), or (b) the welcomer RATES a post of theirs (`on_rating`, hooked where a rating is first created). Sending alone pays nothing: it costs nothing to type.
- **Guards:** once per welcomer per new member (a `Transaction` with `app_key="welcome"`, `target="welcome:<id>"`, so no new table), only in the new member's first `WINDOW_DAYS` (7) and not in the first `MIN_AGE_HOURS` (1), at most `WEEKLY_MAX` (5) paid welcomes a week, never across a block or the age wall, never between accounts `dupez` ties strongly. Both hooks are swallowed.
- **Cost, said plainly:** at most 50 🍥 a week per welcomer; a farmer needs distinct new accounts that pass the dupez check. Tighten there first if it is abused.
- Also in `welcome_nudges`: `tell_members_of_new_members` ("say hi" notice, `member:<name>`) and `remind_owner_to_greet` (`dm:<name>`), run by `send_welcome_nudges`.

## JournalZ wave 4: On this day

`journalz_insight.JournalOnThisDayView`, `GET /api/economy/journalz/onthisday/[?day=YYYY-MM-DD][&journal=main|<id>]`, no migration. Entries the member wrote for this date in earlier years (month and day match, year earlier; 29 Feb only matches 29 Feb), newest year first, at most 50, each `{id, day, year, years_ago, title, snippet, starred, mood}`. Own entries only; empty list when none; junk day or journal is a 400. Free; nothing is scored or counted (`test_journalz_insight.OnThisDayTests`).

## BudgetZ wave 4: savings goals (declared, free, on the rung)

`budgetz_goals.py`, `BudgetGoal` (migration 0319), `GET/POST budgetz/goals/`, `PATCH/DELETE budgetz/goals/<id>/ {name?, target?, add?, take?}`. A name, a target and what the member SAYS they have put aside: both numbers are typed, nothing reads a bank, and putting money aside does not change In, Out or Left. Progress is two numbers and a share, never a score; `saved` never goes below 0. How many is `budget_goals` (Free 3 / Premium 6 / StatZ 12, LadderZ row): only a NEW goal is refused, every goal stays editable and deletable. Free. **No screen yet** (the API is ahead of its client, which is allowed).

## Two more upgrade offers, each sold at a wall the member is measurably at

`offerz_engine.OFFERS` gained `storage_nearly_full` (a Free member at 80% or more of their own storage cap: "You're using N MB of 500. Premium keeps 5120. Nothing is removed when you're full; new uploads wait.") and `portfolio_full` (a Free member holding every portfolio link Free keeps). Both follow the five rules: true from the member's own state at request time, every number read from `TIER_LIMITS`, dismissible, and the CTA lands on `membershipz-plans`. Their data is read in `_context` only for Free members (one aggregate and one profile read), so Premium and StatZ pay nothing for them. They state what stays ("every link you have stays"), because a tier says how much, never whether. `test_funnel_offers` fires both from a `_full_free_user` state.

## Vote reminders and the profile checklist

`vote_nudges.run_due` (hourly inside `send_welcome_nudges`): a member seen in the last 3 days is told, once per battle and at most once a day, about an OPEN battle with two or more entries that they are not in and have not rated; only members who may be told about the host (`newpost_notify.recipients`). Text states the gain ("+1 ⚡ a rating, free"), item `battle:<id>`, kind `newpost` (push off). `welcome_nudges.checklist` + `GET profile/checklist/` serve the optional profile aspects as done/not done (adult-only ones absent for a known minor); a fact, never a score.

## JournalZ wave 5: a daily reminder to write

`journalz_remind.py`, `JournalReminder` (migration 0320), `GET/PUT journalz/reminder/ {on?, hour?}`, hourly `send_journal_reminders` (appended to `render.yaml`). Off until turned on; at the member's chosen hour in their OWN day (`push.tz_of`, else US Eastern), only on a local day with no entry, once per day (`told_for` claimed by one conditional update before the notice is made), never late. It only tells (kind `habit_reminder`, so their notification switches and quiet hours apply), pays nothing and counts nothing. Changing the hour clears `told_for`. Item `journalz:write`.

## The personality test can be worded for a persona

`personalityz.questions(depth, persona)` and `GET personalityz/test/?persona=`: the first four statements per axis are re-worded for producer, designer, writer, video, developer and manager (`PERSONA_BANK`, `family_for`); anything else keeps the music wording. **Ids and sides per position never change**, so `score()` needs no persona and a code means the same either way; the response says `worded_for`. `test_personalityz.PersonaWordingTests` pins sixteen statements per family and unchanged ids and sides.

## The Pitch Editor is Autotune's feature, not a new StatZ row (Dec 2026)

The frontend's `daw/PitchEditorPanel.jsx` (note-by-note pitch editing of one voice or one melody line) is gated by the SAME `daw_autotune` feature as Autotune: it is the same
family (a pro pitch effect that runs on the member's device), so no new `FEATURES` / `DRIVERS` row was added and `test_statz_drivers`' walk is unchanged. Only the label moved
("Autotune and the Pitch Editor: ..."). **Looking at the detected notes is free at every tier; moving a note and rendering is StatZ's (or the sample's).** Nothing is sent to the server and
nothing is charged. If it ever needs its own limit, add a row here first.

## A shared SentenceZ note can be reported, and the owner can take the link down — never edit the words (Dec 2026)

`NoteShare` was a public page of member text with no way to report it. `owner_moderate.py` now knows `note:<token>` (NOUN "shared note"; the ref is the link token, which is what the public page has). The
owner reads the words from the queue like any reported item; **Remove** deletes the `NoteShare` row, so the PUBLIC LINK goes and the note stays the writer's (a `WorkSave` is not touched), with a reason,
a `ModerationAction` row and the writer told why. **Edit is refused with its reason (400):** a note is the member's own writing, the remedy is the takedown, and an owner edit would put words in somebody's
mouth on a page that carries their handle. The report itself is the existing `POST report/` (one per member per item, signed in only, so a report from nobody is not possible). `ModerationAction.kind` is
`varchar(10)`; "note" fits. Tested in `SharedNoteModerationTests`.

## Lilith wave 13: This Evening — a flag on a Today task, and only while it is true (against Things)

`lilith_evening.py`, `LilithTask.evening` (migration 0321, additive), `evening` on task PATCH, and `evening` on every task row. Free at every tier, and not a count of things a member makes, so no rung.

- **A flag and nothing else**: pays nothing, ticks nothing, sends nothing, moves no task between lists (`test_it_pays_and_costs_nothing`).
- **Only a task in Today can be for the evening.** Asking on another list is a 400 with the reason. A task that leaves Today (PATCH bucket or the move endpoint) stops being one, so coming back to Today later is not quietly "this evening". `bucket=today` and `evening=true` in one save works.
- **Served only while true** (`shown`: evening, in Today, not done), so a path that forgot to clear it can never show a task outside Today as evening.
- Not built: a reminder that fires in the evening (a reminder is its own, explicit setting), snooze, and a clock time on an undated task.

## BodieZ wave: a note that stays with a lift, and a calendar of the days you trained (Jefit / Strong)

`bodiez_notes.py`, `BodieZLiftNote` (migration 0322, additive), `GET bodiez/lift-notes/`, `PUT bodiez/exercises/<id>/note/ {text}`, `GET bodiez/calendar/?month=YYYY-MM`. Free at every tier, spends nothing.

- **A lift note** is one private line of text per member per lift (500 characters): "seat at 4", "left knee, go lighter". A blank clears it; too long is a 400 with the number and the old note is kept; another member's custom lift is a 404. It is volume inside one lift, not a count of things a member makes, so it has no rung (like checklist lines in a Lilith task). It scores nothing and nothing reads it. The list is one query however many notes.
- **The calendar** is, per day with a FINISHED session, how many sessions and working sets (a warm-up is not counted), plus the nearest other months that have any. A day with no mark is a day nothing was logged, not a missed one, and the note says so. A junk month is a 400. Days are the server's UTC date, said on the screen. `first_weekday` is the weekday of the 1st (Monday = 0) because the grid pads that many blanks.
- Not built: progress photos (the owner's privacy decision, as before), per-set effort ratings, and calendar marks for planned future sessions.

## JournalZ wave 6: where you wrote from, and who you wrote about (Day One's Map and People, as lists)

`journalz_insight.JournalWhereView`, `GET journalz/where/[?journal=]`, and a `place` filter on the entry list (`?place=`, exact and case-insensitive; `?person=` already existed). No migration, free, own entries only.

- **Counts of what the member typed**: every place name and every person tag with how many entries carry it and the last day, most entries first, capped at `WHERE_MAX` (100) each with the true total served. A place is matched case-insensitively and shown as typed on the newest entry; people are the stored lower-cased handles. No ranking of people or places, and the note says so.
- **Coordinates are never served here** (a test asserts no `lat`): only the name the member typed. The list view's own redaction of coordinates for other readers is unchanged.
- The shelf scope is the same `_scope` the calendar and stats use; a junk `journal` is a 400.
- Not built: a map (nothing renders tiles without a third-party map provider), and merging two spellings of one place (the tag manager's rename is for tags only).

## CalendarZ wave 1: a member's own events, and the calendar as a .ics file (against Google Calendar)

`calendarz_mine.py`, `CalendarEvent` (migration 0323, additive), `GET/POST calendarz/events/`, `PATCH/DELETE calendarz/events/<id>/`, `GET calendarz/export/?file=ics`. A new source `mine` ("My events") joins the calendar read.

- **Private and solo.** An event is a title, a day, optional start and end times and a note, and names no other member, so there is no invite, no notification and no age-wall question. Another member's id is a 404. Deleted with the account.
- **The count is the engine's, not a rung**: `MAX_EVENTS_PER_MEMBER` (500) is volume, like checklist lines in a task. It only refuses a NEW event (402, "every one of them stays") and never removes one.
- **An edit changes only what it names**, and an end time needs a start and must be after it, checked against the stored start too.
- **The file is the screen's own list.** The export runs `CalendarView` for the same window and filters, so a hidden birthday stays out and nobody else's events can appear. Text is escaped and long lines folded to 75 octets (RFC 5545). The parameter is `file`, never `format`.
- Not built: reminders (nothing here sends a notification on a schedule for a calendar event), repeating events, invites and time zones per event (times are the server's local time, as the rest of the calendar is).

## BudgetZ wave 5: split a line across categories — the parts add to the line exactly, and part one IS the original row

`budgetz_split.py`, no migration (a part is an ordinary `BudgetLine`, source `split`), `GET/POST budgetz/line/<id>/split/ {parts: [{category, amount?, note?}]}`. YNAB's and Monarch's split transaction: a $120 receipt that is $80 of gear and $40 of food.

- **The sum is the whole rule.** Two to eight parts (`MAX_PARTS`, the screen's bound, not a tier's), amounts in cents adding to the line exactly, so In, Out and Left for the month are the same after as before (a test pins it). The last part may leave its amount blank and takes the rest, which must be above zero. A short or over split is refused with how far it is ("$10.00 short") and nothing is written.
- **Part one IS the original row** (same id, date, kind and `ext_id`), so a bank sync or a re-imported CSV still recognises the payment and never brings the whole amount back beside its parts. The others are new rows with no `ext_id`. A rule's line keeps its `rule:<id>:<date>` id in part one for the same reason.
- **After a split the parts are the member's own lines.** `BudgetLineView` treats source `split` like `manual` and `rule` (editable in full). That is the one way an arrived line's amount can change, and it can only change by being divided: the sum is checked once, here. Editing a part afterwards is the member's call and the month shows what they chose.
- Parts count toward `MAX_LINES_PER_MONTH` and a split that would pass it is refused whole (the row and the new ones are written in one transaction, the line locked). Only the line's owner can split it (another member's id is a 404). Free, spends and earns nothing (a test fails if the module names a spend primitive).
- **Not built, and why:** merging the parts back (nothing links them: a group id would be a migration, and "delete the parts and add the original" is one line of explanation), splitting across months or dates, and percentage splits.

## CalendarZ wave 2: events that repeat — one row and a rule, days worked out when read, and one day can be taken out

`calendarz_mine.py`, `CalendarEvent.repeat` / `.repeat_until` / `.skips` (migration 0324, additive; `repeat` is `varchar(7)`, "monthly" is exactly 7). `repeat` is `daily | weekly | monthly | yearly` or blank, `POST calendarz/events/<id>/skip/ {day, skip?: bool}` takes one day out of a series or puts it back, and the events list also serves `repeats` (the labels) and `repeat_note`. Free, spends nothing, tells nobody.

- **Nothing is stored per day.** A series is ONE row; `occurrences()` works out the days when the calendar is read, so there is no copy to drift and deleting the event ends every day of it (the screen's button says "Delete the series"). A calendar event for a repeating day has the id `mine:<id>:<day>` so the list and the .ics file give each day its own key and UID; a plain event keeps `mine:<id>`.
- **A month rule is anchored on the event's own day, never drifting.** A series on the 31st lands on 31 Jan, 28 Feb, 31 Mar, 30 Apr: it falls back to the end of a short month and returns to the 31st (`_anchored`), unlike Lilith's repeat, whose copy-by-copy drift is accepted and said. A yearly 29 February lands on the 28th in other years. A weekly series keeps its weekday when a window starts mid-series. `is_occurrence` (one day) and `occurrences` (a window) are two ways to ask the same question and a test holds them together.
- **The end day is the last day a copy may land on** (`repeat_until`, inclusive) and belongs to a repeat: asking for one with no repeat is a 400, an end before the start is a 400 (checked against the STORED start on a partial edit), and turning the repeat off clears the end and the skips.
- **A skip must be a day the series really falls on** (and not after its end), so a request cannot invent one; at most `MAX_SKIPS` (366, the engine's bound, not a plan's number) and a refusal keeps every one already out. Moving the series' start or changing its rule keeps only the skips the new rule still lands on (`_valid_skip`) rather than leaving dates that mean nothing. `skip` must be a real boolean (a first draft would have read "yes" as true). Somebody else's id is a 404.
- **One read never fills more than `MAX_OCCURRENCES` (400) days of one event.** A daily event over a hundred-year window cannot make the response unbounded (a test pins it).
- **An occurrence says where its series starts** (`series_day`, `repeat_until` on the calendar event), because the screen edits the SERIES: opened on the pressed day, saving would have moved the whole series to one Tuesday.
- Not built: a reminder before an event (it needs the hourly cron and the member's own time zone, like Lilith's), editing one day alone (a day is taken out or the series is edited), "every second Tuesday", and a per-event time zone.

## CalendarZ wave 3: a reminder on your own event — it only tells, on the hour, in your own time, and never once it has begun

`calendarz_remind.py`, `CalendarEvent.remind` / `.reminded_for` (migration 0326, additive; it also adds the `event_reminder` Notification kind, which is 14 characters because the column is 16), `remind` on event create and PATCH,
`reminds`, `remind_note`, `reminding` and `remind_limit` on `GET calendarz/events/`, and the hourly `manage.py send_calendar_reminders` (appended to the cron's `startCommand` in `render.yaml`). The same hourly cron and notification path as Lilith's task reminders.

- **Four choices, each one an hourly check can keep**: the morning of the day (9:00 local), 1 hour before, 3 hours before, 1 day before. **There is no "10 minutes before" on purpose**: the check runs once an hour, so a ten-minute promise would be
  kept by luck. The note says "within the hour" rather than claiming a minute it cannot hit. Adding a choice means asking first whether an hourly sweep can honestly keep it.
- **It only TELLS.** An in-app notice, and a push for anybody who allowed them (`push.KINDS["event_reminder"]`, default on, its own `EVENT_DAILY_CAP` of 6 so a busy calendar cannot eat a message). Pays nothing, moves nothing, invites nobody; the event stays private.
- **Once per occurrence, and never late.** `reminded_for` is the occurrence day already told, claimed by one conditional update BEFORE the notification is made, so two cron runs send one (the cost, as everywhere here: a failed send is lost, not repeated). A reminder
  goes from its moment until the event BEGINS (until the end of the day for an all-day one), so a missed hourly run is caught up inside that window and nothing is ever sent for something already underway. A repeating event is told once per day it falls on, and a member
  who was away is told only for the LATEST due occurrence, never once per missed day. Skipped days and ended series are not told (`occurrences` is the one rule).
- **It needs a time to count back from, and an edit cannot leave one that can never fire.** "1 / 3 hours before" is refused for an all-day event; "morning of" is refused for an event that starts at or before 9:00 (the morning would come after it began). The check
  (`combo_problem`) runs against the WHOLE merged event, so removing a start time from an event that has "1 hour before" is refused rather than saved and silently dead.
- **Local time from the member's own clock** (`push.tz_of`, else US Eastern). The times typed on the event are the member's wall clock, so a reminder compares them with their local time. **Cost, said plainly:** the calendar list itself still reads times in the server's zone
  (existing behaviour), so a member whose browser zone differs from the server's sees the calendar and the reminder disagree by the offset. Not changed here.
- **How many events carry a reminder at once is the rung** (Free 3, Premium 6, StatZ 12, the owner unlimited; LadderZ row `calendar_reminders`). Only a NEW reminder is refused (402, `at_limit`, "every one you have keeps firing"); every one already set keeps firing and can
  change. A past one-off and a series that has ended do not use a place. Events themselves stay volume, capped by the engine (`MAX_EVENTS_PER_MEMBER`), not the rung.
- **Changing when it fires can fire again; a retitle never does.** A save that changes `remind`, `day`, `start_time` or `repeat` clears `reminded_for`.
- **The .ics file carries it**: each event with a reminder gets a `VALARM` whose trigger is relative to its start (`-PT1H`, `-P1D`, `PT9H` for the morning of an all-day event). Cost: a member who imports the file gets the reminder from their calendar app as well as from here.
- **Found on the way, and not mine:** `apps.accounts.tests.AuthFlowTests.test_me_refuses_a_bio_over_the_tier_limit` fails on a clean `origin/main` (`e53cb05`): the char-limit raise in that commit left the test's bio under Free's new limit. It is Corey's number, so the test or the number moves with him.
- Not built: a reminder at a clock time, several reminders on one event, snooze, minutes-before (needs a faster cron), and a per-member default reminder for new events.

## SongZ: one finished song, scored whole and then part by part

The marketability coach. A member sends one finished song; it is scored on Opening, Replay, Identity, Clip Moment and
Release Ready, and the same listen scores every voice and instrument it can hear apart (`songparts.py`).

- **It judges a song against its own genre's audience and never predicts.** No streams, no odds, no virality: nobody can
  hear those in a file. Never the artist's looks, age or following.
- **A part is scored on its own coach's dimensions with the one formula** (`strength_weighted_exact`). The model gives
  dimensions, never a part's overall. Two voices are two parts. Under three dimensions heard, the part is left out.
- **Every tier sees every part's number and what is working. Premium opens the detail** (each dimension, why, tip, drill,
  What if). The part's own coach stays open to everybody, so the tier says how much and never whether.
- **`songparts.view` is the only door for the detail and `public` the only one for a share card.** The line-up is popped off
  the payload before anything serves, shares or stores it, and lives in `TakeScore.lineup`, because `read` and `upgrades` are
  served whole. A new reader of `lineup` goes through `view`. A song scored on Free opens in full after an upgrade.
- **Artist names never go to the model or onto a public card.** The prompt gets "A1: rapper, on Verse 1".
- **What if is arithmetic on the song's own scores**, on the server for the song and mirrored in the frontend's
  `songReport.js` for a part's sliders (pinned to numbers this server made). Change the formula and both move.
- Not run against live Gemini when it was written: how well it tells parts apart in a dense mix is unmeasured.
- **A report opened on a paid plan is kept** (`TakeScore.report_kept`): it stays open after the plan ends. A refund clears it.
  The StatZ sample hour does not open one. Free downloads a preview picture; the client draws it from what the server served.
- **The offer is 30% off the first StatZ payment, for 8 hours, once per member** (`songoffer.py`, Corey's numbers). It starts
  when a Free member first meets a locked report, the end is one stored time, and the checkout refuses it afterwards (409).
  It is a Stripe coupon with `duration="once"`, so every screen says what the price is after. While founding seats are left
  they sell the same discount for good, so the offer counts them out loud. The coupon has never been made on live Stripe.
- **A tagged artist is asked first** (`songcredits.py`, through `partcredit`, app `songz`). Their yes puts that part's coach,
  number and strength on their profile as `song_credits`, under their own `coach_best` setting. The number is read off the
  song each time, never copied, and never moves their own best score. The owner can say "that's me" without asking anybody.
- **The marketing plan is part of the read, at every tier** (`songmarket.py`, Corey: "including marketing the songs"): a
  pitch, who it is for, the clip to post, three post ideas with captions, and what to do first. It comes from the same
  listen, so it adds no charge. It never predicts, names no real artist, playlist or company, and never suggests buying
  plays. It is kept in `TakeScore.read["marketing"]` and never on a share card. It posts nothing: the doors keep their prices.
- **The owner's usage charts** (`memberpath.py`, `owner_purchases.py`, `owner_charts.py`): apps opened, downloads and purchases by username,
  the owner included and marked (`tier_of` answers `owner`; Corey: purple owner, gray Free, blue Premium, green StatZ). A download is
  kept as `<app>.<type>`, never a file name. A plan's amount is stored from Dec 2026 (`StripeSubscription.amount_cents`); before that it is
  null and shown as not recorded, never $0. **Who else may open them is the owner's `platform_charts` visibility; what those people get is
  not a setting**: totals only, nobody but the owner named, nothing fewer than `MIN_PEOPLE` members did. The privacy policy says so.

## A coach read of somebody else's track can carry the track (Corey)

`readpost.py`: `include_track` on the read post. From another member's PUBLIC post (never members-only, private, a
minor's or a not-mine one; the maker is notified, may delete the repost, and it loses the track when their original is
deleted or stops being public), or from the member's own upload with "I have their OK" ticked (the terms require the
rights). Every read post is `not_mine`: no royalty and **no members-only join reward** (it used to pay 150 🍥 a join on
somebody else's work). A members-only one shows a stranger only the sharer's name and a join button.
## JournalZ wave 7: a Trash for entries — deleting is not the end, and every reader is blind to what is in it

`journalz_trash.py`, `JournalEntry.trashed_at` (migration 0331, additive, a nullable indexed column), `GET/DELETE journalz/trash/`, `POST/DELETE journalz/trash/<id>/`. `DELETE journalz/<id>/` moves the entry to the Trash;
`?forever=1` is the old hard delete. SentenceZ's notes already had a Trash; the one screen holding a member's own words did not.

- **It fails CLOSED, the Incognito way.** `JournalEntry.objects` is `VisibleEntryManager` and excludes trashed rows; `JournalEntry.everything` does not. About twenty places read entries (diary, calendar, stats, tags, where, On this day, export, lookback, streaks,
  the coach, Lilith's verified actions, tagged-in readers) and none was audited one by one: a trashed entry is simply not there. The opt-ins are `journalz.py` (the delete and the Trash count), `journalz_trash.py`, `account.py` (the member's own data export carries
  it with `trashed_at`: it is their data) and `dupez.py` (a delete destroys trashed rows, so the preview counts them). `test_journalz_trash` lists them and fails if another file uses `everything`, and crawls every journal read endpoint, as the author and as a tagged
  member, for a trashed entry's title, tag and place. Cascades use the plain base manager, so deleting an account still takes its Trash.
- **Sharing is cut, not undone.** People an entry was shared with read through `objects`, so a trashed entry is a 404 to them and the "tagged in" list, and it is readable again on restore. A post published from it STAYS up (as with a hard delete) and the answer says so.
- **30 days (`TRASH_DAYS`), swept when the owner next looks, no cron; at most `MAX_TRASHED` (100)**, the 101st pushes the OLDEST out for good and the answer says so (an unbounded Trash would be a loop of create-and-trash). Both numbers are the engine's, not a tier's, so no LadderZ row.
- **Restoring is never refused.** The plan's entries-a-day number limits what a member may WRITE; refusing a restore would tell them they cannot have their own words back. Cost, said plainly: trash and restore can carry one day past its number.
- Free, spends and earns nothing (a test fails if the module names a spend primitive). `GET journalz/` carries `trash_n` so a screen offers the door only when something is behind it.

## CalendarZ wave 4: import an .ics file — preview first, never doubles, and what the calendar cannot hold is counted

`calendarz_import.py`, `CalendarEvent.ext_id` (migration 0332, additive, `varchar(40)`, indexed), `POST /api/economy/calendarz/import/ {text, dry?}`. The export has existed since wave 1; a calendar you can take out of and not bring into is half a calendar. Free, spends nothing (a test fails if the module names a spend primitive), the file is not kept.

- **Preview first, and the default is the preview.** `dry` is true unless the body says `dry: false` (`"false"` and `0` do not count), as BudgetZ's CSV import. The preview says how many events were read, how many are new, how many are already here, a sample of eight and everything that could not be carried, before a row is written.
- **It never doubles.** Each event keeps a fingerprint (`ext_id`) of its UID alone when it has one, so an event edited in Google keeps its UID and is not added a second time; with no UID, of title, day and start. The same UID twice inside one file counts once. Two presses at once cannot both pass: the add re-reads the fingerprints and the room under a transaction.
- **A file this calendar made is not copied back** (UID ending `@musicconnectz.net`). Its events are already on the calendar or belong to another app; re-filing them as own events would be a second copy. Cost: a member who deleted an own event cannot restore it by importing their own old export.
- **Only what the calendar can hold is carried; the rest is counted with its reason, never dropped quietly.** Carried: title, day, optional start and end, note (location and description, cut to 300), and ONE repeat of daily / weekly / monthly / yearly, with `UNTIL` as the end day, `COUNT=n` worked out into an end day by the calendar's own `occurrences` rule (so imported and typed series agree), and `EXDATE` as days taken out (only days the series really falls on). A repeat with an interval above one, several weekdays, a "first Monday", extra conditions or a count past 400 is imported as a single event on its first day and named in `repeats_dropped_why`. A multi-day event, or a timed one that crosses midnight, keeps its first day and start (`trimmed`). Reminders are not carried (`alarms_not_carried`: a reminder has its own plan count, so it is the member's to add); an edited single day of a series (`RECURRENCE-ID`) is not carried; cancelled events are left out.
- **Times land on the member's own clock.** UTC and zoned times are converted to `push.tz_of` (else US Eastern, like every reminder); a time with no zone is taken as typed; a zone the server does not know is taken as typed and counted. **Cost, said on screen (`zoned_repeats`):** a repeating event is one row with the clock time of its FIRST day, so one moved from another zone is an hour off in the weeks when the two zones have changed their clocks on different dates.
- **Bounds are the engine's, not a tier's:** 1 MB of text, 2000 events read (`capped_read` says so), and the calendar's own 500 events. Events past the room are `no_room`, left out, and nothing already kept is touched; with no room at all a press answers 402 with the number and that every event stays.
- **Found on the way, not mine:** `test_calendarz_remind...test_push_knows_the_kind_and_gives_it_its_own_daily_allowance` fails on a clean `main` (quiet hours, depends on the hour the suite runs).

## Lilith wave 14: snooze a reminder that has gone off

`lilith_remind.py` (`snooze`, `can_snooze`, `snooze_until`, `LilithSnoozeView`, `SNOOZES`), `LilithTask.snoozed_until` (migration 0333, additive), `POST lilith/tasks/<id>/snooze/ {for: hour | hours3 | tomorrow | off}`. The row serves `snoozed_until` and `can_snooze`; the board's `when` serves `snoozes` and `snooze_note`, so the controls and their rule are on screen before they are pressed. Free, pays nothing, counts against no rung (the task already holds its reminder).

- **Only a reminder that has actually gone off can be snoozed** (`reminded_for` is its target day), or one already snoozed so it can be pushed again. Before that it is refused with `NOT_YET`: a snooze before the first telling would be a second way to set a time, and the time is `remind_hour`'s.
- **It is allowed past the day the reminder named.** "Never late" exists so nobody is told "due today" tomorrow; a snooze is the member's own request and its text says "Snoozed reminder: …", never "due today".
- **Three fixed lengths, never a typed clock time**: 1 hour, 3 hours, and tomorrow at the task's own hour in the member's local day (so a clock change keeps the local hour; a test crosses the November change). A free time would need a zone control and a validation for each.
- **One outstanding snooze per task, the latest wins, claimed before it is sent**: the sweep's second pass (`_sweep_snoozed`) clears `snoozed_until` with one conditional update, so two cron runs send one. As with the reminder, a failed send is lost, not repeated.
- **Anything that makes it meaningless clears it or ignores it**: the task done or trashed or its reminder off (the pass skips it), and a new mode or hour (`apply` clears it with `reminded_for`). A save that leaves the reminder alone keeps it.
- It shares the day's `TASK_DAILY_CAP` push allowance like the reminder it follows. **Not built:** a typed snooze time, several reminders on one task, a clock-time reminder on an undated task, and snoozing from the notification itself (the bell opens Lilith, where the buttons are).

## BookZ: any book in 5, 10 or 15 minutes, worded in the member's VoiceZ voice and read out by their own device

`bookz.py`, `bookz_catalog.py` (96 books, 12 genres), `bookz_covers.json`, models `FoundBook`, `BookSummary`, `BookProgress` (migration 0334, additive), `test_bookz.py`. Routes under `/api/economy/bookz/`.

- **The tier buys length, never whether**: `TIER_LIMITS["bookz_minutes"]` is Free 5, Premium 10, StatZ 15 (Corey's numbers). Every plan can have every book.
- **A summary is written once and shared.** Writing costs one AI run; after that anybody whose plan reaches that length hears it free in the same preset voice. A CUSTOM voice's summary is its owner's only, and an edited voice starts fresh (fingerprint).
- **Wording is VoiceZ (surface `book`), sound is the device's** (`speechSynthesis`), so listening never reaches the server or a meter.
- **A book the model does not know answers UNKNOWN, 422, uncharged**, never a made-up summary. The caveat that AI can be wrong is served and shown. Summaries are in the model's own words, never the book's text.
- **The client never supplies a title.** It sends a key; the server reads the book from the shelf or back from Open Library. Search lists the EDITION that matched, because a work carries its original title ("O Alquimista").
- **`GET bookz/public/` is the only open door**: shelves, plan lengths, the caveat and the free plan's daily prompts, for the logged-out `/book` page and its link preview. It never serves a summary or anything about a member.
- **Covers are looked at before they go in.** `tools/bookz_covers.py` suggests ids and writes nothing into the app: picked blind it chose a Spanish SPQR and a Korean/English bilingual Baskervilles. 19 of the 96 are served only through archive.org, which the build box could not reach; those were chosen from their English edition records and not seen.
- **Not checked:** a real Gemini run (no key here), so how close a real summary lands to its minutes is unmeasured.

## BodieZ wave: RPE on a set — how hard it felt, in the member's own number, and it measures nothing

`BodieZSet.rpe` (migration 0335, additive: a nullable `DecimalField(3, 1)`), `bodiez._clean_rpe`, `RPE_NOTE`, `rpe` on `POST sessions/<id>/sets/`, `PATCH sessions/<id>/sets/<set_id>/ {rpe?, kind?}`,
past-session create and `PUT .../sets/` through `clean_set_rows` (now a 7-tuple), `rpe` on every set dict, `rpe_steps` + `rpe_note` on `GET bodiez/exercises/`, and `rpe_avg` / `rpe_sets` per session on `GET bodiez/exercises/<id>/progress/`. Strong and Jefit both have it.

- **Declared, optional, 1 to 10 in halves.** Blank is "didn't say"; 0, 10.5, 7.3, a bool or text is a 400 with `RPE_PROBLEM` and nothing is written (a past or edited workout is refused whole, naming the set). Nothing is inferred and nothing is carried over: the logger blanks it after every set and "Repeat last set" does not copy it, because a number carried forward is one the member never gave for that set.
- **It is read by nothing that measures, and a test walks the source to keep it so** (`test_bodiez_rpe.RpeMeasuresNothingTests`). The substance rule: a number a member can type is not a measurement, so no record, Brolic, plan completion, `vs_last`, goal or badge may read it, and Brolic / records / summary volume are asserted identical at RPE 1, 10 and none. The only reader besides the set writers is `bodiez_lifts.lift_progress`, which AVERAGES it for that lift's own screen.
- **The average says how many sets it covers** (`rpe_sets`) and is `None`, never 0, when no set in the session gave one. A warm-up's number is left out with the warm-up (lift progress already excludes warm-ups). It is an average of what the member said, labelled as such; it is not a fatigue score or a recovery number.
- **A set edit that never mentions `rpe` keeps what is stored** (`RPE_UNSET`): an older client re-saving a workout must not wipe every RPE a newer one wrote. Sending `rpe: null` clears it.
- **Cost: none, and said.** Free at every tier, spends and earns nothing, no plan number (it is a field on a set, not a count of things a member makes).
- Not built, on purpose: RPE-based load suggestions ("next time try 62.5 kg"), which would be a model of the member's body from a number they typed, and an RPE-weighted volume or readiness score.

## BudgetZ wave 6: category rules — "a note that contains this goes in that category", on lines still in Other

`budgetz_catrules.py`, `BudgetCatRule` (migration 0336, additive), `GET/POST budgetz/catrules/`, `PATCH/DELETE budgetz/catrules/<id>/ {contains?, category?, kind?, move?: up|down}`, `POST budgetz/catrules/apply/ {dry}`, and `filed_by_rules` on the CSV import. Monarch's and YNAB's rules. Bank sync files every line under Other and a CSV with no category column does the same, so a member sorted hundreds of lines by hand.

- **Declared, never suggested.** Nothing is learned from spending ("you pay Spotify, make a rule?") and no category is guessed; a rule is text the member typed and a category they chose. A rule that files into Other is refused (it would do nothing), and so is text under `MIN_CONTAINS` (3) characters, so one cannot match everything by accident.
- **Plain text, never a pattern.** Case-blind, spaces collapsed, a substring of the line's note. `.*` is the three characters `.*` (tested). Nobody should need to know what a regex is, and a rule that can match everything by accident is worse than one that cannot match a pattern.
- **First match wins, in the member's own order** (move up / down, renumbered 1..n on the first move so rows that never moved settle). A `kind` narrows a rule to money out or money in only.
- **Only a line still in Other moves** (`file_under`). A category a CSV named, a bank gave or the member chose is never overridden. Cost, said on screen: a line a member deliberately left in Other and then matches a rule would be moved by "Apply", which is why Apply is preview-first.
- **It changes the category and nothing else**: amount, date, kind, note and the month's In / Out / Left are asserted unchanged. Apply updates each group with a conditional `category="Other"` filter, so a line moved by hand between the preview and the press is left alone, and a second press moves 0.
- **Three places, each said before it runs.** The CSV import preview files lines by the rules and shows the result in its sample and `filed_by_rules`, so what is previewed is what is added; bank sync (StatZ already) uses the same function; "Apply to the lines I already have" is `dry` by default (a junk `dry: "false"` is a preview, not a write), looks at the newest `APPLY_CAP` (2000) lines in Other, and lists what it would move.
- **Each rule says what it would take now** (`would_file`, first-match-wins, one query for every rule), so a rule that matches nothing is visible as such.
- **How many is the rung** (`budget_cat_rules`: Free 6, Premium 12, StatZ 24, owner unlimited, a LadderZ row — the ladders were raised from 3/6/12 to 6/12/24 on `main` before this wave, and this follows the current numbers). Only a NEW rule is refused; every rule held stays editable, movable and deletable. Free, spends and earns nothing (a test fails if the module names a spend primitive, and that nothing else names the table).
- Not built: rules that set the NOTE or split a line, a rule on amount, "make a rule from this line" (a suggestion derived from spending), and re-running rules automatically on every new line typed by hand.

## The Free upload ceiling is 300MB, and it is the same number in four places

Corey asked for Free at 300MB. It already was, from `4791cc1`, and the check is that **four numbers agree**: `TIER_LIMITS["free"]["upload_mb"]` (pinned by `test_limits`), `vocalcoach.MAX_MB` (the coach's ceiling, `COACH_MAX_MB`), `models.TRIAL_MAX_MB` (the logged-out door) and no Django body cap (`settings.py` sets none; only the platform in front could). `vocalcoach.cap_for` is the smaller of the first two, so raising the tier limit above the coach's ceiling would silently leave Free at the coach's number: move them together. **Older sections of this file that say Free is 100MB (or the coach is 200MB) predate that commit.** Not verifiable from here: whether Render's edge or the host in front of the API caps a request body below 300MB.

## CalendarZ wave 5: where an event is — its own field, searched with the note, and carried through the file both ways

`CalendarEvent.location` (migration 0337, additive, `varchar(120)`), `location` on `calendarz/events/` create and PATCH, on `event_dict` and on every own event the calendar serves, `LOCATION:` in the `.ics` export, and `calendarz.matches` now reads the note and the place. Google Calendar's "where".

- **Text the member typed, and nothing more.** Whitespace collapsed to one line, angle brackets removed (it is rendered on a row), at most `LOCATION_MAX` (120, a sentence if over). Nothing is looked up, geocoded or sent anywhere, and there is no map link: a map is somebody else's service and the place would have to be given to it. The edit that never names `location` keeps it; `""` clears it.
- **The import stops folding the place into the note.** It used to write `"At The loft. <description>"` into the 300-character note, so an imported gig's venue was prose in a field nobody searches and a second import-export round trip made it worse. `LOCATION` is its own field now (cut to 120 and counted in `shortened`, never refused) and the note is the description alone. **Events imported before this still carry "At …" in their note** — not rewritten: guessing which notes began with that prefix by hand is how a member's own words get edited.
- **Export and import agree**: the same escaping on the way out (`\;` `\,`) and in, tested as a round trip into another account.
- **Search found no note before this.** `matches` read only title, people and kind, so a word typed into a note (or now a place) found nothing even though the sentence on screen said search reads "what the event says". It reads `note` and `location` where the event has them (the other apps' events carry neither and are unchanged). Every typed word must still appear somewhere.
- Free, no plan number (a field on an event, not a count of things a member makes), spends and earns nothing.
- Not built, on purpose: a map or directions link, travel time, and a colour per event (decoration, and a closed list of colours is a design decision for Corey).

## JournalZ wave 8: older entries, and entries with a picture, recording, video or script

`journalz.py` (`JournalZView.get`), no migration. The list used to stop at the newest `PAGE` (200) entries and the count above it said the true
total, so a member with 350 entries saw 200 and no sign of the rest; nothing in the screen could reach the other 150 except the calendar one day at a time.

- **`offset` walks the whole diary, newest first, once each.** The reply carries `offset`, `more`, `next_offset` (None when there is no more) and
  `page_size`. One extra row is read only to learn whether another page exists and is never served. A junk offset (`-1`, `abc`, `1.5`) is a 400, not
  read as 0: it would hand back the same page and a loop on "more" would never end. An offset past the end is an empty page, not an error; blank is 0.
- **`has=image|audio|video|text` filters on the attachment's own `type`** (`HAS_KINDS`, the PostZ slot names), served as `has_kinds` with labels so a screen
  types none. An entry with several attachments matches any of its kinds. Junk is a 400 for the reason a junk shelf is: "entries with a hologram"
  answered with everything would read as if all of them had one.
- **Both are applied BEFORE the page is cut**, in the same scan the tag and person filters already use (the column is JSON, SQLite has no containment
  operator and production is Postgres). So a rare kind is found from anywhere in the diary and not only in the newest 200, and `offset` pages over
  the FILTERED list, not the whole diary (`test_journalz_paging` pins both: the only recording is the oldest of twelve).
- `entries_kept` is the whole diary, unchanged by paging or by a filter, so the screen can say "the newest 200 of 350" only when nothing is narrowing
  it. Reading writes nothing and charges nothing. Trashed entries are not in any page (`JournalEntry.objects` still fails closed).
- Not built: a total for a filtered list ("34 matching" would mean scanning everything on every read), filtering by weather, and a photo grid.

### BookZ: a library, and the voice's slang, emoji and explicit switches

- **`wording_for(user)` is the one place a summary's wording is decided.** Emoji: the member's switch (`Profile.voice_emoji`), then a written voice's own dial or VoiceZ's level. Slang: `voice_slang` for Corey's voice; a member's own voice says it with its register dial. Explicit: `voice_explicit` AND `may_be_explicit` (18+), for Corey's voice and a member's own, **never for the other characters** (Lilith is a teenager, Polly is twelve).
- **Slang and explicit are part of `BookSummary.voice`** (`preset:corey:sx`), so a shared explicit summary is only ever served to somebody who asked for explicit. Do not serve a summary by book and length alone.
- **Emoji are not in the key.** They are written once, heavy, and `thin_emoji` cuts them to the member's level when served: three levels, one paid summary.
- **`BookProgress.summary` is the library's copy.** `kept_for` re-checks it on every read: plan length, owner, and explicit (turning the switch off, or a birthday that no longer earns it, closes it).
- **Subjects cut finer than a shelf** are `FAITHS`, `OUTLOOKS` and `COURSES` in `bookz_catalog.py`, served as `topics`. Every tradition in `religionz.py` and every outlook in `politicz.py` has a book, and a test fails when one is added without. A member's own declared religion or politics is never read for this. The writer reports what such a book teaches and never endorses, mocks or ranks it; a health book is never turned into advice.
- **Every PersonaZ skill has a book.** The map is the frontend's (`src/bookSkills.js`, tested against `personaSkills.js`) because the skill list is; it names keys from `bookz_catalog.py`. Removing or retitling a shelf book there means checking that map.
- **Covers.** 699 books, 61 shelves. No cover found, so the drawn tile shows: a-brief-history-of-seven-killings, a-conflict-of-visions, a-grain-of-wheat, a-tale-of-love-and-darkness, a-theory-of-fun-for-game-design, alcoholics-anonymous, art-fear, beautiful-boy, beyond-the-gender-binary, bi, buzzed, canva-for-dummies, christianity-and-democracy, conga-drumming, cuba-an-american-history, don-quixote, dreamland, dreams-of-trespass, dust-grooves, empire-of-pain, fascism-a-very-short-introduction, ficciones, fun-home, girls-of-riyadh, gut, hello-world, how-to-dj-right, inner-space, jehovah-s-witnesses-continuity-and-change, masters-of-doom, modern-romance, on-playing-the-flute, pakistan-a-hard-country, rock-the-dancefloor, sea-people, starting-point, tenrikyo-a-pilgrimage-faith, the-art-of-gathering, the-art-of-trumpet-playing, the-bullet-journal-method, the-design-of-everyday-things, the-discovery-of-france, the-divine-eye-and-the-diaspora, the-druze-faith, the-easy-way-to-stop-smoking, the-gospel-of-thomas, the-guru-granth-sahib, the-hebrew-bible, the-icon-handbook, the-inner-sky, the-lotus-sutra, the-posthumous-memoirs-of-bras-cubas, the-power-of-babel, the-sociological-imagination, the-talmud, the-tibetan-book-of-the-dead, the-upanishads, the-wisdom-of-the-enneagram, the-yezidis, this-is-your-mind-on-plants, what-color-is-your-parachute, when-i-was-puerto-rican, why-we-love. Matched on title, author and year but **not looked at** (their files redirect to archive.org, blocked where this was built): a-scheme-of-heaven, ace, adhd-nation, agnostic-a-spirited-manifesto, amsterdam, anne-of-green-gables, attached, babel-no-more, ballad-of-the-bullet, bass-guitar-for-dummies, being-mortal, beyond-good-and-evil, bigger-leaner-stronger, blender-for-dummies, blood-sweat-and-pixels, braiding-sweetgrass, building-a-storybrand, campbell-biology, can-t-hurt-me, chasing-the-scream, co-intelligence, confessions, conquerors, contagious, creative-license, crime-and-punishment, crushing-it, decisive, designing-audio-effect-plug-ins-in-c, designing-data-intensive-applications, designing-your-life, dilla-time, drawing-the-head-and-hands, eat-that-frog, effective-modern-c, essay-on-the-true-art-of-playing-keyboard-instruments, exercised, figure-drawing-for-all-it-s-worth, fl-studio-cookbook, fluent-forever, fluent-in-3-months, foundation-b-boys-b-girls-and-hip-hop-culture-in-new-york, four-thousand-weeks, frankenstein, full-catastrophe-living, germany-memories-of-a-nation, go-ahead-in-the-rain, groove-music, gym-launch-secrets, homegoing, how-democracies-die, how-music-works, how-to-make-it-in-the-new-music-business, how-to-shoot-video-that-doesn-t-suck, how-to-write-one-song, in-other-words, indesign-type, kotlin-in-action, life-3-0, logo-design-love, make-it-stick, make-time, making-music, mama-lola, man-s-search-for-meaning, manga-in-theory-and-practice, maybe-you-should-talk-to-someone, me-myself-and-us, measure-what-matters, mixing-secrets-for-the-small-studio, naked-statistics, never-split-the-difference, nineteen-eighty-four, olympic-weightlifting, on-tyranny, on-writing, one-hundred-years-of-solitude, opening-up-by-writing-it-down, original-gangstas, pachinko, photoshop-compositing-secrets, principles-of-corporate-finance, programming-typescript, range, rap-capital, reasons-to-stay-alive, respect-for-acting, set-boundaries-find-peace, shamanism, shoe-dog, sing-to-me, siren-song, smoke-signals, so-good-they-can-t-ignore-you, sophie-s-world, spinning-mambo-into-salsa, squeeze-this, stick-control, superfans, superforecasting, swift-programming, teach-like-a-champion, the-age-of-anxiety, the-alignment-problem, the-almost-nearly-perfect-people, the-anxiety-and-phobia-workbook, the-art-of-clarinet-playing, the-art-of-public-speaking, the-autobiography-of-gucci-mane, the-body-keeps-the-score, the-book-of-tea, the-comic-toolbox, the-complete-guide-to-drones, the-cost-of-discipleship, the-creative-act, the-curated-closet, the-elements-of-style, the-formation-of-candomble, the-gates-of-europe, the-gay-revolution, the-gene, the-girl-with-the-dragon-tattoo, the-harp, the-hound-of-the-baskervilles, the-last-girl, the-last-sultan, the-making-of-a-manager, the-mastering-engineer-s-handbook, the-music-lesson, the-name-of-the-rose, the-origins-of-political-order, the-origins-of-totalitarianism, the-personality-brokers, the-photographer-s-eye, the-populist-explosion, the-power-of-habit, the-rap-year-book, the-republic, the-rust-programming-language, the-socialist-manifesto, the-song-machine, the-unexpected-joy-of-being-sober, the-virtue-of-nationalism, this-naked-mind, together, tom-jackson-s-live-music-method, trumpet-for-dummies, ukulele-for-dummies, unbroken-brain, unwinding-anxiety, violin-for-dummies, what-is-populism, what-the-eye-hears, when-breath-becomes-air, when-crack-was-king, why-we-re-polarized, you-are-your-own-gym, you-were-born-for-this, youtube-secrets, zero-to-one. Look at the image before changing any id: *The Icon Handbook* also matches a book on religious icons, and *Gut* a cigarette packet. Suspense and thriller's covers were looked at, except the-silent-patient, my-sister-the-serial-killer and razorblade-tears (matched by English edition, not viewed).
- **Every part of MCZ has a shelf.** `topics()` also serves `substancez` (a book for every substance in `substancez.py`, tested), `preferencez`, `place:<region>` (every NationalitieZ row) and `apps`. The frontend maps every app to a shelf (`src/appBooks.js`): renaming a shelf here breaks its button there.
## Lilith wave 15: the Logbook, a tick you can take back, and open tasks that production was hiding

`lilith_logbook.py`, `LilithTask.reopened` (migration 0338, additive), `GET lilith/logbook/?offset=&q=`, `POST lilith/tasks/<id>/reopen/`; the board carries `logbook` ({total, more, next_offset, page_size, note}) and every row `can_reopen` and `reopened`.

- **The bug: in production, 500 finished tasks emptied the board.** It read one list `[:500]` ordered by `done_at`. Postgres sorts NULL last and SQLite sorts it first, so on Postgres the OPEN tasks were the ones cut off, and the suite (SQLite) could
  never show it. Reproduced on a real Postgres: Today came back empty with a task in it. Open tasks are read whole now (the plan bounds them) and finished ones 50 at a time. **An order on a nullable column must say `nulls_last` / `nulls_first`,
  and a slice after such an order is where it loses data.** `OPEN_ORDER` is the one order for open tasks (`lilith_order` uses it too).
- **Reopening is free, takes nothing back and pays nothing again.** The first tick's 🍥 and XP stay; `reopened` makes the next tick pay nothing, count toward no combo or sweep and keep no routine, and the row's `pays` says 0 before it is pressed.
  A repeat is switched off on the reopened one because its copy already exists. A task Lilith ticked from the records is a 409: the thing really happened and she would tick it again.
- **Three smaller holes closed.** The bin on a finished task always answered an error; it goes to the Trash now and comes back to the Logbook, never to the to-do list. Adding a task with the Logbook or Trash tab open filed it there unfinished; it goes to
  the Inbox (`heal` brings back the ones already stuck). PATCH could move a finished task to another list, or an open one into the Logbook; it can't. A finished automatic task put in the Trash no longer counts as one the member refused.
- Free at every tier; no plan number. `test_lilith_logbook` runs on both databases (`DATABASE_URL=postgres://… manage.py test`), and only Postgres proves the first one.
- Not built: pasting a list as several tasks, duplicating a task, moving a finished task straight into a project.

## BodieZ wave: a rest time that belongs to a lift

`bodiez_rest.py`, `BodieZLiftRest` (migration 0339, additive), `GET bodiez/lift-rests/`, `PUT bodiez/exercises/<id>/rest/ {seconds}`, and `rest_own_target_seconds` in the session summary's `report`. Strong, Hevy and Jefit all have it; here
the clock had one target for the whole workout, so a heavy squat and a curl rested the same.

- **The member's own number, never suggested.** None set means the routine's goal decides, as before. Null or blank gives the lift back to the workout's rest. Whole seconds, 5 to 900; anything else is a 400 and the old one stays.
- **It belongs to the lift, not a routine**, so it holds in a custom session too. Traded away: one lift cannot rest differently in two routines. It never travels with a published or shared routine.
- **The report compares like with like** (`own_target`): the rest measured on a set was taken after the set BEFORE it, so it answers to that earlier lift. None when no rest was the member's own, or when some rest has nothing to be compared with.
- Free at every tier, no plan number, moves no record, rating or badge (`MeasuresNothingTests` walks the source for readers). Summary costs one more query; the SessionZ list costs none.
- Not built: a separate rest for warm-up sets, a rest per routine, timed holds (a plank is still logged as reps).

## JournalZ wave 9: several attachments on an entry, publishing them, and every picture on one page

`journalz_media.py`, `GET journalz/media/?kind=image|video|audio&journal=&offset=` (`test_journalz_media.py`), and `album` / `attachments` on the share quote. No migration: it reads the `items` entries already hold.

- **The plan's attachment number could not be reached.** The composer added one of each kind and the card drew only the first, so extra pictures were kept and never seen. Both ends are fixed in the frontend; the server always allowed it.
- **An entry with two pictures could not be published**: `create_post` refused it, naming an album tick JournalZ does not have. Sharing sends `is_album` when there are several of a kind (`has_several`), and the quote says so before the press. One of each is still not an album.
- **The page is one row per attachment**, own live entries only (`JournalEntry.objects`, so the Trash is out), newest day first, 36 at a time, in the entry's own order. Counts are the whole diary's (or the shelf's) whatever kind or page is asked for. Scripts are words, not media.
- **`missing` is the upload's own mark**, read for the page in one query and only for the member's own uploads; storage is never asked. Junk `kind`, `offset` or `journal` is a 400. Free, writes nothing.
- Not built: thumbnails (the grid loads the full files, lazily), a map.

## New features are announced to everybody, in the voice each member picked (Corey, Dec 2026)

`whatsnew.py`, `FeatureNotice` (migration 0340), kind `whatsnew`, hourly `announce_features` (in `render.yaml`). **Shipping a new app or a feature a member would thank you for being told about means adding a row to `whatsnew.FEATURES` in the same change.** Fixes and small changes do not go in it.

- Once each, at most one a day, in list order, never before `live` (set it an hour or two after the merge, so the screen is up), and not to somebody in their first day. The row in `FeatureNotice` is claimed before anybody is told.
- **Worded in the voice the member picked for App guides in VoiceZ**, Corey until they pick: `lines` holds standard, corey, lilith, leemy and polly, written by hand, so nothing is charged and no model runs. A member's own custom voice has no hand-written line and reads as standard. A test holds every voice to the same numbers and the same "free" as standard.
- In the bell for everyone, pushed by default, its own switch in notification settings. `item_id` is `new:<key>:<tab>`; the bell and the phone both open that app. Rows are created one at a time because the push hangs off the save signal and a bulk insert sends none.
- Only these notices speak in the chosen voice so far. Reminders and the rest keep their plain wording.

## DeeJay is a persona

`deejay` (skills in the frontend's `personaSkills.js`) has its roles in `personaz._ROLES`, its Lilith routines and tasks, and books on the DJing shelf. SkillZ has no DJ coach, so `skillzhub.COMING` still names it. `royaltyfactor.DJ_SKILLS` keeps "beatmatching" and "beat juggling" away from ProduceZ, whose needle is "beat".

## Corey's own voice in BookZ: the clip is the voice, so nobody can fetch it

`narrator.py`, `narrator_render.py`, `HouseVoice` + `BookNarration` (migration 0342), `narrate_books` (last in the hourly cron), `GET/POST/PATCH/DELETE
bookz/voice/` (owner only), `POST bookz/narration/` (the cron hands a reading over), `GET bookz/narration/<id>/<name>` (the MP3). Corey asked for a clone of
the voice in a recording Corey gave, for the Corey voice.

- **This repository is public. Never commit a clip of a person, or anything made from one that an engine can speak with** (a voice file, a speaker print).
  The clip lives in one database column, no endpoint returns it, and removing it (or the account that gave it) removes every reading and its file.
- **Only the owner can give one, of themselves, and has to say so.** There is no member, celebrity or author version, and adding one is a different
  decision (consent recorded by the person whose voice it is). It is said to be AI wherever it can be heard (`NOTE`).
- **A summary is read once and kept.** Listening stays free. Until a reading exists, and for every other voice, the device reads it as before; a
  reading that can't be made is never promised (`for_listener` answers `coming` only when it can come).
- **The engine is Chatterbox Turbo** (MIT, exact revisions pinned), chosen by measurement against Qwen3-TTS and its own larger sibling: with the clip in use it is
  closest to Corey on two independent judges, it is the quickest, and it marks its sound as made. Two other good ones were left out because their files sit behind terms
  somebody has to accept.
- **The clip decides more than the engine does.** The clip that sounded most like Corey made a voice that blurred small words (9 of 99 wrong); a calmer
  one was clear and less like Corey. The engine learns pace and clearness from one place and sound from another, so the clip holds both, joined by a
  second of dead silence (`narrator_render.split`): 3 of 99, all near-homophones, at 0.70 on a scale where Corey's own takes score 0.69 to 0.86
  against each other and twelve strangers at most 0.19. An ordinary single clip works too. The clip in use was cut from Corey's own recording of
  Dec 25 2026: 1:02.4 to 1:16.4 of its right channel (how), 6:38.6 to 6:52.0 of its left with the treble brought back (sound).
- **It swaps small words now and then**, so nothing is kept unheard: every stretch is written back down by a recogniser, compared with the text, and
  said again when it differs (`narrator_render.wrong`). What it could not get right is in `BookNarration.report["unsure"]`.
- **`STEADY` (0.5) and `PACE`** are there because the engine's own settings are livelier and quicker than a book wants. A reading is slowed, never sped up.
- **Modal, not Render.** It needs a graphics card for a few minutes and the web server has none. The container has no network, an hour with nothing
  waiting opens none, `NARRATOR_MINUTES_A_DAY` (60) caps the time, and a summary that breaks the reader three times is left to the device.
  Without `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` nothing is read and the owner's card says why.
- **The cron has no disk**, so it posts each MP3 to the web service with a ticket signed by the shared `SECRET_KEY` that fits that one file for 15 minutes.
- **Checked:** the whole path on this machine with the real engine and no network, on SQLite and Postgres, and the player in a browser. **Not checked:** a run on
  Modal (no key here, so the image and the graphics-card path have only been read against the library), and nobody but a machine had listened when it was written.
- **Range requests are answered here** (`ranged`), because Django's own media route ignores them and a player then can't jump.
- `whatsnew` rows may carry `when`: this one waits until there is a reading to hear, and holds nobody else up meanwhile.

## A saved tone keeps everything the effect holds (`tonez.py`)

`PARAMS` had never been told about four effects (split, Grid, formula, ducker) or four of Pro delay's controls, so a tone that used one came back from the
account without it, silently. `clean_chain` keeps nested chains, their switches and the modulators on any of them, bounded (`MAX_NESTED` 64). **A new
effect or setting in the frontend's `plugins.js` needs its name in `PARAMS`**; `test_tonez` and the frontend's `tonePresets.test.mjs` hold a side each.

## BreathZ, the member's own part (`breathz_mine.py`, migration 0343)

Own patterns (`breath_patterns` on the rung, a LadderZ row; 15 XP inside the same five a day), measured breaths (`BreathTest`), sessions by the member's
own day, and a daily nudge (`send_breath_reminders`, hourly). **A breath test is a number the member's own device reports, so it pays nothing and nothing
outside BreathZ may read it**; `test_nothing_else_reads_a_breath_test` walks the files. Every write answers with the whole screen (`breathz.state`).

## BeatZ: what you hear is not what you pay for, and money only comes from a payment (Dec 2026, against BeatStars)

`beatz.py` (browse, buy, licenses), `beatz_terms.py` (what each license allows, the agreement), `beatz_files.py` (the files), `beatz_offers.py`, migration 0344.

- **Buying a beat had never worked in production.** The purchase locked the beat joined to its optional audio, and Postgres refuses "FOR UPDATE" on the nullable side of a join; SQLite ignores the lock, so every test passed. **Never put `select_related` of a nullable key on a `select_for_update`.** `test_beatz*` run on Postgres prove this one.
- **The player used to be the product**: the whole untagged file at an open address. Now `BeatFile` holds a tagged preview anybody hears and the MP3, WAV and stems nobody is given an address for; a buyer gets a link signed for one file, good for 6 hours. They are NOT `Upload` rows, because `media.py` opens any upload to whoever has its name. They count as storage.
- **Six licenses, one table** (`OPTIONS`: free, mp3, wav, stems, unlimited, exclusive). Limits are numbers or yes/no, start from this file and are the producer's to change; what "unlimited" and "exclusive" mean is not. The starting numbers are ours, not an industry rule.
- **A purchase is a snapshot**: title, producer, limits and the written agreement are copied onto it, `beat` is SET_NULL, and a file somebody licensed can't be swapped. `BeatZ.exclusive_sold` is set at the sale, so a buyer closing their account can't put it back on the market. The buyer's agreement keeps the producer's username after they leave; `delete-account.html` says so.
- **A listing from before has no options** and is read as the one license it was (`options_of`), with "no written limits" because the producer never stated any. Its audio is still open until the producer gives the file again.
- An offer is an amount and never a message, holds nothing and charges nothing. The price in a purchase is the one the buyer was shown, or it is refused (409).
- `beatz/public/` is the logged-out shelf: previews only, and a producer known to be a minor is reached by a link and never by browsing. The owner can take a listing down (`beat:<id>`); it goes off sale and can't be put back by its producer.
- **Not built:** splitting a beat's money with a co-producer, bundles ("buy 2 get 1"), plays counted, a cart, upgrading a license for the difference.

**`wallet/add/` and `founding/claim/` gave money and founding seats to anybody signed in**, with no payment, from the first version until December 2026, and `payouts.py` sends a balance to a bank. Both are owner-only (`test_no_free_money`). `owner_purchases.unpaid_funds` lists wallets credited with more than their owner paid. **A testing door is owner-only from the day it is written.** Adding money by card (`checkout/stripe/`) now also grants the plan's ⚡, which every screen promised and only the automatic top-up did, and lands back on the screen you left (`back`, a plain tab name).

## Loose ends closed on Dec 25, 2026

- **On this day is free, once.** `journalz/lookback/` sold as Premium what `journalz/onthisday/` gave everybody. The feature row is gone, so
  the plan table no longer lists it, and so is `pick_unlimited`, which described dock pins that stopped working that way.
- **The owner can take unpaid wallet money back** (`owner_purchases.take_back`, POST `owner/purchases/`): never more than was unpaid, never
  more than the wallet holds, refused if the figure the owner saw has moved, and the member is told. The line is a MINUS on
  `KIND_ADD`, which is what makes the list shrink by exactly that much. **A real refund must not use it.**
- **A bug report can be marked fixed from the app.** The +200 🍥 bounty was promised on the screen and only this PATCH pays it, and no
  screen called it. `pay_bug_bounty` claims `paid_at` in one statement, so two presses pay once.
- **A past SentenceZ read opens** (`writecoach/<id>/`, own rows only): the row always kept the words and the read.
- **LogZ never shows a code name.** Lilith's payouts were written as "Lilith — daily_engage"; `lilith_taskz.PAID_FOR` words every kind (a test fails
  if one is missing) and `readable_note` words the lines already written.

## A DAW session remembers when and where it was last opened (Dec 26, 2026)

`DawSession.opened_ms` / `opened_on` (migration 0345), `POST dawz/sessions/<sid>/opened/ {on: phone|tablet|desktop}`, own sessions only. The list is last used first. It is the
server's clock and it never touches `updated_ms`: that stamp decides which copy wins, so opening something must never look like an edit. The privacy policy names it.

`/studio` (frontend) is counted by four funnel kinds, one a step: `studio_view`, `studio_take`, `studio_chain`, `studio_join` (migration 0346, choices only), and `landing_cta` takes `studio`. Nothing recorded there reaches this server.

## A paid plan after it is bought, and going up for the difference (Dec 26, 2026)

`planz.py` (`membership/plan/`, `membership/refund/`), `planupgrade.py` (`membership/upgrade/`), migration 0348.

- **Cancel within 10 days: the money comes back first, then the plan stops. After 10 days: cancel any time, no refund, theirs to the end of what they paid for** (Corey). A refund that fails leaves the plan
  alone. Before this there was no cancel button at all, and the refund took the plan away without refunding.
- **One plan bills at a time.** The webhook's `supersede` stops every other subscription, and raises so Stripe tries again if it can't. `ended` only takes a plan away when the subscription that
  ended is the one paying for it.
- **Premium goes up for the price difference** (month, year or lifetime, founding price while a seat is left). `metadata.upgrade` on the checkout is what stops the old plan's unused days being credited as well.
- **15% off that for 90 minutes, once; 30% for 30 seconds, once, to somebody who presses No thanks.** Both ends are stored times. Saying no does not cut the 90 minutes short: they were told 90. The button sends the price
  it showed and the checkout refuses any other.
- **One more release past the month's: $10 on Free (after 3), $5 on Premium (after 6), from the wallet; StatZ never pays and has no count** (Corey, replacing StatZ's 12). `pay_cents` must be the price the button
  showed, and the release is claimed and paid for in one transaction. `quota.statz` is the upgrade shown at that moment.
- `reasons()` is why to go up, biggest first; every number is read from what gates it.
- Not run against real Stripe (blocked here): the coupon and the 31-minute checkout are the first things to try.

## BoardZ has votes, polls, files, search and anything made here (Dec 26, 2026)

`boardz.py` (its docstring has every decision and what it traded), `itemcards.py`, migration 0347, `test_boardz_more.py`.

- **Votes sort and nothing else**: no pay, no rating, no rank, never your own. No "Hot" list.
- **`itemcards.py` is the one description of a member-made thing** (`post:12`, `beat:3`…): what it is called, whose, where it opens, and only for somebody who may open it. Private, gone, blocked, anonymous and the other
  age group are one answer. A new kind is one reader there.
- A poll's counts show after you vote or when it closes, and nobody is told who chose what, the asker included.
- You are told when somebody answers YOU, mentions you, or a thread you follow moves; one unread notice a thread. A name that can't be told gets one sentence whatever the reason.

## No upload saved, because a storage key had a line break at its end (Dec 26, 2026)

`music_connectz/mediastorage.py`. The access key goes into a request header, and a header can't hold a line break, so every write failed as `HTTPClientError <- ValueError` and members read "That file didn't save on our side". Settings
are read through `env`, which takes out what a paste adds. **`GET /` said `durable: true` throughout**: it reads the settings and never tries a write. The owner's error message names what the storage said, and that is what found it. The
first guess (boto3's checksums on big files) was wrong; that change stays because it does no harm.

## Shared storage inside a collab (Dec 26, 2026)

`collabspace.py` (its docstring has every rule), migration 0349, `test_collabspace.py`, `sweep_collab_spaces` in the hourly cron.

- **One member's plan covers it**: it sets the size of a file, and everything there counts once, against them, whoever sent it (`storage_used_bytes`). They choose it and its limit. Nobody they work with has to upgrade.
- Only members who ACCEPTED the collab see anything. Files leave by a link signed for six hours, and only sound, pictures and video are ever shown; anything else is a download.
- **A save never overwrites**: without the turn, or on top of something newer, it becomes a file of its own.
- Thirty days after the collab ends or its cover stops, it is removed; still the covering member's storage until then, or stopping would be free storage.
- `collab_files.py` is the lasting record of what was delivered and is untouched.

## The Google Play app (Dec 27, 2026)

`GOOGLE_PLAY.md` section 9 has the plan for selling in it (Corey: people must be able to buy Premium and StatZ there). The frontend's CLAUDE.md has how the site knows.

- **`MARK_PLAY` adds `?app=play` to every address the main app opens**, links included. Without it the app would offer a Stripe checkout. A test holds it, and that no other flavor does it.
- **No Android permissions in the main app.** The steps screen is BodieZ's alone.
- **Its icon, splash and banner are the neon handshake** (`tools/make_mcz_play_assets.py`), not the older equaliser mark.
- `tools/make_upload_key.sh` is how Corey makes the signing key, on his own. Never make it here: this session's output is a chat.

## MessageZ: group chats, files, search, taking a message back (Dec 27, 2026)

`chatz.py` and `msgparts.py` (their docstrings have every rule and what it traded), `messages_view.py`, migration 0350, `test_chatz.py`.

- **`messages_view.refusal(me, other)` is the one answer to "may I write to this member"**, and `is_cold` the one to "does it cost". Anything that makes a `Message` asks both. LogZ's door asked neither until now.
- **A group is asked, never added**, one age group with no collab exception, blocked people never read each other in it, and somebody new reads from when they joined (`from_id`).
- Group messages are a table of their own on purpose: every reader of `Message` assumes one sender and one recipient.
- **Files are kept as upload ids; the address is made when read.** BoardZ stored the address the request sent, so a post could show a picture from anybody's server; it makes its own now. Never store an address from a request.
- Anything that isn't a picture, sound or video is only ever a download, by a link that runs out. Programs and web pages are refused.
- A message taken back is emptied, unless it was reported first.
- The chat list is read off every message. It used to be the newest 500, so an old chat fell off the list.

## PostZ: following, search, polls, scheduled posts, saves, answers (Dec 27, 2026)

`postz.py` (the feed), `postdrafts.py`, `postpoll.py`, `mentionz.py`; their docstrings have the rules. Migration 0351, `test_postz_wave.py`.

- **The feed ranks up to 300 and builds only the page asked for** (`_feed_rows`). `next` is the marker for the page after; without it nothing past the newest 100 could be reached. `mine=1` gives all of them (it stopped at 100, so DistributeZ couldn't see older tracks).
- **Blocked members' posts are out of the feed, except anonymous ones**: one that vanished when you blocked a name would say whose it was. For the same reason a search by name and Following never find an anonymous post.
- **A scheduled post is a `PostDraft`, not a hidden `Post`**, so nothing can show it early. The feed itself sends what is due, and `send_scheduled_posts` runs hourly. One that can't go out comes back with the reason.
- `scheduled_posts` is 6 / 12 / 24 waiting. A recommendation, Corey's to move.
- **`create_post` never cuts the words**: it cut every post at 4,000 characters, StatZ's included. Whoever takes a member's words checks the plan's limit. Everything that can refuse a post is asked before it is charged.
- Mentions tell only people who may hear from the writer and never say who wasn't told. Answers are one level deep; deleting a comment leaves the answers.
- Deleting a comment gives its free one back that day. Accepted: nothing pays per comment that a deletion doesn't also void.

## PlaylistZ: playing, finding, keeping, copying (Dec 29, 2026)

`playlistz.py` (the lists), `playlistplay.py` (what a row plays, search, names; its docstring has the rules), migration 0355, `test_playlistplay.py`.

- `play` on a row is what it sounds like: our own files, else a provider's player built by `widgetz`. A file known to be lost, or a post the viewer may not open, gives nothing.
- **Members are told about a playlist once, when it holds 3 tracks.** It was the moment it was named, so the notice opened an empty list.
- A private playlist tells nobody whose track is in it, and isn't in "My work in other sets", until it is opened up.
- **A cover is an upload id; `cover_url` from a request is ignored.** It stored any address, which a public page would now draw.
- A pasted `/p/<id>` link goes in as the post, so the author's "not in other people's playlists" switch covers it too.
- A link asks its provider for its name (oEmbed at three fixed addresses, about a URL rebuilt here). Run against all three on Dec 31, 2026: YouTube and SoundCloud give the title and artist, Spotify the title alone.
- Keeping one is free, private and only a number to its owner. A copy is private and leaves out what the member may not take.
- A list and a page of lists cost a fixed number of queries; they were several a track.

## A feed post is free; the daily count is what bounds posting (Corey, Dec 2026)

`create_post` and `change_visibility` charge no ⚡, and the one-⚡ floor is gone. The charge limited nothing (a post went
through with an empty wallet) and was one more thing for a newcomer to work out. Still charged: battle, venue and collab entries
(`charge_skill_energy`), boosting, extra posts for the day, coaching a post. `Post.skill_cost_cents` still records the price of
the skills. The keys that carried a post's price (`energy_charged`, `publish_cost`, `share_cost`) stay, always 0, for older
screens. Nothing already charged was refunded. This replaces every older sentence here that says posting costs Energy.

## LessonZ: lessons that happen, money that is held, recorded lessons that open (Dec 31, 2026)

`apps/lessonz/`: `money.py` (who gets it and when), `times.py`, `skills.py`, `files.py`, `posts.py` (recorded), `views.py` (live), `reviews.py`, `sweep.py` + `run_lessonz` in the hourly cron. Migrations lessonz 0005 and economy 0358. Each docstring has its rules.

- **What it was:** unlocking a recorded lesson took no money and showed an ID; a live one said "held in escrow" and held nothing, had no date, and was priced by what the request said; a teacher's exact position went to everybody who browsed. **A screen that says money moved is checked against the ledger.**
- **The price is taken when a lesson is asked for.** Back in full on no, no answer in 3 days, a teacher cancelling, or a student cancelling a day ahead; to the teacher when the student says it went well, 48 hours after it ended, or on a later cancel. A problem stops the clock for the owner to decide. The hours are ours, and Corey's to move.
- **`can()` is both the buttons and the check** on a booking. A new action goes there.
- **A teaching rating is the AI coach's or other members'**, never XP. It was the SkillZ level, earned by turning up.
- **`skills.key_of` is the one name of a skill** ("guitar", "acoustic guitar" and "guitarz" are one).
- Places are kept to two decimals, about a kilometre.
- **A part of a recorded lesson is never an `Upload`**: its link is signed. What was paid for stays with whoever paid, taken down or not.
- Anybody but a known minor may look at live lessons; booking and teaching take the ID check. Recorded ones are open to every age.
- `someone_left`: an account deleted with money held gives it to the one who stays.
- A lesson booked over CallZ makes the call itself free while it is on.
- Not built: packs of lessons, repeating lessons, a first lesson at its own price, more than one student at once.

## Messages arrive at once, without sockets (Jan 1, 2027)

`chatpulse.py` (its docstring has the rules), `ChatPulse`, migration 0360, `test_chatpulse.py`.

- Two workers of four threads can't hold a connection open per reader, so a screen asks whether its one number moved. **Anything new that changes what somebody
  sees in a chat calls `bump`**; a queryset `.update()` sends no signal, so it has to say so itself.
- Typing is shown only for somebody whose read receipts are on.
- `messages/attach/` is what a member made or uploaded; `itemcards.made_by` is the list, now with lessons, notes and postings.

## OpportunitieZ: postings with the pay said up front (Jan 1, 2027)

It was a list of profile notes whose Message button did nothing. `opportunitiez.py` (its docstring has the rules), `Opportunity` + `OpportunityAnswer`,
migration 0359, `test_opportunities.py`.

- **Skill and pay can't change once somebody has answered**; they answered for that.
- **No money moves here.** Choosing somebody hands over to CollabZ, where it is held.
- `shown_to` is the one wall (blocks, age groups) and every door asks it, the old profile notes included: those had none.
- Beside a name is evidence or nothing: coach score or members' ratings in that skill. Never a match percentage.
- The poster may message who answered for free; the other way only once shortlisted or chosen (`answer_link`).
- `opportunities` is 6 / 12 / 24 postings up at once. A recommendation, Corey's to move.
- The skill list is LessonZ's (`apps/lessonz/skills.py`) plus four. **A new coach goes in that list**, or its scores count toward neither.

## Every scored part opens a real drill, and a weak one says how (Jan 2027)

Corey: a coach that says "breath is your weak spot" has to say what to do about it, on strengths too.
`scorecard.part_door(key, app_key)` is the ONE map from a scored part to the tool that trains it (`PART_TOOLS`, `APP_TOOLS`;
BreathZ for breath; a part with no tool goes back to its coach's recorder with the exercise in `ADVICE` as the drill).

- **Never point at a coach's `-drills` panel.** It is empty for every coach: only mimez, directz and lessonz drills are seeded,
  and `build.sh` doesn't run the seed at all. Every "Drill it" used to open a level bar and nothing to train.
- The card carries `guide` (every scored part: `weak`, `door`, `how` for a weak one). The history's weakest, consistency, strain,
  the coaching board's problems, alerts and strengths, a take's exports and Inspiration's drills use the same map.
- **A strain warning gets BreathZ only when breath is the low, never a range drill**: it would push a voice already strained.
- Every target is a real `data-tour` anchor. `DRILL_ANCHORS` in `test_scorecard` and the frontend's `partTools.test.mjs` are the
  two copies of that list.

## Somebody answers (Jan 1, 2027)

`unanswered.py` (its docstring has the rules), `AskWatch`, migration 0361, hourly `ask_for_answers`, `test_unanswered.py`. People joined, posted, heard nothing and left.

- **A bulk-created notification never reaches a phone** (push hangs off the save signal), so every "somebody posted" notice was the bell only. Anything that must
  be seen uses `notify`, one at a time, for a few people.
- Three members who fit are asked, three others six hours later, then it stops; the owner hears after a day. One ask a member a day.
- An answer is a rating, a comment, a reply or putting yourself forward, from somebody not credited. Never a like.
- A new kind of thing that waits for an answer is one reader each in `open_asks`, `first_answers` and `watch_new`.
- `push.path_for` is where a target opens, for a phone notice and for an email. A `job:` notice used to open the home page.

## The PoliticZ test: questions first, and the answer is a platform in words

`politicz_quiz.py`, `GET|POST /api/economy/politicz/test/`, no model, no migration. 36 statements under 13 topics; a result has the member's own platform (`PLANKS`), a left-to-right position, the three closest outlooks and the US parties.

- **Free, all of it.** Nothing is held back until somebody pays, and the screen says so before the first question.
- **Nothing is kept**: no row, log line, event or profile write, and no account is read (a test holds it to zero queries).
- **Party lines come from the platforms themselves.** "." means the platform is silent, and it is left out, never guessed. Democratic and Republican 2024 and the Libertarian page were read whole; gp.org refuses automated readers, so the Green line rests on its platform pages as
  quoted in search results and should be read against the page by a person. A new platform means a new line AND a new `PARTIES_SOURCE`.
- **Extremes are results, and only when earned.** Communist and fascist (and far left / far right with them) need agreement with what defines them (`DEFINES`); a test runs every ordinary outlook and every party line through and none comes out fascist. Fascist is not in `POLITICS`, so it
  can't be set on a profile.
- **The checklist covers all of ProfileZ** (`BASICS` in `welcome_nudges.py`: photo, bio, details, links, What I Need). Those are for the checklist and OnboardZ only and are never sent as reminders.

## MerchZ: what a buyer gets, and money held until it arrives (Jan 1, 2027)

`merch.py` (the shelf, listings, Buy), `merch_files.py` (pictures and what people pay for), `merch_orders.py` (the order and its money), migrations 0364 and
0365, `run_merchz` in the hourly cron, `test_merch_orders.py`. Each docstring has its rules.

- **What it was:** the seller was paid the second somebody pressed Buy, and the buyer got nothing: no file, no address asked for, no list. Deleting a listing erased
  the purchase and with it the only way to refund it.
- **A download pays at once; a shipped thing is held** (back in full if not sent in 7 days, to the seller when it arrives or 14 days after it was sent; a problem stops
  the clock for the owner). The days are ours, and Corey's to move.
- **`can()` is both the buttons and the check** on an order. A new action goes there.
- **The address is shown to that seller only and wiped when the money moves.** Known minors neither buy nor sell shipped things. The privacy policy says both.
- The fee is on the price, never on the shipping. `price_cents` on a purchase is everything paid, shipping included.
- A listing from before says nothing about delivery, so it is off the shelf until its seller says; they are told once.
- **Nothing with a file on sale is an `Upload`**: its link is signed. Anything sold is taken off sale, never deleted.
- `someone_left`: a seller who closes their account with orders open gives the money back; a buyer who leaves after it was sent pays for it.
- Not built: quantities and a cart, written reviews, sales tax, shipping labels, and the print-on-demand checkout (`merchshop.py`, still closed).
