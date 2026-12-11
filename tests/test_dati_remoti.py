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
    assert DR.scarica(s3, "x", b) == {"vuoto": False, "scaricati": 0, "uguali": 4, "rimandati": 0}


def test_cronache_a_richiesta(ambiente, monkeypatch):
    """All'avvio le cronache delle conference NCAA restano nello spazio; si scaricano all'apertura."""
    s3, a, b = ambiente
    monkeypatch.setattr(DR, "A_RICHIESTA", b / "a_richiesta.json")
    monkeypatch.setattr(DR, "configurato", lambda: True)
    monkeypatch.setattr(DR, "client", lambda: s3)
    monkeypatch.setenv("DATI_S3_BUCKET", "x")
    for nome in ("ncaam_acc_401.json.gz", "ncaam_sec_402.json.gz"):
        (a / "data" / "cronaca" / "x2627" / nome).write_bytes(nome.encode())
    DR.scarica(s3, "x", a)
    DR.carica(s3, "x", a)
    r = DR.scarica(s3, "x", b, a_richiesta=frozenset({"ncaam_acc", "ncaam_sec"}))
    assert (r["scaricati"], r["rimandati"]) == (4, 2)
    cronaca = b / "data" / "cronaca" / "x2627"
    assert (cronaca / "p1.json.gz").exists() and not (cronaca / "ncaam_acc_401.json.gz").exists()
    # si apre la ACC: arriva solo la sua cronaca, una volta sola
    assert DR.assicura_cronache({"ncaam_acc"}, "x2627", b) == 1
    assert (cronaca / "ncaam_acc_401.json.gz").read_bytes() == b"ncaam_acc_401.json.gz"
    assert not (cronaca / "ncaam_sec_402.json.gz").exists()
    assert DR.assicura_cronache({"ncaam_acc"}, "x2627", b) == 0
    assert DR.assicura_cronache({"lba"}, "x2627", b) == 0            # campionati scaricati all'avvio
    # un salvataggio dalla macchina senza quelle cronache non le toglie dallo spazio
    DR.carica(s3, "x", b)
    assert "dati/data/cronaca/x2627/ncaam_sec_402.json.gz" in s3.oggetti
    assert "data/cronaca/x2627/ncaam_sec_402.json.gz" in DR.leggi_indice(s3, "x").file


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


def _variabili(monkeypatch, endpoint, chiave="a" * 32, segreto="b" * 64, spazio="assist-dati"):
    for k, v in zip(DR.VARIABILI, (endpoint, spazio, chiave, segreto), strict=True):
        monkeypatch.setenv(k, v)


def test_endpoint_senza_nome_dello_spazio(monkeypatch):
    _variabili(monkeypatch, " https://abc123.r2.cloudflarestorage.com/assist-dati ")
    assert DR.endpoint() == "https://abc123.r2.cloudflarestorage.com"
    assert DR.problemi_configurazione() == []


def test_valori_sbagliati_segnalati_senza_mostrarli(monkeypatch):
    _variabili(monkeypatch, "https://example.com", chiave="x" * 10, segreto="y" * 40,
               spazio="Assist-Dati")
    problemi = " ".join(DR.problemi_configurazione())
    assert "DATI_S3_ENDPOINT" in problemi and "DATI_S3_BUCKET" in problemi
    assert "10 caratteri" in problemi and "40 caratteri" in problemi
    assert "x" * 10 not in problemi and "y" * 40 not in problemi


def test_errore_dello_spazio_non_mostra_i_segreti(monkeypatch, capsys):
    _variabili(monkeypatch, "https://abc123.r2.cloudflarestorage.com", segreto="s" * 64)

    class Rifiuta:
        def get_object(self, **_):
            raise Errore("SignatureDoesNotMatch")

    monkeypatch.setattr(DR, "client", lambda: Rifiuta())
    assert DR.main(["scarica"]) == 1
    err = capsys.readouterr().err
    assert "SignatureDoesNotMatch" in err and "s" * 64 not in err


def test_obbligatorio_senza_configurazione_si_ferma(monkeypatch, capsys):
    for v in DR.VARIABILI:
        monkeypatch.delenv(v, raising=False)
    assert DR.main(["scarica", "--obbligatorio"]) == 1
    assert "non configurato" in capsys.readouterr().err


def test_obbligatorio_senza_database_si_ferma(ambiente, monkeypatch, tmp_path):
    s3, _, _ = ambiente
    _variabili(monkeypatch, "https://abc123.r2.cloudflarestorage.com")
    monkeypatch.setattr(DR, "client", lambda: s3)
    monkeypatch.setattr(DR.config, "ROOT", tmp_path / "vuota")
    # spazio vuoto e nessun database in locale: senza --obbligatorio si prosegue, con no
    assert DR.main(["scarica"]) == 0
    assert DR.main(["scarica", "--obbligatorio"]) == 1
    # e non si salva nulla: l'indice nuovo toglierebbe il database dallo spazio
    assert DR.main(["carica"]) == 1
    assert s3.oggetti == {}
