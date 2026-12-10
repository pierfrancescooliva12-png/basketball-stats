"""Archivio dei dati nello spazio esterno (S3/R2), provato con uno spazio finto in memoria."""

import io
import itertools

import pytest

from basket import dati_remoti as DR


class Errore(Exception):
    def __init__(self, codice):
        self.response = {"Error": {"Code": codice}}


class SpazioFinto:
    def __init__(self):
        self.oggetti: dict[str, bytes] = {}
        self.etag: dict[str, str] = {}
        self._n = itertools.count(1)
        self.put = 0

    def put_object(self, Bucket, Key, Body, **_):
        self.oggetti[Key] = bytes(Body)
        self.etag[Key] = f'"{next(self._n)}"'
        self.put += 1
        return {"ETag": self.etag[Key]}

    def get_object(self, Bucket, Key):
        if Key not in self.oggetti:
            raise Errore("NoSuchKey")
        return {"Body": io.BytesIO(self.oggetti[Key]), "ETag": self.etag[Key]}

    def head_object(self, Bucket, Key):
        if Key not in self.oggetti:
            raise Errore("404")
        return {"ETag": self.etag[Key]}


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    monkeypatch.setattr(DR, "STATO_LOCALE", tmp_path / "stato.json")
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "data" / "cronaca" / "x2627").mkdir(parents=True)
    (a / "reports").mkdir()
    (a / "data" / "lnp.sqlite").write_bytes(b"SQLite format 3\x00" + b"x" * 5000)
    (a / "data" / "invii_report.json").write_text("{}")
    (a / "data" / "cronaca" / "x2627" / "p1.json.gz").write_bytes(b"cronaca 1")
    (a / "reports" / "riepilogo_x2627.xlsx").write_bytes(b"excel")
    (a / "reports" / "nota.txt").write_text("non gestito")
    return SpazioFinto(), a, b


def test_spazio_vuoto_lascia_i_file_locali(ambiente):
    s3, a, _ = ambiente
    r = DR.scarica(s3, "x", a)
    assert r["vuoto"] and (a / "data" / "lnp.sqlite").exists()


def test_carica_e_scarica_su_un_altra_macchina(ambiente):
    s3, a, b = ambiente
    DR.scarica(s3, "x", a)
    r = DR.carica(s3, "x", a)
    assert r == {"caricati": 4, "totale": 4}          # il .txt di reports non è un dato
    assert "dati/data/lnp.sqlite.gz" in s3.oggetti      # il database viaggia compresso
    r = DR.scarica(s3, "x", b)
    assert r["scaricati"] == 4
    for rel in ("data/lnp.sqlite", "data/invii_report.json",
                "data/cronaca/x2627/p1.json.gz", "reports/riepilogo_x2627.xlsx"):
        assert (b / rel).read_bytes() == (a / rel).read_bytes()
    # di nuovo: niente da scaricare
    assert DR.scarica(s3, "x", b) == {"vuoto": False, "scaricati": 0, "uguali": 4}


def test_carica_solo_i_file_cambiati(ambiente):
    s3, a, _ = ambiente
    DR.scarica(s3, "x", a)
    DR.carica(s3, "x", a)
    (a / "data" / "cronaca" / "x2627" / "p2.json.gz").write_bytes(b"cronaca 2")
    prima = s3.put
    r = DR.carica(s3, "x", a)
    assert r == {"caricati": 1, "totale": 5}
    assert s3.put - prima == 2                          # il file nuovo e l'indice


def test_conflitto_se_un_altro_ha_salvato(ambiente):
    s3, a, b = ambiente
    DR.scarica(s3, "x", a)
    DR.carica(s3, "x", a)
    DR.scarica(s3, "x", a)                              # aggiornamento 1 legge l'indice
    DR.scarica(s3, "x", b)                              # aggiornamento 2 legge lo stesso indice
    (b / "data" / "invii_report.json").write_text('{"b": 1}')
    DR.carica(s3, "x", b)                               # aggiornamento 2 salva per primo
    DR.STATO_LOCALE.write_text('{"etag": "vecchio"}')
    with pytest.raises(DR.Conflitto):
        DR.carica(s3, "x", a)
    assert DR.carica(s3, "x", a, forza=True)["totale"] == 4


def test_un_file_sparito_in_locale_resta_nello_spazio(ambiente):
    s3, a, b = ambiente
    DR.scarica(s3, "x", a)
    DR.carica(s3, "x", a)
    DR.scarica(s3, "x", b)
    (b / "reports" / "riepilogo_x2627.xlsx").unlink()
    assert DR.carica(s3, "x", b)["totale"] == 4


def test_senza_configurazione_non_fa_nulla(monkeypatch, capsys):
    for v in DR.VARIABILI:
        monkeypatch.delenv(v, raising=False)
    assert DR.main(["scarica"]) == 0
    assert "non configurato" in capsys.readouterr().out
