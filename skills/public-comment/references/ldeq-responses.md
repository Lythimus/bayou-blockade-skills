# How LDEQ has answered permit comments

What to use this for: wording a request so LDEQ can grant it, and answering LDEQ's usual refusals
before it writes them. Read it when drafting a comment on an LDEQ air or water permit, after the
findings are ranked.

**Source.** LDEQ's own responses to 2,007 numbered comments in 90 files on EDMS, dated 2021 to 2026:
mostly petrochemical, LNG and other industrial air permits, and some LPDES water permits. Every
quotation below was checked against the page image. Page numbers are PDF pages of the EDMS document
named.

**Limits. Keep to these when citing anything here.**

- **Cite an example, never a success rate.** Only permits that drew a response are in the sample,
  and facilities, permit writers and commenters differ. "LDEQ added this condition at another
  facility" is supported. "LDEQ grants this kind of request" is not.
- **These are LDEQ's announcements.** Examples marked *(in final)* were also found in the final
  permit. For the rest, open the final permit before telling LDEQ that it contains the condition.
- **Read the whole response before citing a change.** At one refinery LDEQ deleted wording a commenter
  had objected to, but because the rule didn't apply to those units at all.
- A change that follows a comment may have had other causes. Say "in response to a comment" only where
  LDEQ says so.
- Requests by EPA or by the applicant are labeled. Don't present them as public wins.
- Never name a private commenter, even though LDEQ's document does.
- The water files are few, and a permit can change without the response saying so.

To check whether a condition reached a final permit, or to read a newer response, use
`bayou:comment-uptake`.

---

## Part 1. Requests LDEQ acted on

Nearly every change LDEQ announced answered a comment that named something a permit writer could
edit: a condition number, a limit, a test, a unit, a calculation. Many comments that specific were
refused too, so naming the fix is necessary, not enough. LDEQ also often granted less than was asked:
a yearly test instead of a continuous monitor, a cap instead of a new analysis. **Ask for the full remedy, then
name the smaller condition you would accept in the alternative.**

### 1. The calculation assumes something the permit doesn't require

Find a number the emission estimate depends on (hours, fuel, control efficiency, drift rate,
component count) and check whether any condition holds the facility to it. If not, ask for that
condition.

| Facility and source | What the comment said | What LDEQ added |
|---|---|---|
| Hyundai steel mill, 15400258, C137, p. 121 | Furnace emissions were calculated at 7,680 hours a year: "Unless Hyundai accepts a federally enforceable permit limit restricting the throughput of a unit, the BACT analysis must be redone" | Limits on the operating time of each unit whose listed hours are below 8,760 a year, with monitoring and records |
| Hyundai, C56, p. 71, and C258, p. 196 | The permit credited carbon capture but let the plant bypass it without limit | Bypass capped at "500 hours per 12 consecutive month period" |
| CF Blue Point ammonia, 15284549, C29, p. 77 *(in final)* | The annual limits needed an enforceable basis | Boiler gas limited to 1,945.24 million standard cubic feet per 12 months, "the underlying basis of the emission limits" |
| CF Blue Point, C63, p. 131 *(in final)* | The leak estimate used a component count borrowed from an unnamed plant | A condition "to verify component counts upon startup" |
| CF Blue Point, C75, p. 143 *(in final)* | Quoted the cooling tower conditions in a Texas permit and asked LDEQ "to include these permit conditions as Specific Requirements" | "high efficiency drift eliminators with a drift rate of <= 0.0005%" |
| Air Products, 14811178, C72, pp. 146–147 *(in final)* | Listed the missing cooling tower conditions one by one: inspect the drift eliminators, limit and measure dissolved solids, keep records | Dissolved solids measured "at least once per week" by a named method |
| Bio-Lab, 15280056, C7, p. 7 | Asked where a 98.2% dust collector efficiency came from | A condition amended "to require a control efficiency of 98.2 percent" |

**Quoting another state's permit for the same equipment gives the permit writer finished text.** Find
one with `bayou:comparable-facilities`.

### 2. A limit has no test behind it

This is strongest where the limit keeps the facility a minor source.

- **Louisiana Green Fuels**, 13994462, C6, p. 11: the comment said the synthetic minor limits were
  unenforceable without stack tests. LDEQ required "periodic performance testing" of four biomass
  dryers.
- **UBE C1 Chemicals**, 14603566: a test "to verify NOx emissions from the largest unit" (C4, p. 10);
  a minimum firebox temperature, continuously monitored (C7, p. 16); scrubber flow and pH kept in
  range and recorded at least every 4 hours (C9, p. 24, a resident's comment questioning a claimed
  99% control efficiency).
- **Magnolia Power**, 13323744, C24, p. 73: "initial and annual performance tests for formaldehyde."
- **Air Products**, 14811178, C68, p. 142 *(in final)*: LDEQ agreed that "CO CEMS are appropriate for
  units that will be controlled via catalytic oxidation." Compare the CEMS refusal in Part 2.
- **Venture Global CP Express**, 15011896, C4, p. 37: CEMS refused, but CO tests must accompany every
  NOx test instead of running once every 5 years.

### 3. The condition can be satisfied without doing its job

Read each monitoring condition the way an operator looking for the easy path would, and describe that
path.

- **Driftwood LNG**, 14074799, C14, p. 13: "the company could choose to alternate tests of its best
  two turbines per train and never get to the poorly performing turbines." LDEQ said it would revise
  the condition so that "all turbines in each train must be included in the testing rotation."
- **Interfor** (water), 13554950, C2, p. 10: the permit allowed almost two hours of stormwater
  discharge before sampling, though "the first hour of flushing could well contain the highest
  concentrations of pollutants." Samples are now due within the first hour.
- **Nucor**, 14815801, C5, p. 7: the permit "should limit the sulfur in all pipeline natural gas
  consumed at the facility, not just the pipeline gas that is combusted." LDEQ amended Specific
  Requirement 140 to say so.
- **Hyundai**, 15400258, C99, p. 97: the condition "should add a requirement to observe the effect of
  the corrective measures and record if such measures were ineffective." Added.
- **Hyundai**, C163, p. 142: LDEQ removed "complies by using sweet natural gas as fuel" and added
  opacity monitoring.
- **Magnolia Power**, 13323744, C20, p. 62: the end of startup had no objective definition. The
  operator must now identify the parameter and apply to add it to the permit.

### 4. A required limit, rule or number is missing or wrong

These are short, and the permit writer can check them in minutes. Compare the statement of basis with
the conditions line by line.

- **Hyundai**, 15400258, C53, p. 69: "Fluorides trigger PSD review and carry no numeric BACT limit at
  the units that emit them." LDEQ set 0.01 pounds per ton of steel and required periodic tests.
- **Hyundai**, C66, p. 77: the statement of basis listed 40 CFR 63 Subpart A and the permit didn't.
  Added.
- **Venture Global Plaquemines**, 15466660, C4, p. 27: the permit used the old annual PM2.5 standard
  of 12 µg/m³ instead of 9. Corrected.
- **Formosa**, 14243887, C4, p. 9 *(in final)*: LDEQ agreed that leak detection and vinyl chloride
  requirements from a consent decree belonged in the permit.
- **St. Charles Clean Fuels**, 15011760: flares must meet 40 CFR 60.18 (C17, p. 51); "Audio,
  olfactory, and visual checks for ammonia leaks shall be made daily" (C58, p. 104, a resident's
  comment on missing leak detection).

### 5. Equipment was left out of the modeling

LDEQ defended leaving emergency engines out of 1-hour NO2 modeling and still added a condition.

- **EPA's comment** on Calcasieu Pass LNG, 14705489, C17, p. 40: "Please identify requirements in the
  permit that were included to ensure that the operation of these 11 sources," left out of the
  modeling, won't contribute to a violation. LDEQ prohibited "the simultaneous non-emergency use of
  the emergency generators and fire water pumps." EPA got a similar condition at Shintech, 14591606,
  C15, p. 15.
- **An organization's comment** on CP2 LNG, 14862918, C7, p. 38, got the same prohibition, "in order
  to provide an extra level of protection."

The transferable request: *list the sources the modeling left out, and ask which condition keeps them
from running together.*

### 6. Water permits

At **PCS Nitrogen Geismar**, 13465997, organizations raised phosphorus, low oxygen and ammonia. LDEQ
set no new limits in answer, but added reporting: the river-flow-based phosphorus limit now goes on
the monthly reports (C5, p. 21), dissolved oxygen is monitored at five outfalls (C6, p. 23), and
analytical data are due from four new outfalls (C17, p. 38). Of those data LDEQ said it "may choose to
modify this permit to change the permit requirements based on this information." Ask for the limit
and, in the alternative, for the data that would support one.

**Look for the applicant's own comments too.** In the same permit, limits for radioactivity at one
outfall were loosened to 400 and 500 pCi/L at the applicant's request (C35, p. 64).

---

## Part 2. LDEQ's standard refusals, and how to answer them first

LDEQ reuses these paragraphs. Each entry gives the refusal, one source, and what to put in the comment so
that the paragraph doesn't answer it. **None of these answers is known to have worked;** they make the
standard reply insufficient, which matters most for the record.

### Air quality and modeling

**"Standards such as the NAAQS and AAS contemplate multiple sources of pollution and establish
protective limits on cumulative emissions"** (ExxonMobil, 12607959, C1, p. 5; similar wording in
about a third of the files). This answers any general cumulative-impact comment.
→ Don't argue that the area is overburdened in general. Name what the demonstration left out: a
nearby source, a startup case, an averaging period, a pollutant with no standard. Ask for that run.

**The impact is below the significant impact level, so it doesn't contribute.** LDEQ quotes EPA that such a change is
"indistinguishable from the inherent variability in the measured atmosphere" (Mitsubishi, 14400942,
C1, p. 34).
→ Dispute the inputs, not the concept: omitted units, emission rates, receptors. Then quote LDEQ
itself: it "retains full discretion to require a refined modeling exercise … even in circumstances
where the impacts … have been determined to be below the SILs" (Commonwealth LNG, 13750539, C2,
p. 37).

**"EPA has consistently allowed the use of AP-42 factors to calculate potential emissions"** (Lake
Charles Methanol II, 14542273, C3, p. 28, citing EPA's 1995 White Paper).
→ Don't argue that AP-42 is barred. Say that the factor sets a limit nobody will verify, and ask
for a stack test of that unit (Part 1, section 2).

**Upsets: "emissions from upsets are not included in the permits, but such emissions must be reported
to LDEQ"** (Mitsubishi, 14400942, C10, p. 43, citing LAC 33:III.501.B.1.d).
→ The same response says the permits do cover routine startup and shutdown. Ask for limits, hours
and records for those. Use the facility's release history as evidence for a specific monitoring or
maintenance condition.

**Ships: "The requirement to obtain a permit does not apply to mobile sources"** (CF Blue Point,
15284549, C12, p. 49, citing LAC 33:III.501.B.1.c). LDEQ also says ships aren't "secondary
emissions."
→ Address both points or leave ships out. Direct the request to what the permit covers: loading,
vapor recovery, dock equipment. Raise ship emissions in the federal review if there is one
(`postures/federal-review.md`).

### Monitoring and controls

**CEMS aren't warranted.** Two reasons recur: temperature or another parameter "provides a reasonable
assurance of ongoing compliance" (Mitsubishi, 14400942, C31, p. 80), and "CO emissions will not be
dependent on the proper functioning of an add-on control device" (CP Express, 15011896, C4, p. 37).
→ Turn the second reason around: where a catalyst or other add-on device does control the pollutant, cite it
with the Air Products agreement (Part 1, section 2). Otherwise show that the parameter doesn't track
the pollutant, and ask for more frequent tests in the alternative.

**"Given the results of the air dispersion modeling … LDEQ does not believe that fenceline monitoring
is warranted"** (Air Products, 14811178, C5, p. 33). For BACT, LDEQ adds that ambient monitors "could
not accurately assess compliance with BACT requirements" (Shintech, 14745162, C14, p. 25).
→ Don't offer fenceline monitoring as a BACT compliance method. Tie it to what modeling can't
confirm, such as an assumed leak rate, and name the pollutant, method, location and reporting
interval. In the alternative, ask for verified component counts or daily leak checks.

**A control can be rejected on cost.** BACT is set "on a case-by-case basis, taking into account
energy, environmental, and economic impacts and other costs" (Lotte, 13173596, C4, p. 5, quoting LAC
33:III.509.B).
→ "Cost shouldn't matter" fails. Check the arithmetic: tons removed, equipment life, interest rate,
and what similar plants pay per ton. Cite a comparable plant that uses the control.

### "The commenter does not specify"

LDEQ closes comments this way when they leave a gap: "The commenter does not specify what 'better
protections' she believes Chalmette Refining should provide" (14847962, C7, p. 9); "the commenter
does not identify any specific deficiency in the proposed monitoring requirements" (Commonwealth LNG,
13750539, C13, p. 51); "The commenter did not provide any documentation to substantiate the claim"
(Dyno Nobel, 14068390, C30, p. 42).
→ Every request names the condition number, unit, pollutant and change wanted. Every figure has its
source attached as an exhibit, not only linked.

### "Not LDEQ's decision"

| Subject | LDEQ's answer | What to do |
|---|---|---|
| Property values | "not required to consider potential economic costs to neighboring landowners, such as property values" (CF Blue Point, 15284549, C113, p. 174) | Leave them out as harm. If the applicant claims economic benefits, challenge that claim under the cost-benefit factor (`louisiana-hooks.md`, *Save Ourselves*) |
| Environmental justice in the EAS | R.S. 30:2018 "does not require that an EAS address environmental justice concerns" (Shell, 14091741, C3, p. 5) | Tie each fact to a topic the statute lists: adverse effects, cost-benefit, alternatives |
| Noise | "The Louisiana Air Control Law does not establish numerical noise thresholds" (Valero Meraux, 12943787, C15, p. 13) | Take it to the parish and its noise ordinance |
| Land use plan, siting | "beyond the purview of LDEQ" and for the parish (Koch Methanol, 14103891, C14, p. 16) | Raise it with the parish (`postures/land-use.md`). At LDEQ, ask for the alternative-sites analysis |
| ITEP and hiring | "beyond the purview of LDEQ" (Mitsubishi, 14400942, C18, p. 52; Air Products, 14811178, C19, p. 63) | Use only to test a jobs claim LDEQ relies on (`bayou:itep-lookup`) |
| CO2 pipeline and Class VI wells | The decision "will be made by C&E, not LDEQ" (CF Blue Point, 15284549, C45, p. 103) | Comment there (`bayou:la-class-vi`). At LDEQ, ask what limits emissions when capture is down, as at Hyundai |
| Climate Action Plan | Future requirements "will be incorporated into the air permit, as appropriate" (Koch Methanol, 14103891, C1, p. 4) | Ask for an enforceable greenhouse gas limit under the current PSD rules |

**"LDEQ does not believe a second public hearing is warranted"** (Dyno Nobel, 14068390, C32, p. 44),
after a 71-day comment period and one hearing.
→ Show what changed since the first hearing: a revised draft, new modeling, a document posted late.

### Water permits

**"the facility does not have a reasonable potential to discharge this pollutant at a level that would
cause a water quality concern"** (Eco Services, 14921070, C2, p. 27). LDEQ relied on its water quality screen
and the facility's discharge reports.
→ Check the same reports (`bayou:cwa-watershed-context`) for detections, missing months and
detection limits too high to show a problem. If the data are thin, ask for monitoring, which LDEQ
added at PCS without setting new limits.

**"A reopener clause has been established in the final permit"** for a future TMDL (International
Paper Mansfield, 13240004, C2, p. 14).
→ A reopener requires nothing now. Ask for an interim limit or monitoring with a date.

**The time allowed for an investigation "is in keeping with current office guidance"** (Interfor,
13554950, C3, p. 11; two years).
→ Ask for interim sampling and a progress report, and for the guidance to be placed in the record.
