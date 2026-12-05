# Terminal berth correction — approved December 3

The user approved this correction on December 3. It is now recorded in
`expanded_physical_assumptions.json`. Physical execution and fleet/storage
validation remain required; the diagnostic files below predate activation.

The current expanded inputs map each northbound and southbound GTFS stop to
one physical track. At several terminals, that forces an arriving train to
move to the opposite platform before its next passenger trip. The saved path
then requires three reversals. For example, the current 242 St path takes
456 seconds under the approved motion assumptions, including three separate
120-second preparations.

Approved rule: a reused train may start its next trip from the berth where it
arrived, reverse once where needed, and follow an explicit crossover path to
the prescribed outbound track. This is an approved research berth assignment,
not a change to the published stops or departure times. It is fixed before
the run; RL cannot choose a track. Keep the approved 120-second terminal
preparation, 10 mph switch limit, train sizes and protection margin.

The candidate builder requires the same station (a passenger connection alone
does not qualify), room for the whole train, continuous source geometry, and
the identical ordered path outside the terminal area. It produced 181
pattern-specific candidates; two additional geometric candidates were rejected
because they changed the outside-terminal path. The accepted candidates are
active in `runs/expanded_fleet_20261203/approved_terminal_departures/`.
The frozen L baseline is unchanged.

GTFS directional stop identifiers and the already approved passenger walking
estimates would remain fixed. Those estimates do not describe the exact berth
used by a particular train. This limitation should remain explicit in the
passenger assumptions and walking-time comparisons.

An earlier diagnostic exhausted parking positions because vehicle assignment
favored distant trains over available trains at the same terminal. Correcting
that assignment rule allows the 28-day timetable to be assigned to 493
connecting-service trains. That is a planning result; actual storage access,
shared-track conflicts and delays still require physical execution. No full
expanded baseline or experimental result is claimed.

Evidence: `runs/expanded_fleet_20261203/approved_terminal_departures/` and
`runs/expanded_fleet_20261203/assignment_final_timing_28day/`. The timing index
is being refreshed to include the minimum final-station stop before all empty
departures; the physical check must use the matching rebuilt fleet and storage.

Approval covers this physical berth mapping correction. It does not change the
timetable, enlarge the study, or relax protection.
