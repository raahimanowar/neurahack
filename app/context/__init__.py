"""Optional v1.1 operational context modules (brief §6 Optional):

- ``rainfall``  — synthetic labelled rainfall & waterlogging advisory context per DMA
- ``schedule``  — multi-shift crew scheduling sketch (suggestion-only, no auto-dispatch)
- ``assets``    — read-only synthetic DMA/trunk/valve/sensor/critical-site asset graph

All three are strictly additive and read-only: they never modify fusion scores, never
alter calibrated rankings (ARCHITECTURE.md §6.6), never dispatch crews, and never
control physical valves.
"""
