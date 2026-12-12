# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
"""Prompt Amplifier: a model-agnostic, offline-first intent linter, fluency coach,
pre-write workbench and prompt library for any AI/SI."""

from .analyzer import VERSION, analyze

__version__ = VERSION
__all__ = ["analyze", "__version__"]
