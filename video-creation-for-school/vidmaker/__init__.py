"""vidmaker - an automated video editor for school projects (built on FFmpeg)."""

from .recipe import RecipeError, auto_recipe, load, normalize
from .render import render

__all__ = ["RecipeError", "auto_recipe", "load", "normalize", "render"]
__version__ = "0.1.0"
