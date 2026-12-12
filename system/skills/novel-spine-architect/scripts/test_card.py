#!/usr/bin/env python3
"""Compatibility entry point for the current spine planning-contract suite.

This is not a card checker. The sole card checker is owned by novel-chapter-collab.
The pre-2026-11-18 card tests are preserved under legacy/.
"""
import pathlib
import runpy

TARGET = pathlib.Path(__file__).with_name("test_spine_contract.py")
runpy.run_path(str(TARGET), run_name="__main__")
