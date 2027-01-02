"""The child half of the multiprocessing pin probe.

Driven by `tests/_mp_start_probe.py` and asserted in
`tests/test_multiprocessing_start_method.py`. Importing a model at module level is what
`scheduling/utils.py` does (`from resources.models import Tool, ...`), and it is exactly
what a `forkserver` / `spawn` child cannot survive: the module is re-imported while the
process object is being unpickled, long before `run()` could bootstrap Django.

The process class therefore lives in its own module instead of in the runner's `__main__`,
so the failure lands in the unpickle - the same frame the 02/Jan/2027 traceback shows.

No database: the pin is about the app registry, not about data.
"""

import multiprocessing as mp

from django.apps import apps

from resources.models import Tool  # noqa: F401 - the import IS the probe; it needs the registry


class ProbeProcess(mp.Process):
    """A child whose module import needs the app registry, like `WorkerProcess`."""

    def __init__(self) -> None:
        mp.Process.__init__(self)
        self.name = "ProbeProcess"

    def run(self) -> None:
        # Reached only when the child survived its own import, i.e. only under `fork`.
        print(f"CHILD_OK registry={apps.ready} method={mp.get_start_method()}", flush=True)
