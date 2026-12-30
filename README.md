# open-cdu-specs

Open, vendor-neutral 30-field JSON Schema and deterministic thermodynamic normalization toolkit for data center Coolant Distribution Units (CDUs), maintained as an open engineering reference by [CDUCompare](https://cducompare.com/).

## Why Matched-ATD Normalization Matters

Manufacturers publish liquid-to-liquid (L2L) CDU capacities across widely varying Approach Temperature Differences ($\text{ATD} = T_{\text{TCS,supply}} - T_{\text{FWS,supply}}$), ranging from `3.0 °C` (OCP Project Deschutes) to `8.0 °C` or `12.8 °C`. Meanwhile, indoor liquid-to-air (L2A) CDUs reference room dry-bulb air (`10–24 °C` Air ATD), and refrigerant CDUs (L2R / Two-Phase) follow separate thermodynamic boundaries.

Comparing headline kW ratings without isolating heat-rejection media and normalizing ATD leads to undersized secondary pumps or overloaded white-space CRAC units in `40–150+ kW` AI rack deployments.

## Normalization Rules Implemented

1. **Immutable Vendor-Stated Ratings**: Headline manufacturer kW figures are never overwritten.
2. **Strict Medium Isolation**: L2A air-rejected units, L2R/Two-Phase refrigerant units, and L2L units with unpublished ATD (`atd_c: null`) are physically excluded from same-basis FWS water rankings.
3. **Multi-Point Vendor Curve Priority**: Exact ATD matches return the native datasheet rating; intermediate targets use piecewise linear interpolation between published vendor operating points.
4. **Hydraulic Ceiling Clamping**: Upward scaling above a unit's highest published ATD is capped at $Q_{\text{cap}} = (V_{\max,\text{LPM}} \times C_{\text{vol}} \times \Delta T_{\text{TCS}}) / 60$. When secondary flow or rated $\Delta T_{\text{TCS}}$ is unpublished, upward extrapolation is forbidden and capacity clamps at the highest vendor-stated rating.

## Repository Contents

- `schema/cdu-model.schema.json` — Standardized 30-key JSON Schema (Draft 2020-12) covering topology, ATD test conditions, hydraulic flow/head, wetted materials, and source datasheet provenance.
- `python/atd_lpm_normalizer.py` — Zero-dependency Python 3 library and CLI for same-basis ATD normalization, secondary volumetric flow (LPM / US GPM), and WMO/Sonntag Magnus dew-point condensation checks (`+2.0 °C` safety margin).
- `examples/sample-cdus.json` — Five real public CDU reference records illustrating native L2L matching, multi-point ATD interpolation, L2A isolation, and `ATD unspecified` handling.
- `tests/test_normalizer.py` — Deterministic unit test suite (`python3 -m unittest discover -s tests`).

## Quick Start

```bash
# Run the deterministic unit tests
python3 -m unittest discover -s tests -v

# Normalize the sample CDU records to a matched 4.0 °C FWS-water ATD basis
python3 python/atd_lpm_normalizer.py examples/sample-cdus.json --target-atd 4.0
```

## Full Methodology & Live Interactive Database

- **Rating Methodology, Hydraulic Equations & Provenance Rules**: https://cducompare.com/methodology/
- **Live 50-Model Neutral CDU Database & Sizing Filter**: https://cducompare.com/

## License & Contact

- Schema, documentation, and example specification records: **CC-BY-4.0** (`LICENSE`).
- Python normalization and verification scripts: **MIT License** (`LICENSE-CODE`).
- Technical corrections or public OEM datasheet links: `contact@cducompare.com`.
