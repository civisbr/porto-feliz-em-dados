import hashlib

import pytest

from scripts import ftp_datasus


class FtpFalso:
    conteudo = b""
    falhas: list[int | None] = []
    pedidos: list[int] = []
    datas: list[str] = []
    ignora_rest = False
    binario = False

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self):
        pass

    def set_pasv(self, v):
        pass

    def voidcmd(self, cmd):
        self.binario = cmd == "TYPE I"

    def sendcmd(self, cmd):
        return self.datas.pop(0) if self.datas else "213 20260101000000"

    def size(self, caminho):
        assert self.binario
        return len(self.conteudo)

    def retrbinary(self, cmd, callback, rest=None):
        self.pedidos.append(rest or 0)
        corte = self.falhas.pop(0) if self.falhas else None
        resto = self.conteudo[0 if self.ignora_rest else rest or 0:]
        callback(resto if corte is None else resto[:corte])
        if corte is not None:
            raise TimeoutError


@pytest.fixture
def ftp(monkeypatch):
    monkeypatch.setattr(ftp_datasus.ftplib, "FTP", FtpFalso)
    monkeypatch.setattr(ftp_datasus.time, "sleep", lambda s: None)
    FtpFalso.conteudo, FtpFalso.falhas, FtpFalso.pedidos = bytes(range(100)), [], []
    FtpFalso.datas, FtpFalso.ignora_rest = [], False
    return FtpFalso


def test_retoma_de_onde_parou_apos_timeout(ftp):
    ftp.falhas = [40, 30]
    dados, h = ftp_datasus.baixar("x.dbc")
    assert dados == ftp.conteudo and h == hashlib.sha256(ftp.conteudo).hexdigest()
    assert ftp.pedidos == [0, 40, 70]


def test_timeout_depois_do_ultimo_byte_nao_baixa_de_novo(ftp):
    ftp.falhas = [100]
    assert ftp_datasus.baixar("x.dbc")[0] == ftp.conteudo
    assert ftp.pedidos == [0]


def test_desiste_informando_o_arquivo(ftp):
    ftp.falhas = [0] * 10
    with pytest.raises(RuntimeError, match=r"x\.dbc.*TimeoutError"):
        ftp_datasus.baixar("x.dbc")
    assert len(ftp.pedidos) == ftp_datasus.TENTATIVAS_DOWNLOAD


def test_arquivo_acima_do_limite(ftp):
    with pytest.raises(ValueError):
        ftp_datasus.baixar("x.dbc", limite=10)


@pytest.mark.parametrize("corte", [40, 30])
def test_arquivo_trocado_com_mesmo_tamanho_recomeca(ftp, corte):
    ftp.falhas, ftp.datas = [corte], ["213 1", "213 2"]
    assert ftp_datasus.baixar("x.dbc")[0] == ftp.conteudo
    assert ftp.pedidos == [0, 0]


def test_servidor_que_ignora_rest_nao_trava(ftp):
    ftp.falhas, ftp.ignora_rest = [40], True
    assert ftp_datasus.baixar("x.dbc")[0] == ftp.conteudo
    assert ftp.pedidos == [0, 40, 0]
