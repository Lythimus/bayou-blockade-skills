---
metadata:
  freshness-cadence: "semiannual"
  freshness-watch: "USPS EDDM Retail price and volume limits; Meta's SIEP ad policy, its Marketing API special-ad-category audience rules, Customer List Custom Audience Terms and Business Tools Terms; Nextdoor Ads policy on political and local-issue ads; Kit Acceptable Use Policy (permission and list-sourcing rules); Twilio US SMS and carrier fees; Campaign Verify eligibility; Meta's pre-election restriction window"
  freshness-sources: "Pew Research Center social media fact sheet | annual | 2026 (survey Jan 30-Jun 18, 2026) | 2027-10; USPS Notice 123 price list | irregular | effective 2026-10-04 | 2027-01"
---

# Outreach channels for a campaign

Read this when planning how a campaign reaches people: in `hearing-turnout` Step 4 ("Reach"), before
spending money on mail, signs or ads, or when someone asks which channel to use. It covers which
channels to use, in what order, what each costs per unit, and what the platforms allow. The skills
that produce the pieces are elsewhere: `canvass-lists` (doors and addressed mail), `press-kit`
(flyers, door hangers, radio, press), `kit-dissemination` (email), `nextdoor-campaign` (organic
posts), `campaign-site` (the page every piece links to).

Prices and platform rules below were checked on 2026-12-06 against the sources listed at the end.
Anything marked **not confirmed** wasn't. Re-check prices before quoting a budget to anyone.

## The order of work

Every channel has one job: get people to the hearing, comment or vote, and add them to a list the
campaign owns. A list you own (email, and text numbers given with permission) costs almost nothing
to use again when the next notice drops on short notice. An audience rented from a platform has to
be paid for every time.

**First 45 days (a hearing or vote is set)**

1. **Use the list you already have.** Email it with the date and the ask, and ask each person for a
   mobile number, their neighbourhood and permission to text urgent alerts.
2. **Knock on the doors nearest the site.** Build turfs with `canvass-lists`, nearest door first.
   Carry a sign-up sheet (or a phone form) and leave a flyer with a QR code where no one answers. In
   Gerber and Green's New Haven field experiment, a short nonpartisan doorstep visit raised turnout
   by about 6.3 percentage points among the people reached. Canvassers reached 35.6% of the homes
   they tried, and the authors estimated about $16 of paid canvassing per additional voter (PNAS
   96:10939, 1999). That was voting in an election. Showing up to a hearing is a harder ask, so treat
   the number as a direction, not a forecast.
3. **Fill the room.** A packed hearing is what gets TV and the paper to cover it, which no ad budget
   matches. Write letters to the editor and calendar listings first. Buy newspaper space only for
   the decisive week, to reach older readers who aren't online.
4. **Mail every door on the routes next to the site** 7 to 10 days before the deadline (EDDM, below).
5. **Test paid social small before scaling.** Spend a fixed small amount, measure cost per sign-up
   for a week, then decide.

**Months 2 to 12 (between votes)**

- Meet people where they already trust the host: churches, senior centres, community halls, not
  only the agency's daytime hearing.
- Recruit block captains. Run moderated WhatsApp or text groups by neighbourhood, so an alert spreads
  person to person when a notice drops.
- Keep `campaign-watch` running weekly. Aim for one sourced letter to the editor a month, and short
  videos of residents (homeowners, retired plant workers) between votes.
- Partner with legal, technical and ratepayer groups that already work the agency in question. See
  `references/legal-help.md`.

**Rule of thumb for a small budget.** Put most of it into things the campaign keeps or that land on
a door: sign-up infrastructure, flyers, private-yard signs, route mail. Cap the paid-social test at
about a fifth of the budget until it shows a cost per sign-up you can live with. This is a judgment,
not a measured result.

## Sizing it for a list of N

Work from the campaign's own numbers, not from another campaign's.

- **Text alerts:** N × segments per message × per-segment cost. At Twilio's list price (checked
  2026-12-06), a US long-code SMS costs $0.0083 per segment plus a carrier fee of $0.0035–0.005,
  so about 1.2–1.3 cents a segment, before the platform's own fees. One 160-character alert to 1,000
  people costs about $13.
- **Route mail:** homes on the chosen carrier routes × (EDDM postage + print per piece). The USPS
  EDDM map lists route counts.
- **Cost per sign-up** for any channel: spend ÷ new sign-ups that came from it. Give each channel its
  own QR code or short link (a distinct URL path, not a tracking script) so sign-ups can be counted
  by source.
- **Doors:** volunteer hours × doors an hour × contact rate (about one door in three answered in the
  New Haven study). Plan turfs from `canvass-lists` counts.

## Channels

| Channel | Unit cost (checked 2026-12-06) | Rules and limits | Best use |
|---|---|---|---|
| Email to the owned list | Platform plan only | Kit requires direct permission from every subscriber and proof of it, and bans purchased or scraped lists (Acceptable Use Policy, dated 2026-05-07). Double opt-in through a Kit form counts as proof | The main engine. Every other channel feeds it |
| Peer-to-peer text | About 1.2–1.3¢ a segment plus platform fees (Twilio list price) | US senders register for 10DLC through their texting vendor. Registration fees vary by vendor (not confirmed here). Campaign Verify ($95 a cycle) is for candidates, parties, PACs and other 527 political committees; a nonprofit advocacy group presumably registers under the vendor's ordinary brand types (not confirmed). Plugin rule: text only numbers given with permission to text | Short-notice turnout |
| Door to door, flyers left at the door | Volunteer time; flyers a few cents each | `references/organizer-legal-risk.md` rules 3 and 8: front path only, door or mat, never the mailbox (18 U.S.C. 1725). Check local canvassing ordinances | Convincing neighbours face to face; signing them up |
| Every Door Direct Mail (EDDM Retail) | $0.260 a piece postage, flats up to 3.3 oz (USPS Notice 123, effective 2026-10-04), plus print | 200 to 5,000 pieces a day per ZIP Code. No permit. Addressed "Postal Customer" and delivered to every address on the routes you pick. Bundles of 50–100. Printers cite 0.5–2% response; USPS publishes none (not confirmed) | Reaching every home on the routes next to a site before a deadline. It needs no address list, so no resident data leaves the campaign |
| Addressed mail ("Current Resident") | First-Class or Marketing Mail rates, plus print | Built by `canvass-lists`; uploading the CSV to a mail house discloses addresses (its privacy rules) | Homes that matter but don't line up with whole carrier routes, such as everyone within 2 miles of the site |
| Yard signs | A few dollars each in bulk | Private property with the owner's consent only. Check the parish's right-of-way sign ordinance and subdivision covenants; many parishes pull signs from rights-of-way and poles. In St. Charles, use `scp-civics:scp-ordinances` | Visibility along commuter routes. Add a large QR code and a short URL |
| Local newspaper | Ask for a quote; rate cards are often not posted | Note the ad deadline and file specs | Free earned media first (letters, calendar, tips). A paid ad only in the decisive week |
| Meta (Facebook, Instagram) ads | Measure it; outside benchmarks vary a lot | Social-issue ad rules (below) | List-building, and only after a small test |
| Nextdoor ads | Not available for this | Political ads are banned on self-serve; local-issue ads are managed-service only (below) | None. Post organically with `nextdoor-campaign` |

## Growing the list from the public comment record

People who already filed a comment or spoke against the project are the likeliest recruits. They
are in the permit record: comment letters and emails, hearing transcripts and speaker lists, the
agency's response-to-comments summary, council minutes and speaker cards, and `regulations.gov`
dockets for federal rules. Reach them **one at a time, as a person**, and let them decide.

**Who to contact.** Only people whose own words in the record share the campaign's concern. Skip:
- the applicant, its consultants and contractors;
- agency and parish staff, and elected officials (use the official channels for them);
- anyone who commented anonymously, asked that their contact details be withheld, or had them
  redacted;
- anyone on a sign-in sheet who didn't comment (their view isn't known).

**How.**
- One personal email, or one signed, postage-paid letter, from a named organizer's own address. Not
  BCC, not a Kit broadcast, no mail merge, no tracking links or pixels. If there are more people than
  one organizer can write to, split the list among several organizers.
- Say who you are and that you found them through their public comment on the named permit or
  item, with its date. Give the next date and why it matters. Make one ask: join the list through
  the campaign's sign-up form (give the plain URL), or reply "yes".
- Promise only what the campaign will do: "We won't add you to anything unless you sign up, and we
  won't share your details." Then keep it.
- One message. If there's no reply, don't follow up. If someone says no, add them to a private
  `commenters-declined.txt` in the campaign's private folder, so no organizer writes to them again.
  If they also ask not to be visited, add their home address to the `canvass-lists`
  `do-not-contact.txt`. That file matches by address only, so names and emails don't go in it.
- A home address taken from a comment letter is used for that one letter only. It doesn't go into a
  mailing list.

**Never import commenters into Kit, Meta, a texting platform or any other tool.** Kit's
Acceptable Use Policy bans "scraped lists, or any other form of non-permission based list
collection" and can close the account without notice. Meta's Custom Audience Terms make you warrant
"all necessary rights and permissions and a lawful basis" for every uploaded contact. A comment
letter gives you neither. People who sign up through the form are a different matter: they go in
on their own consent.

Keep the working list of commenters private, under the same rules as `canvass-lists` (outside git,
deleted when the campaign ends). Material people tell you in replies falls under
`references/community-information.md`.

## Meta ads about a local concern

An ad asking people to oppose a plant, a rezoning or a data centre, or to attend its hearing, is an
ad about a social issue. Meta requires it to run under the "Social Issues, Elections or Politics"
(SIEP) category. Without the category and a disclaimer, it is disapproved and still logged in the
Ad Library.

**Before the first ad (SIEP policy, read 2026-12-06):**
- Someone completes Meta's authorization (facebook.com/id). Each ad carries a verified "Paid for by"
  disclaimer naming the person or entity responsible.
- The ads are public in the Ad Library. Reports say they are kept there for seven years (not
  confirmed on Meta's pages in this check). Decide on purpose whose name and which organization go
  on the disclaimer. See `references/organizer-legal-risk.md`.
- Disclose any photorealistic image or video that was digitally created or altered. Since
  2026-06-01, Meta also detects third-party AI edits and rejects undisclosed ones. `press-kit`
  already avoids generative assets.
- Meta blocks new SIEP ads in the days before a US general election (2026: October 27 to November
  3), and running ads can't be edited during that window. Launch before it.

**Can a lookalike audience be used?** Meta's own Marketing API documentation (read 2026-12-06)
says: "Audience options for ads about social issues, elections, or politics are not affected by the
`special_ad_categories` label." The lookalike ban and the other audience limits it lists (ages
fixed at 18–65+, no gender choice, no ZIP targeting, a 15-mile minimum radius) are stated for
**housing, employment and financial products** ads, not for SIEP. So by Meta's documentation, a US
issue ad can use custom and lookalike audiences. Some third-party guides say otherwise. The check
that settles it is building the ad set: error 2909035, "Lookalike Audiences Are Not Available",
means it's blocked for that account.

**What the seed may be:**
- **People who signed up on a form whose consent text covers ads**, for example: "We may use your
  email to show you campaign updates on Facebook and Instagram. You can opt out at any time." Honour
  opt-outs: Meta's terms require removing anyone who opts out from the audience.
- **Meta engagement audiences:** people who interacted with the campaign's Page, Instagram account,
  videos or lead forms. They need no upload and no pixel.
- **Lead-form sign-ups** from earlier ads, which come with the form's consent text.
- **Not** commenters, canvass lists, owner lists or anything else gathered without that consent (see
  the section above). **Not** website visitors: the campaign site runs no tracking pixel
  (`campaign-site`).
- **No health data as a targeting criterion.** Meta's Custom Audience Terms bar health information
  as audience criteria. Never upload `incident-log`, symptom reports or a "residents with asthma"
  segment.

**Whether a lookalike helps a local event** is a judgment call. A lookalike is drawn from people
across a whole country. Narrowed to one parish, it may hold few people. With a seed of a few hundred
local sign-ups, plain location targeting (the parish and its ZIP Codes) may do as well. Test both
for the same small budget and compare cost per sign-up. Put the parish's name in the first line and
the image, so people outside it scroll past.

## Nextdoor

Nextdoor's ad policy (effective 2025-04-01, read 2026-12-06) says: "No political advertisements are
permitted via self-serve." Ads on local issues are "only available in certain regions to managed
service clients", and even those "cannot advocate for or against a particular candidate, party,
legislation, referendum, or ballot proposition". A self-serve account can't run a campaign ad at
all, managed service is offered only in some regions, and a rezoning ordinance is legislation in any
case. Don't budget for Nextdoor ads, and so audience targeting there doesn't arise. Have verified residents post
calm, sourced updates with `nextdoor-campaign`.

## Not used: tracking pixels on the campaign site

The campaign site loads no third-party code (`campaign-site`), and that includes Meta's pixel and
other ad-platform tags. A pixel would tell the ad platform which residents read which pages,
including the health and exposure pages, and some readers work at the plant. Meta's Business Tools
Terms would also require a prominent notice on every page carrying the pixel. Build ad audiences
from consented sign-ups and engagement instead, and count channel results with distinct URLs.

## Matching channels and framing to the people

- **Who lives there.** Pull the parish's and the tracts' race, language, renter share and income from
  the ACS (`hearing-turnout` Step 2 already pulls languages from C16001). No single channel reaches
  everyone. Physical channels (doors, route mail, church bulletins) reach people that platforms miss.
- **Who uses what, nationally** (Pew Research Center fact sheet, survey Jan 30–Jun 18, 2026, % of US
  adults who ever use each):

  | Platform | White | Black | Hispanic | Ages 18–29 | Ages 30–49 | Ages 50–64 | Ages 65+ |
  |---|---|---|---|---|---|---|---|
  | YouTube | 83 | 84 | 85 | 95 | 91 | 85 | 65 |
  | Facebook | 71 | 68 | 70 | 69 | 78 | 71 | 59 |
  | Instagram | 46 | 55 | 60 | 79 | 64 | 41 | 21 |
  | TikTok | 30 | 51 | 53 | 65 | 45 | 31 | 11 |
  | WhatsApp | 24 | 40 | 56 | 37 | 39 | 36 | 20 |
  | Nextdoor | 18 | 16 | 16 | 10 | 21 | 19 | 18 |

  These are national figures. Ask locally which groups and channels people actually use.
- **Framing.** Different residents oppose the same project for different reasons: health and
  exposure near the fenceline, utility bills and tax incentives for homeowners, pipeline and
  explosion risk for people who work in the plants. Write a version for each without changing the
  facts. `nextdoor-campaign`'s archetypes and `press-kit`'s pieces carry this through. Every claim
  comes from the campaign's fact base.

## Sources checked (2026-12-06)

- USPS Notice 123, effective 2026-10-04 (EDDM Retail flats $0.260), and the USPS EDDM page (200 to
  5,000 pieces per ZIP Code a day, no permit, bundles of 50–100).
- Meta: the SIEP advertising policy (transparency.meta.com); the Marketing API page on Special Ad
  Categories; the Customer List Custom Audiences Terms (effective 2025-12-03); the Business Tools
  Terms (effective 2025-11-03); the developer blog post on the 2026 US restriction period. The Meta
  Business Help Center pages returned no text and were not read.
- Nextdoor Ads policy, effective 2025-04-01.
- Kit Acceptable Use Policy, dated 2026-05-07.
- Twilio US SMS pricing (November 2026). Twilio's 10DLC registration-fee article returned no text.
- Campaign Verify (campaignverify.org): $95 per entity per two-year cycle; eligibility.
- Pew Research Center, "Americans' Use of Social Media in 2026" fact sheet (October 19, 2026).
- Gerber, A. S. and Green, D. P., "Does canvassing increase voter turnout? A field experiment,"
  PNAS 96(19):10939–10942 (1999), Table 1 and the cost-effectiveness section.
