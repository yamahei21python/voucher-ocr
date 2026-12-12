"""GUI（tkinter）。ドラッグ&ドロップは tkinterdnd2 があれば有効になる。"""

from .app import main, run_gui
from .template_editor import open_template_editor

__all__ = ["main", "run_gui", "open_template_editor"]
