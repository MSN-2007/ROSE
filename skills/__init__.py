"""
skills/__init__.py — ROSE Skills Registry

Skills are lightweight, installable capabilities that extend ROSE's toolset.
Each skill lives in skills/catalog/ as a .py file with a standard interface.
"""

from .manager import SkillManager

__all__ = ["SkillManager"]
