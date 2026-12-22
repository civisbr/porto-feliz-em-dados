"""Download de arquivos do FTP público do DATASUS (só leitura, sem credenciais)."""

from __future__ import annotations

import ftplib
import hashlib
import sys
import time

HOST = "ftp.datasus.gov.br"
BASE = "/dissemin/publicos"
LIMITE_BYTES = 200 * 1024 * 1024
TENTATIVAS_DOWNLOAD = 6


def _tentar(fn, tentativas: int = 3, alvo: str = ""):
    for t in range(tentativas):
        try:
            return fn()
        except (ftplib.Error, OSError, EOFError) as e:
            print(f"FTP do DATASUS {alvo}tentativa {t + 1}/{tentativas}: {type(e).__name__}", file=sys.stderr)
            if t == tentativas - 1:
                raise RuntimeError(f"falha no FTP do DATASUS {alvo}({type(e).__name__})") from None
            time.sleep(2 ** t * 2)


def listar(pasta: str) -> list[str]:
    def _go() -> list[str]:
        with ftplib.FTP(HOST, timeout=60) as f:
            f.login()
            return f.nlst(f"{BASE}/{pasta}")
    return [n.rsplit("/", 1)[-1] for n in _tentar(_go)]


def baixar(caminho: str, limite: int = LIMITE_BYTES) -> tuple[bytes, str]:
    """Devolve (conteúdo, sha256). Aborta se passar do limite."""
    remoto = f"{BASE}/{caminho}"
    # sobrevive entre as tentativas: o FTP é lento e costuma travar no meio, então cada uma retoma de onde a anterior parou
    buf = bytearray()
    versao = None  # (tamanho, data de modificação)

    def _recebe(b: bytes) -> None:
        buf.extend(b)
        if len(buf) > limite:
            raise ValueError("arquivo acima do limite esperado")

    def _go() -> bytes:
        nonlocal versao
        if versao is None or len(buf) < versao[0]:
            # retomar é barato, então desistir cedo de uma conexão travada cabe melhor no timeout dos workflows
            with ftplib.FTP(HOST, timeout=60) as f:
                f.login()
                f.set_pasv(True)
                f.voidcmd("TYPE I")  # SIZE é recusado em modo ASCII
                atual = (f.size(remoto), f.sendcmd(f"MDTM {remoto}"))
                if atual[0] is None:
                    raise EOFError("servidor não informou o tamanho")
                if atual[0] > limite:
                    raise ValueError("arquivo acima do limite esperado")
                if atual != versao:  # arquivo trocado entre tentativas: recomeça
                    buf.clear()
                    versao = atual
                f.retrbinary(f"RETR {remoto}", _recebe, rest=len(buf) or None)
        if len(buf) != versao[0]:
            if len(buf) > versao[0]:  # servidor ignorou o REST
                buf.clear()
            raise EOFError("download incompleto")
        return bytes(buf)

    dados = _tentar(_go, TENTATIVAS_DOWNLOAD, f"em {caminho} ")
    return dados, hashlib.sha256(dados).hexdigest()
