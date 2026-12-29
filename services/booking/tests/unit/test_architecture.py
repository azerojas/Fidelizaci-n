from pathlib import Path

import booking
from platform_testing import assert_layers


def test_layers_do_not_depend_on_infrastructure() -> None:
    assert_layers(Path(booking.__file__).parent, 4)
