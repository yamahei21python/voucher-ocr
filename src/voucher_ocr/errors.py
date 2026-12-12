"""例外の統一。

利用者が対処できる失敗は VoucherOcrError の派生で表し、
CLI はこれを捕まえて短いメッセージで終了する。
内部の想定外エラーはそのまま伝播させる。
"""


class VoucherOcrError(Exception):
    """このツールの想定内エラーの基底。"""


class ConfigurationError(VoucherOcrError):
    """設定・登録簿・テンプレートの不備。"""


class DocumentError(VoucherOcrError):
    """伝票ファイルの読み取り失敗。"""


class StorageError(VoucherOcrError):
    """保存・索引まわりの失敗。"""
