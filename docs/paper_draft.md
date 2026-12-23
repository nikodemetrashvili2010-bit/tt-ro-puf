# How Much of an RO-PUF Response Is Decided Before Fabrication? A Pre-Silicon Study of an Open-Source SKY130 Design

**Nikoloz Demetrashvili** · Student researcher · Georgia

Draft, 23 December 2026

---

## Abstract

A ring-oscillator PUF takes its secret from manufacturing variation. An
automated ASIC flow also gives every oscillator different wires. That
difference is the same on every die, and on an open shuttle the files that
describe it are public. This paper asks how many response bits those files
already decide. The chip has 48 oscillators in three arms of sixteen, eight
bits an arm. With 0.345% random mismatch per ring, a reader of the public
files calls 7.39 of the 8 bits of Arm A, which the flow placed and routed.
Guessing calls 4. Placing the rings by hand from one template (Arm C) cuts the
frequency spread from 5.88% to 2.19%, but a reader still calls 7.23. Sixteen
copies of one hardened macro (Arm B) bring it to 4.01. On an earlier build,
pairing rings of similar speed takes a reader from 7.21 to 5.38, and
subtracting the predicted layout term takes it to 5.09. All of this is
simulation of one design. The chips are due in mid 2027.

## 1. Introduction

An RO-PUF compares the frequencies of identical ring oscillators and turns
each comparison into a bit [1]. It is secure only if the differences come from
manufacturing.

Place and route adds another difference. Each oscillator gets its own wires,
so each one has a different load. Every die from the same mask repeats that
pattern, and the extraction file lists it net by net. In a closed flow the
file stays inside the company. On a TinyTapeout shuttle the GDS, netlist and
SPEF are public.

That a flow adds a systematic term is known [2]. The question here is how much
of the response follows from the files alone, without a chip and without any
challenge-response pairs. The paper gives:

- how predictable each bit of one open-flow RO-PUF is, frozen before any chip
  exists
- three layouts of the same oscillator on one die, so placement and routing
  can be told apart
- two corrections that need no new hardware, scored against a reader who has
  the same files

Two builds appear. The *release build* is the three-arm chip on TTSKY26d. The
*baseline* is an earlier two-arm build that most side experiments were run on.

## 2. Related work

Suh and Devadas introduced the RO-PUF [1]. The properties a PUF should have
are covered in [18, 20]. Maiti and Schaumont compensated for systematic
effects [2], and FPGA studies mapped them [3, 5]. Others reduce the bias with
statistics, configurable structures or placement [5-8]. Katzenbeisser et al.
measured several PUF types on 96 ASICs [12].

The closest work is by Feiten et al., who measured 38 identical FPGAs and
traced the frequency biases to routing, location and activity [19]. They
needed many parts to see it. Bias does not always help an attacker: Wilde,
Hiller and Pehl compared neighbouring oscillators and their predictor could
not beat the baseline [4].

Known attacks need a device. Modelling attacks fit challenge-response pairs
[8], and Shiozaki and Fujino recovered 94.2% of an ASIC RO-PUF's response from
one electromagnetic trace [16]. Aljafar et al. use layout effects to tune ring
frequency on purpose [17].

OpenLane/OpenROAD [9] and the SKY130 PDK [10] make every design file readable,
and an RO-PUF has been built on TinyTapeout before [11]. I did not find work
that counts the response bits the public extraction decides.

## 3. Design

The design is `tt_um_nikodemetrashvili20_ro_puf`, a TinyTapeout 2x2 tile. Each
oscillator is a 31-stage ring of SKY130 standard cells: an enable NAND, 30
inverters, and an output buffer tapped near the middle. A shared core turns on
one ring at a time, counts its edges over a window of 256, 512, 2048 or 16384
clock cycles and gives the count out (Figure 1). The bits are made from the
counts outside the chip.

| arm | placement | routing |
|---|---|---|
| A | by the flow | by the flow |
| B | one hardened macro, sixteen copies | the same in every copy |
| C | by hand, one template, sixteen copies | by the flow |

![Figure 1. The release build. One core selects one of 48 oscillators and counts its edges over a fixed window.](figures/chip_block_3arm.png)

The baseline has Arms A and B only. Their cells and macros sit at the same
coordinates in both builds and only the wires were redone. Both builds pass
Magic and KLayout DRC, XOR, LVS, antenna, route and power grid checks with
zero violations.

The window stops a ring through its own NAND, so the last pulse can be any
width. I drove a real `dfrtp` flip-flop from the extracted ring and dropped
the enable at 38 phases across a period. It settled to a rail every time, and
the count moved by one at most in about twenty thousand.

Arm B's macros have longer output wires than Arm A's rings, 14.46 fF on
average against 0.84. They are outside the loop and do not change its
frequency.

## 4. Method

The flow gives a netlist, a DEF and a nominal SPEF. A script checks that every
ring kept its NAND, 30 inverters and tap buffer. Each ring is then rebuilt
from the SKY130 transistor models with its extracted wires, and ngspice
measures the frequency over 20 periods at 1.8 V, 27 C, typical. The *lumped*
model puts each net's total capacitance to ground. The *full RC* model uses
the extraction's resistors and the coupling inside a ring.

Spreads are peak to peak over the sixteen rings, as a share of the arm mean.
Standard deviations are population values. Corrections are scored by
leave-one-out cross validation.

A pair's frequency difference is a fixed layout part plus Gaussian mismatch,
which is new on every die. The bit is the sign of the sum. "Called" is the
number of bits a reader gets right on average by picking the more likely sign
of each. Entropy is what is left in the bits across dies.

## 5. The layout term

### 5.1 Earlier 32-oscillator layout

The first layout had 32 automatically placed oscillators. Without wires all of
them read 633.640 MHz. With extracted capacitance they run from 539 to 589
MHz, an 8.8% spread. Ring capacitance goes from 7.4 to 17.8 fF and frequency
follows it at -4.93 MHz/fF, *r* = -0.997 (Figure 2a). Position explains little,
|*r*| < 0.27 (Figure 2b). So this is a load per ring and not a gradient across
the die.

![Figure 2. The 32-oscillator layout: (a) frequency against extracted ring capacitance, with the control that has no wires, and (b) frequency by position.](../sim/spice/gono/ro_gono.png)

### 5.2 Baseline build

Arm A of the baseline averages 554.7 MHz with a 5.53% spread, a slope of -4.94
MHz/fF and *r* = -0.9997. A line fitted only on the 32-oscillator layout
predicts it to about 0.1%. The loads change with every layout, the rule from
load to frequency does not.

### 5.3 Nine builds

One build could be an unlucky draw, so I moved the target placement density
from 56% to 64% in 1% steps. The spread ranges from 4.19% to 6.99% with a
median of 5.75% (Figure 3). Density itself explains little (*r* = 0.32).
Running the sweep again gave the same nine numbers.

![Figure 3. Arm A's spread in nine builds that differ only in target placement density. The dashed line is the median, the highlighted point is the baseline.](../dualarm/placement_sweep/placement_sweep.png)

### 5.4 Process, voltage and temperature

The layout term stays a fixed percentage of whatever speed the corner sets:

| corner, baseline | Arm A, MHz | spread |
|---|---|---:|
| slow, 100 C, 1.60 V | 276.2 to 291.7 | 5.46% |
| typical, 27 C, 1.80 V | 540.0 to 570.7 | 5.53% |
| fast, -40 C, 1.95 V | 840.3 to 888.3 | 5.56% |

### 5.5 Full RC network

With the full RC network every Arm A ring gets slower by 0.66% to 1.34%, and
the spread goes from 5.55% to 5.84%. The order barely changes (rank correlation
0.994) and no pair reverses. The macro goes from 570.62 to 566.05 MHz. Coupling
to nets outside the ring is still grounded.

### 5.6 Mismatch

Every bit count below depends on the size of the random part. With the PDK's
mismatch switch on and process variation off, 40 runs of the macro give a
frequency standard deviation of 0.345% (95% interval 0.283% to 0.443%). Two
more runs of the same deck gave 0.365% and 0.438%. A second method, a threshold
offset on each of the 68 transistors of one ring, gives 0.237% over 40 dies. I
use 0.345% per ring and give results for 0.237% to 0.438% as well.

**Correction.** Drafts before 19 December used 0.062%. I had divided 0.345% by
the square root of 31, because I thought ngspice gives all transistors of one
kind the same draw in a run. It gives each its own. The old number was 5.6
times too small, made the layout look more decisive than it is, and led to
wrong conclusions on compensation and re-pairing.

### 5.7 What a single reading can resolve

On the baseline a ring moves 105.9% per volt, but the two rings of a pair share
one supply. After the common shift they differ by 0.034% at most, a tenth of
the mismatch. From -40 to 125 C the arm mean moves 0.97%, a drift other designs
have to compensate for [15]. All eight nominal Arm A bits keep their sign over
eleven supply and temperature points. Estimated thermal jitter [13, 14]
averages to 0.00036% over a window and counting adds 0.0013% rms, which is 265
times under the mismatch.

## 6. Can the layout term be predicted?

### 6.1 Fitting on the victim

The usual correction fits a smooth surface in x and y and subtracts it [2].
Here that makes things worse. Baseline, full RC, standard deviation 1.739%
before correction:

| read from | residual | removed |
|---|---:|---:|
| position, quadratic | 2.086% | -20.0% |
| position, linear | 1.970% | -13.3% |
| ring resistance | 1.238% | 28.8% |
| sum of R times C | 0.516% | 70.3% |
| ring capacitance | 0.190% | 89.1% |
| capacitance and resistance | 0.183% | 89.5% |

A ring's load comes from its own wires and not from where it sits. Two numbers
per ring from the SPEF remove nine tenths of the term, and what is left is
about half the mismatch.

### 6.2 Fitting on another build

Leave-one-out still gives the attacker fifteen of the sixteen frequencies. So I
fitted on the 32-oscillator layout and never refitted.

| model | fitted on | residual | removed |
|---|---|---:|---:|
| capacitance | earlier build | 0.2046% | 88.2% |
| capacitance and resistance | earlier build | 0.2356% | 86.4% |
| capacitance and resistance | baseline, leave-one-out | 0.1828% | 89.5% |

It costs 1.3 points and no bits. If the capacitances are shuffled between the
rings, the model is 34.8% worse than nothing and gets three of eight signs. So
an attacker needs the target's own extraction, but does not need to simulate
it. Both builds share the ring and the PDK, so this shows transfer between
layouts and not between designs.

## 7. How many response bits the files decide

### 7.1 The baseline

Ring 0 is compared with 1, 2 with 3 and so on. The random part of a pair is
0.488%. Four of the eight pairs sit 3.8 to 7.5 standard deviations apart and
are fixed on every die. The other four hold 0.97, 0.87, 0.40 and 0.07 bits.

In total Arm A keeps 2.32 bits of 8 and a reader calls 7.21, or 7.08 to 7.40
over the mismatch range (Figure 4). Sorting the rings by extracted capacitance,
with no simulation, gives the same eight signs.

![Figure 4. Arm A's eight bits on the baseline. Left, each pair's layout separation in standard deviations of the mismatch; in the shaded strip the die can still decide the sign. Right, the entropy left in each bit.](../sim/spice/gono/predictable_bits.png)

### 7.2 Subtracting the layout term

The predicted part of each ring can be taken off its count in software. The
reader here does the same subtraction.

| baseline Arm A | entropy of 8 | called of 8 |
|---|---:|---:|
| as built | 2.32 | 7.21 |
| compensated | 7.39 | 5.09 |
| guessing | 8.00 | 4.00 |

That takes away 66% of the reader's advantage over guessing (Figure 5). Over
the mismatch range the reader calls 4.87 to 5.51. It does not reach 4, because
where each resistor and capacitor sits along the ring still matters, and a full
simulation has that too. Five of the eight signs flip, so a key enrolled before
the correction does not survive it.

![Figure 5. Arm A's eight baseline bits before and after compensation. Left, the entropy of each bit. Right, how often a reader who applies the same correction calls it.](../sim/spice/gono/compensated_bits.png)

### 7.3 Pairing the rings differently

If two rings have nearly the same load, mismatch decides between them. The risk
is that a close pair flips when supply or temperature moves. This scores all
2,027,025 ways to pair sixteen rings on the baseline, with the flips expected
from -40 to 125 C and 1.62 to 1.98 V:

| pairing | called of 8 | entropy | expected to flip |
|---|---:|---:|---:|
| as built | 7.21 | 2.32 | 0.08 |
| sort by speed, pair neighbours | 5.38 | 6.73 | 0.16 |
| sort, slow half against fast half | 8.00 | 0.00 | 0.00 |
| the best of all | 5.27 | 6.72 | 0.14 |

Pairing neighbours in speed order takes away 57% of that advantage and costs
under a tenth of a bit in stability. Sorting by extracted capacitance instead
calls 5.46, with no simulation. How much it helps depends on the layout: on the
release build the same sort takes Arm A from 7.39 to only 6.72, and Arm C from
7.23 to 5.27.

### 7.4 The release build

This is the chip. Full RC, 0.345% per ring, the mismatch range in brackets:

| arm | spread | entropy of 8 | called of 8 |
|---|---:|---:|---:|
| A | 5.88% | 1.86 (1.50 to 2.19) | 7.39 (7.28 to 7.56) |
| C | 2.19% | 3.00 (1.75 to 3.96) | 7.23 (6.92 to 7.61) |
| B | 0.0033% | 8.00 | 4.01 |

![Figure 6. How often a reader with the public files calls each bit of the release build.](../sim/spice/gono/release_bits.png)

Arm A pair by pair:

| pair | separation | standard deviations | called |
|---|---:|---:|---:|
| 0/1 | +1.083% | 2.2 | 98.7% |
| 2/3 | +0.212% | 0.4 | 66.8% |
| 4/5 | +2.037% | 4.2 | 100.0% |
| 6/7 | -1.423% | 2.9 | 99.8% |
| 8/9 | -0.316% | 0.6 | 74.2% |
| 10/11 | -2.291% | 4.7 | 100.0% |
| 12/13 | -2.878% | 5.9 | 100.0% |
| 14/15 | -1.840% | 3.8 | 100.0% |

Arm A's cells did not move between the builds, but two bits changed. The
baseline reads `01101000` and the release build `11100000`, at all three
corners. Only the wires differ. So a prediction belongs to one routed layout.

Arm C's rings carry 9.90 fF with a standard deviation of 0.55, against 14.66
and 1.77 for Arm A. That is about a third of the spread, but six of the eight
gaps are still bigger than the mismatch of a pair, so most bits stay
predictable. Its bits are `11010110` at all three corners.

## 8. Matched-macro arm

### 8.1 One macro, sixteen instances

The macro is one ring in a 60 x 40 um block with about 11.0 fF on the ring. I
extracted each instance with the enable and output route it has on the chip:

| routes | slow | typical | fast |
|---|---:|---:|---:|
| baseline | 0.0001% | 0.0025% | 0.0009% |
| release build | 0.0001% | 0.0033% | 0.0019% |

That is under one count, and most of it is the solver. Run one at a time with
tighter settings, the routes move a ring by under 0.04 ppm. On silicon the
sixteen will still differ by mismatch.

### 8.2 Is anything left to read?

Section 6's correctors were run on Arm B at three corners, 21 numbers. Four are
positive and the best is 15.5%, all at one corner, against 89.5% for Arm A. A
reader calls 4.00 of 8 on the baseline routes at every corner and 4.01 on the
release routes at typical.

## 9. Planned silicon test

The predictions are frozen in `chip/PREDICTIONS.json`. Arm A should read
`11100000` and Arm C `11010110`, with the wide pairs right on nearly every die
and the close ones often wrong. Arm B's bits should look like coin flips that
repeat on one die and differ between dies.

There are two primary tests, both on the first die read at 1.80 V and 25 C. One
is Arm C's standard deviation over Arm A's, 0.36 in the extraction. The other
is Arm A's bits. Holm's correction covers the two, so five right out of five,
1 in 32 by chance, passes only if the spread test passes first.

A pair is scored if it is more than 0.6179% apart and a second extractor,
magic, calls it the same way. That leaves five pairs in Arm A and three in Arm
C. The line was frozen in August on the old mismatch and stays where it was,
although it is now 1.8 ring sigmas and not ten. A pair right on it would come
out the other way on about 10% of dies. The five Arm A pairs sit at 1.42% or
more in the main extraction.

The mismatch is measured first. If it is much bigger than 0.345%, the entropy
goes back toward 8 and the argument fails, close to what Wilde, Hiller and Pehl
saw [4].

Predictions for two RO-PUFs on the earlier TT07 shuttle, one of them [11], are
frozen in `extraction/` as well.

## 10. Limitations

- **No silicon.** Every number is a nominal simulation of one design.
- **Mismatch.** Taken as Gaussian and independent between rings, somewhere from
  0.24% to 0.44%.
- **Eight bits per arm.** Resampling the baseline's eight pairs gives 6.33 to
  7.92 called, wider than the mismatch range. Compensated it is 4.65 to 5.57.
- **Extraction.** The main numbers come from one extractor. magic flips two of
  Arm A's eight bits, 0/1 and 2/3.
- **Two builds.** Compensation, the flip counts and the noise floor were done
  on the baseline only.
- **Not covered.** Ageing, the package, supply ripple, wire corners, error
  correction and key extraction.

A second solver repeats the fits and gets the same numbers. Counting the choice
of the best corrector moves 89.5% to 89.2%, 7.39 bits to 7.26 and 5.09 called
to 5.17.

## 11. Conclusion

The public files decide most of this chip's response before it exists. A reader
calls 7.39 of Arm A's 8 bits. Hand placement brings that only to 7.23, because
the wires still differ. One macro used sixteen times brings it to 4.01, about
the same as guessing. Where a macro is not an option, the same extraction can
be used for defence: on the baseline, pairing similar rings or subtracting the
predicted term takes away more than half of a reader's advantage.

Code, data and the frozen predictions are at
https://github.com/nikodemetrashvili2010-bit/tt-ro-puf.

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

