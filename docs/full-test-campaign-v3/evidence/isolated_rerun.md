# Isolated rerun of the slowest and timed-out cases

For most of this campaign the same 4 vCPUs also ran fix work (scoring trials, a 60-plan sample three times and the
full backend suite), so the campaign's runtimes are inflated. To separate load from code, 23 cases were rerun alone
(1 worker, nothing else running, engine `a85bea7`, 2026-12-25): the 3 that newly timed out, the next case of
that family, and 19 picked at random (seed 1) from the 334 valid cases that ran more than 2x and 10 s slower than in v2.

| Case | v2 (s) | v3 campaign (s) | v3 alone (s) | Status alone |
|---|---:|---:|---:|---|
| `A1-DIM-P-48x30-N-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 8.8 | 19.4 | 10.3 | PASS |
| `A1-DIM-P-56x51-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 5.9 | 16.5 | 7.4 | PASS |
| `A1-DIM-P-71x29-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 8.8 | 24.3 | 10.0 | PASS |
| `A1-DIM-P-37x31-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.2 | 21.2 | 7.0 | PASS |
| `A1-DIM-P-43x44-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 5.8 | 16.4 | 6.7 | PASS |
| `A1-DIM-P-46x31-N-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 8.6 | 19.1 | 10.2 | PASS |
| `A1-DIM-P-42x30-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 9.2 | 19.2 | 10.3 | PARTIAL |
| `A1-DIM-P-53x38-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.0 | 16.4 | 7.2 | PASS |
| `A1-DIM-P-39x42-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 12.4 | 29.6 | 14.4 | PARTIAL |
| `A1-DIM-P-52x58-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.1 | 16.2 | 7.6 | PASS |
| `A1-DIM-P-46x33-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 10.4 | 22.6 | 12.4 | PARTIAL |
| `A1-DIM-P-62x30-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 7.9 | 23.8 | 9.5 | PASS |
| `A1-DIM-P-75x30-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 7.0 | 20.0 | 8.2 | PARTIAL |
| `A1-DIM-P-73x46-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 5.8 | 15.8 | 6.9 | PARTIAL |
| `A1-DIM-P-43x30-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 8.4 | 18.8 | 9.4 | PARTIAL |
| `A1-DIM-P-46x41-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.1 | 16.9 | 7.0 | PARTIAL |
| `A1-DIM-P-27x50-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.7 | 17.5 | 7.7 | PARTIAL |
| `A1-DIM-P-54x49-E-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | 6.2 | 16.8 | 6.9 | PASS |
| `B-LP-P-40x60-N-FPF-G+4-L0-PK00-B0-SB-UNK-VB-2BHK_1BHK_3BHK_2BHK_1BHK` | 42.8 | 157.7 | 43.2 | PARTIAL |
| `B-PW-P-80x30-E-STL-G+2-L0-PK10-B0-SB-TYP-VB-STILT-EMPTY_3BHK_U-LOUNGE2-r28` | 225.8 | 307.5 | 250.7 | EXPECTED_INFEASIBLE |
| `A2-DIMX-P-76x26-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | 300.4 | 300.5 | 300.7 | PARTIAL |
| `A2-DIMX-P-73x45-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | 42.5 | 114.4 | 42.6 | PARTIAL |
| `A2-DIMX-P-75x27-S-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | 277.4 | 308.3 | 291.3 | PARTIAL |

**Result:** alone, the 18 sampled single-storey cases ran 1.17x their v2 time on average (not 2-3x as in the campaign), so most of
the slowdown in the comparison is load. A real slowdown of roughly 10-20% remains (the stored-room trim step and the
search changes since v2). The 3 new timeouts give their v2 outcome alone (two valid plans, one correctly reported as
not fitting), but two of them still take 290-300 s, at the edge of the 300 s job limit: they belong with F-021.
