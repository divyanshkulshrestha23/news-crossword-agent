import pytest

from crossword import grid


@pytest.fixture(autouse=True)
def quick_grids(monkeypatch):
    """Tests need a valid grid, not the best one."""
    monkeypatch.setattr(grid, "ATTEMPTS", 300)
