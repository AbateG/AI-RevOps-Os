"""
Tests for utils/ai_engine.py
"""
import pytest
from utils.ai_engine import generate_response, _sanitize_input, is_available


def test_sanitize_input():
    """Test input sanitization removes control characters."""
    assert _sanitize_input("hello\nworld") == "hello\nworld"
    assert _sanitize_input("hello\x00world") == "helloworld"
    assert _sanitize_input("  hello  ") == "hello"


def test_is_available():
    """Test availability check."""
    # Since no API key, should be False
    assert is_available() is False


def test_generate_response_demo():
    """Test generate_response in demo mode."""
    result = generate_response("system", "user")
    assert "🤖 AI Engine — Demo Mode" in result
    assert "system" in result
    assert "user" in result


def test_generate_response_sanitization():
    """Test that inputs are sanitized."""
    # This will use demo mode
    result = generate_response("system\x00", "user\x01")
    assert "\x00" not in result
    assert "\x01" not in result