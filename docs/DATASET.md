# Datasets

The datasets are not part of this repository. `python scripts/download_data.py` fetches them and checks size and SHA-256 against [`data_manifest.json`](../configs/data_manifest.json).

| | LG 18650HG2 | Oxford Battery Degradation Dataset 1 |
|---|---|---|
| Source | [doi:10.17632/b5mj79w5w9.2](https://doi.org/10.17632/b5mj79w5w9.2), Mendeley Data V2, 2020 | [uuid:03ba4b01-cfed-46d3-9b1a-7d4a7bdf6fac](https://ora.ox.ac.uk/objects/uuid:03ba4b01-cfed-46d3-9b1a-7d4a7bdf6fac), University of Oxford |
| Authors | M. Naguib (listed creator); tests by P. Kollmeyer, McMaster University | C. Birkl, D. Howey |
| Licence | CC BY 4.0 | ODbL 1.0 |
| Size | 201 MB | 266 MB |
| Cells | **one** new 3 Ah cylindrical cell | 8 pouch cells of 740 mAh (Kokam SLPB533459H4) |
| Temperature | chamber at -20, -10, 0, 10, 25 and 40 °C | 40 °C |
| Tests | C/20 cycle, pulse test (HPPC), drive cycles | every 100 cycles: 1C cycle and slow cycle (about C/18) |
| Current | recorded, tester with 75 A range, accuracy 0.1 % of full scale | not recorded; calculated from the recorded charge |
| Temperature sensor | on the cell, ±1 °C | on the cell |

A third dataset was added for the second protocol:

| | Panasonic 18650PF |
|---|---|
| Source | [doi:10.17632/wykht8y7tg.1](https://doi.org/10.17632/wykht8y7tg.1), Mendeley Data V1, 2018 |
| Author | P. Kollmeyer, tests at the University of Wisconsin-Madison |
| Licence | CC BY 4.0 |
| Cell | **one** 2.9 Ah cylindrical cell, which aged during the tests |
| Tests used | C/20 cycle at 25 °C, pulse tests, nine driving profiles at each of -20, -10, 0, 10 and 25 °C |
| SOC reference | counted charge and one capacity per temperature series, see [PROTOCOL_V2.md](PROTOCOL_V2.md) |
| Gaps | the log of the pulse tests misses the first minute of each discharge and five minutes after it. Current there comes from the charge counter, voltage is marked as missing and never filled in |

A fourth one for the third protocol:

| | Samsung INR21700 30T |
|---|---|
| Source | [doi:10.17632/9xyvy2njj3.2](https://doi.org/10.17632/9xyvy2njj3.2), Mendeley Data V2 |
| Author | P. Kollmeyer, tests at McMaster University |
| Licence | CC BY 4.0 |
| Cell | **one** new 3 Ah cell made for high power |
| Tests used | C/20 cycle at 25 °C, pulse tests, driving profiles at -20, -10, 0, 10, 25 and 40 °C |
| Gaps | pulse tests as for the Panasonic cell. Three logs at 40 °C are damaged: a log counts up to its first defect, and one cycle is left out ([PROTOCOL_V3.md](PROTOCOL_V3.md)) |

A fifth one for the fourth protocol:

| | Turnigy Graphene 5000mAh 65C |
|---|---|
| Source | [doi:10.17632/4fx8cjprxm.1](https://doi.org/10.17632/4fx8cjprxm.1), Mendeley Data V1 |
| Authors | P. Kollmeyer and M. Skells, tests at McMaster University |
| Licence | CC BY 4.0 |
| Cell | **one** 5 Ah pouch cell for models and drones |
| Tests used | slow cycle at 25 °C, pulse tests, driving profiles at -10, 0, 10, 25 and 40 °C |
| Gaps | four drive logs are left out: three damaged ones at 25 °C, and one at -10 °C that ends after 8 minutes ([PROTOCOL_V4.md](PROTOCOL_V4.md)) |

## Attribution

*LG 18650HG2 Li-ion Battery Data*, Mendeley Data, V2, 2020, CC BY 4.0. Changes here: resampled to 1 s (0.5 s for pulses), sign of the current reversed, incomplete rows dropped.
`tests/fixtures/` holds a shortened extract under the same licence.

Phillip Kollmeyer, *Panasonic 18650PF Li-ion Battery Data*, Mendeley Data, V1, 2018, CC BY 4.0. Changes here: resampled to 1 s, sign of the current reversed. `results/panasonic_*.json` hold values calculated from it.

Phillip Kollmeyer, *Samsung INR21700 30T 3Ah Li-ion Battery Data*, Mendeley Data, V2, CC BY 4.0. Changes here: resampled to 1 s, sign of the current reversed. `results/samsung_*.json` hold values calculated from it.

Phillip Kollmeyer and Michael Skells, *Turnigy Graphene 5000mAh 65C Li-ion Battery Data*, Mendeley Data, V1, CC BY 4.0. Changes here: resampled to 1 s, sign of the current reversed. `results/turnigy_*.json` hold values calculated from it.

Christoph Birkl, *Oxford Battery Degradation Dataset 1*, University of Oxford, 2017, ODbL 1.0. See also C. Birkl, *Diagnosis and Prognosis of Degradation in Lithium-Ion Batteries*, PhD thesis, University of Oxford, 2017.
The raw file is not redistributed. The result files `results/oxford_*.json` hold capacities taken from it and stay under the ODbL.

## The SOC reference is calculated, not measured

No instrument measures SOC. All references count charge:

- **Start.** 100 % after a full charge. For the LG cell, the charge ends at 4.2 V and 50 mA at 22 °C or more. Then the chamber goes to the test temperature.
- **Scale.** LG: 2.778 Ah, the C/20 discharge at 25 °C, **for every temperature**. A cold cell reaches its voltage limit with charge left, so its SOC does not end at 0 %. Oxford: the slow discharge of the same check-up.
- **Sign.** Discharge is positive here. The source files use the opposite sign.
- **Integration.** The tester's own charge counter is used. The current of each step is the charge difference divided by the step, so no charge is lost by resampling.

### How wrong can the reference be?

| Source | Effect |
|---|---|
| Current offset of the tester | the data sheet allows 75 mA, which would be useless. The C/20 cycle returns 2.970 Ah after taking 2.778 Ah over 40 h. If all of that were an offset, it would be about 5 mA. **5 mA over the longest held-out cycle (2.8 h) is 0.5 percentage points** |
| Capacity | C/20 gives 2.778 Ah, the pulse test 2.774 Ah. The 1C capacity fell from 2.726 to 2.693 Ah within two days of tests, about 1 % |
| Full charge | the charge after a drive cycle differs from the discharged charge by 1 to 1.7 % |

**Differences below about 1 percentage point are within the uncertainty of the reference** and must not be read as an advantage of one estimator.

## Data that was left out

See [PROTOCOL.md](PROTOCOL.md): files with gaps, a file with rest only, and tests that stopped early. Missing samples are never filled in. The readers raise an error for a gap above 90 s.

## What the data cannot show

There is no drive cycle on an *aged* cell here: the LG cell is new, and the Oxford check-ups hold constant current only. The driving profile that aged the Oxford cells is not recorded in the file.
