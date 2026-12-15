import hashlib
import ipaddress
import math
import socket
from urllib.parse import urlparse

import pandas as pd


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


def progresso_colecao(total, possuidas, pendencias=0):
    total_itens = max(0, int(total)) + max(0, int(pendencias))
    if total_itens == 0:
        return 0.0
    quantidade = max(0, min(total_itens, int(possuidas)))
    return quantidade / total_itens * 100


def valores_duplicados(valores):
    vistos = set()
    duplicados = set()
    for valor in valores:
        if valor in vistos:
            duplicados.add(valor)
        vistos.add(valor)
    return duplicados


def _normalizar_csv_texto(valor):
    return " ".join(str(valor).split())


def parse_garam(banco, prio=None, *, texto_importacao, grupo_completo):
    if hasattr(banco, "seek"):
        validar_tamanho_csv(banco)
    dados = pd.read_csv(banco)
    dados.columns = [str(coluna).strip() for coluna in dados.columns]
    obrigatorias = [
        "Grupo", "Idol", "Quantidade Total", "Quantidade adquirida"
    ]
    if not set(obrigatorias) <= set(dados.columns):
        raise ValueError(
            texto_importacao(
                "erro_colunas_banco", colunas=", ".join(obrigatorias)
            )
        )
    dados = dados[obrigatorias].dropna(subset=["Grupo", "Idol"]).copy()
    dados["Grupo"] = dados["Grupo"].map(_normalizar_csv_texto)
    dados["Idol"] = dados["Idol"].map(_normalizar_csv_texto)
    dados["Idol"] = dados["Idol"].map(
        lambda idol: grupo_completo
        if idol.casefold() in {"-", "todos os membros", grupo_completo.casefold()}
        else idol
    )
    dados["chave"] = (dados["Grupo"] + "|" + dados["Idol"]).str.casefold()
    chaves_duplicadas = valores_duplicados(dados["chave"])
    duplicados = (
        dados.loc[dados["chave"].isin(chaves_duplicadas), ["Grupo", "Idol"]]
        .drop_duplicates()
        .rename(columns={"Grupo": "grupo", "Idol": "idol"})
        .reset_index(drop=True)
    )

    avisos = []
    dados["n_total"] = dados["Quantidade Total"].map(inteiro_csv_seguro)
    dados["n_possuo"] = dados["Quantidade adquirida"].map(inteiro_csv_seguro)
    invalido = dados["n_total"].isna() | dados["n_possuo"].isna()
    for linha in dados[invalido].itertuples():
        avisos.append(
            texto_importacao(
                "linha_invalida", grupo=linha.Grupo, idol=linha.Idol
            )
        )
    dados = dados[~invalido].copy()
    acima_total = dados["n_possuo"] > dados["n_total"]
    for linha in dados[acima_total].itertuples():
        avisos.append(
            texto_importacao(
                "acima_total",
                grupo=linha.Grupo,
                idol=linha.Idol,
                possuo=linha.n_possuo,
                total=linha.n_total,
            )
        )
    dados = dados[~acima_total].copy()

    saida = pd.DataFrame({
        "grupo": dados["Grupo"],
        "idol": dados["Idol"],
        "total": dados["n_total"].astype(int),
        "possuo": dados["n_possuo"].astype(int),
        "categoria": dados["Grupo"].map(
            lambda grupo: "Solo" if grupo.casefold() == "solo" else "Grupo"
        ),
        "prioridade": "Média",
        "chave": dados["chave"],
    })

    if prio is not None:
        if hasattr(prio, "seek"):
            validar_tamanho_csv(prio)
        prioridades = pd.read_csv(prio)
        prioridades.columns = [str(coluna).strip() for coluna in prioridades.columns]
        colunas_prio = {"Group", "Idol", "Priority", "Category"}
        if colunas_prio <= set(prioridades.columns):
            prioridades["chave"] = (
                prioridades["Group"].map(_normalizar_csv_texto)
                + "|"
                + prioridades["Idol"].map(_normalizar_csv_texto)
            ).str.casefold()
            mapa_prioridade = dict(zip(
                prioridades["chave"],
                prioridades["Priority"].map(
                    {"High": "Alta", "Medium": "Média", "Low": "Baixa"}
                ),
            ))
            mapa_categoria = dict(zip(
                prioridades["chave"],
                prioridades["Category"].map(
                    {"Group only": "Grupo", "Solo only": "Solo"}
                ),
            ))
            saida["prioridade"] = saida["chave"].map(mapa_prioridade).fillna(
                saida["prioridade"]
            )
            saida["categoria"] = saida["chave"].map(mapa_categoria).fillna(
                saida["categoria"]
            )
        else:
            raise ValueError(texto_importacao("erro_colunas_priolist"))

    saida["possuo"] = saida[["possuo", "total"]].min(axis=1)
    return saida.drop(columns="chave").reset_index(drop=True), avisos, duplicados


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
