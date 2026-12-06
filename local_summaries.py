import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


RESUMOS_FILE = Path(__file__).resolve().parent / "data" / "resumos_idols.json"


def _normalizar(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").casefold())
    texto = texto.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", texto)


@lru_cache(maxsize=1)
def carregar_resumos():
    with RESUMOS_FILE.open(encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    if dados.get("format_version") != 1 or not isinstance(dados.get("entries"), list):
        raise ValueError(f"Formato inválido no arquivo de resumos: {RESUMOS_FILE}")
    return dados["entries"]


def buscar_resumo_local(tipo, nome, grupo=""):
    tipo_esperado = "group" if tipo == "grupo" else "member"
    nome_normalizado = _normalizar(nome)
    grupo_normalizado = _normalizar(grupo)
    if not nome_normalizado:
        return None

    candidatos = [
        item
        for item in carregar_resumos()
        if item.get("type") == tipo_esperado
        and any(_normalizar(alias) == nome_normalizado for alias in item.get("aliases", []))
    ]
    if tipo_esperado == "group":
        return candidatos[0] if len(candidatos) == 1 else None

    if grupo_normalizado:
        correspondentes = [
            item for item in candidatos
            if any(_normalizar(alias) == grupo_normalizado for alias in item.get("groups", []))
        ]
        if len(correspondentes) == 1:
            return correspondentes[0]
        if correspondentes:
            return None
        if candidatos and all(not item.get("groups") for item in candidatos):
            return candidatos[0] if len(candidatos) == 1 else None
        return None

    return candidatos[0] if len(candidatos) == 1 else None
