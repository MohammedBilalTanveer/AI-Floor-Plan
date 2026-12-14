# Reproduced issues

All observations in this section refer to the initial main revision. The fixtures use synthetic inputs.

| ID | Evidence | Consequence |
| --- | --- | --- |
| V1 | On a 9000 mm square, call door_spot on the north side with free span [5450,6520] and door width 1000. It returns x=5950 in N. The centre can legally reach x=6020 in NE. The 100 mm sampling loop skips the last 70 mm. | A reachable critical anchor can be reported as a compromise. |
| V2 | LayoutGenerator._attempt calls diverse on floor scores before select_final. The key contains each room type and centre zone. It omits master identity, target overlap, entrance point and actual frame. | Distinct placements can be removed before anchor-first ranking. The 8-case diagnostic in retention-before.json did not lose the best measured placement in those 8 runs. |
| AI1 | Reproductions.json records a one-floor job accepting a living-room recommendation for level 6. validate_strategy checks the union of room types. | The guidance can be applied to a different floor than the one the provider named. |
| AI2 | compare computes a single frame, aggregates every room of a type and takes the maximum target share. | One room meeting a preference can label several rooms followed. Per-dwelling results cannot be distinguished. |
| T1 | BuildingRequirements accepts a single shared floor schedule. _run_twin rebuilds the same solved rooms twice. | Unequal twins require a new additive input contract. Mirroring and repeating are supported legacy behavior. |
| T2 | _run_twin and ApartmentPlanner copy a subset of RoomGeometry fields into RoomInstance when rebuilding. The open_kitchen flag is omitted. | A kitchen counter represented by a hall can disappear from the combined plan and the kitchen anchor report. |
| F1 | With ground, first, second and a second ground entry, validate_requirements uses the last ground program and returns ok. See reproductions.json. | Required rooms can silently change. |
| F2 | An explicit chain copying 0 to 1 and 1 to 2 returns needs_clarification because the second copy reads the unexpanded input. | An explicitly repeated flat is treated as missing. |
| F3 | In a builder-floor request with ground use=parking, _make_flats changes the parking floor to flat and appends a flat lobby. See reproductions.json. | The normalized floor use disagrees with the submitted one. |

The ordinary ground/first/second 2/1/3-bedroom schedule already normalizes to exactly those bedroom counts in distinct units. Failure to find a stack within a short search budget is a separate generation outcome.
