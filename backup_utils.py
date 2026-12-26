import json
from datetime import date, datetime, timezone


BACKUP_FORMAT = "binderlog-backup"
BACKUP_VERSION = 1
MAX_BACKUP_BYTES = 25 * 1024 * 1024
MAX_BACKUP_ROWS = 100_000

BACKUP_TABLES = {
    "colecao": {
        "id", "bot", "grupo", "idol", "categoria", "prioridade", "total",
        "possuo", "image_url", "descricao_pt", "descricao_url",
        "descricao_versao",
    },
    "membros": {
        "id", "colecao_id", "nome", "descricao_pt", "descricao_url",
        "descricao_versao",
    },
    "eras": {
        "id", "colecao_id", "membro_id", "nome", "sigla", "diamantes",
        "conquistada", "descricao",
    },
    "eventos": {
        "id", "colecao_id", "membro_id", "nome", "sigla", "marcadores",
        "conquistada", "descricao",
    },
    "historico": {
        "id", "colecao_id", "membro_id", "tipo", "registro_id", "nome",
        "nivel", "conquistada_em",
    },
}


def _json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Unsupported backup value: {type(value).__name__}")


def serializar_backup(tabelas, criado_em=None):
    if criado_em is None:
        criado_em = datetime.now(timezone.utc)
    pacote = {
        "formato": BACKUP_FORMAT,
        "versao": BACKUP_VERSION,
        "criado_em": criado_em.isoformat(),
        "tabelas": tabelas,
    }
    conteudo = json.dumps(
        pacote,
        ensure_ascii=False,
        indent=2,
        default=_json_value,
    ).encode("utf-8")
    if len(conteudo) > MAX_BACKUP_BYTES:
        raise ValueError("O backup excede o limite de tamanho permitido.")
    return conteudo


def _validar_texto(valor, campo, permitir_nulo=False):
    if valor is None and permitir_nulo:
        return
    if not isinstance(valor, str) or "\x00" in valor:
        raise ValueError(f"Campo de texto inválido: {campo}.")


def _validar_inteiro(valor, campo, minimo=0, permitir_nulo=False):
    if valor is None and permitir_nulo:
        return
    if type(valor) is not int or valor < minimo:
        raise ValueError(f"Campo numérico inválido: {campo}.")


def validar_backup(conteudo):
    if not isinstance(conteudo, bytes):
        raise ValueError("O conteúdo do backup precisa ser bytes.")
    if not conteudo or len(conteudo) > MAX_BACKUP_BYTES:
        raise ValueError("O arquivo está vazio ou excede o limite de tamanho.")
    try:
        pacote = json.loads(conteudo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as erro:
        raise ValueError("O arquivo não contém um backup JSON válido.") from erro

    if not isinstance(pacote, dict):
        raise ValueError("Estrutura de backup inválida.")
    if pacote.get("formato") != BACKUP_FORMAT:
        raise ValueError("Este arquivo não é um backup do BinderLog.")
    if type(pacote.get("versao")) is not int or pacote["versao"] != BACKUP_VERSION:
        raise ValueError("A versão deste backup não é compatível.")
    criado_em = pacote.get("criado_em")
    if not isinstance(criado_em, str):
        raise ValueError("Data de criação do backup inválida.")
    try:
        datetime.fromisoformat(criado_em)
    except ValueError as erro:
        raise ValueError("Data de criação do backup inválida.") from erro

    tabelas = pacote.get("tabelas")
    if not isinstance(tabelas, dict) or set(tabelas) != set(BACKUP_TABLES):
        raise ValueError("O backup está incompleto ou tem tabelas inesperadas.")

    linhas_por_tabela = {}
    quantidade_linhas = 0
    for tabela, campos in BACKUP_TABLES.items():
        linhas = tabelas[tabela]
        if not isinstance(linhas, list):
            raise ValueError(f"A lista de dados {tabela} está inválida.")
        quantidade_linhas += len(linhas)
        if quantidade_linhas > MAX_BACKUP_ROWS:
            raise ValueError("O backup contém linhas demais.")
        ids = set()
        for linha in linhas:
            if not isinstance(linha, dict) or set(linha) != campos:
                raise ValueError(f"Uma linha de {tabela} está incompleta ou inválida.")
            _validar_inteiro(linha["id"], f"{tabela}.id", minimo=1)
            if linha["id"] in ids:
                raise ValueError(f"O backup contém IDs duplicados em {tabela}.")
            ids.add(linha["id"])
        linhas_por_tabela[tabela] = linhas

    ids_colecoes = {linha["id"] for linha in linhas_por_tabela["colecao"]}
    ids_membros = {linha["id"] for linha in linhas_por_tabela["membros"]}
    colecao_por_membro = {
        linha["id"]: linha["colecao_id"]
        for linha in linhas_por_tabela["membros"]
    }
    for linha in linhas_por_tabela["colecao"]:
        for campo in ("bot", "grupo", "idol", "categoria", "prioridade"):
            _validar_texto(linha[campo], f"colecao.{campo}")
        for campo in ("image_url", "descricao_pt", "descricao_url"):
            _validar_texto(linha[campo], f"colecao.{campo}", permitir_nulo=True)
        _validar_inteiro(linha["total"], "colecao.total")
        _validar_inteiro(linha["possuo"], "colecao.possuo")
        _validar_inteiro(linha["descricao_versao"], "colecao.descricao_versao")
        if linha["possuo"] > linha["total"]:
            raise ValueError("O backup contém uma quantidade possuída maior que o total.")

    for linha in linhas_por_tabela["membros"]:
        _validar_inteiro(linha["colecao_id"], "membros.colecao_id", minimo=1)
        if linha["colecao_id"] not in ids_colecoes:
            raise ValueError("O backup contém um membro sem card correspondente.")
        _validar_texto(linha["nome"], "membros.nome")
        for campo in ("descricao_pt", "descricao_url"):
            _validar_texto(linha[campo], f"membros.{campo}", permitir_nulo=True)
        _validar_inteiro(linha["descricao_versao"], "membros.descricao_versao")

    for tabela in ("eras", "eventos"):
        for linha in linhas_por_tabela[tabela]:
            _validar_inteiro(linha["colecao_id"], f"{tabela}.colecao_id", minimo=1)
            if linha["colecao_id"] not in ids_colecoes:
                raise ValueError(f"O backup contém registro de {tabela} sem card.")
            _validar_inteiro(
                linha["membro_id"],
                f"{tabela}.membro_id",
                minimo=1,
                permitir_nulo=True,
            )
            if (
                linha["membro_id"] is not None
                and linha["membro_id"] not in ids_membros
            ):
                raise ValueError(f"O backup contém registro de {tabela} sem membro.")
            if (
                linha["membro_id"] is not None
                and colecao_por_membro[linha["membro_id"]] != linha["colecao_id"]
            ):
                raise ValueError(f"O backup contém membro de outro card em {tabela}.")
            _validar_texto(linha["nome"], f"{tabela}.nome")
            _validar_texto(linha["sigla"], f"{tabela}.sigla")
            _validar_texto(linha["descricao"], f"{tabela}.descricao", permitir_nulo=True)
            if type(linha["conquistada"]) is not bool:
                raise ValueError(f"Estado inválido em {tabela}.")
            campo_quantidade = "diamantes" if tabela == "eras" else "marcadores"
            _validar_inteiro(
                linha[campo_quantidade], f"{tabela}.{campo_quantidade}", minimo=1
            )

    for linha in linhas_por_tabela["historico"]:
        _validar_inteiro(linha["colecao_id"], "historico.colecao_id", minimo=1)
        if linha["colecao_id"] not in ids_colecoes:
            raise ValueError("O backup contém histórico sem card correspondente.")
        _validar_inteiro(
            linha["membro_id"],
            "historico.membro_id",
            minimo=1,
            permitir_nulo=True,
        )
        if linha["membro_id"] is not None and linha["membro_id"] not in ids_membros:
            raise ValueError("O backup contém histórico sem membro correspondente.")
        if (
            linha["membro_id"] is not None
            and colecao_por_membro[linha["membro_id"]] != linha["colecao_id"]
        ):
            raise ValueError("O backup contém histórico de membro de outro card.")
        _validar_texto(linha["tipo"], "historico.tipo")
        if linha["tipo"] not in {"era", "evento"}:
            raise ValueError("O backup contém um tipo de conquista inválido.")
        _validar_inteiro(linha["registro_id"], "historico.registro_id", minimo=1)
        _validar_texto(linha["nome"], "historico.nome")
        _validar_inteiro(linha["nivel"], "historico.nivel", minimo=1)
        if not isinstance(linha["conquistada_em"], str):
            raise ValueError("Data inválida no histórico de conquistas.")
        try:
            datetime.fromisoformat(linha["conquistada_em"])
        except ValueError as erro:
            raise ValueError("Data inválida no histórico de conquistas.") from erro

    return pacote
