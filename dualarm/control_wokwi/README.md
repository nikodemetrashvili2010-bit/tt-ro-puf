# A control for the warning counts

`sim/spice/gono/triage_warnings.py` recounts the flow's warnings from the
layout. This is a different design, one tile and 32 rings with no macro, to
check that the rules aren't fitted to one build. It has 10 unconnected pins
where run 83 has 5, and no max-fanout violation where run 83 has one.

    python3 sim/spice/gono/triage_warnings.py --build dualarm/control_wokwi

Don't update these four files, then they stop being a control.
