import pytest
from app.sync import inspect_nav

def test_reject_html():
    with pytest.raises(ValueError):
        inspect_nav(b"<html>error</html>")

def test_reject_empty():
    with pytest.raises(ValueError):
        inspect_nav(b"")
