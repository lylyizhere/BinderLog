import hashlib
import ipaddress
import math
import socket
from urllib.parse import urlparse


MAX_CSV_BYTES = 5 * 1024 * 1024


def assinatura_dataframe(dataframe):
    conteudo = dataframe.to_json(orient="split", date_format="iso")
    return hashlib.sha256(conteudo.encode("utf-8")).hexdigest()


def quantidade_possuidas(total, manual, automatico):
    limite = max(0, int(total))
    quantidade = max(0, int(manual)) + max(0, int(automatico))
    return min(limite, quantidade)


def quantidade_faltante(total, manual, automatico):
    limite = max(0, int(total))
    return limite - quantidade_possuidas(total, manual, automatico)


def validar_tamanho_csv(arquivo, limite=MAX_CSV_BYTES):
    arquivo.seek(0, 2)
    tamanho = arquivo.tell()
    arquivo.seek(0)
    if tamanho > limite:
        raise ValueError(
            f"O arquivo excede o limite de {limite // (1024 * 1024)} MB."
        )


def url_imagem_segura(valor):
    if not isinstance(valor, str):
        return None
    url = valor.strip()
    if not url:
        return None

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    if parsed.username or parsed.password:
        return None

    hostname = parsed.hostname
    if not hostname:
        return None
    hostname = hostname.rstrip(".").casefold()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return None

    try:
        for _, _, _, _, endereco in socket.getaddrinfo(hostname, None):
            ip = ipaddress.ip_address(endereco[0])
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return None
        return url
    except (socket.gaierror, UnicodeError, ValueError):
        return None


def inteiro_csv_seguro(valor):
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numero) or numero < 0 or not numero.is_integer():
        return None
    return int(numero)


def proteger_formula_csv(valor):
    if not isinstance(valor, str):
        return valor
    texto = valor.lstrip(" \t\r")
    if texto.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + valor
    return valor


def dataframe_para_csv_seguro(dataframe):
    protegid = dataframe.copy()
    for coluna in protegid.columns:
        protegid[coluna] = protegid[coluna].map(proteger_formula_csv)
    return protegid.to_csv(index=False)
