"""Re-export of the timezone tables that moved to `shared/data.py` (prompt 14 §3.4).

They were here, and `runsheets/utils.py` imported them from here - the reporting app
depending on the scheduling app for a table that has nothing to do with scheduling.
The lists themselves now live in `shared/data.py`, next to the resolver that reads
them; this module keeps resolving for the existing importer (`scheduling/utils.py:47`)
and for the optional Cython build (`cython/setup.py:18`). Nothing here is derived at
runtime: the *order* of both lists is wire contract, because the frontend sends them
as indices into `Globals.globe_area` / `Globals.timezone`.
"""

from shared.data import globe_areas, timezones  # noqa: F401 - re-exported on purpose
