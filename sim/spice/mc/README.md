# Mismatch of one ring

One Arm B ring with the macro's own parasitics, the PDK's mismatch switch on
and process variation off, 40 runs. Every transistor gets its own draw, so
the spread from run to run is the random mismatch of a ring.

**0.345%**, 95% interval 0.283% to 0.443%.

    cd sim/spice/mc
    python3 ../run_ngspice.py mc_matched.spice --log mc_out.txt    # 2 to 4 minutes
    python3 analyze_mc.py mc_out.txt

`PDK_ROOT` has to point at the folder with sky130A. The seed doesn't pin the
PDK's draws, so a new run gives a slightly different number. Two reruns in
November gave 0.365% and 0.438%, and a different method in `sim/uneven/`
gave 0.237% from thresholds alone.

Until December this folder divided 0.345% by the square root of 31 and
reported 0.062%. That was wrong, `sim/uneven/pdk_switch.py` shows why.

It is one ring at one corner. Ageing, noise and mismatch that follows
position on the die are not in it.
