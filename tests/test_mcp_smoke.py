import pytest

from tools import mcp_smoke


@pytest.mark.docker
def test_external_mcp_client_end_to_end() -> None:
    assert mcp_smoke.main() == 0
