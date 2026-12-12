"""La memoria delle funzioni della piattaforma che ricevono il contesto tiene conto del suo gruppo."""
from types import SimpleNamespace

from dashboard.stato import cache_ctx


def test_chiave_con_il_gruppo_del_contesto():
    chiamate = []

    @cache_ctx(show_spinner=False, max_entries=8)
    def _posizione(_ctx, mtime: float, squadra: int, lg: str = "it") -> str:
        chiamate.append(_ctx.famiglia)
        return f"{squadra} in {_ctx.famiglia} ({lg})"

    acc, pac = SimpleNamespace(famiglia="ncaam_acc+7"), SimpleNamespace(famiglia="ncaam_pac12")
    assert _posizione(acc, 1.0, 7) == "7 in ncaam_acc+7 (it)"
    assert _posizione(pac, 1.0, 7) == "7 in ncaam_pac12 (it)"       # stessa squadra, altro gruppo: si ricalcola
    assert _posizione(SimpleNamespace(famiglia="ncaam_pac12"), 1.0, 7) == "7 in ncaam_pac12 (it)"
    assert _posizione(pac, 1.0, 7, lg="en") == "7 in ncaam_pac12 (en)"
    assert chiamate == ["ncaam_acc+7", "ncaam_pac12", "ncaam_pac12"]
    assert _posizione.__name__ == "_posizione"
    _posizione.clear()
    assert _posizione(acc, 1.0, 7) and len(chiamate) == 4
