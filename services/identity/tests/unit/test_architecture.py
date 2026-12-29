from pathlib import Path

import identity
from platform_testing import assert_layers


def test_layers_do_not_depend_on_infrastructure() -> None:
    assert_layers(Path(identity.__file__).parent, 11)
