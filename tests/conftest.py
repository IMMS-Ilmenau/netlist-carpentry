import logging
import os
from pathlib import Path
from typing import List

import pytest

from netlist_carpentry.utils.log import initialize_logging


def pytest_configure(config: pytest.Config) -> None:
    initialize_logging()
    from netlist_carpentry import CFG

    CFG.allow_detached_segments = True


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Disable logging before a doctest runs."""
    # Checks if the test item is a Doctest module (.py) or Doctest textfile (.rst/.md)
    if 'Doctest' in item.__class__.__name__:
        logging.disable(logging.CRITICAL)


def pytest_runtest_teardown(item: pytest.Item) -> None:
    """Re-enable logging after the doctest finishes."""
    if 'Doctest' in item.__class__.__name__:
        logging.disable(logging.NOTSET)


def pytest_collection_modifyitems(config: pytest.Config, items: List[pytest.Item]):
    """Dynamically skip integration tests unless they are explicitly requested."""
    args = [str(arg).replace('\\', '/') for arg in config.args]

    # Check if the integration folder or a file inside it was explicitly targeted and only in this case,
    # integration tests are executed (i.e. every path in the arguments has the "integration" directory)
    ignore_integration_tests = not all('tests/integration' in arg for arg in args)

    # If they weren't explicitly requested, mark them as 'skipped'
    if ignore_integration_tests:
        skip_marker = pytest.mark.skip(reason="Integration test (Skipped during 'Run All')")
        for item in items:
            # item.path gives the absolute path to the test file
            if 'tests/integration' in str(item.path).replace('\\', '/'):
                item.add_marker(skip_marker)

    d1037 = not all('d1037' in arg for arg in args)

    # If they weren't explicitly requested, mark them as 'skipped'
    if d1037:
        skip_marker = pytest.mark.skip(reason="Integration test (Skipped during 'Run All')")
        for item in items:
            # item.path gives the absolute path to the test file
            if 'd1037' in str(item.path).replace('\\', '/'):
                item.add_marker(skip_marker)


nc_dir = Path(os.path.dirname(os.path.abspath(__file__))).parent
collect_ignore = [
    nc_dir / 'src' / 'netlist_carpentry' / 'io' / 'read' / 'yosys_netlist.py',
    nc_dir / 'src' / 'netlist_carpentry' / 'io' / 'read' / 'yosys_netlist_types.py',
]
