"""枠登録エディタ。ウィンドウ・描画レイヤー・座標変換に分かれる。"""

from .geometry import region_from_drag
from .window import TemplateEditor, open_template_editor

__all__ = ["TemplateEditor", "open_template_editor", "region_from_drag"]
