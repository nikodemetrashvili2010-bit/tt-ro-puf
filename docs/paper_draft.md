# How Much of an RO-PUF Response Is Decided Before Fabrication? A Pre-Silicon Study of an Open-Source SKY130 Design

**Nikoloz Demetrashvili** · Student researcher · Georgia

Draft, 19 December 2026

Two builds appear in this paper. The *release build* is the three-arm chip
on the TTSKY26d shuttle. The *baseline* is an earlier two-arm build that most
of the side experiments were run on. Each number says which one it is from.

---

## Abstract

A ring-oscillator PUF turns manufacturing variation into a device secret. An
automated ASIC flow adds a second difference between the oscillators, the
wire load each one gets from the router. That one is the same on every die,
and on an open shuttle the files that describe it are public. This paper
asks how many response bits those files already decide.

The chip has 48 ring oscillators in three arms of sixteen. Each arm gives
eight bits. With 0.345% random mismatch per ring, a reader who has only the
public files calls 7.39 of the 8 bits of Arm A, which the flow placed and
routed, where guessing calls 4. Arm C was placed by hand from one template
and routed by the flow. Its frequency spread is 2.19% against 5.88% for Arm
A, but a reader still calls 7.23. Arm B is one hardened macro used sixteen
times, and there a reader gets 4.01.

Two cheaper fixes were tried on the baseline, where a reader calls 7.21.
Comparing rings of similar speed brings it down to 5.38. Subtracting the
layout term predicted from the extraction brings it down to 5.09. Both work
on the counts after they are read, so this chip can test them.

Everything here is simulation of one design. The chips are due in mid 2027
and can prove it wrong.

## 1. Introduction

An RO-PUF compares the frequencies of identical ring oscillators and turns
each comparison into a bit [1]. It is secure only if those frequencies come
from manufacturing variation, which nobody can read off a drawing.

Place and route weakens that. The tool gives each oscillator its own wires,
so rings that are identical in the source leave the flow with different
loads. Every die from that mask gets the same pattern, and the extraction
file lists it net by net. In a closed flow that file stays inside the
company. This design goes to a TinyTapeout shuttle, so its GDS, netlist and
SPEF are public.

That an automated flow adds a systematic term is known [2]. The question
here is how much of the response someone can work out from files they can
download, without a chip and without any challenge-response pairs.

What the paper adds:

- how predictable each bit of one open-flow RO-PUF is, worked out from its
  public extraction and frozen before any chip exists
- three layouts of the same oscillator on one die, so placement and routing
  can be told apart
- a comparison of correctors. A surface in x and y, the usual one, makes
  things worse here. Two numbers per ring from the extraction remove 89.5%
  of the spread
- what re-pairing the rings and subtracting the layout term are worth
  against a reader who has the same files

## 2. Background and related work

Suh and Devadas introduced the RO-PUF [1]. Maiti and Schaumont studied
better designs and compensation for systematic effects [2], and FPGA studies
mapped spatial and placement-dependent variation [3, 5]. Others propose bias
reduction, configurable structures and placement-aware designs [5-8].
Katzenbeisser et al. measured several PUF types on 96 ASICs [12]. Herder et
al. [20] and Maes [18] cover the properties a PUF should have.

The closest work is on FPGAs. Feiten et al. measured 38 identical Altera
devices and traced the frequency biases to LUT routing, oscillator location
and payload activity [19]. They found the bias by measuring many parts. On
an open ASIC flow it can be read from the files before any part exists.

Systematic structure does not always make an RO-PUF predictable. Wilde,
Hiller and Pehl found that comparing neighbours reduced the spatial
structure, and that their predictor could not beat the baseline [4].

Known attacks need a device. Modelling attacks fit challenge-response pairs
[8]. Shiozaki and Fujino recovered 94.2% of an ASIC RO-PUF's response from
one electromagnetic trace, which needs the part and a probe [16].
Compensation fits its surface on measured dies [2]. Aljafar et al. use local
layout effects to tune ring frequency on purpose, on 65 nm silicon [17].

OpenLane/OpenROAD [9] and the SKY130 PDK [10] make every file readable, and
an RO-PUF has already been built on TinyTapeout [11]. I did not find anyone
asking how many response bits the public extraction decides.

## 3. Design under test

The design is `tt_um_nikodemetrashvili20_ro_puf`, a TinyTapeout 2x2 tile.
Each oscillator is a 31-stage ring of SKY130 standard cells: an enable NAND,
30 inverters, and an output buffer tapped near the middle. With no wires it
runs near 633 MHz. A shared core turns on one ring at a time, counts its
edges over a fixed window and gives the count out. The bits are made from
the counts outside the chip.

In Arm A the flow places and routes every ring with the rest of the logic.
Arm B is sixteen copies of one hardened macro on a grid (Figure 1).

![Figure 1. Block diagram of the two-arm baseline. Arm A lets the flow place and route each oscillator separately; Arm B repeats one hardened macro with a common internal layout.](figures/chip_block.png)

The release build adds Arm C: the same ring in standard cells, sixteen
copies placed by hand from one template, with the routing left to the flow
(Figure 1b). Its window can be 256, 512, 2048 or 16384 clock cycles, and a
counter wrap sets a flag. The 512 Arm A cells and the sixteen macros sit at
exactly their baseline coordinates and only the wires were redone.

![Figure 1b. Block diagram of the three-arm release build. Arm C's sixteen rings are placed by hand from one template and routed by the flow; the core selects one of 48 and counts over a selectable window.](figures/chip_block_3arm.png)

Both builds pass Magic and KLayout DRC, XOR, LVS, antenna, route and power
grid checks with zero violations.

**Closing the window.** An earlier version clocked the counter through an
AND of the ring and the window enable. The enable can fall anywhere in a
570 MHz cycle, so the gate could cut the last pulse to a sliver. Now the
counter is clocked straight from the ring and the window switches the ring
off through its own NAND. The last pulse can still be any width, so I drove
a real `dfrtp` flip-flop from the extracted ring and dropped the enable at
38 phases across a period. It settled to a rail every time and the count
moved by one at most, in about twenty thousand.

**What else differs between the arms.** Arm B's macros have delay buffers at
the boundary and drive longer output wires, 14.46 fF on average against
0.84. They also sit in another part of the die. Neither touches the loop, so
neither moves the frequencies here. Two floorplans that mixed the arms were
tried and both stretched one ring into a line over 100 um long.

## 4. Method

1. The flow gives the gate-level netlist, the DEF and the nominal SPEF.
2. `verify_ring_topology.py` checks that every ring kept its NAND, 30
   inverters and tap buffer, with nothing inserted.
3. A generator rebuilds each ring from the SKY130 transistor models and puts
   every net's SPEF capacitance on it as a grounded load.
4. ngspice (1.8 V, 27 C, typical) measures the frequency over 20 periods,
   next to a control deck with no wire capacitance.

Pin capacitance is not in the transferred load (`PIN_CAP NONE`). Wire
resistance is added in Section 5.5. All sixteen rings run in one deck, which
changes nothing because they only share an ideal supply.

A corrector is scored by leave-one-out cross validation. Frequencies are
taken as a fraction of the arm mean. For the bits, each pair's difference is
a fixed routing offset plus a Gaussian mismatch term, and the bit is the
sign of the sum.

Spreads are peak to peak over the sixteen rings of one layout. Standard
deviations are population values, since those rings are the whole set.

Extracted capacitance is the only thing the lumped model varies, so a strong
correlation with frequency is expected there. The spread and the slope are
the parts that mean something.

## 5. The layout term in automatically placed arrays

### 5.1 Earlier 32-oscillator layout

An older build placed 32 oscillators automatically. With no wire load every
ring gives 633.640 MHz, which checks the generator. With extracted
capacitance the mean is 567.6 MHz and the rings run from 539 to 589 MHz, an
8.8% spread (standard deviation 1.90%).

Ring capacitance runs from 7.4 to 17.8 fF and frequency follows it at
*r* = -0.997, about -4.93 MHz/fF (Figure 2a). Correlation with position is
weak, |*r*| < 0.27 (Figure 2b). So this is a load per ring and not a
gradient across the die.

![Figure 2. Nominal post-layout results for the earlier 32-oscillator layout: frequency versus extracted ring capacitance with the no-parasitic control, and a spatial frequency map.](../sim/spice/gono/ro_gono.png)

### 5.2 Coherent dual-arm build

Arm A of the baseline averages 554.7 MHz and spans 30.7 MHz, 5.53% of the
mean, standard deviation 1.65%. The slowest is RO14 at 540.0 MHz with 17.0
fF, the fastest RO7 at 570.7 MHz with 10.9 fF. The slope is -4.94 MHz/fF,
*r* = -0.9997 (Figure 7). Dropping any one ring leaves the spread between
4.7% and 5.5%.

An earlier build gave 10.5%, because the router put 24.35 fF on one ring.
Without it that build measured 4.60%. The spread depends on draws like that,
so Section 5.3 looks at nine builds.

A fit trained only on the 32-oscillator build (624.6 MHz - 4.93 MHz/fF)
predicts later builds to about 0.1%. The loads change with every layout. The
rule from load to frequency stays the same.

### 5.3 Dispersion across nine builds

LibreLane 3.0.3 does not expose the place-and-route seed, so I changed the
target placement density from 56% to 64% in 1% steps and kept everything
else fixed. All nine builds came out with every ring intact.

The spread has a median of 5.75% and a range of 4.19% to 6.99% (Figure 3).
Density itself explains little (*r* = 0.32). Running the whole sweep again
gave the same nine numbers, so this is sensitivity to placement and not
noise.

![Figure 3. Nominal Arm A dispersion for nine builds that differ only in target placement density. The dashed line is the median, and the highlighted point is the baseline configuration.](../dualarm/placement_sweep/placement_sweep.png)

### 5.4 The dispersion across process, voltage and temperature

| corner | Arm A, MHz | spread |
|---|---|---:|
| slow, 100 C, 1.60 V | 276.2 to 291.7 | 5.46% |
| typical, 27 C, 1.80 V | 540.0 to 570.7 | 5.53% |
| fast, -40 C, 1.95 V | 840.3 to 888.3 | 5.56% |

That is the baseline. The slope changes with speed but stays near 0.9% per
fF, so the layout term is a fixed percentage of whatever speed the corner
sets. The same pattern should show on dies measured at different
temperatures and supplies.

On the release build the fastest ring is in Arm C, 911.1 MHz at the fast
corner. It reads 37318 of 65535 with the 2048 window at 50 MHz.

### 5.5 Does the lumped model survive the real RC network?

The lumped model drops wire resistance and treats every coupling as if the
far end were quiet. I rebuilt all sixteen Arm A rings of the baseline from
the extraction's own network, with the resistors and the capacitors between
nodes of the same ring.

Every ring gets slower, by 0.66% to 1.34%, and the spread goes from 5.55% to
5.84%. The order barely changes (rank correlation 0.994) and none of the
eight pairs reverses. The Arm B macro goes from 570.62 to 566.05 MHz.

My first try at this was wrong. A SPEF lists a coupling capacitor under both
of its nets and I built each one twice, which added 5 to 14% to a ring's
load. The numbers here are from after the fix.

The extraction is a reduced network and not a field solution, and coupling
to nets outside the ring is still grounded.

### 5.6 The mismatch scale everything is compared against

Everything below is measured against the size of the random part, so this
number matters most and it is the weakest one.

With the PDK's mismatch switch on and process variation off, 40 runs of the
macro give a frequency standard deviation of 0.345% (95% interval 0.283% to
0.443%). Two more runs of the same deck gave 0.365% and 0.438%. A second way
that does not use the switch puts a threshold offset on each of the 68
transistors of one Arm A ring. It gives 0.237% over 40 dies, from thresholds
alone.

I use 0.345% per ring and give every result for 0.237% to 0.438% as well.

**Correction.** Drafts before 19 December used 0.062%. I had divided 0.345%
by the square root of 31, because I thought ngspice gives all transistors of
one kind the same draw in a run. It gives each its own. The old number was
5.6 times too small and made the layout look more decisive than it is. It
also got two conclusions wrong, on compensation (7.2) and on re-pairing
(7.3). The runs are in `sim/uneven/`.

### 5.7 What a single reading can resolve

These are from the baseline, `sim/spice/gono/gen_noise_decks.py`.

**Supply.** A ring moves 105.9% per volt, so ten millivolts is about 1%. But
a bit compares two rings on the same supply. After the common shift is taken
out, rings differ by 0.027% at 1.62 V and 0.034% at 1.98 V, a tenth of the
mismatch.

**Temperature.** From -40 to 125 C the arm mean moves 0.97% and the spread
goes from 5.66% to 5.36%. Threshold and mobility nearly cancel at 1.80 V.
Other designs have to compensate for this drift [15].
Across eleven supply and temperature points all eight nominal Arm A bits
keep their sign.

**Noise and counting.** Estimated thermal jitter is 0.94 ps a period [13,
14], which averages down to 0.00036% over a window. The counter is coarser,
0.0013% rms. That is the floor, and it is 265 times under the mismatch.

## 6. Can the layout term be predicted?

### 6.1 Fitting on the victim

The usual correction fits a smooth surface in x and y and subtracts it [2].
Others use many devices [6] or a different design [7]. With one layout and
no dies, the surface is what can be tested.

It does not work here. Scored leave-one-out on the baseline's full RC
frequencies (standard deviation 1.739%):

| read from | residual | removed |
|---|---:|---:|
| position, quadratic | 2.086% | -20.0% |
| position, linear | 1.970% | -13.3% |
| ring resistance | 1.238% | 28.8% |
| sum of R times C | 0.516% | 70.3% |
| ring capacitance | 0.190% | 89.1% |
| capacitance and resistance | 0.183% | 89.5% |

Position makes it worse, because a ring's load comes from its own wires and
not from where it sits. Two numbers per ring from the SPEF take out nine
tenths.

Uncorrected, the layout term is 4 to 7 times the random one. Corrected, it
is about half of it.

On the lumped decks a capacitance fit removes 97.6%. That does not count,
since capacitance is the only thing those decks vary. The script is
`sim/spice/gono/compensation.py`.

### 6.2 Fitting on somebody else's build

Leave-one-out still gives an attacker fifteen of the sixteen frequencies. So
I fitted on the 32-oscillator build instead and never refitted.

| model | fitted on | residual | removed |
|---|---|---:|---:|
| capacitance | earlier build | 0.2046% | 88.2% |
| capacitance and resistance | earlier build | 0.2356% | 86.4% |
| capacitance | baseline, lumped decks | 0.1853% | 89.3% |
| capacitance and resistance | baseline, leave-one-out | 0.1828% | 89.5% |

It costs 1.3 points and no bits. Even a slope from two rings of the other
build calls all eight signs the way the full simulation does.

If I keep the capacitances but shuffle which ring has which, the model is
34.8% worse than nothing and gets three of eight signs. So an attacker needs
the target's own extraction, and does not need to simulate it.

Both builds use the same ring and PDK, so this is transfer across layouts
and not across designs. The script is `sim/spice/gono/build_transfer.py`.

## 7. How many response bits the design files decide

### 7.1 Counting the bits

Ring 0 is compared with 1, 2 with 3 and so on, so sixteen rings give eight
bits. A pair's difference is a part the mask fixes, which is in the
extraction, plus mismatch, which is new on every die. The bit is the sign of
the sum. With 0.345% per ring the random part is 0.488% per pair.

On the baseline four of the eight pairs sit 3.8 to 7.5 standard deviations
apart and are fixed on every die. The other four hold 0.97, 0.87, 0.40 and
0.07 bits.

In total Arm A keeps 2.32 bits of 8 and a reader calls 7.21 (Figure 4).
Over the mismatch range it is 1.84 to 2.68 bits and 7.08 to 7.40 called.
Sorting the rings by extracted capacitance, with no simulation, gives the
same eight signs.

![Figure 4. Arm A's eight adjacent-pair bits on the baseline. On the left, each pair's layout separation in standard deviations of the mismatch; in the shaded strip the die can still decide the sign. On the right, the across-die entropy left in each bit.](../sim/spice/gono/predictable_bits.png)

The script is `sim/spice/gono/predictable_bits.py`.

### 7.2 If the layout term is compensated away

The layout term is 89.5% predictable from public files, so it can be
subtracted from the counts. That can be done in software. I took out each
ring's predicted part, built the pairs from what is left, and kept the same
mismatch.

| baseline Arm A | entropy of 8 | called of 8 |
|---|---:|---:|
| as built | 2.32 | 7.21 |
| compensated | 7.39 | 5.09 |
| guessing | 8.00 | 4.00 |

It helps, also against a reader who does the same subtraction. What is left
is smaller than the mismatch, so the die decides most bits. A reader loses
66% of what he held above guessing (Figure 5). Over the mismatch range the
entropy is 6.82 to 7.61 and the reader calls 4.87 to 5.51.

It does not get to 4. The last part is where along the ring each resistor
and capacitor sits, and a reader who simulates the full network has that
too. Five of the eight signs also flip, so a key enrolled before the
correction does not survive it.

Earlier drafts said compensation buys no secrecy. That came from the wrong
mismatch scale.

![Figure 5. What compensating the layout term does to Arm A's eight bits. On
the left, the across-die entropy of each bit before and after. On the right,
how often a reader with the public files calls the bit right, against 50% for
guessing. The reader applies the same correction.](../sim/spice/gono/compensated_bits.png)

The script is `sim/spice/gono/compensated_bits.py`.

### 7.3 If the oscillators are paired differently

Comparing 0 with 1 and 2 with 3 is just the loop order. Sixteen rings pair
up in 2,027,025 ways. If two rings have nearly the same load, mismatch
decides between them. The risk is that a close pair flips when supply or
temperature moves, so each pairing is also scored on how many bits are
expected to flip somewhere between -40 and 125 C and 1.62 and 1.98 V.

On the baseline, over all of them:

| pairing | called of 8 | entropy | expected to flip |
|---|---:|---:|---:|
| as built | 7.21 | 2.32 | 0.08 |
| sort by speed, pair neighbours | 5.38 | 6.73 | 0.16 |
| sort, slowest against fastest | 7.24 | 1.87 | 0.07 |
| sort, slow half against fast half | 8.00 | 0.00 | 0.00 |
| the best of all 2,027,025 | 5.27 | 6.72 | 0.14 |

The best pairing takes 60% of what a reader holds above guessing, and
pairing neighbours in speed order takes 57%. Both cost under a tenth of a
bit in stability. Over the mismatch range the best one is worth 1.80 to 1.97
bits.

The sort does not need a simulation. Ordering by extracted capacitance puts
1 of the 120 ring pairs the wrong way round and calls 5.46.

How much it helps depends on the layout. On the release build, sorting by
capacitance takes Arm A from 7.39 to 6.72 and Arm C from 7.23 to 5.27. On
the 32-oscillator build it goes from 15.34 of 16 to 9.93 by speed.

The flips come from lumped decks and the separations from the full RC
network. The release build has no supply and temperature logs of its own.
The script is `sim/spice/gono/pairing_policy.py`.

### 7.4 The build that is actually being made

The release build, from its own extraction, full RC network, 0.345% per
ring:

| Arm A pair | separation | standard deviations | entropy | called |
|---|---:|---:|---:|---:|
| 0/1 | +1.083% | 2.2 | 0.10 | 98.7% |
| 2/3 | +0.212% | 0.4 | 0.92 | 66.8% |
| 4/5 | +2.037% | 4.2 | 0.00 | 100.0% |
| 6/7 | -1.423% | 2.9 | 0.02 | 99.8% |
| 8/9 | -0.316% | 0.6 | 0.82 | 74.2% |
| 10/11 | -2.291% | 4.7 | 0.00 | 100.0% |
| 12/13 | -2.878% | 5.9 | 0.00 | 100.0% |
| 14/15 | -1.840% | 3.8 | 0.00 | 100.0% |

Arm by arm, with the mismatch range in brackets:

| arm | spread | entropy of 8 | called of 8 |
|---|---:|---:|---:|
| A | 5.88% | 1.86 (1.50 to 2.19) | 7.39 (7.28 to 7.56) |
| C | 2.19% | 3.00 (1.75 to 3.96) | 7.23 (6.92 to 7.61) |
| B | 0.0033% | 8.00 | 4.01 |

Arm A's cells did not move between the builds, so I expected the same bits.
Two changed. The baseline reads `01101000` and the release build `11100000`,
at all three corners and under both parasitic models. Only the wires are
different. One ring's load moved by 3.4 fF. So a prediction belongs to one
routed layout.

Arm C's rings carry 9.90 fF on average with a standard deviation of 0.55,
against 14.66 and 1.77 for Arm A. Hand placement takes out about two thirds
of the spread, but six of the eight gaps are still bigger than the mismatch
of a pair, so most bits stay predictable. Its bits are `11010110` at all
three corners.

## 8. Matched-macro arm

### 8.1 One macro, sixteen instances

The macro is one ring in a 60 x 40 um block with about 11.0 fF on the ring.
It runs at 566.05 MHz with the full RC network, 570.62 lumped at the same
timestep, and 569.5 in the first lumped deck at a coarser one, which is the
line in Figures 6 and 7.

The sixteen share one internal layout. I extracted each with the enable and
output route it has on the chip:

| routes | slow | typical | fast |
|---|---:|---:|---:|
| baseline | 0.0001% | 0.0025% | 0.0009% |
| release build | 0.0001% | 0.0033% | 0.0019% |

That is under one count. Most of it is the solver: sixteen copies of one
instance spread 4.3 ppm in the deck where the real ones spread 33, and run
one at a time with tighter settings the routes move a ring by under 0.04
ppm.

On silicon the sixteen will still differ by mismatch. Whether Arm B spreads
less than Arm A is what the chip measures.

![Figure 6. The earlier 32-oscillator array beside the matched-macro reference line at 569.5 MHz, both under the lumped-capacitance model. The macro's distributed-RC figure is 566.05 MHz; see Section 5.5.](../sim/spice/gono/armB_prediction.png)

![Figure 7. Arm A of the baseline build (5.53% peak to peak) beside the matched-macro reference line.](../sim/spice/gono/dualarm_gono.png)

### 8.2 Is anything left, and could anyone use it?

I ran Section 6's correctors on Arm B at three corners, 21 numbers. Four are
positive, the best 15.5%, all at one corner. Against 89.5% for Arm A that is
nothing.

| corner, baseline routes | entropy of 8 | called of 8 |
|---|---:|---:|
| typical | 8.00 | 4.00 |
| slow | 8.00 | 4.00 |
| fast | 8.00 | 4.00 |

On the release routes a reader gets 4.01 at typical.

One thing I got wrong before. Some instances read faster than a ring with no
route, and a route can only slow a ring, so I said the routes were not the
cause. The conclusion was right and the reason was not. With a tighter
solver the instances sit just under that ring, as they should
(`sim/spice/gono/armb_residual.py`).

## 9. Planned silicon test

The predictions are for the release build and are frozen in
`chip/PREDICTIONS.json`. Arm A should read `11100000` and Arm C `11010110`,
with the wide pairs right on nearly every die and the close ones often
wrong. On average that is 7.39 and 7.23 bits of 8 per die. Arm B's bits
should look like coin flips that repeat on one die and differ between dies.

The preregistered test scores only the pairs whose separation is over
0.6179% and that a second extractor, magic, calls the same way. That leaves
five Arm A pairs and three Arm C pairs. The 0.6179% line was frozen in
August as ten ring sigmas on the old scale. On the corrected one it is 1.8,
and a pair right on the line would come out the other way on about 10% of
dies. I left the frozen files as they are. The five Arm A pairs sit at 1.42%
or more in the main extraction.

The mismatch itself gets measured first, because it is the number
everything hangs on. If it is much bigger than 0.345%, the entropy goes back
toward 8 and the argument fails, close to what Wilde, Hiller and Pehl saw
[4].

Compensation and re-pairing can be tried on the same readings. They are not
part of the preregistered test.

A second test gives an attacker readings from other dies and none from the
target. Accuracy is judged against the per-bit baseline with whole chips
held out. One chip cannot support a claim about a population.

## 10. Limitations

- **No silicon.** Every number is a nominal simulation of one layout. The
  Monte Carlo is 40 runs of one ring.
- **The mismatch.** It is taken as Gaussian and independent between rings,
  and it could be anywhere from 0.24% to 0.44%.
- **Eight bits per arm.** Resampling the baseline's eight pairs gives 0.40
  to 4.61 bits of entropy and 6.33 to 7.92 called, wider than the mismatch
  range. Compensated it is 6.91 to 7.79 and 4.65 to 5.57.
- **One extractor for the main numbers.** magic flips two of Arm A's eight
  bits, 0/1 and 2/3.
- **Two builds.** Compensation, the stability side of re-pairing and the
  noise floor were measured on the baseline only.
- **Corners.** They pair device corners with nominal wires. Ageing, the
  package, supply ripple and the bench are not covered.
- **Raw bits only.** A real PUF adds error correction and an extractor.
- **Timestep.** The lumped decks run at 5 ps and the RC decks at 1 ps. The
  bits are read from the 1 ps set.

`sim/spice/gono/numerical_audit.py` repeats the fits with a different solver
and gets the same numbers. Counting the choice of the best corrector moves
89.5% to 89.2%, 7.39 bits to 7.26, and 5.09 called to 5.17.

## 11. Conclusion

For this chip the public files decide most of the response. A reader calls
7.39 of Arm A's 8 bits before the chip exists. Placing the rings by hand
shrinks the spread to about a third and only brings that to 7.23, because
the wires still differ. One macro used sixteen times brings it to 4.01,
which is guessing.

Where a macro is not an option, the extraction can be used for defence as
well. On the baseline, comparing rings of similar load or subtracting the
predicted term takes more than half of a reader's advantage, and neither
needs new hardware.

The predictions are frozen and the chips are due in mid 2027.

## References

[1] G. E. Suh and S. Devadas, "Physical Unclonable Functions for Device
Authentication and Secret Key Generation," *Proceedings of the 44th ACM/IEEE
Design Automation Conference (DAC)*, pp. 9-14, 2007.
https://doi.org/10.1145/1278480.1278484

[2] A. Maiti and P. Schaumont, "Improved Ring Oscillator PUF: An
FPGA-Friendly Secure Primitive," *Journal of Cryptology*, vol. 24,
pp. 375-397, 2011. https://doi.org/10.1007/s00145-010-9088-4

[3] A. Maiti, J. Casarona, L. McHale, and P. Schaumont, "A Large Scale
Characterization of RO-PUF," *IEEE International Symposium on
Hardware-Oriented Security and Trust (HOST)*, pp. 66-71, 2010.
https://schaumont.dyn.wpi.edu/schaum/pdf/papers/2010hostm.pdf

[4] F. Wilde, M. Hiller, and M. Pehl, "Statistic-Based Security Analysis of
Ring Oscillator PUFs," *2014 International Symposium on Integrated Circuits
(ISIC)*, pp. 148-151, 2014. https://doi.org/10.1109/ISICIR.2014.7029528

[5] A. S. Chauhan, V. Sahula, and A. S. Mandal, "Novel Randomized Placement for FPGA
Based Robust ROPUF with Improved Uniqueness," *Journal of Electronic Testing*,
vol. 35, no. 5, pp. 581-601, 2019. https://doi.org/10.1007/s10836-019-05829-5

[6] K. A. Asha, L. E. Hsu, A. Patyal, and H.-M. Chen, "Improving the Quality
of FPGA RO-PUF by Principal Component Analysis (PCA)," *ACM Journal on
Emerging Technologies in Computing Systems*, vol. 17, no. 3, article 34,
2021. https://doi.org/10.1145/3442444

[7] W.-C. Wang, Z. Li, J. Skudlarek, M. Larouche, M. Chen, and P. Gupta,
"UNBIAS PUF: A Physical Implementation Bias Agnostic Strong PUF,"
arXiv:1703.10725, 2017. https://arxiv.org/abs/1703.10725

[8] J. Miskelly, C. Gu, Q. Ma, Y. Cui, W. Liu, and M. O'Neill, "Modelling Attack
Analysis of Configurable Ring Oscillator (CRO) PUF Designs," *2018 IEEE 23rd
International Conference on Digital Signal Processing (DSP)*, pp. 1-5, 2018.
https://doi.org/10.1109/ICDSP.2018.8631638

[9] M. Shalan and T. Edwards, "Building OpenLANE: A 130nm OpenROAD-based
Tapeout-Proven Flow," *2020 IEEE/ACM International Conference on Computer
Aided Design (ICCAD)*, article 110, pp. 1-6, 2020.
https://doi.org/10.1145/3400302.3415735

[10] SkyWater Technology and Google, "SkyWater Open Source PDK (SKY130)."
https://github.com/google/skywater-pdk

[11] litneet64, "RO-based Physically Unclonable Function in sky130
(TinyTapeout tt07)." https://github.com/litneet64/tt07-RO-based-PUF

[12] S. Katzenbeisser, U. Kocabas, V. Rožić, A.-R. Sadeghi, I. Verbauwhede,
and C. Wachsmann, "PUFs: Myth, Fact or Busted? A Security Evaluation of
Physically Unclonable Functions (PUFs) Cast in Silicon," *Cryptographic
Hardware and Embedded Systems (CHES 2012)*, LNCS 7428, pp. 283-301, 2012.
https://doi.org/10.1007/978-3-642-33027-8_17

[13] T. C. Weigandt, B. Kim, and P. R. Gray, "Analysis of Timing Jitter in CMOS
Ring Oscillators," *Proceedings of the IEEE International Symposium on Circuits
and Systems (ISCAS)*, vol. 4, pp. 27-30, 1994.
https://doi.org/10.1109/ISCAS.1994.409188

[14] A. Hajimiri, S. Limotyrakis, and T. H. Lee, "Jitter and Phase Noise in Ring
Oscillators," *IEEE Journal of Solid-State Circuits*, vol. 34, no. 6,
pp. 790-804, 1999. https://doi.org/10.1109/4.766813

[15] C.-E. Yin and G. Qu, "Temperature-Aware Cooperative Ring Oscillator PUF,"
*2009 IEEE International Workshop on Hardware-Oriented Security and Trust
(HOST)*, pp. 36-42, 2009. https://doi.org/10.1109/HST.2009.5225055

[16] M. Shiozaki and T. Fujino, "Simple Electromagnetic Analysis Attacks based
on Geometric Leak on an ASIC Implementation of Ring-Oscillator PUF,"
*Proceedings of the 3rd ACM Workshop on Attacks and Solutions in Hardware
Security (ASHES)*, pp. 13-21, 2019. https://doi.org/10.1145/3338508.3359569
Extended version: *Journal of Cryptographic Engineering*, vol. 11, pp. 201-212,
2021. https://doi.org/10.1007/s13389-020-00240-9

[17] M. J. Aljafar, Z. U. Abideen, A. Peetermans, B. Gierlichs, and
S. Pagliarini, "SCALLER: Standard Cell Assembled and Local Layout Effect-Based
Ring Oscillators," *IEEE Embedded Systems Letters*, vol. 16, no. 4,
pp. 493-496, 2024. https://arxiv.org/abs/2406.01258

[18] R. Maes, *Physically Unclonable Functions: Constructions, Properties and
Applications*. Springer, 2013. https://doi.org/10.1007/978-3-642-41395-7

[19] L. Feiten, J. Oesterle, T. Martin, M. Sauer, and B. Becker, "Systemic Frequency
Biases in Ring Oscillator PUFs on FPGAs," *IEEE Transactions on Multi-Scale
Computing Systems*, vol. 2, no. 3, pp. 174-185, 2016.
https://ieeexplore.ieee.org/document/7539304

[20] C. Herder, M.-D. Yu, F. Koushanfar, and S. Devadas, "Physical Unclonable
Functions and Applications: A Tutorial," *Proceedings of the IEEE*, vol. 102,
no. 8, pp. 1126-1141, 2014. https://doi.org/10.1109/JPROC.2014.2320516

