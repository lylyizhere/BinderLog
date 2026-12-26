import copy
import inspect
import io
import os
import re
import time
import tomllib
from contextlib import contextmanager
from datetime import datetime, timezone
from html import escape as esc
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urljoin

import pandas as pd
import psycopg2
from psycopg2.pool import PoolError, ThreadedConnectionPool
import requests
import streamlit as st

from binderlog_utils import (
    assinatura_dataframe,
    dataframe_para_csv_seguro,
    parse_garam,
    quantidade_faltante,
    quantidade_possuidas,
    progresso_colecao,
    url_imagem_segura,
)
from backup_utils import serializar_backup, validar_backup
from local_summaries import buscar_resumo_local

from kprofiles import (
    KProfilesRateLimited,
    MyMemoryRateLimited,
    VERSAO_CACHE_PERFIL,
    buscar_imagens_kprofiles,
    buscar_integrantes_kprofiles,
    buscar_perfil_kprofiles,
    nome_aparece_em_texto,
    traduzir_descricao,
    traduzir_descricao_ptbr,
)

BOTS = ["Garam", "Hanbin", "Felix", "Jisoo", "Haewon", "Aeri"]
PRIORIDADES = ["Alta", "Média", "Baixa"]
CATEGORIAS = ["Grupo", "Solo", "Outro"]
GRUPO_COMPLETO = "Grupo completo"  # idol "-" no CSV: coleciona o grupo todo
VERSAO_DESCRICAO = 9
FONTE_RESUMO_LOCAL = "binderlog://resumos-idols.json"
IDIOMAS = ("Português (Brasil)", "English", "Español")
TRADUCOES_NAVEGACAO = {
    "label_idioma": {
        "Português (Brasil)": "Idioma",
        "English": "Language",
        "Español": "Idioma",
    },
    "colecao_bots_discord": {
        "Português (Brasil)": "Coleção de bots do Discord",
        "English": "Discord bot collection",
        "Español": "Colección de bots de Discord",
    },
    "progresso_colecao": {
        "Português (Brasil)": "Progresso da coleção",
        "English": "Collection progress",
        "Español": "Progreso de la colección",
    },
    "adicionar_idol_bot": {
        "Português (Brasil)": "＋  Adicionar à coleção",
        "English": "＋  Add to collection",
        "Español": "＋  Añadir a la colección",
    },
    "foto_perfil": {
        "Português (Brasil)": "Foto do perfil",
        "English": "Profile picture",
        "Español": "Foto de perfil",
    },
    "foto_perfil_indisponivel": {
        "Português (Brasil)": "Foto do perfil indisponível",
        "English": "Profile picture unavailable",
        "Español": "Foto de perfil no disponible",
    },
    "conta_conectada": {
        "Português (Brasil)": "Conta conectada",
        "English": "Connected account",
        "Español": "Cuenta conectada",
    },
    "configuracoes_conta": {
        "Português (Brasil)": "Configurações da conta",
        "English": "Account settings",
        "Español": "Configuración de la cuenta",
    },
    "sair_conta": {
        "Português (Brasil)": "Sair da conta",
        "English": "Sign out",
        "Español": "Cerrar sesión",
    },
    "aba_painel": {
        "Português (Brasil)": "Painel",
        "English": "Dashboard",
        "Español": "Panel",
    },
    "aba_tabela": {
        "Português (Brasil)": "Tabela",
        "English": "Table",
        "Español": "Tabla",
    },
    "aba_fotos": {
        "Português (Brasil)": "Fotos",
        "English": "Photos",
        "Español": "Fotos",
    },
    "aba_pendencias": {
        "Português (Brasil)": "Pendências",
        "English": "Pending",
        "Español": "Pendientes",
    },
    "aba_importar_csv": {
        "Português (Brasil)": "Importar CSV",
        "English": "Import CSV",
        "Español": "Importar CSV",
    },
    "painel_vazio": {
        "Português (Brasil)": "Nada por aqui ainda. Use **Importar CSV** ou o botão **Adicionar à coleção**.",
        "English": "Nothing here yet. Use **Import CSV** or the **Add to collection** button.",
        "Español": "Todavía no hay nada aquí. Usa **Importar CSV** o el botón **Añadir a la colección**.",
    },
    "progresso_geral": {
        "Português (Brasil)": "PROGRESSO GERAL",
        "English": "OVERALL PROGRESS",
        "Español": "PROGRESO GENERAL",
    },
    "cartas_coletadas": {
        "Português (Brasil)": "{possuidas} de {total} itens da coleção",
        "English": "{possuidas} of {total} collection items",
        "Español": "{possuidas} de {total} elementos de la colección",
    },
    "colecoes_avancadas": {
        "Português (Brasil)": "Coleções mais avançadas por bot",
        "English": "Most complete collections by bot",
        "Español": "Colecciones más completas por bot",
    },
    "cartas": {
        "Português (Brasil)": "cartas",
        "English": "cards",
        "Español": "cartas",
    },
    "itens": {
        "Português (Brasil)": "itens",
        "English": "items",
        "Español": "elementos",
    },
    "contagem_automatica_card": {
        "Português (Brasil)": "+{quantidade} automática(s)",
        "English": "+{quantidade} automatic",
        "Español": "+{quantidade} automática(s)",
    },
    "ajuste_manual_card": {
        "Português (Brasil)": "Ajusta apenas a quantidade manual; eras e eventos são ajustados nos detalhes.",
        "English": "Adjusts only the manual count; eras and events are changed in card details.",
        "Español": "Ajusta solo la cantidad manual; las eras y eventos se cambian en los detalles.",
    },
    "conquista_conta_progresso": {
        "Português (Brasil)": "Cada era ou evento conquistado soma 1 ao progresso. Registros ainda não conquistados permanecem pendentes e impedem a coleção de chegar a 100%.",
        "English": "Each completed era or event adds 1 to progress. Uncompleted records remain pending and keep the collection below 100%.",
        "Español": "Cada era o evento completado suma 1 al progreso. Los registros sin completar siguen pendientes e impiden que la colección llegue al 100%.",
    },
    "bots": {
        "Português (Brasil)": "BOTS",
        "English": "BOTS",
        "Español": "BOTS",
    },
    "gerenciar_colecoes": {
        "Português (Brasil)": "⚙️ Gerenciar coleções",
        "English": "⚙️ Manage collections",
        "Español": "⚙️ Gestionar colecciones",
    },
    "nenhuma_colecao": {
        "Português (Brasil)": "Nenhuma coleção ativa.",
        "English": "No active collections.",
        "Español": "No hay colecciones activas.",
    },
    "cards_contagem": {
        "Português (Brasil)": "{quantidade} cards",
        "English": "{quantidade} cards",
        "Español": "{quantidade} tarjetas",
    },
    "excluir_colecao": {
        "Português (Brasil)": "Excluir coleção",
        "English": "Delete collection",
        "Español": "Eliminar colección",
    },
    "excluir_grupo": {
        "Português (Brasil)": "Excluir grupo inteiro",
        "English": "Delete entire group",
        "Español": "Eliminar grupo completo",
    },
    "selecionar_bot": {
        "Português (Brasil)": "Escolha o bot",
        "English": "Choose bot",
        "Español": "Elige el bot",
    },
    "selecionar_grupo": {
        "Português (Brasil)": "Escolha o grupo",
        "English": "Choose group",
        "Español": "Elige el grupo",
    },
    "nenhum_grupo_para_excluir": {
        "Português (Brasil)": "Este bot não tem grupos cadastrados para excluir.",
        "English": "This bot has no groups to delete.",
        "Español": "Este bot no tiene grupos para eliminar.",
    },
    "confirmar_exclusao_grupo": {
        "Português (Brasil)": "Excluir {quantidade} cards do grupo {grupo} no bot {bot}, incluindo eras e eventos? Essa ação não pode ser desfeita.",
        "English": "Delete {quantidade} cards for {grupo} in bot {bot}, including eras and events? This cannot be undone.",
        "Español": "¿Eliminar {quantidade} tarjetas del grupo {grupo} en el bot {bot}, incluidas eras y eventos? Esta acción no se puede deshacer.",
    },
    "confirmar_exclusao": {
        "Português (Brasil)": "Excluir todos os cards do bot {bot}? Essa ação não pode ser desfeita.",
        "English": "Delete all cards for bot {bot}? This cannot be undone.",
        "Español": "¿Eliminar todas las tarjetas del bot {bot}? Esta acción no se puede deshacer.",
    },
    "confirmar": {
        "Português (Brasil)": "Confirmar exclusão",
        "English": "Confirm deletion",
        "Español": "Confirmar eliminación",
    },
    "cancelar": {
        "Português (Brasil)": "Cancelar",
        "English": "Cancel",
        "Español": "Cancelar",
    },
    "status": {
        "Português (Brasil)": "Status",
        "English": "Status",
        "Español": "Estado",
    },
    "status_todos": {
        "Português (Brasil)": "Todos",
        "English": "All",
        "Español": "Todos",
    },
    "status_incompletos": {
        "Português (Brasil)": "Incompletos",
        "English": "Incomplete",
        "Español": "Incompletos",
    },
    "status_concluidos": {
        "Português (Brasil)": "Concluídos",
        "English": "Completed",
        "Español": "Completados",
    },
    "status_sem_foto": {
        "Português (Brasil)": "Sem foto",
        "English": "Without photo",
        "Español": "Sin foto",
    },
    "nenhum_resultado": {
        "Português (Brasil)": "Nenhuma coleção corresponde aos filtros.",
        "English": "No collections match the current filters.",
        "Español": "Ninguna colección coincide con los filtros.",
    },
    "limpar_filtros": {
        "Português (Brasil)": "Limpar filtros",
        "English": "Clear filters",
        "Español": "Limpiar filtros",
    },
    "historico_conquistas": {
        "Português (Brasil)": "Histórico de conquistas",
        "English": "Achievement history",
        "Español": "Historial de logros",
    },
    "nenhuma_conquista": {
        "Português (Brasil)": "Nenhuma conquista registrada ainda.",
        "English": "No achievements recorded yet.",
        "Español": "Todavía no hay logros registrados.",
    },
    "repetidas": {
        "Português (Brasil)": "Repetidas",
        "English": "Duplicates",
        "Español": "Repetidas",
    },
    "baixar_faltantes": {
        "Português (Brasil)": "⬇️ Cartas faltantes",
        "English": "⬇️ Missing cards",
        "Español": "⬇️ Tarjetas pendientes",
    },
    "baixar_eras": {
        "Português (Brasil)": "⬇️ Eras pendentes",
        "English": "⬇️ Pending eras",
        "Español": "⬇️ Eras pendientes",
    },
    "baixar_eventos": {
        "Português (Brasil)": "⬇️ Eventos pendentes",
        "English": "⬇️ Pending events",
        "Español": "⬇️ Eventos pendientes",
    },
    "concluir_colecao": {
        "Português (Brasil)": "Marcar coleção como completa",
        "English": "Mark collection as complete",
        "Español": "Marcar colección como completada",
    },
    "confirmar_conclusao_titulo": {
        "Português (Brasil)": "Confirmar conclusão",
        "English": "Confirm completion",
        "Español": "Confirmar finalización",
    },
    "confirmar_conclusao": {
        "Português (Brasil)": "Confirmar cartas coletadas",
        "English": "Confirm collected cards",
        "Español": "Confirmar tarjetas reunidas",
    },
    "cancelar_conclusao": {
        "Português (Brasil)": "Cancelar",
        "English": "Cancel",
        "Español": "Cancelar",
    },
    "todos": {
        "Português (Brasil)": "Todos",
        "English": "All",
        "Español": "Todos",
    },
    "idols_contagem": {
        "Português (Brasil)": "{quantidade} idols",
        "English": "{quantidade} idols",
        "Español": "{quantidade} ídolos",
    },
    "progresso": {
        "Português (Brasil)": "Progresso",
        "English": "Progress",
        "Español": "Progreso",
    },
    "buscar": {
        "Português (Brasil)": "Buscar",
        "English": "Search",
        "Español": "Buscar",
    },
    "buscar_idol_grupo": {
        "Português (Brasil)": "Buscar idol ou grupo",
        "English": "Search idols or groups",
        "Español": "Buscar ídolos o grupos",
    },
    "ordenar": {
        "Português (Brasil)": "Ordenar",
        "English": "Sort",
        "Español": "Ordenar",
    },
    "prioridade": {
        "Português (Brasil)": "Prioridade",
        "English": "Priority",
        "Español": "Prioridad",
    },
    "todas_colecoes": {
        "Português (Brasil)": "Todas as coleções",
        "English": "All collections",
        "Español": "Todas las colecciones",
    },
    "abrir_detalhes": {
        "Português (Brasil)": "Abrir detalhes de {nome}",
        "English": "Open details for {nome}",
        "Español": "Abrir los detalles de {nome}",
    },
    "mostrar_mais": {
        "Português (Brasil)": "Mostrar mais ({quantidade} restantes)",
        "English": "Show more ({quantidade} remaining)",
        "Español": "Mostrar más ({quantidade} restantes)",
    },
    "ordens": {
        "Português (Brasil)": {
            "Idol (A–Z)": "Idol (A–Z)",
            "Grupo (A–Z)": "Grupo (A–Z)",
            "Menor progresso": "Menor progresso",
            "Maior progresso": "Maior progresso",
            "Mais cartas faltando": "Mais cartas faltando",
            "Prioridade": "Prioridade",
        },
        "English": {
            "Idol (A–Z)": "Idol (A–Z)",
            "Grupo (A–Z)": "Group (A–Z)",
            "Menor progresso": "Least progress",
            "Maior progresso": "Most progress",
            "Mais cartas faltando": "Most cards missing",
            "Prioridade": "Priority",
        },
        "Español": {
            "Idol (A–Z)": "Ídolo (A–Z)",
            "Grupo (A–Z)": "Grupo (A–Z)",
            "Menor progresso": "Menor progreso",
            "Maior progresso": "Mayor progreso",
            "Mais cartas faltando": "Más cartas pendientes",
            "Prioridade": "Prioridad",
        },
    },
    "prioridades": {
        "Português (Brasil)": {"Alta": "Alta", "Média": "Média", "Baixa": "Baixa"},
        "English": {"Alta": "High", "Média": "Medium", "Baixa": "Low"},
        "Español": {"Alta": "Alta", "Média": "Media", "Baixa": "Baja"},
    },
    "detalhe": {
        "Português (Brasil)": {
            "card_url_invalido": "O identificador do card na URL é inválido.",
            "card_removido": "Este card não está mais na coleção.",
            "voltar_painel": "← Voltar ao painel",
            "bot": "Bot",
            "buscando_traduzindo": "Buscando no KProfiles e traduzindo para português...",
            "traducao_pausada": "A tradução está temporariamente pausada por limite de solicitações. Tente novamente mais tarde.",
            "kprofiles_pausado": "O KProfiles limitou as consultas temporariamente. Tente novamente mais tarde.",
            "descricao_indisponivel": "Não foi possível carregar a descrição: {erro}",
            "foto_card": "Foto do card",
            "sem_foto_card": "Ainda não há uma imagem para este card.",
            "sobre": "Sobre",
            "fonte_original_ingles": "texto original em inglês",
            "traducao_automatica": "tradução automática",
            "fonte_resumo_local": "resumo do arquivo local",
            "falha_traduzir_resumo": "Não foi possível traduzir o resumo para o idioma selecionado: {erro}",
            "resumo_indisponivel": "O perfil ainda não tem um resumo disponível.",
            "membros": "Membros",
            "verificando_membros": "Conferindo os integrantes de {grupo} no KProfiles...",
            "membros_indisponiveis": "Não foi possível verificar os integrantes no KProfiles: {erro}",
            "tentar_novamente": "Tentar buscar novamente",
            "fonte_conferida": "Fonte conferida",
            "blocos_membros_indisponiveis": "Os blocos dos integrantes aparecerão quando a lista for encontrada.",
            "membros_adicionais": "Há integrantes salvos que não aparecem na lista atual do KProfiles. Eles e seus dados foram mantidos.",
            "carregar_resumo": "Carregar resumo de {membro}",
            "carregando_resumo": "Carregando resumo de {membro}...",
            "resumo_membro_indisponivel": "Resumo de {membro} indisponível: {erro}",
            "resumo_temporariamente_indisponivel": "Resumo de {membro} temporariamente indisponível. Tente novamente mais tarde.",
            "registros_antigos": "Registros antigos sem integrante",
            "registros_anteriores": "Estes registros foram adicionados antes da divisão por membro.",
            "resumo": "Resumo",
            "eras": "Eras",
            "eventos": "Eventos",
            "marcadores": "marcadores",
            "nome_era": "Nome da era",
            "sigla_era": "Sigla da era",
            "diamantes_era": "Diamantes da era",
            "adicionar_era": "Adicionar era",
            "nome_sigla_era_obrigatorios": "Informe o nome da era.",
            "nenhuma_era": "Nenhuma era adicionada ainda.",
            "editar": "Editar",
            "excluir": "Excluir",
            "conquistada": "Conquistada",
            "faltando": "Falta",
            "falta_era": "{quantidade} era(s) faltando",
            "falta_evento": "{quantidade} evento(s) faltando",
            "nada_faltando": "Tudo concluído",
            "diamante_faltando": "Falta {diamantes}",
            "diamantes_faltantes": "Faltam {diamantes}",
            "nome_evento": "Nome do evento",
            "sigla_gerada": "Sigla gerada: {sigla}",
            "marcadores_happy_birthday": "Marcadores do Happy Birthday",
            "um_marcador": "Este evento usa 1 marcador.",
            "nome_evento_obrigatorio": "Informe o nome do evento.",
            "adicionar_evento": "Adicionar evento",
            "nenhum_evento": "Nenhum evento adicionado ainda.",
            "marcadores_evento": "Marcadores: {quantidade}",
            "eras_contagem": "{quantidade} eras",
            "eventos_contagem": "{quantidade} eventos",
            "diamantes_contagem": "{quantidade} 💎",
            "resumo_registros": "{eras} · {diamantes} · {eventos} · {marcadores} {rotulo_marcadores}",
        },
        "English": {
            "card_url_invalido": "The card ID in the URL is invalid.",
            "card_removido": "This card is no longer in the collection.",
            "voltar_painel": "← Back to dashboard",
            "bot": "Bot",
            "buscando_traduzindo": "Checking KProfiles and translating the profile into Portuguese...",
            "traducao_pausada": "Translation is temporarily paused because the service rate limit was reached. Please try again later.",
            "kprofiles_pausado": "KProfiles has temporarily rate-limited requests. Please try again later.",
            "descricao_indisponivel": "Could not load the profile: {erro}",
            "foto_card": "Card image",
            "sem_foto_card": "There is no image for this card yet.",
            "sobre": "About",
            "fonte_original_ingles": "original English text",
            "traducao_automatica": "automatically translated",
            "fonte_resumo_local": "summary from the local file",
            "falha_traduzir_resumo": "Could not translate the summary into the selected language: {erro}",
            "resumo_indisponivel": "No profile summary is available yet.",
            "membros": "Members",
            "verificando_membros": "Checking the KProfiles member list for {grupo}...",
            "membros_indisponiveis": "Could not verify the members on KProfiles: {erro}",
            "tentar_novamente": "Try again",
            "fonte_conferida": "Source checked",
            "blocos_membros_indisponiveis": "Member sections will appear when the list is available.",
            "membros_adicionais": "Some saved members are not on the current KProfiles list. Their entries and data have been kept.",
            "carregar_resumo": "Load {membro}'s profile summary",
            "carregando_resumo": "Loading {membro}'s profile summary...",
            "resumo_membro_indisponivel": "Could not load {membro}'s profile summary: {erro}",
            "resumo_temporariamente_indisponivel": "{membro}'s profile summary is temporarily unavailable. Please try again later.",
            "registros_antigos": "Older entries without a member",
            "registros_anteriores": "These entries were added before records were separated by member.",
            "resumo": "Summary",
            "eras": "Eras",
            "eventos": "Events",
            "marcadores": "markers",
            "nome_era": "Era name",
            "sigla_era": "Era abbreviation",
            "diamantes_era": "Era diamonds",
            "adicionar_era": "Add era",
            "nome_sigla_era_obrigatorios": "Enter the era name.",
            "nenhuma_era": "No eras added yet.",
            "editar": "Edit",
            "excluir": "Delete",
            "conquistada": "Completed",
            "faltando": "Missing",
            "falta_era": "{quantidade} era(s) missing",
            "falta_evento": "{quantidade} event(s) missing",
            "nada_faltando": "Everything completed",
            "diamante_faltando": "Missing {diamantes}",
            "diamantes_faltantes": "Missing {diamantes}",
            "nome_evento": "Event name",
            "sigla_gerada": "Generated abbreviation: {sigla}",
            "marcadores_happy_birthday": "Happy Birthday markers",
            "um_marcador": "This event uses 1 marker.",
            "nome_evento_obrigatorio": "Enter an event name.",
            "adicionar_evento": "Add event",
            "nenhum_evento": "No events added yet.",
            "marcadores_evento": "Markers: {quantidade}",
            "eras_contagem": "{quantidade} eras",
            "eventos_contagem": "{quantidade} events",
            "diamantes_contagem": "{quantidade} 💎",
            "resumo_registros": "{eras} · {diamantes} · {eventos} · {marcadores} {rotulo_marcadores}",
        },
        "Español": {
            "card_url_invalido": "El identificador de la tarjeta en la URL no es válido.",
            "card_removido": "Esta tarjeta ya no está en la colección.",
            "voltar_painel": "← Volver al panel",
            "bot": "Bot",
            "buscando_traduzindo": "Consultando KProfiles y traduciendo el perfil al portugués...",
            "traducao_pausada": "La traducción está pausada temporalmente porque se alcanzó el límite de solicitudes. Inténtalo de nuevo más tarde.",
            "kprofiles_pausado": "KProfiles ha limitado temporalmente las consultas. Inténtalo de nuevo más tarde.",
            "descricao_indisponivel": "No se pudo cargar la descripción: {erro}",
            "foto_card": "Imagen de la tarjeta",
            "sem_foto_card": "Esta tarjeta aún no tiene imagen.",
            "sobre": "Acerca de",
            "fonte_original_ingles": "texto original en inglés",
            "traducao_automatica": "traducción automática",
            "fonte_resumo_local": "resumen del archivo local",
            "falha_traduzir_resumo": "No se pudo traducir el resumen al idioma seleccionado: {erro}",
            "resumo_indisponivel": "El perfil aún no tiene un resumen disponible.",
            "membros": "Integrantes",
            "verificando_membros": "Comprobando los integrantes de {grupo} en KProfiles...",
            "membros_indisponiveis": "No se pudieron comprobar los integrantes en KProfiles: {erro}",
            "tentar_novamente": "Volver a intentarlo",
            "fonte_conferida": "Fuente consultada",
            "blocos_membros_indisponiveis": "Las secciones de los integrantes aparecerán cuando se encuentre la lista.",
            "membros_adicionais": "Hay integrantes guardados que no aparecen en la lista actual de KProfiles. Se conservaron sus registros y datos.",
            "carregar_resumo": "Cargar el resumen del perfil de {membro}",
            "carregando_resumo": "Cargando el resumen del perfil de {membro}...",
            "resumo_membro_indisponivel": "No se pudo cargar el resumen del perfil de {membro}: {erro}",
            "resumo_temporariamente_indisponivel": "El resumen del perfil de {membro} no está disponible temporalmente. Inténtalo de nuevo más tarde.",
            "registros_antigos": "Registros anteriores sin integrante",
            "registros_anteriores": "Estos registros se añadieron antes de separar los datos por integrante.",
            "resumo": "Resumen",
            "eras": "Eras",
            "eventos": "Eventos",
            "marcadores": "marcadores",
            "nome_era": "Nombre de la era",
            "sigla_era": "Abreviatura de la era",
            "diamantes_era": "Diamantes de la era",
            "adicionar_era": "Añadir era",
            "nome_sigla_era_obrigatorios": "Escribe el nombre de la era.",
            "nenhuma_era": "Todavía no se ha añadido ninguna era.",
            "editar": "Editar",
            "excluir": "Eliminar",
            "conquistada": "Conseguida",
            "faltando": "Pendiente",
            "falta_era": "{quantidade} era(s) pendientes",
            "falta_evento": "{quantidade} evento(s) pendientes",
            "nada_faltando": "Todo completado",
            "diamante_faltando": "Falta {diamantes}",
            "diamantes_faltantes": "Faltan {diamantes}",
            "nome_evento": "Nombre del evento",
            "sigla_gerada": "Abreviatura generada: {sigla}",
            "marcadores_happy_birthday": "Marcadores de Happy Birthday",
            "um_marcador": "Este evento usa 1 marcador.",
            "nome_evento_obrigatorio": "Escribe el nombre del evento.",
            "adicionar_evento": "Añadir evento",
            "nenhum_evento": "Todavía no se ha añadido ningún evento.",
            "marcadores_evento": "Marcadores: {quantidade}",
            "eras_contagem": "{quantidade} eras",
            "eventos_contagem": "{quantidade} eventos",
            "diamantes_contagem": "{quantidade} 💎",
            "resumo_registros": "{eras} · {diamantes} · {eventos} · {marcadores} {rotulo_marcadores}",
        },
    },
    "autenticacao": {
        "Português (Brasil)": {
            "entrar_google": "Entrar com Google",
            "login_eyebrow": "SEU CANTINHO DE PHOTOCARDS",
            "login_form_eyebrow": "ENTRE PARA CONTINUAR",
            "login_title": "Sua coleção merece um lugar só dela.",
            "login_copy": "Organize seus cards, acompanhe o progresso e guarde cada era e evento em um só lugar.",
            "login_art_title": "Cada card conta uma história.",
            "login_art_copy": "Deixe suas coleções organizadas e veja o quanto já conquistou.",
            "login_feature_cards": "Cards",
            "login_feature_eras": "Eras & eventos",
            "login_feature_progress": "Seu progresso",
            "login_secure_note": "Sua coleção é privada e fica vinculada à sua conta Google.",
            "auth_nao_configurada": "O login com Google ainda não foi configurado. Configure a seção [auth] nos segredos do Streamlit e reinicie o app.",
            "como_usar": "Como usar o site",
            "titulo_ajuda": "Como usar o site",
            "ajuda_intro": "O **BinderLog** ajuda você a acompanhar sua coleção de cards de K-pop: quais idols e grupos você coleciona, quantos cards já tem e quanto falta. Você também pode organizar eras, eventos e fotos.",
            "ajuda_comecar": "Como começar",
            "ajuda_passo_1": "Entre com sua conta Google.",
            "ajuda_passo_2": "Cadastre seus idols manualmente pelo botão **Adicionar à coleção**.",
            "ajuda_passo_3": "Atualize a quantidade de cards e organize sua coleção nas abas do app.",
            "ajuda_csv_sem_obrigacao": "Você não precisa criar nem ter um arquivo CSV para usar o BinderLog. O cadastro manual funciona normalmente.",
            "ajuda_csv_titulo": "O que é um arquivo CSV?",
            "ajuda_csv_explicacao": "CSV é um arquivo simples de tabela, parecido com uma planilha: cada linha contém um registro e as colunas guardam informações como grupo, idol e quantidade de cards. No BinderLog, a importação está disponível para os arquivos da Garam **Bancodedados** e **Priolist**.",
            "ajuda_csv_importacao": "Se você já tem esses arquivos, entre no app, abra a aba **Importar CSV** e envie-os. Se não tem, basta cadastrar sua coleção manualmente.",
            "identidade_google_invalida": "Não foi possível verificar sua identidade Google. Tente entrar novamente.",
            "sair": "Sair",
            "owner_email_ausente": "OWNER_EMAIL não está configurado. Defina o e-mail Google da conta proprietária da coleção nos segredos do Streamlit.",
        },
        "English": {
            "entrar_google": "Sign in with Google",
            "login_eyebrow": "YOUR PHOTOCARD CORNER",
            "login_form_eyebrow": "SIGN IN TO CONTINUE",
            "login_title": "Your collection deserves a place of its own.",
            "login_copy": "Organize your cards, track your progress, and keep every era and event in one place.",
            "login_art_title": "Every card tells a story.",
            "login_art_copy": "Keep your collection organized and see how far you've come.",
            "login_feature_cards": "Cards",
            "login_feature_eras": "Eras & events",
            "login_feature_progress": "Your progress",
            "login_secure_note": "Your collection is private and linked to your Google account.",
            "auth_nao_configurada": "Google sign-in is not configured. Set up the [auth] section in Streamlit secrets and restart the app.",
            "como_usar": "How to use BinderLog",
            "titulo_ajuda": "How to use BinderLog",
            "ajuda_intro": "**BinderLog** helps you keep track of your K-pop photocards: the idols and groups you collect, how many cards you have, and how many you still need. You can also organize eras, events, and photos.",
            "ajuda_comecar": "Getting started",
            "ajuda_passo_1": "Sign in with your Google account.",
            "ajuda_passo_2": "Add idols manually using the **Add to collection** button.",
            "ajuda_passo_3": "Update your card counts and organize your collection in the app's tabs.",
            "ajuda_csv_sem_obrigacao": "You don't need to create or have a CSV file to use BinderLog. You can manage your collection manually.",
            "ajuda_csv_titulo": "What is a CSV file?",
            "ajuda_csv_explicacao": "A CSV is a simple table file, similar to a spreadsheet: each row is a record, and columns hold details such as group, idol, and card count. BinderLog can import Garam's **Bancodedados** and **Priolist** files.",
            "ajuda_csv_importacao": "If you already have these files, sign in, open the **Import CSV** tab, and upload them. Otherwise, you can simply add your collection manually.",
            "identidade_google_invalida": "We couldn't verify your Google identity. Please sign in again.",
            "sair": "Sign out",
            "owner_email_ausente": "OWNER_EMAIL is not configured. Add the Google email address of the collection owner to Streamlit secrets.",
        },
        "Español": {
            "entrar_google": "Iniciar sesión con Google",
            "login_eyebrow": "TU RINCÓN DE PHOTOCARDS",
            "login_form_eyebrow": "INICIA SESIÓN PARA CONTINUAR",
            "login_title": "Tu colección merece un espacio propio.",
            "login_copy": "Organiza tus tarjetas, sigue tu progreso y guarda cada era y evento en un solo lugar.",
            "login_art_title": "Cada tarjeta cuenta una historia.",
            "login_art_copy": "Mantén tu colección organizada y descubre cuánto has avanzado.",
            "login_feature_cards": "Tarjetas",
            "login_feature_eras": "Eras y eventos",
            "login_feature_progress": "Tu progreso",
            "login_secure_note": "Tu colección es privada y está vinculada a tu cuenta de Google.",
            "auth_nao_configurada": "El inicio de sesión con Google no está configurado. Configura la sección [auth] en los secretos de Streamlit y reinicia la aplicación.",
            "como_usar": "Cómo usar BinderLog",
            "titulo_ajuda": "Cómo usar BinderLog",
            "ajuda_intro": "**BinderLog** te ayuda a llevar el control de tus tarjetas de K-pop: los ídolos y grupos que coleccionas, cuántas tarjetas tienes y cuántas te faltan. También puedes organizar eras, eventos y fotos.",
            "ajuda_comecar": "Cómo empezar",
            "ajuda_passo_1": "Inicia sesión con tu cuenta de Google.",
            "ajuda_passo_2": "Añade tus ídolos manualmente con el botón **Añadir a la colección**.",
            "ajuda_passo_3": "Actualiza la cantidad de tarjetas y organiza tu colección en las pestañas de la aplicación.",
            "ajuda_csv_sem_obrigacao": "No necesitas crear ni tener un archivo CSV para usar BinderLog. Puedes gestionar tu colección manualmente.",
            "ajuda_csv_titulo": "¿Qué es un archivo CSV?",
            "ajuda_csv_explicacao": "Un CSV es un archivo de tabla sencillo, parecido a una hoja de cálculo: cada fila contiene un registro y las columnas guardan datos como el grupo, el ídolo y la cantidad de tarjetas. BinderLog permite importar los archivos **Bancodedados** y **Priolist** de Garam.",
            "ajuda_csv_importacao": "Si ya tienes esos archivos, inicia sesión, abre la pestaña **Importar CSV** y súbelos. Si no, puedes añadir tu colección manualmente.",
            "identidade_google_invalida": "No se pudo verificar tu identidad de Google. Vuelve a iniciar sesión.",
            "sair": "Cerrar sesión",
            "owner_email_ausente": "OWNER_EMAIL no está configurado. Añade a los secretos de Streamlit la dirección de Google de la cuenta propietaria de la colección.",
        },
    },
    "cadastro": {
        "Português (Brasil)": {
            "titulo": "Adicionar à coleção",
            "idol_solista": "Idol / Solista",
            "grupo_ou_solo": "Grupo (ou SOLO)",
            "bot": "Bot",
            "categoria": "Categoria",
            "prioridade": "Prioridade",
            "total_cartas": "Total de cartas",
            "quantidade_possuo": "Quantas eu tenho",
            "adicionar": "Adicionar",
            "informe_nome": "Informe o nome.",
            "possuo_maior_total": "Você não pode ter mais cartas do que o total.",
            "ja_existe": "{idol} ({grupo}) já existe no bot {bot}. Edite na aba {aba}.",
            "categorias": {"Grupo": "Grupo", "Solo": "Solo", "Outro": "Outro"},
            "prioridades": {"Alta": "Alta", "Média": "Média", "Baixa": "Baixa"},
        },
        "English": {
            "titulo": "Add to collection",
            "idol_solista": "Idol / soloist",
            "grupo_ou_solo": "Group (or SOLO)",
            "bot": "Bot",
            "categoria": "Category",
            "prioridade": "Priority",
            "total_cartas": "Total cards",
            "quantidade_possuo": "Cards I have",
            "adicionar": "Add",
            "informe_nome": "Enter a name.",
            "possuo_maior_total": "The number of cards you have cannot exceed the total.",
            "ja_existe": "{idol} ({grupo}) already exists for bot {bot}. Edit it in the {aba} tab.",
            "categorias": {"Grupo": "Group", "Solo": "Soloist", "Outro": "Other"},
            "prioridades": {"Alta": "High", "Média": "Medium", "Baixa": "Low"},
        },
        "Español": {
            "titulo": "Añadir a la colección",
            "idol_solista": "Ídolo / solista",
            "grupo_ou_solo": "Grupo (o SOLO)",
            "bot": "Bot",
            "categoria": "Categoría",
            "prioridade": "Prioridad",
            "total_cartas": "Total de tarjetas",
            "quantidade_possuo": "Tarjetas que tengo",
            "adicionar": "Añadir",
            "informe_nome": "Escribe un nombre.",
            "possuo_maior_total": "No puedes tener más tarjetas que el total.",
            "ja_existe": "{idol} ({grupo}) ya existe en el bot {bot}. Edítalo en la pestaña {aba}.",
            "categorias": {"Grupo": "Grupo", "Solo": "Solista", "Outro": "Otro"},
            "prioridades": {"Alta": "Alta", "Média": "Media", "Baixa": "Baja"},
        },
    },
    "tabela": {
        "Português (Brasil)": {
            "vazio": "Nada por aqui ainda.",
            "instrucoes": "Edite direto na tabela e clique em **Salvar alterações**. O total geral soma cada linha; cartas compartilhadas entre membros do mesmo grupo podem ser contadas mais de uma vez.",
            "lista_cards": "Sua coleção",
            "bot": "Bot",
            "grupo": "Grupo",
            "prioridade": "Prioridade",
            "categoria": "Categoria",
            "buscar_idol": "Buscar idol",
            "ordenar_por": "Ordenar por",
            "idol": "Idol",
            "total": "Total",
            "possuo": "Tenho",
            "faltam": "Faltam cartas",
            "progresso": "Progresso",
            "url_foto": "URL da foto",
            "excluir": "Excluir",
            "possuo_manual": "Tenho (manual)",
            "automatico": "Auto (eras/eventos)",
            "possuo_auto": "Eras/eventos conquistados",
            "possuo_total": "Tenho (total)",
            "total_progresso": "Total geral",
            "faltam_total": "Pendências gerais",
            "progresso_automatico": "Eras e eventos conquistados somam ao progresso; registros pendentes também entram no total geral.",
            "confirmar_exclusao_titulo": "Confirmar exclusão",
            "confirmar_exclusao_cards": "Excluir {quantidade} card(s)? Essa ação não pode ser desfeita.",
            "confirmar_exclusao": "Excluir selecionados",
            "cancelar_exclusao": "Cancelar",
            "salvar": "💾 Salvar alterações",
            "alteracoes_salvas": "Alterações salvas. Os cards foram atualizados.",
            "valores_negativos": "{idol} ({bot}): os valores não podem ser negativos.",
            "possuo_maior_total": "{idol} ({bot}): a quantidade manual não pode superar o total.",
            "duplicado": "{idol} ({grupo}) já existe no bot {bot}.",
            "baixar_csv": "⬇️ Baixar CSV",
            "colunas_exportadas": {
                "bot": "Bot", "grupo": "Grupo", "idol": "Idol",
                "categoria": "Categoria", "prioridade": "Prioridade",
                "total": "Total", "possuo": "Tenho (manual)",
                "possuo_auto": "Eras/eventos conquistados", "possuo_total": "Tenho (total)",
                "image_url": "URL da foto",
                "descricao_pt": "Descrição (português)", "descricao_url": "URL da descrição",
                "descricao_versao": "Versão da descrição",
            },
        },
        "English": {
            "vazio": "Nothing here yet.",
            "instrucoes": "Edit the table directly, then click **Save changes**. The overall total adds up every row; cards shared by members of the same group may be counted more than once.",
            "lista_cards": "Your collection",
            "bot": "Bot",
            "grupo": "Group",
            "prioridade": "Priority",
            "categoria": "Category",
            "buscar_idol": "Search idols",
            "ordenar_por": "Sort by",
            "idol": "Idol",
            "total": "Total",
            "possuo": "Owned",
            "faltam": "Cards remaining",
            "progresso": "Progress",
            "url_foto": "Image URL",
            "excluir": "Delete",
            "possuo_manual": "Owned (manual)",
            "automatico": "Auto (eras/events)",
            "possuo_auto": "Completed eras/events",
            "possuo_total": "Owned (total)",
            "total_progresso": "Overall total",
            "faltam_total": "Overall remaining",
            "progresso_automatico": "Completed eras/events add to progress; pending records are also included in the overall total.",
            "confirmar_exclusao_titulo": "Confirm deletion",
            "confirmar_exclusao_cards": "Delete {quantidade} card(s)? This cannot be undone.",
            "confirmar_exclusao": "Delete selected",
            "cancelar_exclusao": "Cancel",
            "salvar": "💾 Save changes",
            "alteracoes_salvas": "Changes saved. The cards have been updated.",
            "valores_negativos": "{idol} ({bot}): values cannot be negative.",
            "possuo_maior_total": "{idol} ({bot}): the manual quantity cannot exceed the total.",
            "duplicado": "{idol} ({grupo}) already exists for bot {bot}.",
            "baixar_csv": "⬇️ Download CSV",
            "colunas_exportadas": {
                "bot": "Bot", "grupo": "Group", "idol": "Idol",
                "categoria": "Category", "prioridade": "Priority",
                "total": "Total", "possuo": "Owned (manual)",
                "possuo_auto": "Completed eras/events", "possuo_total": "Owned (total)",
                "image_url": "Image URL",
                "descricao_pt": "Description (Portuguese)", "descricao_url": "Description URL",
                "descricao_versao": "Description version",
            },
        },
        "Español": {
            "vazio": "Todavía no hay nada aquí.",
            "instrucoes": "Edita la tabla directamente y luego pulsa **Guardar cambios**. El total general suma todas las filas; las tarjetas compartidas entre integrantes de un mismo grupo pueden contarse más de una vez.",
            "lista_cards": "Tu colección",
            "bot": "Bot",
            "grupo": "Grupo",
            "prioridade": "Prioridad",
            "categoria": "Categoría",
            "buscar_idol": "Buscar ídolos",
            "ordenar_por": "Ordenar por",
            "idol": "Ídolo",
            "total": "Total",
            "possuo": "Tengo",
            "faltam": "Tarjetas pendientes",
            "progresso": "Progreso",
            "url_foto": "URL de la imagen",
            "excluir": "Eliminar",
            "possuo_manual": "Tengo (manual)",
            "automatico": "Auto (eras/eventos)",
            "possuo_auto": "Eras/eventos completados",
            "possuo_total": "Tengo (total)",
            "total_progresso": "Total general",
            "faltam_total": "Pendientes generales",
            "progresso_automatico": "Las eras/eventos completados suman al progreso; los registros pendientes también se incluyen en el total general.",
            "confirmar_exclusao_titulo": "Confirmar eliminación",
            "confirmar_exclusao_cards": "¿Eliminar {quantidade} tarjeta(s)? Esta acción no se puede deshacer.",
            "confirmar_exclusao": "Eliminar seleccionadas",
            "cancelar_exclusao": "Cancelar",
            "salvar": "💾 Guardar cambios",
            "alteracoes_salvas": "Cambios guardados. Las tarjetas se actualizaron.",
            "valores_negativos": "{idol} ({bot}): los valores no pueden ser negativos.",
            "possuo_maior_total": "{idol} ({bot}): la cantidad manual no puede superar el total.",
            "duplicado": "{idol} ({grupo}) ya existe en el bot {bot}.",
            "baixar_csv": "⬇️ Descargar CSV",
            "colunas_exportadas": {
                "bot": "Bot", "grupo": "Grupo", "idol": "Ídolo",
                "categoria": "Categoría", "prioridade": "Prioridad",
                "total": "Total", "possuo": "Tengo (manual)",
                "possuo_auto": "Eras/eventos completados", "possuo_total": "Tengo (total)",
                "image_url": "URL de la imagen",
                "descricao_pt": "Descripción (portugués)", "descricao_url": "URL de la descripción",
                "descricao_versao": "Versión de la descripción",
            },
        },
    },
    "fotos": {
        "Português (Brasil)": {
            "vazio": "Importe ou adicione idols primeiro.",
            "descricao_busca": "As buscas usam KProfiles primeiro e kpopping.com como alternativa. Os resultados ficam em cache por até 24 horas.",
            "kpopping_pausado": "O kpopping.com está temporariamente pausado após limitar uma busca. O KProfiles continua disponível.",
            "buscar_lote": "Buscar fotos em lote",
            "filtrar_bot": "Filtrar por bot (vazio = todos)",
            "escolher_bots": "Escolha os bots",
            "buscar_para": "Buscar fotos para",
            "so_faltantes": "Só as que faltam",
            "faltantes_repetidas": "Faltam + repetidas",
            "todas_substituir": "Todas (substituir)",
            "limite": "Limite por busca",
            "buscar_contagem": "🔎 Buscar fotos ({quantidade} idols)",
            "atualizadas": "{quantidade} fotos atualizadas.",
            "lote_interrompido": "{erro} O restante da busca em lote foi interrompido.",
            "sem_novas": "Sem foto nova: {itens}. Use o ajuste individual abaixo.",
            "sem_foto_contagem": "{quantidade} sem foto",
            "repetidas_contagem": "{quantidade} repetidas",
            "ajuste_individual": "Ajustar foto individual",
            "idol": "Idol",
            "card_sem_foto": "Este card ainda não tem foto.",
            "buscar_outra": "🔄 Buscar outra foto",
            "outra_nao_encontrada": "Não achei outra foto. Cole uma URL abaixo.",
            "url_direta": "URL direta da foto",
            "salvar_url": "Salvar URL",
        },
        "English": {
            "vazio": "Import or add idols first.",
            "descricao_busca": "Photos are searched on KProfiles first, with kpopping.com as a backup. Results are cached for up to 24 hours.",
            "kpopping_pausado": "kpopping.com is temporarily paused after rate-limiting a request. KProfiles is still available.",
            "buscar_lote": "Search for photos in bulk",
            "filtrar_bot": "Filter by bot (leave empty for all)",
            "escolher_bots": "Choose bots",
            "buscar_para": "Find photos for",
            "so_faltantes": "Missing photos only",
            "faltantes_repetidas": "Missing and duplicate photos",
            "todas_substituir": "All photos (replace)",
            "limite": "Maximum photos per search",
            "buscar_contagem": "🔎 Search for photos ({quantidade} idols)",
            "atualizadas": "Photos updated: {quantidade}.",
            "lote_interrompido": "{erro} The rest of the bulk search was stopped.",
            "sem_novas": "No new photo found for: {itens}. Use the individual photo controls below.",
            "sem_foto_contagem": "{quantidade} without a photo",
            "repetidas_contagem": "{quantidade} duplicates",
            "ajuste_individual": "Update an individual photo",
            "idol": "Idol",
            "card_sem_foto": "This card does not have a photo yet.",
            "buscar_outra": "🔄 Find another photo",
            "outra_nao_encontrada": "Couldn't find another photo. Paste an image URL below.",
            "url_direta": "Direct image URL",
            "salvar_url": "Save URL",
        },
        "Español": {
            "vazio": "Primero, importa o añade ídolos.",
            "descricao_busca": "Primero se buscan fotos en KProfiles y, como alternativa, en kpopping.com. Los resultados se guardan en caché hasta 24 horas.",
            "kpopping_pausado": "kpopping.com está en pausa temporalmente porque limitó una solicitud. KProfiles sigue disponible.",
            "buscar_lote": "Buscar fotos en lote",
            "filtrar_bot": "Filtrar por bot (vacío = todos)",
            "escolher_bots": "Elige los bots",
            "buscar_para": "Buscar fotos para",
            "so_faltantes": "Solo las que faltan",
            "faltantes_repetidas": "Faltantes y repetidas",
            "todas_substituir": "Todas (reemplazar)",
            "limite": "Límite de fotos por búsqueda",
            "buscar_contagem": "🔎 Buscar fotos ({quantidade} ídolos)",
            "atualizadas": "Fotos actualizadas: {quantidade}.",
            "lote_interrompido": "{erro} Se detuvo el resto de la búsqueda en lote.",
            "sem_novas": "No se encontró una foto nueva para: {itens}. Usa los controles individuales de abajo.",
            "sem_foto_contagem": "{quantidade} sin foto",
            "repetidas_contagem": "{quantidade} repetidas",
            "ajuste_individual": "Cambiar una foto individual",
            "idol": "Ídolo",
            "card_sem_foto": "Esta tarjeta aún no tiene foto.",
            "buscar_outra": "🔄 Buscar otra foto",
            "outra_nao_encontrada": "No se encontró otra foto. Pega una URL de imagen abajo.",
            "url_direta": "URL directa de la imagen",
            "salvar_url": "Guardar URL",
        },
    },
    "importacao": {
        "Português (Brasil)": {
            "titulo": "Importar coleção da Garam",
            "descricao": "O arquivo Bancodedados é obrigatório e contém o total e a quantidade adquirida. Priolist é opcional e preenche prioridade e categoria. Cards correspondentes serão atualizados; os demais serão mantidos.",
            "bot": "Bot",
            "bancodedados": "Bancodedados (.csv)",
            "priolist": "Priolist (.csv) — opcional",
            "arquivo_preservado": "Arquivo mantido nesta sessão: {nome}",
            "limpar_arquivos": "Limpar arquivos carregados",
            "previa": "Prévia da importação",
            "linhas_prontas": "{quantidade} linhas lidas",
            "avisos_csv": "⚠️ {quantidade} aviso(s) na leitura do CSV",
            "erro_duplicados": "Há cards duplicados no CSV. Corrija ou remova estas combinações de grupo e idol antes de importar.",
            "col_grupo": "Grupo",
            "col_idol": "Idol",
            "col_total": "Total",
            "col_possuo": "Tenho",
            "col_categoria": "Categoria",
            "col_prioridade": "Prioridade",
            "importar": "Importar CSV",
            "importados": "{quantidade} linhas importadas para {bot}!",
            "erro_colunas_banco": "O arquivo Bancodedados precisa conter estas colunas: {colunas}",
            "erro_colunas_priolist": "A Priolist precisa conter: Group, Idol, Priority, Category",
            "linha_invalida": "{grupo} / {idol}: quantidade vazia, inválida ou negativa — linha ignorada.",
            "acima_total": "{grupo} / {idol}: a quantidade adquirida ({possuo}) excede o total ({total}) — ajustada para o total.",
        },
        "English": {
            "titulo": "Import a collection from Garam",
            "descricao": "The Bancodedados file is required and contains the total and owned card counts. Priolist is optional and supplies priority and category. Matching cards will be updated; all other cards will be kept.",
            "bot": "Bot",
            "bancodedados": "Bancodedados (.csv)",
            "priolist": "Priolist (.csv) — optional",
            "arquivo_preservado": "File kept for this session: {nome}",
            "limpar_arquivos": "Clear uploaded files",
            "previa": "Import preview",
            "linhas_prontas": "{quantidade} rows read",
            "avisos_csv": "⚠️ {quantidade} CSV warning(s)",
            "erro_duplicados": "The CSV contains duplicate cards. Fix or remove these group/idol pairs before importing.",
            "col_grupo": "Group",
            "col_idol": "Idol",
            "col_total": "Total",
            "col_possuo": "Owned",
            "col_categoria": "Category",
            "col_prioridade": "Priority",
            "importar": "Import CSV",
            "importados": "Imported {quantidade} rows into {bot}!",
            "erro_colunas_banco": "The Bancodedados file must contain these columns: {colunas}",
            "erro_colunas_priolist": "Priolist must contain: Group, Idol, Priority, Category",
            "linha_invalida": "{grupo} / {idol}: card count is missing, invalid, or negative; row skipped.",
            "acima_total": "{grupo} / {idol}: owned count ({possuo}) exceeds the total ({total}); adjusted to the total.",
        },
        "Español": {
            "titulo": "Importar una colección de Garam",
            "descricao": "El archivo Bancodedados es obligatorio y contiene el total y la cantidad de tarjetas que tienes. Priolist es opcional y aporta la prioridad y la categoría. Se actualizarán las tarjetas coincidentes; las demás se conservarán.",
            "bot": "Bot",
            "bancodedados": "Bancodedados (.csv)",
            "priolist": "Priolist (.csv) — opcional",
            "arquivo_preservado": "Archivo conservado en esta sesión: {nome}",
            "limpar_arquivos": "Borrar archivos cargados",
            "previa": "Vista previa de la importación",
            "linhas_prontas": "{quantidade} filas leídas",
            "avisos_csv": "⚠️ {quantidade} aviso(s) en el CSV",
            "erro_duplicados": "El CSV contiene tarjetas duplicadas. Corrige o elimina estas combinaciones de grupo e ídolo antes de importar.",
            "col_grupo": "Grupo",
            "col_idol": "Ídolo",
            "col_total": "Total",
            "col_possuo": "Tengo",
            "col_categoria": "Categoría",
            "col_prioridade": "Prioridad",
            "importar": "Importar CSV",
            "importados": "Se importaron {quantidade} filas a {bot}.",
            "erro_colunas_banco": "El archivo Bancodedados debe contener estas columnas: {colunas}",
            "erro_colunas_priolist": "Priolist debe contener: Group, Idol, Priority, Category",
            "linha_invalida": "{grupo} / {idol}: la cantidad de tarjetas está vacía, no es válida o es negativa; se omitió la fila.",
            "acima_total": "{grupo} / {idol}: la cantidad que tienes ({possuo}) supera el total ({total}); se ajustó al total.",
        },
    },
    "backup": {
        "Português (Brasil)": {
            "titulo": "Backup e restauração",
            "descricao": "Baixe um arquivo JSON com cards, integrantes, eras, eventos e histórico de conquistas. A restauração mescla os dados: itens novos são adicionados e nada que já existe é sobrescrito ou apagado.",
            "baixar": "Baixar backup completo",
            "enviar": "Arquivo de backup do BinderLog (.json)",
            "previa": "Backup válido: {cards} cards, {membros} integrantes, {eras} eras, {eventos} eventos e {historico} conquistas no histórico.",
            "restaurar": "Restaurar dados ausentes",
            "restaurado": "Backup mesclado: {cards} cards, {membros} integrantes, {eras} eras, {eventos} eventos e {historico} conquistas adicionados.",
            "erro_arquivo": "Não foi possível validar o backup: {erro}",
            "erro_exportacao": "Não foi possível gerar o backup: {erro}",
            "erro_restauracao": "A restauração falhou e nenhuma alteração foi aplicada: {erro}",
            "aviso": "A restauração não substitui nem remove dados atuais. Ela pode ser feita novamente sem duplicar itens já restaurados.",
        },
        "English": {
            "titulo": "Backup and restore",
            "descricao": "Download a JSON file containing cards, members, eras, events, and achievement history. Restore merges data: missing items are added, and existing data is never overwritten or deleted.",
            "baixar": "Download full backup",
            "enviar": "BinderLog backup file (.json)",
            "previa": "Valid backup: {cards} cards, {membros} members, {eras} eras, {eventos} events, and {historico} achievement history entries.",
            "restaurar": "Restore missing data",
            "restaurado": "Backup merged: added {cards} cards, {membros} members, {eras} eras, {eventos} events, and {historico} achievement history entries.",
            "erro_arquivo": "Could not validate the backup: {erro}",
            "erro_exportacao": "Could not create the backup: {erro}",
            "erro_restauracao": "Restore failed and no changes were applied: {erro}",
            "aviso": "Restore does not replace or remove current data. You can restore the same backup again without duplicating already restored items.",
        },
        "Español": {
            "titulo": "Copia de seguridad y restauración",
            "descricao": "Descarga un archivo JSON con tarjetas, integrantes, eras, eventos e historial de logros. La restauración combina los datos: añade los elementos que faltan y no sobrescribe ni elimina los existentes.",
            "baixar": "Descargar copia completa",
            "enviar": "Archivo de copia de BinderLog (.json)",
            "previa": "Copia válida: {cards} tarjetas, {membros} integrantes, {eras} eras, {eventos} eventos y {historico} logros en el historial.",
            "restaurar": "Restaurar datos que faltan",
            "restaurado": "Copia combinada: se añadieron {cards} tarjetas, {membros} integrantes, {eras} eras, {eventos} eventos y {historico} logros al historial.",
            "erro_arquivo": "No se pudo validar la copia: {erro}",
            "erro_exportacao": "No se pudo crear la copia: {erro}",
            "erro_restauracao": "La restauración falló y no se aplicaron cambios: {erro}",
            "aviso": "La restauración no reemplaza ni elimina datos actuales. Puedes restaurar la misma copia de nuevo sin duplicar elementos ya restaurados.",
        },
    },
    "sistema": {
        "Português (Brasil)": {
            "erro_secrets_sintaxe": "Erro de sintaxe no arquivo de segredos {arquivo}: {erro}",
            "database_ausente": "DATABASE_URL não encontrada. Crie o arquivo indicado abaixo e adicione a URL de conexão do PostgreSQL.",
            "arquivo_contexto": "Arquivo existe? {existe} · Pasta atual do terminal: {pasta}",
            "login_necessario": "Entre com uma conta Google para conectar sua coleção.",
            "role_insegura": "A conexão do banco usa uma conta que ignora as regras de privacidade do PostgreSQL. Configure DATABASE_URL com um usuário sem SUPERUSER e sem BYPASSRLS.",
            "erro_operacao": "Não foi possível salvar a coleção: {erro}",
        },
        "English": {
            "erro_secrets_sintaxe": "Syntax error in secrets file {arquivo}: {erro}",
            "database_ausente": "DATABASE_URL was not found. Create the file shown below and add the PostgreSQL connection URL.",
            "arquivo_contexto": "File exists? {existe} · Current working directory: {pasta}",
            "login_necessario": "Sign in with a Google account to connect to your collection.",
            "role_insegura": "The database connection uses an account that can bypass PostgreSQL privacy policies. Set DATABASE_URL to a user without SUPERUSER or BYPASSRLS privileges.",
            "erro_operacao": "Could not save the collection: {erro}",
        },
        "Español": {
            "erro_secrets_sintaxe": "Error de sintaxis en el archivo de secretos {arquivo}: {erro}",
            "database_ausente": "No se encontró DATABASE_URL. Crea el archivo indicado abajo y añade la URL de conexión de PostgreSQL.",
            "arquivo_contexto": "¿Existe el archivo? {existe} · Directorio actual de la terminal: {pasta}",
            "login_necessario": "Inicia sesión con una cuenta de Google para conectar tu colección.",
            "role_insegura": "La conexión a la base de datos usa una cuenta que puede omitir las políticas de privacidad de PostgreSQL. Configura DATABASE_URL con un usuario sin privilegios SUPERUSER ni BYPASSRLS.",
            "erro_operacao": "No se pudo guardar la colección: {erro}",
        },
    },
}

st.set_page_config(page_title="BinderLog", page_icon="💿", layout="wide")


SECRETS_FILE = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"


def _secret(name):
    """Lê uma configuração: st.secrets, variável de ambiente ou o secrets.toml
    que fica ao lado deste arquivo (não depende da pasta onde o terminal está)."""
    try:
        v = st.secrets.get(name)
        if v:
            return v
    except Exception:
        pass
    v = os.environ.get(name)
    if v:
        return v
    try:
        with open(SECRETS_FILE, "rb") as f:
            return tomllib.load(f).get(name)
    except FileNotFoundError:
        return None
    except tomllib.TOMLDecodeError as e:
        st.error(
            texto_sistema(
                "erro_secrets_sintaxe", arquivo=SECRETS_FILE, erro=e
            )
        )
        return None


# ---------------------------------------------------------------- Banco (PostgreSQL)
@st.cache_resource
def _connection_pool(database_url):
    return ThreadedConnectionPool(
        minconn=1,
        maxconn=10,
        dsn=database_url,
        connect_timeout=10,
        application_name="BinderLog",
    )


def _release_connection(pool, connection, pooled, *, discard=False):
    if pooled:
        pool.putconn(connection, close=discard or bool(connection.closed))
    else:
        connection.close()


def _rollback_and_release(pool, connection, pooled):
    try:
        if not connection.closed:
            connection.rollback()
    except psycopg2.Error:
        _release_connection(pool, connection, pooled, discard=True)
        raise
    _release_connection(pool, connection, pooled)


@contextmanager
def conn():
    url = _secret("DATABASE_URL")
    if not url:
        st.error("DATABASE_URL não encontrada. Crie o arquivo abaixo com a linha "
                 'DATABASE_URL = "postgresql://usuario:senha@localhost:5432/binderlog"')
        st.code(str(SECRETS_FILE))
        st.caption(f"Arquivo existe? {SECRETS_FILE.exists()} · Pasta atual do terminal: {Path.cwd()}")
        st.stop()
    user_sub = st.session_state.get("authenticated_user_sub")
    user_email = st.session_state.get("authenticated_user_email")
    owner_email = st.session_state.get("owner_email")
    if not user_sub or not user_email or not owner_email:
        st.error(texto_sistema("login_necessario"))
        st.stop()

    try:
        pool = _connection_pool(url)
    except psycopg2.OperationalError:
        time.sleep(1)
        try:
            pool = _connection_pool(url)
        except psycopg2.OperationalError:
            st.error(
                "Não foi possível conectar ao PostgreSQL. "
                "Confira DATABASE_URL e se o servidor/banco está disponível."
            )
            st.stop()

    connection = None
    pooled = True
    for tentativa in range(2):
        try:
            try:
                connection = pool.getconn()
                pooled = True
            except PoolError:
                connection = psycopg2.connect(
                    url,
                    connect_timeout=10,
                    application_name="BinderLog",
                )
                pooled = False
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('binderlog.user_sub', %s, false), "
                    "set_config('binderlog.user_email', %s, false), "
                    "set_config('binderlog.owner_email', %s, false)",
                    (user_sub, user_email, owner_email),
                )
                if not st.session_state.get("_database_role_verified"):
                    cursor.execute(
                        "SELECT COALESCE(bool_or(rolsuper OR rolbypassrls), false) "
                        "FROM pg_roles WHERE rolname = current_user "
                        "OR pg_has_role(current_user, oid, 'MEMBER')"
                    )
                    bypasses_policies = cursor.fetchone()[0]
                    if bypasses_policies:
                        _release_connection(
                            pool, connection, pooled, discard=True
                        )
                        connection = None
                        st.error(texto_sistema("role_insegura"))
                        st.stop()
            st.session_state["_database_role_verified"] = True
            break
        except psycopg2.OperationalError:
            if connection is not None:
                _release_connection(pool, connection, pooled, discard=True)
                connection = None
            if tentativa == 0:
                time.sleep(1)
            else:
                st.error(
                    "Não foi possível conectar ao PostgreSQL. "
                    "Confira DATABASE_URL e se o servidor/banco está disponível."
                )
                st.stop()
        except BaseException:
            if connection is not None:
                _rollback_and_release(pool, connection, pooled)
            raise

    if connection is None:
        st.error(
            "Não foi possível conectar ao PostgreSQL. "
            "Confira DATABASE_URL e se o servidor/banco está disponível."
        )
        st.stop()

    try:
        yield connection
    except BaseException:
        _rollback_and_release(pool, connection, pooled)
        raise
    else:
        _release_connection(pool, connection, pooled)


def _sql(sql):
    return sql.replace("?", "%s")  # o código usa ? como marcador; o psycopg2 usa %s


def q(sql, params=()):
    with conn() as c:
        with c, c.cursor() as cur:  # "with c" confirma (commit) a transação; INSERT ... RETURNING precisa disso
            cur.execute(_sql(sql), params)
            if cur.description is None:
                return pd.DataFrame()
            cols = [d[0] for d in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)


def run(sql, params=()):
    with conn() as c:
        with c, c.cursor() as cur:  # "with c" confirma (commit) a transação
            cur.execute(_sql(sql), params)


def run_many(sql, linhas):
    with conn() as c:
        try:
            with c:
                with c.cursor() as cur:
                    cur.execute("SAVEPOINT binderlog_run_many")
                    for linha in linhas:
                        cur.execute(_sql(sql), linha)
                    cur.execute("RELEASE SAVEPOINT binderlog_run_many")
        except Exception:
            if not c.closed:
                c.rollback()
            raise


def coletar_backup():
    consultas = {
        "colecao": (
            "SELECT id, bot, grupo, idol, categoria, prioridade, total, possuo, "
            "image_url, descricao_pt, descricao_url, descricao_versao "
            "FROM colecao ORDER BY id"
        ),
        "membros": (
            "SELECT id, colecao_id, nome, descricao_pt, descricao_url, "
            "descricao_versao FROM colecao_membros ORDER BY id"
        ),
        "eras": (
            "SELECT id, colecao_id, membro_id, nome, sigla, diamantes, "
            "conquistada, descricao FROM colecao_eras ORDER BY id"
        ),
        "eventos": (
            "SELECT id, colecao_id, membro_id, nome, sigla, marcadores, "
            "conquistada, descricao FROM colecao_eventos ORDER BY id"
        ),
        "historico": (
            "SELECT id, colecao_id, membro_id, tipo, registro_id, nome, nivel, "
            "conquistada_em FROM colecao_historico_conquistas ORDER BY id"
        ),
    }
    tabelas = {}
    with conn() as connection:
        with connection, connection.cursor() as cursor:
            for tabela, consulta in consultas.items():
                cursor.execute(consulta)
                colunas = [coluna.name for coluna in cursor.description]
                tabelas[tabela] = [
                    dict(zip(colunas, linha)) for linha in cursor.fetchall()
                ]
    return serializar_backup(tabelas)


def _instante_utc(valor):
    instante = (
        valor
        if isinstance(valor, datetime)
        else datetime.fromisoformat(valor)
    )
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(timezone.utc)


def restaurar_backup(pacote):
    tabelas = pacote["tabelas"]
    adicionados = {
        "cards": 0,
        "membros": 0,
        "eras": 0,
        "eventos": 0,
        "historico": 0,
    }
    ids_colecoes = {}
    ids_membros = {}
    ids_registros = {"era": {}, "evento": {}}

    with conn() as connection:
        with connection:
            with connection.cursor() as cursor:
                for card in tabelas["colecao"]:
                    cursor.execute(
                        "INSERT INTO colecao "
                        "(bot, grupo, idol, categoria, prioridade, total, possuo, "
                        "image_url, descricao_pt, descricao_url, descricao_versao) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (owner_id, bot, grupo, idol) DO NOTHING "
                        "RETURNING id",
                        (
                            card["bot"], card["grupo"], card["idol"],
                            card["categoria"], card["prioridade"], card["total"],
                            card["possuo"], card["image_url"], card["descricao_pt"],
                            card["descricao_url"], card["descricao_versao"],
                        ),
                    )
                    resultado = cursor.fetchone()
                    if resultado:
                        colecao_id = int(resultado[0])
                        adicionados["cards"] += 1
                    else:
                        cursor.execute(
                            "SELECT id FROM colecao "
                            "WHERE bot=%s AND grupo=%s AND idol=%s",
                            (card["bot"], card["grupo"], card["idol"]),
                        )
                        existente = cursor.fetchone()
                        if not existente:
                            raise RuntimeError(
                                "Não foi possível localizar o card após a mesclagem."
                            )
                        colecao_id = int(existente[0])
                    ids_colecoes[card["id"]] = colecao_id

                colecoes_destino = sorted(set(ids_colecoes.values()))
                membros_existentes = {}
                if colecoes_destino:
                    cursor.execute(
                        "SELECT id FROM colecao WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
                        (colecoes_destino,),
                    )
                    cursor.fetchall()
                    cursor.execute(
                        "SELECT id, colecao_id, nome FROM colecao_membros "
                        "WHERE colecao_id=ANY(%s) ORDER BY id",
                        (colecoes_destino,),
                    )
                    for membro_id, colecao_id, nome in cursor.fetchall():
                        membros_existentes.setdefault(
                            (int(colecao_id), str(nome)), []
                        ).append(int(membro_id))
                membros_processados = {}
                for membro in tabelas["membros"]:
                    colecao_id = ids_colecoes[membro["colecao_id"]]
                    chave = (colecao_id, membro["nome"])
                    ocorrencia = membros_processados.get(chave, 0)
                    membros_processados[chave] = ocorrencia + 1
                    ids_existentes = membros_existentes.setdefault(chave, [])
                    if ocorrencia < len(ids_existentes):
                        membro_id = ids_existentes[ocorrencia]
                    else:
                        cursor.execute(
                            "INSERT INTO colecao_membros "
                            "(colecao_id, nome, descricao_pt, descricao_url, "
                            "descricao_versao) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                            (
                                colecao_id, membro["nome"], membro["descricao_pt"],
                                membro["descricao_url"], membro["descricao_versao"],
                            ),
                        )
                        membro_id = int(cursor.fetchone()[0])
                        ids_existentes.append(membro_id)
                        adicionados["membros"] += 1
                    ids_membros[membro["id"]] = membro_id

                for tabela, tipo, coluna_quantidade in (
                    ("eras", "era", "diamantes"),
                    ("eventos", "evento", "marcadores"),
                ):
                    nome_tabela = (
                        "colecao_eras" if tipo == "era" else "colecao_eventos"
                    )
                    colunas = (
                        "id, colecao_id, membro_id, nome, sigla, diamantes, "
                        "conquistada, descricao"
                        if tipo == "era"
                        else (
                            "id, colecao_id, membro_id, nome, sigla, marcadores, "
                            "conquistada, descricao"
                        )
                    )
                    cursor.execute(
                        f"SELECT {colunas} FROM {nome_tabela} "
                        "WHERE colecao_id=ANY(%s) ORDER BY id",
                        (colecoes_destino,),
                    )
                    existentes = {}
                    for registro in cursor.fetchall():
                        (
                            registro_id, colecao_id, membro_id, nome, sigla,
                            quantidade, conquistada, descricao,
                        ) = registro
                        chave = (
                            int(colecao_id),
                            int(membro_id) if membro_id is not None else None,
                            str(nome), sigla, int(quantidade),
                            bool(conquistada), descricao or "",
                        )
                        existentes.setdefault(chave, []).append(int(registro_id))

                    registros_processados = {}
                    for registro in tabelas[tabela]:
                        colecao_id = ids_colecoes[registro["colecao_id"]]
                        membro_id = (
                            ids_membros[registro["membro_id"]]
                            if registro["membro_id"] is not None
                            else None
                        )
                        chave = (
                            colecao_id, membro_id, registro["nome"],
                            registro["sigla"], registro[coluna_quantidade],
                            registro["conquistada"], registro["descricao"] or "",
                        )
                        ocorrencia = registros_processados.get(chave, 0)
                        registros_processados[chave] = ocorrencia + 1
                        ids_existentes = existentes.setdefault(chave, [])
                        if ocorrencia < len(ids_existentes):
                            registro_id = ids_existentes[ocorrencia]
                        else:
                            if tipo == "era":
                                cursor.execute(
                                    "INSERT INTO colecao_eras "
                                    "(colecao_id, membro_id, nome, sigla, diamantes, "
                                    "conquistada, descricao) "
                                    "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                    (
                                        colecao_id, membro_id, registro["nome"],
                                        registro["sigla"], registro["diamantes"],
                                        registro["conquistada"],
                                        registro["descricao"] or "",
                                    ),
                                )
                            else:
                                cursor.execute(
                                    "INSERT INTO colecao_eventos "
                                    "(colecao_id, membro_id, nome, sigla, marcadores, "
                                    "conquistada, descricao) "
                                    "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                    (
                                        colecao_id, membro_id, registro["nome"],
                                        registro["sigla"], registro["marcadores"],
                                        registro["conquistada"],
                                        registro["descricao"] or "",
                                    ),
                                )
                            registro_id = int(cursor.fetchone()[0])
                            ids_existentes.append(registro_id)
                            adicionados[tabela] += 1
                        ids_registros[tipo][registro["id"]] = registro_id

                cursor.execute(
                    "SELECT tipo, registro_id FROM colecao_historico_conquistas"
                )
                ids_historico_existentes = {
                    (tipo, int(registro_id))
                    for tipo, registro_id in cursor.fetchall()
                }
                cursor.execute(
                    "SELECT colecao_id, membro_id, tipo, nome, nivel, conquistada_em "
                    "FROM colecao_historico_conquistas "
                    "WHERE colecao_id=ANY(%s)",
                    (colecoes_destino,),
                )
                historico_existente = {}
                for (
                    colecao_id, membro_id, tipo, nome, nivel, conquistada_em
                ) in cursor.fetchall():
                    chave = (
                        int(colecao_id),
                        int(membro_id) if membro_id is not None else None,
                        tipo, nome, int(nivel), _instante_utc(conquistada_em),
                    )
                    historico_existente.setdefault(chave, []).append(True)
                historico_processado = {}
                for conquista in tabelas["historico"]:
                    colecao_id = ids_colecoes[conquista["colecao_id"]]
                    membro_id = (
                        ids_membros[conquista["membro_id"]]
                        if conquista["membro_id"] is not None
                        else None
                    )
                    conquistada_em = _instante_utc(conquista["conquistada_em"])
                    chave = (
                        colecao_id, membro_id, conquista["tipo"],
                        conquista["nome"], conquista["nivel"], conquistada_em,
                    )
                    ocorrencia = historico_processado.get(chave, 0)
                    historico_processado[chave] = ocorrencia + 1
                    existentes = historico_existente.setdefault(chave, [])
                    if ocorrencia < len(existentes):
                        continue
                    registro_id = ids_registros[conquista["tipo"]].get(
                        conquista["registro_id"]
                    )
                    if (
                        registro_id is not None
                        and (conquista["tipo"], registro_id)
                        in ids_historico_existentes
                    ):
                        continue
                    if registro_id is None:
                        registro_id = -abs(conquista["id"])
                        while (conquista["tipo"], registro_id) in ids_historico_existentes:
                            registro_id -= 1
                    cursor.execute(
                        "INSERT INTO colecao_historico_conquistas "
                        "(colecao_id, membro_id, tipo, registro_id, nome, nivel, "
                        "conquistada_em) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (
                            colecao_id, membro_id, conquista["tipo"], registro_id,
                            conquista["nome"], conquista["nivel"], conquistada_em,
                        ),
                    )
                    existentes.append(True)
                    ids_historico_existentes.add((conquista["tipo"], registro_id))
                    adicionados["historico"] += 1

    return adicionados


def texto_navegacao(chave):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO[chave][idioma]


def texto_painel(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO[chave][idioma].format(**valores)


def texto_detalhe(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["detalhe"][idioma][chave].format(**valores)


def descricao_para_idioma(texto, original_ingles=None):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    if idioma == IDIOMAS[0]:
        if original_ingles:
            return traduzir_descricao_ptbr(original_ingles), False
        return texto, False
    if idioma == "English":
        if original_ingles:
            return original_ingles, True
        return traduzir_descricao(texto, "pt-BR|en"), False
    if original_ingles:
        return traduzir_descricao(original_ingles, "en|es"), False
    return traduzir_descricao(texto, "pt-BR|es"), False


def texto_autenticacao(chave):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["autenticacao"][idioma][chave]


def texto_cadastro(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["cadastro"][idioma][chave].format(**valores)


def texto_tabela(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["tabela"][idioma][chave].format(**valores)


def texto_fotos(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["fotos"][idioma][chave].format(**valores)


def texto_importacao(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["importacao"][idioma][chave].format(**valores)


def texto_backup(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["backup"][idioma][chave].format(**valores)


def preservar_estado_abas():
    estado = st.session_state.setdefault("_estado_widgets_abas", {})
    prefixos = (
        "p_",
        "t_",
        "f_",
        "pendencias_",
        "bot_imp",
        "collection_table_editor_",
    )
    for chave in st.session_state:
        if chave.startswith(prefixos) and chave not in {"f_banco", "f_prio"}:
            estado[chave] = copy.deepcopy(st.session_state[chave])
    st.session_state["_estado_widgets_abas"] = estado


def restaurar_estado_aba(prefixos):
    estado = st.session_state.get("_estado_widgets_abas", {})
    for chave, valor in estado.items():
        if chave.startswith(prefixos) and chave not in st.session_state:
            st.session_state[chave] = valor


def criar_abas(rotulos):
    callback = inspect.signature(st.tabs).parameters.get("on_change")
    if callback and "WidgetCallback" in str(callback.annotation):
        return st.tabs(rotulos, on_change=preservar_estado_abas)
    return st.tabs(rotulos)


def aba_deve_renderizar(aba):
    return getattr(aba, "open", None) is not False


def recuperar_csv_enviado(arquivo, chave):
    if arquivo is not None:
        st.session_state[chave] = (arquivo.name, arquivo.getvalue())
        return arquivo, False
    arquivo_preservado = st.session_state.get(chave)
    if arquivo_preservado is None:
        return None, False
    return io.BytesIO(arquivo_preservado[1]), True


def limpar_csv_preservado():
    st.session_state.pop("_csv_banco_preservado", None)
    st.session_state.pop("_csv_prio_preservado", None)
    st.session_state["_csv_upload_generation"] = (
        st.session_state.get("_csv_upload_generation", 0) + 1
    )


def texto_sistema(chave, **valores):
    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    return TRADUCOES_NAVEGACAO["sistema"][idioma][chave].format(**valores)


def seletor_idioma():
    st.session_state.setdefault("idioma_interface", IDIOMAS[0])
    nomes_idiomas = {
        IDIOMAS[0]: "Português",
        IDIOMAS[1]: "English",
        IDIOMAS[2]: "Español",
    }
    st.segmented_control(
        texto_navegacao("label_idioma"),
        options=IDIOMAS,
        format_func=nomes_idiomas.get,
        selection_mode="single",
        key="idioma_interface",
        label_visibility="collapsed",
        width="stretch",
        wrap=True,
    )


def mostrar_como_usar():
    @st.dialog(texto_autenticacao("titulo_ajuda"))
    def dialog_ajuda():
        st.markdown(texto_autenticacao("ajuda_intro"))
        st.markdown(f"### {texto_autenticacao('ajuda_comecar')}")
        st.markdown(
            f"1. {texto_autenticacao('ajuda_passo_1')}\n"
            f"2. {texto_autenticacao('ajuda_passo_2')}\n"
            f"3. {texto_autenticacao('ajuda_passo_3')}"
        )
        st.info(texto_autenticacao("ajuda_csv_sem_obrigacao"))
        st.markdown(f"### {texto_autenticacao('ajuda_csv_titulo')}")
        st.markdown(texto_autenticacao("ajuda_csv_explicacao"))
        st.markdown(texto_autenticacao("ajuda_csv_importacao"))

    dialog_ajuda()


def mostrar_configuracoes_conta(nome, email, avatar_html):
    @st.dialog(
        texto_navegacao("configuracoes_conta"),
        width="large",
        position="center",
    )
    def dialog_configuracoes():
        st.markdown(
            '<div class="account-menu__identity">'
            f'{avatar_html}<div><strong>{esc(nome)}</strong>'
            f'<span>{esc(email)}</span></div></div>',
            unsafe_allow_html=True,
        )
        st.caption(texto_navegacao("label_idioma"))
        seletor_idioma()
        st.divider()
        st.subheader(texto_backup("titulo"))
        st.caption(texto_backup("descricao"))
        try:
            dados_backup = coletar_backup()
        except ValueError as erro:
            st.error(texto_backup("erro_exportacao", erro=erro))
        except psycopg2.Error as erro:
            st.error(texto_backup("erro_exportacao", erro=erro))
        else:
            st.download_button(
                texto_backup("baixar"),
                data=dados_backup,
                file_name=(
                    "binderlog-backup-"
                    f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.json"
                ),
                mime="application/json",
                width="stretch",
                key="download_full_backup",
            )
        arquivo_backup = st.file_uploader(
            texto_backup("enviar"),
            type=["json"],
            key="restore_full_backup_file",
            max_upload_size=25,
        )
        if arquivo_backup is not None:
            try:
                pacote = validar_backup(arquivo_backup.getvalue())
            except ValueError as erro:
                st.error(texto_backup("erro_arquivo", erro=erro))
            else:
                tabelas_backup = pacote["tabelas"]
                st.caption(
                    texto_backup(
                        "previa",
                        cards=len(tabelas_backup["colecao"]),
                        membros=len(tabelas_backup["membros"]),
                        eras=len(tabelas_backup["eras"]),
                        eventos=len(tabelas_backup["eventos"]),
                        historico=len(tabelas_backup["historico"]),
                    )
                )
                st.info(texto_backup("aviso"))
                if st.button(
                    texto_backup("restaurar"),
                    type="primary",
                    width="stretch",
                    key="restore_full_backup",
                ):
                    try:
                        resultado = restaurar_backup(pacote)
                    except (psycopg2.Error, RuntimeError) as erro:
                        st.error(
                            texto_backup("erro_restauracao", erro=erro)
                        )
                    else:
                        st.success(texto_backup("restaurado", **resultado))
                        st.rerun(scope="app")
        st.divider()
        if st.button(
            texto_navegacao("sair_conta"),
            key="account_dialog_logout",
            width="stretch",
        ):
            st.logout()

    dialog_configuracoes()


def renderizar_tela_login(auth_configurada):
    with st.container(key="login_screen"):
        visual, formulario = st.columns(
            [1.12, 0.88], gap="large", vertical_alignment="center"
        )
        with visual:
            with st.container(key="login_visual"):
                st.markdown(
                    '<div class="login-art">'
                    '<div class="login-art__brand">'
                    '<span class="login-art__logo">💿</span>'
                    '<span>BinderLog</span>'
                    '</div>'
                    '<div class="login-art__stage" aria-hidden="true">'
                    '<span class="login-orbit login-orbit--one"></span>'
                    '<span class="login-orbit login-orbit--two"></span>'
                    '<span class="login-spark login-spark--one">✦</span>'
                    '<span class="login-spark login-spark--two">✧</span>'
                    '<div class="login-vinyl"><span></span></div>'
                    '<div class="login-mini-card login-mini-card--back">'
                    '<span>ERA</span><b>✦</b></div>'
                    '<div class="login-mini-card login-mini-card--front">'
                    '<span>MY COLLECTION</span><b>♥</b></div>'
                    '</div>'
                    f'<div class="login-art__eyebrow">{esc(texto_autenticacao("login_eyebrow"))}</div>'
                    f'<h2>{esc(texto_autenticacao("login_art_title"))}</h2>'
                    f'<p>{esc(texto_autenticacao("login_art_copy"))}</p>'
                    '<div class="login-art__features">'
                    f'<span><i>✦</i>{esc(texto_autenticacao("login_feature_cards"))}</span>'
                    f'<span><i>✧</i>{esc(texto_autenticacao("login_feature_eras"))}</span>'
                    f'<span><i>◌</i>{esc(texto_autenticacao("login_feature_progress"))}</span>'
                    '</div>'
                    '</div>',
                    unsafe_allow_html=True,
                )
        with formulario:
            with st.container(key="login_form"):
                seletor_idioma()
                st.markdown(
                    '<div class="login-form__intro">'
                    f'<span>{esc(texto_autenticacao("login_form_eyebrow"))}</span>'
                    f'<h1>{esc(texto_autenticacao("login_title"))}</h1>'
                    f'<p>{esc(texto_autenticacao("login_copy"))}</p>'
                    '</div>',
                    unsafe_allow_html=True,
                )
                if auth_configurada:
                    if st.button(
                        texto_autenticacao("entrar_google"),
                        type="primary",
                        width="stretch",
                        key="login_google",
                    ):
                        st.login()
                    st.markdown(
                        '<div class="login-secure-note">'
                        f'<span>🔒</span>{esc(texto_autenticacao("login_secure_note"))}'
                        '</div>',
                        unsafe_allow_html=True,
                    )
                    if st.button(
                        texto_autenticacao("como_usar"),
                        width="stretch",
                        key="como_usar_site",
                    ):
                        mostrar_como_usar()
                else:
                    st.error(texto_autenticacao("auth_nao_configurada"))


def autenticar_usuario():
    estado_login = getattr(st.user, "is_logged_in", None)
    if estado_login is None:
        renderizar_tela_login(auth_configurada=False)
        st.stop()

    if not estado_login:
        renderizar_tela_login(auth_configurada=True)
        st.stop()

    email = str(st.user.get("email", "")).strip().casefold()
    user_sub = str(st.user.get("sub", "")).strip()
    if not email or not user_sub or st.user.get("email_verified") is not True:
        st.error(texto_autenticacao("identidade_google_invalida"))
        if st.button(texto_autenticacao("sair")):
            st.logout()
        st.stop()

    owner_email = str(_secret("OWNER_EMAIL") or "").strip().casefold()
    if not owner_email:
        st.error(texto_autenticacao("owner_email_ausente"))
        st.stop()

    st.session_state["authenticated_user_sub"] = user_sub
    st.session_state["authenticated_user_email"] = email
    st.session_state["owner_email"] = owner_email
    st.session_state["authenticated_user_name"] = (
        str(st.user.get("name", "")).strip() or email.split("@", 1)[0]
    )
    st.session_state["authenticated_user_picture"] = str(
        st.user.get("picture", "")
    ).strip()


def sigla_evento(nome):
    palavras = re.findall(r"\w+", str(nome), flags=re.UNICODE)
    return "".join(palavra[0] for palavra in palavras).upper()


def eh_happy_birthday(nome):
    return re.sub(r"[^a-z]", "", str(nome).casefold()) == "happybirthday"


def marcadores_evento(nome):
    return 2 if eh_happy_birthday(nome) else 1


def era_conquistada(diamantes, conquistada=False):
    return int(diamantes) >= 3 or bool(conquistada)


def era_estilo(bot):
    bot_normalizado = str(bot).strip().casefold()
    if bot_normalizado in ("aeri", "jisoo"):
        return "stars"
    if bot_normalizado in ("felix", "haewon"):
        return "five_point_stars"
    if bot_normalizado == "hanbin":
        return "white_hearts"
    return "diamonds"


def era_visual(nivel, bot):
    nivel = int(nivel)
    estilo = era_estilo(bot)
    if estilo == "stars":
        return ("✦" * nivel) + f" {nivel}s"
    if estilo == "five_point_stars":
        return ("⭐" * nivel) + f" {nivel}s"
    if estilo == "white_hearts":
        return ("🤍" * nivel) + f" {nivel}h"
    return ("💎" * nivel) + f" {nivel}d"


def diamantes_faltantes(diamantes):
    atual = int(diamantes)
    return [nivel for nivel in (2, 3) if nivel > atual]


def texto_diamantes_faltantes(diamantes):
    faltantes = diamantes_faltantes(diamantes)
    if not faltantes:
        return texto_detalhe("nada_faltando")

    idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
    atual = int(diamantes)

    if len(faltantes) == 1:
        if idioma == "Português (Brasil)":
            return f"Tenho {atual}d; falta apenas a {faltantes[0]}d"
        if idioma == "English":
            return f"I have {atual}d; missing only {faltantes[0]}d"
        return f"Tengo {atual}d; solo falta la {faltantes[0]}d"

    if idioma == "Português (Brasil)":
        return f"Tenho {atual}d; faltam a 2d e a 3d"
    if idioma == "English":
        return f"I have {atual}d; missing 2d and 3d"
    return f"Tengo {atual}d; faltan las 2d y 3d"


def icone_evento(nome):
    termo = re.sub(r"[^a-z0-9]", "", str(nome).casefold())
    icones = (
        (("birthday", "aniversario"), "🎂"),
        (("airport", "flight", "aviation"), "✈️"),
        (("autumn", "fall"), "🍂"),
        (("booster",), "🚀"),
        (("barbie",), "💄"),
        (("cocacola", "coke"), "🥤"),
        (("coquette",), "🎀"),
        (("frostyfriends", "frosty"), "☃️"),
        (("fansign", "signing", "autograph"), "✍️"),
        (("fanmeeting", "meetandgreet"), "🫶"),
        (("ken",), "🧢"),
        (("kofi",), "☕"),
        (("lunar", "moon", "chinese"), "🌙"),
        (("lucky", "clover"), "🍀"),
        (("lightstick",), "🔦"),
        (("minive",), "🐰"),
        (("olens",), "👁️"),
        (("oreo",), "🍪"),
        (("pets", "pet", "animal"), "🐾"),
        (("pride",), "🏳️‍🌈"),
        (("school",), "🏫"),
        (("spring",), "🌸"),
        (("ships", "ship", "relationship", "relacionamento", "casal"), "💕"),
        (("sleepover", "pajama"), "🌙"),
        (("sugarpop",), "🍭"),
        (("squidgames",), "🦑"),
        (("sanrio",), "🎀"),
        (("sanvalentin", "valentine"), "💘"),
        (("sportsworld", "sport"), "🏅"),
        (("skzoo",), "🐾"),
        (("taco",), "🌮"),
        (("verano", "summer"), "☀️"),
        (("winter",), "❄️"),
        (("christmas", "xmas"), "🎄"),
        (("halloween",), "🎃"),
    )
    return next((icone for termos, icone in icones
                 if any(termo_evento in termo for termo_evento in termos)), "📅")


def _normalizar_nome_grupo(nome):
    return re.sub(r"[^a-z0-9]", "", str(nome).casefold())


# Schema setup is global; data backfills follow RLS and are cached per account.
@st.cache_resource
def init_db():
    run("""CREATE TABLE IF NOT EXISTS binderlog_migrations (
        versao INTEGER PRIMARY KEY,
        aplicada_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    run("INSERT INTO binderlog_migrations (versao) "
        "VALUES (1) ON CONFLICT (versao) DO NOTHING")
    run("""CREATE TABLE IF NOT EXISTS colecao (
        id SERIAL PRIMARY KEY,
        owner_id TEXT,
        bot TEXT NOT NULL,
        grupo TEXT NOT NULL DEFAULT '',
        idol TEXT NOT NULL,
        categoria TEXT DEFAULT 'Grupo',
        prioridade TEXT DEFAULT 'Média',
        total INTEGER NOT NULL DEFAULT 0,
        possuo INTEGER NOT NULL DEFAULT 0,
        image_url TEXT,
        descricao_pt TEXT,
        descricao_url TEXT,
        descricao_versao INTEGER NOT NULL DEFAULT 0)""")
    run("ALTER TABLE colecao ADD COLUMN IF NOT EXISTS owner_id TEXT")
    run("ALTER TABLE colecao ADD COLUMN IF NOT EXISTS image_url TEXT")
    run("ALTER TABLE colecao ADD COLUMN IF NOT EXISTS descricao_pt TEXT")
    run("ALTER TABLE colecao ADD COLUMN IF NOT EXISTS descricao_url TEXT")
    run("ALTER TABLE colecao ADD COLUMN IF NOT EXISTS descricao_versao "
        "INTEGER NOT NULL DEFAULT 0")
    run(
        "ALTER TABLE colecao ALTER COLUMN owner_id "
        "SET DEFAULT current_setting('binderlog.user_sub')"
    )
    run(
        "ALTER TABLE colecao DROP CONSTRAINT IF EXISTS "
        "colecao_bot_grupo_idol_key"
    )
    run(
        "CREATE UNIQUE INDEX IF NOT EXISTS colecao_owner_bot_grupo_idol_idx "
        "ON colecao (owner_id, bot, grupo, idol)"
    )
    run("""CREATE TABLE IF NOT EXISTS colecao_membros (
        id SERIAL PRIMARY KEY,
        colecao_id INTEGER NOT NULL REFERENCES colecao(id) ON DELETE CASCADE,
        nome TEXT NOT NULL,
        descricao_pt TEXT,
        descricao_url TEXT,
        descricao_versao INTEGER NOT NULL DEFAULT 0)""")
    run("ALTER TABLE colecao_membros ADD COLUMN IF NOT EXISTS descricao_pt TEXT")
    run("ALTER TABLE colecao_membros ADD COLUMN IF NOT EXISTS descricao_url TEXT")
    run("ALTER TABLE colecao_membros ADD COLUMN IF NOT EXISTS descricao_versao "
        "INTEGER NOT NULL DEFAULT 0")
    run("""CREATE TABLE IF NOT EXISTS colecao_eras (
        id SERIAL PRIMARY KEY,
        colecao_id INTEGER NOT NULL REFERENCES colecao(id) ON DELETE CASCADE,
        membro_id INTEGER REFERENCES colecao_membros(id) ON DELETE CASCADE,
        nome TEXT NOT NULL,
        sigla TEXT NOT NULL DEFAULT '',
        diamantes INTEGER NOT NULL DEFAULT 1,
        descricao TEXT NOT NULL DEFAULT '')""")
    run("ALTER TABLE colecao_eras ADD COLUMN IF NOT EXISTS membro_id "
        "INTEGER REFERENCES colecao_membros(id) ON DELETE CASCADE")
    run("ALTER TABLE colecao_eras ADD COLUMN IF NOT EXISTS sigla TEXT NOT NULL DEFAULT ''")
    run("ALTER TABLE colecao_eras ADD COLUMN IF NOT EXISTS diamantes INTEGER NOT NULL DEFAULT 1")
    run("ALTER TABLE colecao_eras ADD COLUMN IF NOT EXISTS conquistada BOOLEAN NOT NULL DEFAULT FALSE")
    run("ALTER TABLE colecao_eras ADD COLUMN IF NOT EXISTS descricao TEXT")
    run("""CREATE TABLE IF NOT EXISTS colecao_eventos (
        id SERIAL PRIMARY KEY,
        colecao_id INTEGER NOT NULL REFERENCES colecao(id) ON DELETE CASCADE,
        membro_id INTEGER REFERENCES colecao_membros(id) ON DELETE CASCADE,
        nome TEXT NOT NULL,
        sigla TEXT NOT NULL DEFAULT '',
        marcadores INTEGER NOT NULL DEFAULT 1,
        descricao TEXT NOT NULL DEFAULT '')""")
    run("ALTER TABLE colecao_eventos ADD COLUMN IF NOT EXISTS membro_id "
        "INTEGER REFERENCES colecao_membros(id) ON DELETE CASCADE")
    run("ALTER TABLE colecao_eventos ADD COLUMN IF NOT EXISTS sigla TEXT NOT NULL DEFAULT ''")
    run("ALTER TABLE colecao_eventos ADD COLUMN IF NOT EXISTS marcadores INTEGER NOT NULL DEFAULT 1")
    run("ALTER TABLE colecao_eventos ADD COLUMN IF NOT EXISTS conquistada BOOLEAN NOT NULL DEFAULT FALSE")
    run("ALTER TABLE colecao_eventos ADD COLUMN IF NOT EXISTS descricao TEXT")
    run("UPDATE colecao SET "
        "total=GREATEST(0, COALESCE(total, 0)), "
        "possuo=GREATEST(0, COALESCE(possuo, 0))")
    run("UPDATE colecao SET possuo=LEAST(possuo, total)")
    run("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'colecao_quantidades_validas'
            ) THEN
                ALTER TABLE colecao
                ADD CONSTRAINT colecao_quantidades_validas
                CHECK (total >= 0 AND possuo >= 0 AND possuo <= total);
            END IF;
        END $$;
    """)
    run("""CREATE TABLE IF NOT EXISTS colecao_historico_conquistas (
        id SERIAL PRIMARY KEY,
        colecao_id INTEGER NOT NULL REFERENCES colecao(id) ON DELETE CASCADE,
        membro_id INTEGER REFERENCES colecao_membros(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL,
        registro_id INTEGER NOT NULL,
        nome TEXT NOT NULL,
        nivel INTEGER NOT NULL DEFAULT 1,
        conquistada_em TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP)""")

    politica_colecao = (
        "owner_id = current_setting('binderlog.user_sub', true) OR "
        "(owner_id IS NULL AND "
        "current_setting('binderlog.user_email', true) = "
        "current_setting('binderlog.owner_email', true))"
    )
    for tabela in (
        "colecao",
        "colecao_membros",
        "colecao_eras",
        "colecao_eventos",
        "colecao_historico_conquistas",
    ):
        run(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY")
        run(f"DROP POLICY IF EXISTS binderlog_user_isolation ON {tabela}")
        condicao = (
            politica_colecao
            if tabela == "colecao"
            else "EXISTS (SELECT 1 FROM colecao c WHERE c.id = colecao_id)"
        )
        run(
            f"CREATE POLICY binderlog_user_isolation ON {tabela} "
            f"USING ({condicao}) WITH CHECK ({condicao})"
        )

    return True


@st.cache_resource
def migrar_dados_usuario(user_sub):
    if user_sub != st.session_state.get("authenticated_user_sub"):
        raise RuntimeError("The migration user does not match the authenticated session.")

    eventos = q("SELECT id, nome, sigla FROM colecao_eventos")
    siglas_atualizadas = [
        (sigla_evento(evento.nome), int(evento.id))
        for evento in eventos.itertuples()
        if evento.sigla != sigla_evento(evento.nome)
    ]
    if siglas_atualizadas:
        run_many("UPDATE colecao_eventos SET sigla=? WHERE id=?", siglas_atualizadas)
    eventos_para_marcadores = q("SELECT id, nome FROM colecao_eventos")
    marcadores_atualizados = [
        (marcadores_evento(evento.nome), int(evento.id))
        for evento in eventos_para_marcadores.itertuples()
    ]
    if marcadores_atualizados:
        run_many("UPDATE colecao_eventos SET marcadores=? WHERE id=?", marcadores_atualizados)
    eras = q("SELECT id, nome, sigla FROM colecao_eras")
    siglas_eras_atualizadas = [
        (sigla_evento(era.nome), int(era.id))
        for era in eras.itertuples()
        if era.sigla != sigla_evento(era.nome)
    ]
    if siglas_eras_atualizadas:
        run_many("UPDATE colecao_eras SET sigla=? WHERE id=?", siglas_eras_atualizadas)
    run("UPDATE colecao_eras SET conquistada=TRUE WHERE diamantes>=3 AND conquistada=FALSE")
    eras_conquistadas = q(
        "SELECT id, colecao_id, membro_id, nome, diamantes FROM colecao_eras "
        "WHERE conquistada=TRUE"
    )
    if not eras_conquistadas.empty:
        ids_eras = [int(era_id) for era_id in eras_conquistadas["id"]]
        historico_existente = q(
            "SELECT registro_id FROM colecao_historico_conquistas "
            "WHERE tipo='era' AND registro_id=ANY(?)",
            (ids_eras,),
        )
        ids_no_historico = {
            int(registro_id) for registro_id in historico_existente["registro_id"]
        }
        novos_registros = [
            (
                int(era.colecao_id),
                era.membro_id,
                "era",
                int(era.id),
                era.nome,
                int(era.diamantes),
            )
            for era in eras_conquistadas.itertuples()
            if int(era.id) not in ids_no_historico
        ]
        if novos_registros:
            run_many(
                "INSERT INTO colecao_historico_conquistas "
                "(colecao_id, membro_id, tipo, registro_id, nome, nivel) "
                "VALUES (?,?,?,?,?,?)",
                novos_registros,
            )
    eventos_conquistados = q(
        "SELECT id, colecao_id, membro_id, nome, marcadores "
        "FROM colecao_eventos WHERE conquistada=TRUE"
    )
    if not eventos_conquistados.empty:
        ids_eventos = [int(evento_id) for evento_id in eventos_conquistados["id"]]
        historico_existente = q(
            "SELECT registro_id FROM colecao_historico_conquistas "
            "WHERE tipo='evento' AND registro_id=ANY(?)",
            (ids_eventos,),
        )
        ids_no_historico = {
            int(registro_id) for registro_id in historico_existente["registro_id"]
        }
        novos_registros = [
            (
                int(evento.colecao_id),
                evento.membro_id,
                "evento",
                int(evento.id),
                evento.nome,
                int(evento.marcadores),
            )
            for evento in eventos_conquistados.itertuples()
            if int(evento.id) not in ids_no_historico
        ]
        if novos_registros:
            run_many(
                "INSERT INTO colecao_historico_conquistas "
                "(colecao_id, membro_id, tipo, registro_id, nome, nivel) "
                "VALUES (?,?,?,?,?,?)",
                novos_registros,
            )
    try:
        run("UPDATE colecao SET idol=? WHERE idol IN ('Todos os membros', '-')",
            (GRUPO_COMPLETO,))
    except psycopg2.IntegrityError:
        pass
    return True


def reivindicar_colecao_existente():
    if st.session_state.get("_colecao_existente_verificada"):
        return
    email = st.session_state["authenticated_user_email"]
    if email == st.session_state["owner_email"]:
        run(
            "UPDATE colecao SET owner_id=? WHERE owner_id IS NULL",
            (st.session_state["authenticated_user_sub"],),
        )
    st.session_state["_colecao_existente_verificada"] = True


# ---------------------------------------------------------------- Visual
CSS_DIR = Path(__file__).resolve().parent / "css"
app_css = (CSS_DIR / "app.css").read_text(encoding="utf-8")
st.markdown(
    f"<style>{app_css}</style>",
    unsafe_allow_html=True,
)

autenticar_usuario()
init_db()
reivindicar_colecao_existente()
migrar_dados_usuario(st.session_state["authenticated_user_sub"])


# ---------------------------------------------------------------- Busca de imagens
# Idols que aparecem como "Solo" ou em subunidades: grupo principal usado na busca
PESSOA_GRUPO = {
    "miyeon": "(G)I-DLE", "chungha": "I.O.I", "eunbi": "IZ*ONE", "yiren": "EVERGLOW",
    "taeyeon": "Girls' Generation", "yoona": "Girls' Generation",
    "taeyong": "NCT", "seulgi": "Red Velvet", "wendy": "Red Velvet",
    "irene": "Red Velvet", "joy": "Red Velvet", "jiwoo": "KARD", "somin": "KARD",
    "jonghyun": "SHINee", "yeji": "ITZY", "jurin asaya": "XG",
}
PESSOA_ALIAS_BUSCA = {"eunbi": "Kwon Eunbi", "jurin asaya": "Jurin"}
ALIAS_GRUPO = {
    "snsd": "Girls' Generation", "(g)i-dle": "(G)I-DLE", "i-dle": "(G)I-DLE",
    "nct u": "NCT U", "nct127": "NCT 127", "tts": "Girls' Generation-TTS",
    "triples": "tripleS", "got the beat": "GOT the Beat",
}
def _url(x):
    return url_imagem_segura(x)


def contexto(idol, grupo):
    """Devolve (tipo, nome, grupo_para_busca).
    grupo   -> idol "-" (coleção do grupo todo): busca a foto do grupo
    solista -> linhas SOLO: busca o idol como solista (grupo de origem só ajuda a achar a pessoa)
    pessoa  -> membro dentro do próprio grupo"""
    idol = "" if idol is None or pd.isna(idol) else str(idol).strip()
    grupo = "" if grupo is None or pd.isna(grupo) else str(grupo).strip()
    if idol in (GRUPO_COMPLETO, "Todos os membros", "-"):
        return "grupo", grupo, ALIAS_GRUPO.get(grupo.casefold(), grupo)
    base = re.sub(r"\s+\d+$", "", idol).strip()
    solo = grupo.casefold() == "solo"
    g = PESSOA_GRUPO.get(base.casefold(), "") if solo else (
        ALIAS_GRUPO.get(grupo.casefold(), grupo) or PESSOA_GRUPO.get(base.casefold(), "")
    )
    return ("solista" if solo else "pessoa"), base, g or ""


def _termos_busca_imagem(tipo, base, grupo):
    if tipo == "grupo":
        return [grupo]
    nomes = list(dict.fromkeys(
        (base, PESSOA_ALIAS_BUSCA.get(base.casefold(), base))
    ))
    termos = []
    for nome in nomes:
        if tipo == "solista":
            termos.append(f"{nome} Soloist")
        if grupo and grupo.casefold() != "solo":
            termos.extend((f"{grupo} {nome}", f"{nome} {grupo}"))
        termos.append(nome)
    return list(dict.fromkeys(termo.strip() for termo in termos if termo.strip()))


class KpoppingUnavailable(requests.RequestException):
    def __init__(self, status_code):
        self.status_code = status_code
        self.cooldown = 86400 if status_code == 403 else 3600
        super().__init__(
            f"kpopping.com respondeu HTTP {status_code}; essa fonte foi pausada."
        )


class _KpoppingImageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        atributos = dict(attrs)
        src = (atributos.get("data-src") or atributos.get("data-lazy-src")
               or atributos.get("src", ""))
        srcset = atributos.get("srcset", "")
        if srcset:
            src = srcset.split(",")[-1].strip().split(" ")[0] or src
        if src:
            self.images.append((src, atributos.get("alt", "")))


@st.cache_data(ttl=86400, show_spinner=False)
def _imagens_kpopping(tipo, base, grupo):
    alvo = grupo if tipo == "grupo" else PESSOA_ALIAS_BUSCA.get(base.casefold(), base)
    alvo_normalizado = _normalizar_nome_grupo(alvo)
    membros_grupo = []
    if tipo == "grupo":
        membros_grupo, _ = buscar_integrantes_kprofiles(grupo)

    paginas = []
    if tipo == "grupo":
        slug = quote(grupo, safe="")
        paginas.append(("https://kpopping.com/profiles/group/" + slug, None))
    paginas.extend(
        ("https://kpopping.com/search", {"query": termo})
        for termo in _termos_busca_imagem(tipo, base, grupo)[:3]
    )

    imagens = []
    for url, parametros in paginas:
        resposta = requests.get(
            url,
            params=parametros,
            headers={
                "User-Agent": "BinderLog/1.0 (+https://github.com/lylyizhere/BinderLog)"
            },
            timeout=20,
        )
        if resposta.status_code in (403, 429):
            raise KpoppingUnavailable(resposta.status_code)
        if resposta.status_code == 404:
            continue
        resposta.raise_for_status()
        parser = _KpoppingImageParser()
        parser.feed(resposta.text)
        for src, alt in parser.images:
            imagem_url = urljoin(resposta.url, src)
            contexto_imagem = f"{alt} {imagem_url}"
            nome_normalizado = _normalizar_nome_grupo(contexto_imagem)
            if (
                not imagem_url.startswith("https://")
                or alvo_normalizado not in nome_normalizado
            ):
                continue
            if tipo == "grupo" and any(
                nome_aparece_em_texto(membro, contexto_imagem)
                for membro in membros_grupo
            ):
                continue
            if any(
                termo in nome_normalizado
                for termo in ("logo", "flag", "symbol", "signature", "map", "avatar")
            ):
                continue
            if imagem_url not in imagens:
                imagens.append(imagem_url)
        if imagens:
            break
    return imagens[:12]


def buscar_candidatas(tipo, base, grupo):
    """Busca primeiro no KProfiles e usa kpopping.com como alternativa."""
    candidatas = []
    erros = []
    try:
        candidatas.extend(buscar_imagens_kprofiles(
            tipo,
            base,
            grupo,
            PESSOA_ALIAS_BUSCA.get(base.casefold(), base),
            _termos_busca_imagem(tipo, base, grupo),
            PESSOA_ALIAS_BUSCA,
        ))
    except KProfilesRateLimited:
        raise
    except (requests.RequestException, ValueError) as erro:
        erros.append(f"KProfiles: {erro}")
    if not candidatas and time.time() >= st.session_state.get(
        "kpopping_fotos_cooldown_ate", 0
    ):
        try:
            candidatas.extend(_imagens_kpopping(tipo, base, grupo))
        except KpoppingUnavailable as erro:
            st.session_state["kpopping_fotos_cooldown_ate"] = (
                time.time() + erro.cooldown
            )
            erros.append(f"kpopping.com: {erro}")
        except KProfilesRateLimited:
            raise
        except (requests.RequestException, ValueError, KeyError, TypeError) as erro:
            erros.append(f"kpopping.com: {erro}")
    if candidatas:
        return list(dict.fromkeys(candidatas))
    if erros:
        raise RuntimeError("Não foi possível pesquisar imagens. " + " | ".join(erros))
    return []


def atualizar_descricao_card(card_id, idol, grupo):
    tipo, base, grupo_busca = contexto(idol, grupo)
    perfil_local = buscar_resumo_local(tipo, base, grupo_busca)
    if perfil_local:
        perfil = {
            "descricao": perfil_local["summary"],
            "url": FONTE_RESUMO_LOCAL,
        }
    else:
        perfil = buscar_perfil_kprofiles(
            tipo,
            base,
            grupo_busca,
            PESSOA_ALIAS_BUSCA.get(base.casefold(), base),
            _termos_busca_imagem(tipo, base, grupo_busca),
            VERSAO_CACHE_PERFIL,
        )
    guardar_descricao_original("card", card_id, perfil["descricao"], perfil["url"])
    try:
        traducao = traduzir_descricao_ptbr(perfil["descricao"])
    except (requests.RequestException, ValueError):
        guardar_descricao_original("card", card_id, perfil["descricao"], perfil["url"])
        raise
    run(
        "UPDATE colecao SET descricao_pt=?, descricao_url=?, descricao_versao=? WHERE id=?",
        (traducao, perfil["url"], VERSAO_DESCRICAO, int(card_id)),
    )
    return traducao, perfil["url"]


def atualizar_descricao_membro(membro_id, nome, grupo):
    tipo, base, grupo_busca = contexto(nome, grupo)
    perfil_local = buscar_resumo_local(tipo, base, grupo_busca)
    if perfil_local:
        perfil = {
            "descricao": perfil_local["summary"],
            "url": FONTE_RESUMO_LOCAL,
        }
    else:
        perfil = buscar_perfil_kprofiles(
            tipo,
            base,
            grupo_busca,
            PESSOA_ALIAS_BUSCA.get(base.casefold(), base),
            _termos_busca_imagem(tipo, base, grupo_busca),
            VERSAO_CACHE_PERFIL,
        )
    guardar_descricao_original("membro", membro_id, perfil["descricao"], perfil["url"])
    try:
        traducao = traduzir_descricao_ptbr(perfil["descricao"])
    except (requests.RequestException, ValueError):
        guardar_descricao_original(
            "membro", membro_id, perfil["descricao"], perfil["url"]
        )
        raise
    run(
        "UPDATE colecao_membros SET descricao_pt=?, descricao_url=?, descricao_versao=? "
        "WHERE id=?",
        (traducao, perfil["url"], VERSAO_DESCRICAO, int(membro_id)),
    )
    return traducao, perfil["url"]


def guardar_descricao_original(tipo, id_, descricao, url):
    descricoes = st.session_state.setdefault("descricoes_originais", {})
    descricoes[(tipo, int(id_))] = (descricao, url)


def descricao_original(tipo, id_):
    descricoes = st.session_state.setdefault("descricoes_originais", {})
    return descricoes.get((tipo, int(id_)))


def _tentativas_descricao():
    return st.session_state.setdefault("tentativas_descricoes", {})


def _chave_tentativa_descricao(tipo, id_):
    return tipo, int(id_), VERSAO_DESCRICAO


def descricao_pode_carregar(tipo, id_):
    tentativas = _tentativas_descricao()
    chave = _chave_tentativa_descricao(tipo, id_)
    agora = time.time()
    if tentativas.get(chave, 0) > agora:
        return False
    tentativas.pop(chave, None)
    return True


def registrar_falha_descricao(tipo, id_):
    _tentativas_descricao()[_chave_tentativa_descricao(tipo, id_)] = time.time() + 900


def registrar_sucesso_descricao(tipo, id_):
    _tentativas_descricao().pop(_chave_tentativa_descricao(tipo, id_), None)


def escolher(cands, usadas, atual=None):
    """Próxima candidata (depois da atual) que nenhum outro card está usando."""
    if not cands:
        return None
    i = cands.index(atual) if atual in cands else -1
    for u in cands[i + 1:] + cands[:i + 1]:
        if u not in usadas and u != atual:
            return u
    return None


def trocar_foto(id_, idol, grupo, atual=None):
    """Busca e salva uma foto diferente das já usadas em outros cards."""
    tipo, base, g = contexto(idol, grupo)
    cands = buscar_candidatas(tipo, base, g)
    outras = q("SELECT image_url FROM colecao WHERE id != ? AND image_url IS NOT NULL", (int(id_),))
    nova = escolher(cands, set(outras["image_url"]), atual)
    if nova:
        run("UPDATE colecao SET image_url=? WHERE id=?", (nova, int(id_)))
    return nova


UPSERT = """INSERT INTO colecao (bot, grupo, idol, categoria, prioridade, total, possuo)
    VALUES (?,?,?,?,?,?,?)
    ON CONFLICT (owner_id, bot, grupo, idol) DO UPDATE SET
        categoria=excluded.categoria, prioridade=excluded.prioridade,
        total=excluded.total,
        possuo=LEAST(
            excluded.possuo,
            GREATEST(
                0,
                excluded.total
                - (SELECT COUNT(*) FROM colecao_eras
                   WHERE colecao_id=colecao.id AND conquistada=TRUE)
                - (SELECT COUNT(*) FROM colecao_eventos
                   WHERE colecao_id=colecao.id AND conquistada=TRUE)
            )
        )"""


# ---------------------------------------------------------------- Importação Garam
def ordenar(df, ordem):
    df = df.copy()
    # "Grupo completo" é ordenado pelo nome do grupo
    df["_nome"] = df.apply(lambda r: r["grupo"] if r["idol"] == GRUPO_COMPLETO else r["idol"], axis=1)
    df["_nome"] = df["_nome"].str.casefold()
    df["_grupo"] = df["grupo"].str.casefold()
    if ordem == "Idol (A–Z)":
        df = df.sort_values(["_nome", "_grupo"])
    elif ordem == "Grupo (A–Z)":
        df = df.sort_values(["_grupo", "_nome"])
    elif ordem == "Menor progresso":
        df = df.sort_values(["progresso", "_nome"])
    elif ordem == "Maior progresso":
        df = df.sort_values(["progresso", "_nome"], ascending=[False, True])
    elif ordem == "Mais cartas faltando":
        coluna_faltantes = (
            "faltam_total" if "faltam_total" in df.columns else "faltam"
        )
        df = df.sort_values([coluna_faltantes, "_nome"], ascending=[False, True])
    else:
        ordem_p = {p: i for i, p in enumerate(PRIORIDADES)}
        df["_p"] = df["prioridade"].map(ordem_p)
        df = df.sort_values(["_p", "_nome"])
    return df.drop(columns=[c for c in ["_nome", "_grupo", "_p"] if c in df.columns])


def pct(parte, total):
    return float(parte) / float(total) * 100 if total else 0.0


def ring(v, sm=False):
    v = max(0, min(100, v))
    faixa = int(round(v / 10) * 10)
    return f'<div class="ring{" sm" if sm else ""} ring-p{faixa}"><b>{v:.0f}%</b></div>'


def barra(v):
    faixa = int(round(max(0, min(100, v)) / 10) * 10)
    return f'<div class="bar"><span class="bar-p{faixa}"></span></div>'


def card_html(r):
    nome = r.grupo if r.idol == GRUPO_COMPLETO else r.idol
    grupo = esc(r.grupo or "—")
    conclusao = " complete" if r.progresso >= 100 else ""
    badges = (f'<span class="bg">{grupo}</span>'
              f'<span class="bp{conclusao}">{r.progresso:.0f}%</span>')
    foto = _url(r.url_foto)
    if foto:
        ph = f'<div class="ph"><img src="{esc(foto, quote=True)}" referrerpolicy="no-referrer" loading="lazy">{badges}</div>'
    else:
        h = sum(map(ord, r.grupo or "x")) % 360
        ini = "".join(w[0] for w in nome.replace("-", " ").split()[:2]).upper() or "?"
        paleta = int(round(h / 30) * 30) % 360
        ph = (f'<div class="ph empty ph-p{paleta}">'
              f'<span class="ini">{esc(ini)}</span>{badges}</div>')
    return ph + f'<div class="nm">{esc(nome)}</div>'


# ---------------------------------------------------------------- Ações
def ajustar(id_, delta):
    run(
        "UPDATE colecao c SET possuo=GREATEST(0, LEAST("
        "c.total - "
        "(SELECT COUNT(*) FROM colecao_eras WHERE colecao_id=c.id AND conquistada=TRUE) - "
        "(SELECT COUNT(*) FROM colecao_eventos WHERE colecao_id=c.id AND conquistada=TRUE), "
        "c.possuo + ?)) WHERE c.id=?",
        (int(delta), int(id_)),
    )


def selecionar_bot(nome):
    st.session_state["bot_sel"] = nome
    st.session_state["n_cards"] = 12


def mostrar_mais():
    st.session_state["n_cards"] = st.session_state.get("n_cards", 12) + 12


def limpar_filtros_painel():
    st.session_state.pop("p_busca", None)
    st.session_state.pop("p_ordem", None)
    st.session_state.pop("p_prio", None)
    st.session_state.pop("p_status", None)
    st.session_state["n_cards"] = 12


def adicionar_evento(card_id, membro_id=None):
    chave_membro = membro_id if membro_id is not None else "card"
    prefixo = f"evento_{card_id}_{chave_membro}"
    chave_nome = f"{prefixo}_nome"
    nome = st.session_state.get(chave_nome, "").strip()
    chave_erro = f"{prefixo}_erro"
    if not nome:
        st.session_state[chave_erro] = "nome_evento_obrigatorio"
        return

    marcador = marcadores_evento(nome)
    q(
        "INSERT INTO colecao_eventos "
        "(colecao_id, membro_id, nome, sigla, marcadores, conquistada) "
        "VALUES (?,?,?,?,?,FALSE) RETURNING id",
        (int(card_id), membro_id, nome, sigla_evento(nome), marcador),
    )
    st.session_state[chave_nome] = ""
    st.session_state[f"{prefixo}_marcadores"] = 1
    st.session_state.pop(chave_erro, None)


def atualizar_era(era_id, nome, diamantes, conquistada):
    if nome.strip():
        conquistada = era_conquistada(diamantes, conquistada)
        anterior = q(
            "SELECT colecao_id, membro_id, conquistada FROM colecao_eras WHERE id=?",
            (int(era_id),),
        )
        run(
            "UPDATE colecao_eras SET nome=?, sigla=?, diamantes=?, conquistada=? WHERE id=?",
            (nome.strip(), sigla_evento(nome), int(diamantes), bool(conquistada), int(era_id)),
        )
        if conquistada and not anterior.empty and not bool(anterior.iloc[0]["conquistada"]):
            registrar_conquista(
                "era",
                int(anterior.iloc[0]["colecao_id"]),
                anterior.iloc[0]["membro_id"],
                int(era_id),
                nome.strip(),
                int(diamantes),
            )


def atualizar_evento(evento_id, nome, marcadores, conquistada):
    if nome.strip():
        marcadores = marcadores_evento(nome)
        anterior = q(
            "SELECT colecao_id, membro_id, conquistada FROM colecao_eventos WHERE id=?",
            (int(evento_id),),
        )
        run(
            "UPDATE colecao_eventos SET nome=?, sigla=?, marcadores=?, conquistada=? WHERE id=?",
            (nome.strip(), sigla_evento(nome), int(marcadores), bool(conquistada), int(evento_id)),
        )
        if conquistada and not anterior.empty and not bool(anterior.iloc[0]["conquistada"]):
            registrar_conquista(
                "evento",
                int(anterior.iloc[0]["colecao_id"]),
                anterior.iloc[0]["membro_id"],
                int(evento_id),
                nome.strip(),
                int(marcadores),
            )


def excluir_era(era_id):
    run("DELETE FROM colecao_eras WHERE id=?", (int(era_id),))


def excluir_evento(evento_id):
    run("DELETE FROM colecao_eventos WHERE id=?", (int(evento_id),))


def registrar_conquista(tipo, colecao_id, membro_id, registro_id, nome, nivel):
    existente = q(
        "SELECT id FROM colecao_historico_conquistas "
        "WHERE tipo=? AND registro_id=? LIMIT 1",
        (tipo, int(registro_id)),
    )
    if existente.empty:
        run(
            "INSERT INTO colecao_historico_conquistas "
            "(colecao_id, membro_id, tipo, registro_id, nome, nivel) "
            "VALUES (?,?,?,?,?,?)",
            (int(colecao_id), membro_id, tipo, int(registro_id), nome, int(nivel)),
        )


def renderizar_eras_eventos(card_id, membro_id=None, nome_membro=None):
    card_bot = q("SELECT bot FROM colecao WHERE id=?", (int(card_id),))
    bot = str(card_bot.iloc[0]["bot"]) if not card_bot.empty else ""
    sufixo = membro_id if membro_id is not None else "card"
    filtro_membro = "AND membro_id IS NOT DISTINCT FROM ?"
    parametros = (int(card_id), membro_id)
    eras = q("SELECT id, nome, sigla, diamantes, conquistada FROM colecao_eras "
             f"WHERE colecao_id=? {filtro_membro} ORDER BY id", parametros)
    eventos = q("SELECT id, nome, sigla, marcadores, conquistada FROM colecao_eventos "
                f"WHERE colecao_id=? {filtro_membro} ORDER BY id", parametros)
    total_diamantes = sum(int(era.diamantes) for era in eras.itertuples())
    total_marcadores = sum(int(evento.marcadores) for evento in eventos.itertuples())
    resumo_eras = (
        f"{total_diamantes}✦"
        if era_estilo(bot) == "stars"
        else (
            f"{total_diamantes}⭐"
            if era_estilo(bot) == "five_point_stars"
            else (
                f"{total_diamantes}🤍"
                if era_estilo(bot) == "white_hearts"
                else texto_detalhe("diamantes_contagem", quantidade=total_diamantes)
            )
        )
    )
    resumo = texto_detalhe(
        "resumo_registros",
        eras=texto_detalhe("eras_contagem", quantidade=len(eras)),
        diamantes=resumo_eras,
        eventos=texto_detalhe("eventos_contagem", quantidade=len(eventos)),
        marcadores=total_marcadores,
        rotulo_marcadores=texto_detalhe("marcadores"),
    )
    titulo = f"👤 {nome_membro} · {resumo}" if nome_membro else resumo

    if nome_membro:
        with st.expander(titulo, expanded=False):
            _renderizar_formularios_card(card_id, membro_id, sufixo, eras, eventos, resumo, bot)
    else:
        _renderizar_formularios_card(card_id, membro_id, sufixo, eras, eventos, resumo, bot)


def _renderizar_formularios_card(card_id, membro_id, sufixo, eras, eventos, resumo, bot=""):
    st.caption(f"{texto_detalhe('resumo')}: {resumo}")
    eras_faltando = int(sum(
        not era_conquistada(era.diamantes, era.conquistada)
        for era in eras.itertuples()
    )) if not eras.empty else 0
    eventos_faltando = int((~eventos["conquistada"].fillna(False)).sum()) if not eventos.empty else 0
    c1, c2 = st.columns(2)
    with c1:
        st.caption(
            texto_detalhe("nada_faltando")
            if eras_faltando == 0
            else texto_detalhe("falta_era", quantidade=eras_faltando)
        )
    with c2:
        st.caption(
            texto_detalhe("nada_faltando")
            if eventos_faltando == 0
            else texto_detalhe("falta_evento", quantidade=eventos_faltando)
        )
    col_eras, col_eventos = st.columns(2, gap="large")
    with col_eras:
        st.subheader(texto_detalhe("eras"))
        st.caption(texto_painel("conquista_conta_progresso"))
        with st.form(f"form_era_{card_id}_{sufixo}", clear_on_submit=True):
            nome_era = st.text_input(texto_detalhe("nome_era"))
            sigla_era = sigla_evento(nome_era)
            st.caption(texto_detalhe("sigla_gerada", sigla=sigla_era or "—"))
            diamantes_era = st.selectbox(
                texto_detalhe("diamantes_era"), [1, 2, 3],
                format_func=lambda n: era_visual(n, bot),
                key=f"diamantes_era_{card_id}_{sufixo}",
            )
            enviar_era = st.form_submit_button(
                texto_detalhe("adicionar_era"), type="primary"
            )
        if enviar_era:
            if not nome_era.strip():
                st.error(texto_detalhe("nome_sigla_era_obrigatorios"))
            else:
                q("INSERT INTO colecao_eras "
                    "(colecao_id, membro_id, nome, sigla, diamantes, conquistada) "
                    "VALUES (?,?,?,?,?,?) RETURNING id",
                    (int(card_id), membro_id, nome_era.strip(), sigla_era.strip(),
                     int(diamantes_era), era_conquistada(diamantes_era)))
                st.rerun()

        if eras.empty:
            st.info(texto_detalhe("nenhuma_era"))
        else:
            for era in eras.itertuples():
                diamantes = era_visual(era.diamantes, bot)
                conquistada = era_conquistada(era.diamantes, era.conquistada)
                estado = texto_detalhe("conquistada") if conquistada else texto_detalhe("faltando")
                with st.container(border=True):
                    st.markdown(f"{'✅' if conquistada else '⭕'} **{esc(era.nome)}** · `{esc(era.sigla)}` · {diamantes} · {estado}")
                    if not conquistada:
                        if era_estilo(bot) in ("stars", "five_point_stars"):
                            faltantes = diamantes_faltantes(era.diamantes)
                            if len(faltantes) == 1:
                                st.caption(f"Tenho {era.diamantes}s; falta apenas a {faltantes[0]}s")
                            else:
                                st.caption(f"Tenho {era.diamantes}s; faltam a 2s e a 3s")
                        elif era_estilo(bot) == "white_hearts":
                            faltantes = diamantes_faltantes(era.diamantes)
                            if len(faltantes) == 1:
                                st.caption(f"Tenho {era.diamantes}h; falta apenas a {faltantes[0]}h")
                            else:
                                st.caption(f"Tenho {era.diamantes}h; faltam a 2h e a 3h")
                        else:
                            st.caption(texto_diamantes_faltantes(era.diamantes))
                    with st.expander(texto_detalhe("editar")):
                        nome = st.text_input(texto_detalhe("nome_era"), value=era.nome, key=f"era_nome_{era.id}")
                        st.caption(texto_detalhe("sigla_gerada", sigla=sigla_evento(nome) or "—"))
                        n_diamantes = st.selectbox(texto_detalhe("diamantes_era"), [1, 2, 3],
                                                   index=int(era.diamantes) - 1,
                                                   format_func=lambda n: era_visual(n, bot),
                                                   key=f"era_diamantes_{era.id}")
                        conquistada_automatica = int(n_diamantes) >= 3
                        conquistada = st.checkbox(
                            texto_detalhe("conquistada"),
                            value=era_conquistada(n_diamantes, era.conquistada),
                            key=f"era_conquistada_{era.id}",
                            disabled=conquistada_automatica,
                        )
                        c_salvar, c_excluir = st.columns(2)
                        c_salvar.button(texto_detalhe("editar"), key=f"era_salvar_{era.id}",
                                        on_click=atualizar_era,
                                        args=(era.id, nome, n_diamantes, conquistada))
                        c_excluir.button(texto_detalhe("excluir"), key=f"era_excluir_{era.id}",
                                         on_click=excluir_era, args=(era.id,))

    with col_eventos:
        st.subheader(texto_detalhe("eventos"))
        st.caption(texto_painel("conquista_conta_progresso"))
        chave_membro = membro_id if membro_id is not None else "card"
        prefixo_evento = f"evento_{card_id}_{chave_membro}"
        chave_nome_evento = f"{prefixo_evento}_nome"
        nome_evento = st.text_input(
            texto_detalhe("nome_evento"), key=chave_nome_evento
        )
        sigla_gerada = sigla_evento(nome_evento)
        st.caption(texto_detalhe("sigla_gerada", sigla=sigla_gerada or "—"))
        if eh_happy_birthday(nome_evento):
            st.caption(texto_detalhe("marcadores_evento", quantidade=2))
        else:
            st.caption(texto_detalhe("um_marcador"))
        chave_erro = f"{prefixo_evento}_erro"
        if st.session_state.get(chave_erro):
            st.error(texto_detalhe(st.session_state[chave_erro]))
        st.button(
            texto_detalhe("adicionar_evento"),
            key=f"adicionar_{prefixo_evento}",
            type="primary",
            on_click=adicionar_evento,
            args=(int(card_id), membro_id),
        )

        if eventos.empty:
            st.info(texto_detalhe("nenhum_evento"))
        else:
            for evento in eventos.itertuples():
                estado = texto_detalhe("conquistada") if bool(evento.conquistada) else texto_detalhe("faltando")
                with st.container(border=True):
                    st.markdown(
                        f"{'✅' if bool(evento.conquistada) else '⭕'} "
                        f"{icone_evento(evento.nome)} **{esc(evento.nome)}** · "
                        f"`{esc(evento.sigla)}` · "
                        f"{texto_detalhe('marcadores_evento', quantidade=int(evento.marcadores))} · "
                        f"{estado}"
                    )
                    with st.expander(texto_detalhe("editar")):
                        nome = st.text_input(texto_detalhe("nome_evento"), value=evento.nome,
                                             key=f"evento_nome_{evento.id}")
                        marcadores = marcadores_evento(nome)
                        if marcadores == 2:
                            st.caption(texto_detalhe("marcadores_evento", quantidade=2))
                        else:
                            st.caption(texto_detalhe("um_marcador"))
                        conquistada = st.checkbox(
                            texto_detalhe("conquistada"),
                            value=bool(evento.conquistada),
                            key=f"evento_conquistada_{evento.id}",
                        )
                        c_salvar, c_excluir = st.columns(2)
                        c_salvar.button(texto_detalhe("editar"), key=f"evento_salvar_{evento.id}",
                                        on_click=atualizar_evento,
                                        args=(evento.id, nome, marcadores, conquistada))
                        c_excluir.button(texto_detalhe("excluir"), key=f"evento_excluir_{evento.id}",
                                         on_click=excluir_evento, args=(evento.id,))


def solicitar_adicionar_colecao():
    st.session_state["abrir_adicionar_colecao"] = True


def dialog_adicionar():
    @st.dialog(texto_cadastro("titulo"))
    def dialog_formulario():
        with st.container(key="add_collection_dialog"):
            idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
            traducoes = TRADUCOES_NAVEGACAO["cadastro"][idioma]
            with st.form("novo", clear_on_submit=True):
                idol = st.text_input(texto_cadastro("idol_solista"))
                grupo = st.text_input(texto_cadastro("grupo_ou_solo"))
                bot = st.selectbox(texto_cadastro("bot"), BOTS)
                c4, c5 = st.columns(2)
                cat = c4.selectbox(
                    texto_cadastro("categoria"),
                    CATEGORIAS,
                    format_func=traducoes["categorias"].get,
                )
                prio = c5.selectbox(
                    texto_cadastro("prioridade"),
                    PRIORIDADES,
                    index=1,
                    format_func=traducoes["prioridades"].get,
                )
                c6, c7 = st.columns(2)
                total = c6.number_input(
                    texto_cadastro("total_cartas"), min_value=0, value=0
                )
                possuo = c7.number_input(
                    texto_cadastro("quantidade_possuo"), min_value=0, value=0
                )
                if st.form_submit_button(texto_cadastro("adicionar"), type="primary"):
                    if not idol.strip():
                        st.error(texto_cadastro("informe_nome"))
                    elif possuo > total:
                        st.error(texto_cadastro("possuo_maior_total"))
                    else:
                        try:
                            run("INSERT INTO colecao (bot, grupo, idol, categoria, prioridade, total, possuo) "
                                "VALUES (?,?,?,?,?,?,?)",
                                (bot, grupo.strip(), idol.strip(), cat, prio, int(total), int(possuo)))
                            st.rerun()
                        except psycopg2.IntegrityError:
                            st.error(
                                texto_cadastro(
                                    "ja_existe",
                                    idol=idol,
                                    grupo=grupo,
                                    bot=bot,
                                    aba=texto_navegacao("aba_tabela"),
                                )
                            )
                        except psycopg2.Error as erro:
                            st.error(
                                texto_sistema(
                                    "erro_operacao",
                                    erro=str(erro).splitlines()[0],
                                )
                            )

    dialog_formulario()


def dialog_gerenciar_colecoes():
    @st.dialog(texto_painel("gerenciar_colecoes"))
    def dialog_formulario():
        with st.container(key="manage_collections_dialog"):
            bot_confirmar = st.session_state.get("confirmar_exclusao_bot")
            grupo_confirmar = st.session_state.get("confirmar_exclusao_grupo")
            if grupo_confirmar:
                bot_grupo, nome_grupo = grupo_confirmar
                quantidade = int(
                    (
                        (df_all["bot"] == bot_grupo)
                        & (df_all["grupo"] == nome_grupo)
                    ).sum()
                )
                st.warning(
                    texto_painel(
                        "confirmar_exclusao_grupo",
                        quantidade=quantidade,
                        grupo=esc(nome_grupo),
                        bot=esc(bot_grupo),
                    )
                )
                c_confirmar, c_cancelar = st.columns(2)
                if c_confirmar.button(
                    texto_painel("confirmar"),
                    type="primary",
                    width="stretch",
                ):
                    run(
                        "DELETE FROM colecao WHERE bot=? AND grupo=?",
                        (bot_grupo, nome_grupo),
                    )
                    st.session_state.pop("confirmar_exclusao_grupo", None)
                    st.rerun(scope="app")
                if c_cancelar.button(
                    texto_painel("cancelar"),
                    width="stretch",
                ):
                    st.session_state.pop("confirmar_exclusao_grupo", None)
                    st.rerun()
                return

            if bot_confirmar:
                st.warning(
                    texto_painel("confirmar_exclusao", bot=esc(bot_confirmar))
                )
                c_confirmar, c_cancelar = st.columns(2)
                if c_confirmar.button(
                    texto_painel("confirmar"),
                    type="primary",
                    width="stretch",
                ):
                    run("DELETE FROM colecao WHERE bot=?", (bot_confirmar,))
                    st.session_state.pop("confirmar_exclusao_bot", None)
                    st.session_state["bot_sel"] = texto_painel("todos")
                    st.rerun(scope="app")
                if c_cancelar.button(
                    texto_painel("cancelar"),
                    width="stretch",
                ):
                    st.session_state.pop("confirmar_exclusao_bot", None)
                    st.rerun()
                return

            bots_ativos = sorted(df_all["bot"].dropna().unique())
            if not bots_ativos:
                st.info(texto_painel("nenhuma_colecao"))
                return

            for bot in bots_ativos:
                quantidade = int((df_all["bot"] == bot).sum())
                c_nome, c_excluir = st.columns([3, 1], vertical_alignment="center")
                c_nome.markdown(
                    f"**{esc(bot)}**  \n"
                    f"{texto_painel('idols_contagem', quantidade=quantidade)}"
                )
                if c_excluir.button(
                    texto_painel("excluir_colecao"),
                    key=f"excluir_colecao_{bot}",
                    width="stretch",
                ):
                    st.session_state["confirmar_exclusao_bot"] = bot
                    st.rerun()

            st.divider()
            st.subheader(texto_painel("excluir_grupo"))
            grupos_normalizados = df_all["grupo"].fillna("").str.strip()
            registros_grupo = df_all[
                grupos_normalizados.ne("")
                & grupos_normalizados.str.casefold().ne("solo")
            ]
            bots_com_grupos = sorted(registros_grupo["bot"].dropna().unique())
            if not bots_com_grupos:
                st.info(texto_painel("nenhum_grupo_para_excluir"))
                return
            bot_grupo = st.selectbox(
                texto_painel("selecionar_bot"),
                bots_com_grupos,
                key="manage_group_bot",
            )
            grupos_bot = sorted(
                registros_grupo.loc[
                    registros_grupo["bot"] == bot_grupo, "grupo"
                ].unique(),
                key=str.casefold,
            )
            grupo = st.selectbox(
                texto_painel("selecionar_grupo"),
                grupos_bot,
                key="manage_group_name",
            )
            quantidade = int(
                (
                    (registros_grupo["bot"] == bot_grupo)
                    & (registros_grupo["grupo"] == grupo)
                ).sum()
            )
            st.caption(
                texto_painel("cards_contagem", quantidade=quantidade)
            )
            if st.button(
                texto_painel("excluir_grupo"),
                key="delete_group_collection",
                width="stretch",
            ):
                st.session_state["confirmar_exclusao_grupo"] = (
                    bot_grupo,
                    grupo,
                )
                st.rerun()

    dialog_formulario()


def dialog_confirmar_exclusao_cards():
    ids = list(st.session_state.get("confirmar_exclusao_cards", []))
    if not ids:
        return

    @st.dialog(texto_tabela("confirmar_exclusao_titulo"))
    def dialog_confirmacao():
        st.warning(texto_tabela("confirmar_exclusao_cards", quantidade=len(ids)))
        c_confirmar, c_cancelar = st.columns(2)
        if c_confirmar.button(
            texto_tabela("confirmar_exclusao"),
            type="primary",
            width="stretch",
        ):
            run_many(
                "DELETE FROM colecao WHERE id=?",
                [(int(card_id),) for card_id in ids],
            )
            st.session_state.pop("confirmar_exclusao_cards", None)
            st.rerun(scope="app")
        if c_cancelar.button(
            texto_tabela("cancelar_exclusao"),
            width="stretch",
        ):
            st.session_state.pop("confirmar_exclusao_cards", None)
            st.rerun()

    dialog_confirmacao()


def dialog_confirmar_conclusao_colecao():
    ids = list(st.session_state.get("confirmar_conclusao_ids", []))
    if not ids:
        return

    @st.dialog(texto_painel("confirmar_conclusao_titulo"))
    def dialog_confirmacao():
        st.warning(texto_painel("confirmar_conclusao"))
        c_confirmar, c_cancelar = st.columns(2)
        if c_confirmar.button(
            texto_painel("confirmar_conclusao"),
            type="primary",
            width="stretch",
        ):
            run(
                "UPDATE colecao c SET possuo=GREATEST(0, c.total "
                "- (SELECT COUNT(*) FROM colecao_eras "
                "WHERE colecao_id=c.id AND conquistada=TRUE) "
                "- (SELECT COUNT(*) FROM colecao_eventos "
                "WHERE colecao_id=c.id AND conquistada=TRUE) "
                ") "
                "WHERE c.id=ANY(?)",
                (ids,),
            )
            st.session_state.pop("confirmar_conclusao_ids", None)
            st.rerun()
        if c_cancelar.button(
            texto_painel("cancelar_conclusao"),
            width="stretch",
        ):
            st.session_state.pop("confirmar_conclusao_ids", None)
            st.rerun()

    dialog_confirmacao()


# ---------------------------------------------------------------- Dados
if st.session_state.pop("tabela_alteracoes_salvas", False):
    st.toast(texto_tabela("alteracoes_salvas"), icon="✅")

df_all = q(
    "SELECT c.id, c.bot, c.grupo, c.idol, c.categoria, c.prioridade, c.total, c.possuo, "
    "COALESCE(e.conquistadas, 0) + COALESCE(v.conquistados, 0) AS possuo_auto, "
    "COALESCE(e.pendentes, 0) + COALESCE(v.pendentes, 0) AS pendencias_registros, "
    "c.image_url, c.descricao_pt, c.descricao_url, c.descricao_versao "
    "FROM colecao c "
    "LEFT JOIN (SELECT colecao_id, "
    "COUNT(*) FILTER (WHERE conquistada=TRUE OR diamantes>=3) AS conquistadas, "
    "COUNT(*) FILTER (WHERE conquistada IS DISTINCT FROM TRUE AND diamantes<3) AS pendentes "
    "FROM colecao_eras GROUP BY colecao_id) e ON e.colecao_id=c.id "
    "LEFT JOIN (SELECT colecao_id, "
    "COUNT(*) FILTER (WHERE conquistada=TRUE) AS conquistados, "
    "COUNT(*) FILTER (WHERE conquistada IS DISTINCT FROM TRUE) AS pendentes "
    "FROM colecao_eventos GROUP BY colecao_id) v ON v.colecao_id=c.id"
)
df_all["total_progresso"] = df_all["total"] + df_all["pendencias_registros"]
df_all["possuo_total"] = [
    quantidade_possuidas(row.total, row.possuo, row.possuo_auto)
    for row in df_all.itertuples()
]
df_all["progresso"] = [
    progresso_colecao(row.total, row.possuo_total, row.pendencias_registros)
    for row in df_all.itertuples()
]
df_all["faltam"] = [
    quantidade_faltante(row.total, row.possuo, row.possuo_auto)
    for row in df_all.itertuples()
]
df_all["faltam_total"] = (
    df_all["total_progresso"] - df_all["possuo_total"]
).clip(lower=0)
df_all["url_foto"] = df_all["image_url"].map(_url)
ORDENS = ["Idol (A–Z)", "Grupo (A–Z)", "Menor progresso", "Maior progresso",
          "Mais cartas faltando", "Prioridade"]

# ---------------------------------------------------------------- Detalhes do card
card_selecionado = st.query_params.get("card")
if card_selecionado:
    try:
        card_selecionado = int(card_selecionado)
    except ValueError:
        st.error(texto_detalhe("card_url_invalido"))
        st.query_params.pop("card", None)
        st.stop()

    selecionado = df_all[df_all["id"] == card_selecionado]
    if selecionado.empty:
        st.warning(texto_detalhe("card_removido"))
        if st.button(texto_detalhe("voltar_painel")):
            st.query_params.pop("card", None)
            st.rerun()
        st.stop()

    card = selecionado.iloc[0]
    if st.button(texto_detalhe("voltar_painel")):
        st.query_params.pop("card", None)
        st.rerun()
    st.title(card["grupo"] if card["idol"] == GRUPO_COMPLETO else card["idol"])
    st.caption(f'{card["grupo"]} · {texto_detalhe("bot")} {card["bot"]}')

    tipo_resumo_card, base_resumo_card, grupo_resumo_card = contexto(
        card["idol"], card["grupo"]
    )
    resumo_local_card = buscar_resumo_local(
        tipo_resumo_card, base_resumo_card, grupo_resumo_card
    )
    descricao_card = card["descricao_pt"]
    fonte_descricao = card["descricao_url"]
    descricao_card_em_ingles = False
    descricao_card_desatualizada = (
        pd.isna(card["descricao_versao"])
        or int(card["descricao_versao"]) < VERSAO_DESCRICAO
        or (
            resumo_local_card is not None
            and card["descricao_url"] != FONTE_RESUMO_LOCAL
        )
    )
    if descricao_card_desatualizada:
        descricao_card = None
        fonte_descricao = None
    original_card = descricao_original("card", card_selecionado)
    if resumo_local_card:
        original_card = (resumo_local_card["summary"], FONTE_RESUMO_LOCAL)
        guardar_descricao_original(
            "card", card_selecionado, resumo_local_card["summary"],
            FONTE_RESUMO_LOCAL,
        )
    if (
        (pd.isna(descricao_card) or not str(descricao_card).strip())
        and original_card
    ):
        descricao_card, fonte_descricao = original_card
        descricao_card_em_ingles = True
    if (
        pd.isna(descricao_card) or not str(descricao_card).strip()
        or descricao_card_desatualizada
    ) and descricao_pode_carregar("card", card_selecionado):
        try:
            with st.spinner(texto_detalhe("buscando_traduzindo")):
                descricao_card, fonte_descricao = atualizar_descricao_card(
                    int(card_selecionado), card["idol"], card["grupo"]
                )
            registrar_sucesso_descricao("card", card_selecionado)
        except MyMemoryRateLimited:
            st.warning(texto_detalhe("traducao_pausada"))
            registrar_falha_descricao("card", card_selecionado)
        except KProfilesRateLimited:
            st.warning(texto_detalhe("kprofiles_pausado"))
            registrar_falha_descricao("card", card_selecionado)
        except (requests.RequestException, ValueError) as erro:
            st.error(texto_detalhe("descricao_indisponivel", erro=erro))
            registrar_falha_descricao("card", card_selecionado)
        original_card = descricao_original("card", card_selecionado)
        if (
            original_card
            and (pd.isna(descricao_card) or not str(descricao_card).strip())
        ):
            descricao_card, fonte_descricao = original_card
            descricao_card_em_ingles = True

    if pd.notna(descricao_card) and str(descricao_card).strip():
        try:
            descricao_card, descricao_card_em_ingles = descricao_para_idioma(
                str(descricao_card),
                original_card[0] if original_card else None,
            )
        except MyMemoryRateLimited:
            st.warning(texto_detalhe("traducao_pausada"))
        except (requests.RequestException, ValueError) as erro:
            st.warning(texto_detalhe("falha_traduzir_resumo", erro=erro))

    coluna_foto, coluna_sobre = st.columns([1, 2], gap="large", vertical_alignment="top")
    with coluna_foto:
        if card["url_foto"]:
            st.markdown(
                f'<div class="detail-photo"><img src="{esc(card["url_foto"], quote=True)}" '
                f'alt="{esc(texto_detalhe("foto_card"), quote=True)}" '
                'referrerpolicy="no-referrer" loading="lazy"></div>',
                unsafe_allow_html=True,
            )
        else:
            st.info(texto_detalhe("sem_foto_card"))
    with coluna_sobre:
        st.subheader(texto_detalhe("sobre"))
        if pd.notna(descricao_card) and str(descricao_card).strip():
            st.write(str(descricao_card))
            if pd.notna(fonte_descricao) and fonte_descricao:
                texto_fonte = (
                    texto_detalhe("fonte_original_ingles")
                    if descricao_card_em_ingles
                    else texto_detalhe("traducao_automatica")
                )
                if fonte_descricao == FONTE_RESUMO_LOCAL:
                    st.caption(f"Fonte: {texto_detalhe('fonte_resumo_local')} · {texto_fonte}")
                else:
                    st.caption(f"Fonte: [KProfiles]({fonte_descricao}) · {texto_fonte}")
        else:
            st.caption(texto_detalhe("resumo_indisponivel"))

    grupo_completo = card["idol"] == GRUPO_COMPLETO
    if grupo_completo:
        membros = q("SELECT id, nome, descricao_pt, descricao_url, descricao_versao "
                    "FROM colecao_membros "
                    "WHERE colecao_id=? ORDER BY nome",
                    (int(card_selecionado),))
        roster_url = None
        roster = None
        st.subheader(texto_detalhe("membros"))
        try:
            with st.spinner(
                texto_detalhe("verificando_membros", grupo=card["grupo"])
            ):
                roster, roster_url = buscar_integrantes_kprofiles(card["grupo"])
            existentes = {
                str(membro.nome).strip().casefold()
                for membro in membros.itertuples()
            }
            novos = [
                nome for nome in roster
                if nome.strip().casefold() not in existentes
            ]
            if novos:
                run_many(
                    "INSERT INTO colecao_membros (colecao_id, nome) VALUES (?,?)",
                    [(int(card_selecionado), nome) for nome in novos],
                )
                membros = q("SELECT id, nome, descricao_pt, descricao_url, descricao_versao "
                            "FROM colecao_membros "
                            "WHERE colecao_id=? ORDER BY nome",
                            (int(card_selecionado),))
        except (requests.RequestException, ValueError) as erro:
            st.warning(texto_detalhe("membros_indisponiveis", erro=erro))
            if st.button(
                texto_detalhe("tentar_novamente"),
                key=f"buscar_membros_{card_selecionado}",
            ):
                st.rerun()

        if roster_url:
            st.markdown(
                f'{texto_detalhe("fonte_conferida")}: [KProfiles]({roster_url})'
            )

        if membros.empty:
            st.info(texto_detalhe("blocos_membros_indisponiveis"))
        else:
            membros_por_nome = {
                str(membro.nome).strip().casefold(): membro
                for membro in membros.itertuples()
            }
            ordem_membros = []
            if roster:
                ordem_membros.extend(
                    membros_por_nome[nome.strip().casefold()]
                    for nome in roster
                    if nome.strip().casefold() in membros_por_nome
                )
                nomes_fonte = {nome.strip().casefold() for nome in roster}
                adicionais = [
                    membro for chave, membro in membros_por_nome.items()
                    if chave not in nomes_fonte
                ]
                if adicionais:
                    st.warning(texto_detalhe("membros_adicionais"))
                    ordem_membros.extend(adicionais)
            else:
                ordem_membros = list(membros.itertuples())

            for indice in range(0, len(ordem_membros), 2):
                colunas_membros = st.columns(2, gap="medium")
                for deslocamento, membro in enumerate(ordem_membros[indice:indice + 2]):
                    with colunas_membros[deslocamento]:
                        with st.container(
                            border=True,
                            key=f"membro_card_{membro.id}",
                        ):
                            st.markdown(
                                f'<div class="member-card__name">{esc(str(membro.nome))}</div>',
                                unsafe_allow_html=True,
                            )
                            descricao_membro = membro.descricao_pt
                            fonte_membro = membro.descricao_url
                            descricao_membro_em_ingles = False
                            descricao_membro_desatualizada = (
                                pd.isna(membro.descricao_versao)
                                or int(membro.descricao_versao) < VERSAO_DESCRICAO
                            )
                            if descricao_membro_desatualizada:
                                descricao_membro = None
                                fonte_membro = None
                            original_membro = descricao_original("membro", membro.id)
                            tipo_resumo_membro, base_resumo_membro, grupo_resumo_membro = (
                                contexto(membro.nome, card["grupo"])
                            )
                            resumo_local_membro = buscar_resumo_local(
                                tipo_resumo_membro,
                                base_resumo_membro,
                                grupo_resumo_membro,
                            )
                            if (
                                resumo_local_membro is not None
                                and membro.descricao_url != FONTE_RESUMO_LOCAL
                            ):
                                descricao_membro = None
                                fonte_membro = None
                            if resumo_local_membro:
                                original_membro = (
                                    resumo_local_membro["summary"],
                                    FONTE_RESUMO_LOCAL,
                                )
                                guardar_descricao_original(
                                    "membro",
                                    membro.id,
                                    resumo_local_membro["summary"],
                                    FONTE_RESUMO_LOCAL,
                                )
                            if (
                                (pd.isna(descricao_membro) or not str(descricao_membro).strip())
                                and original_membro
                            ):
                                descricao_membro, fonte_membro = original_membro
                                descricao_membro_em_ingles = True

                            resumo_vazio = (
                                pd.isna(descricao_membro) or not str(descricao_membro).strip()
                            )
                            pode_buscar = descricao_pode_carregar("membro", membro.id)
                            if resumo_vazio and pode_buscar:
                                if st.button(
                                    texto_detalhe(
                                        "carregar_resumo", membro=str(membro.nome)
                                    ),
                                    key=f"carregar_resumo_membro_{membro.id}",
                                    width="stretch",
                                ):
                                    try:
                                        with st.spinner(
                                            texto_detalhe(
                                                "carregando_resumo", membro=str(membro.nome)
                                            )
                                        ):
                                            descricao_membro, fonte_membro = atualizar_descricao_membro(
                                                int(membro.id), membro.nome, card["grupo"]
                                            )
                                        registrar_sucesso_descricao("membro", membro.id)
                                    except MyMemoryRateLimited:
                                        registrar_falha_descricao("membro", membro.id)
                                        st.warning(texto_detalhe("traducao_pausada"))
                                    except KProfilesRateLimited:
                                        registrar_falha_descricao("membro", membro.id)
                                        st.warning(texto_detalhe("kprofiles_pausado"))
                                    except (requests.RequestException, ValueError) as erro:
                                        registrar_falha_descricao("membro", membro.id)
                                        st.caption(
                                            texto_detalhe(
                                                "resumo_membro_indisponivel",
                                                membro=str(membro.nome),
                                                erro=erro,
                                            )
                                        )
                                    original_membro = descricao_original("membro", membro.id)
                                    if (
                                        original_membro
                                        and (
                                            pd.isna(descricao_membro)
                                            or not str(descricao_membro).strip()
                                        )
                                    ):
                                        descricao_membro, fonte_membro = original_membro
                                        descricao_membro_em_ingles = True
                            elif resumo_vazio:
                                st.caption(
                                    texto_detalhe(
                                        "resumo_temporariamente_indisponivel",
                                        membro=str(membro.nome),
                                    )
                                )

                            if pd.notna(descricao_membro) and str(descricao_membro).strip():
                                try:
                                    descricao_membro, descricao_membro_em_ingles = (
                                        descricao_para_idioma(
                                            str(descricao_membro),
                                            original_membro[0] if original_membro else None,
                                        )
                                    )
                                except MyMemoryRateLimited:
                                    st.warning(texto_detalhe("traducao_pausada"))
                                except (requests.RequestException, ValueError) as erro:
                                    st.warning(
                                        texto_detalhe("falha_traduzir_resumo", erro=erro)
                                    )

                            if pd.notna(descricao_membro) and str(descricao_membro).strip():
                                with st.expander(texto_detalhe("resumo"), expanded=False):
                                    st.markdown(str(descricao_membro))
                                    if pd.notna(fonte_membro) and fonte_membro:
                                        texto_fonte = (
                                            texto_detalhe("fonte_original_ingles")
                                            if descricao_membro_em_ingles
                                            else texto_detalhe("traducao_automatica")
                                        )
                                        if fonte_membro == FONTE_RESUMO_LOCAL:
                                            st.caption(
                                                f"Fonte: {texto_detalhe('fonte_resumo_local')} · "
                                                f"{texto_fonte}"
                                            )
                                        else:
                                            st.caption(
                                                f"Fonte: [KProfiles]({fonte_membro}) · "
                                                f"{texto_fonte}"
                                            )
                            renderizar_eras_eventos(
                                int(card_selecionado), int(membro.id), membro.nome
                            )
        eras_sem_membro = q(
            "SELECT id, nome, sigla, diamantes, conquistada FROM colecao_eras "
            "WHERE colecao_id=? AND membro_id IS NULL ORDER BY id",
            (int(card_selecionado),),
        )
        eventos_sem_membro = q(
            "SELECT id, nome, sigla, marcadores, conquistada FROM colecao_eventos "
            "WHERE colecao_id=? AND membro_id IS NULL ORDER BY id",
            (int(card_selecionado),),
        )
        if not eras_sem_membro.empty or not eventos_sem_membro.empty:
            with st.expander(texto_detalhe("registros_antigos"), expanded=False):
                st.caption(texto_detalhe("registros_anteriores"))
                for era in eras_sem_membro.itertuples():
                    diamantes = era_visual(era.diamantes, card["bot"])
                    conquistada = era_conquistada(era.diamantes, era.conquistada)
                    estado = texto_detalhe("conquistada") if conquistada else texto_detalhe("faltando")
                    st.markdown(f"{'✅' if conquistada else '⭕'} **{esc(era.nome)}** · `{esc(era.sigla)}` · {diamantes} · {estado}")
                    if not conquistada:
                        if era_estilo(card["bot"]) in ("stars", "five_point_stars"):
                            faltantes = diamantes_faltantes(era.diamantes)
                            if len(faltantes) == 1:
                                st.caption(f"Tenho {era.diamantes}s; falta apenas a {faltantes[0]}s")
                            else:
                                st.caption(f"Tenho {era.diamantes}s; faltam a 2s e a 3s")
                        elif era_estilo(card["bot"]) == "white_hearts":
                            faltantes = diamantes_faltantes(era.diamantes)
                            if len(faltantes) == 1:
                                st.caption(f"Tenho {era.diamantes}h; falta apenas a {faltantes[0]}h")
                            else:
                                st.caption(f"Tenho {era.diamantes}h; faltam a 2h e a 3h")
                        else:
                            st.caption(texto_diamantes_faltantes(era.diamantes))
                for evento in eventos_sem_membro.itertuples():
                    estado = texto_detalhe("conquistada") if bool(evento.conquistada) else texto_detalhe("faltando")
                    st.markdown(
                        f"{'✅' if bool(evento.conquistada) else '⭕'} "
                        f"{icone_evento(evento.nome)} **{esc(evento.nome)}** · "
                        f"`{esc(evento.sigla)}` · "
                        f"{texto_detalhe('marcadores_evento', quantidade=int(evento.marcadores))} · {estado}"
                    )
    else:
        renderizar_eras_eventos(int(card_selecionado))
    st.stop()

# ---------------------------------------------------------------- Cabeçalho
def renderizar_cabecalho(tot_g, pos_g, nome_conta, email_conta, foto_conta):
    with st.container(key="app_header"):
        c_tit, c_acoes = st.columns(
            [1, 1.45], vertical_alignment="center"
        )
        c_tit.markdown(
            '<div class="ttl"><div class="logo">💿</div><div><b>BinderLog</b><br>'
            f'<span class="mut">{esc(texto_navegacao("colecao_bots_discord"))}</span>'
            '</div></div>',
            unsafe_allow_html=True,
        )
        if foto_conta.startswith("https://"):
            avatar_html = (
                f'<img src="{esc(foto_conta, quote=True)}" '
                f'alt="{esc(texto_navegacao("foto_perfil"), quote=True)}" '
                'class="avatar-imagem">'
            )
        else:
            iniciais = esc(
                "".join(parte[0] for parte in nome_conta.split()[:2]).upper()
            )
            avatar_html = (
                f'<div aria-label="{esc(texto_navegacao("foto_perfil_indisponivel"), quote=True)}" '
                'class="avatar-iniciais">'
                f'{iniciais}</div>'
            )
        with c_acoes:
            c_pill, c_btn, c_user = st.columns(
                [1, 1, 0.34], vertical_alignment="center"
            )
            c_pill.markdown(
                f'<div class="pill">{ring(pct(pos_g, tot_g), sm=True)} '
                f'{esc(texto_navegacao("progresso_colecao"))}</div>',
                unsafe_allow_html=True,
            )
            c_btn.button(
                texto_navegacao("adicionar_idol_bot"),
                type="primary",
                width="stretch",
                on_click=solicitar_adicionar_colecao,
            )
            with c_user:
                c_foto, c_menu = st.columns(
                    [1.1, 0.9], vertical_alignment="center"
                )
                c_foto.markdown(avatar_html, unsafe_allow_html=True)
                if c_menu.button(
                    "⋮",
                    help=texto_navegacao("configuracoes_conta"),
                    key="account_settings_open",
                    width="stretch",
                ):
                    mostrar_configuracoes_conta(
                        nome_conta, email_conta, avatar_html
                    )


renderizar_cabecalho(
    int(df_all["total_progresso"].sum()),
    int(df_all["possuo_total"].sum()),
    st.session_state["authenticated_user_name"],
    st.session_state["authenticated_user_email"],
    st.session_state.get("authenticated_user_picture", ""),
)
if st.session_state.pop("abrir_adicionar_colecao", False):
    dialog_adicionar()

tab_painel, tab_tabela, tab_fotos, tab_pendencias, tab_imp = criar_abas(
    [
        texto_navegacao("aba_painel"),
        texto_navegacao("aba_tabela"),
        texto_navegacao("aba_fotos"),
        texto_navegacao("aba_pendencias"),
        texto_navegacao("aba_importar_csv"),
    ]
)

# ---------------------------------------------------------------- Painel
if aba_deve_renderizar(tab_painel):
    restaurar_estado_aba("p_")
    with tab_painel:
        if df_all.empty:
            st.info(texto_painel("painel_vazio"))
            if st.button(texto_navegacao("adicionar_idol_bot"), type="primary"):
                dialog_adicionar()
        else:
            bots_ord = [texto_painel("todos")] + sorted(df_all["bot"].unique())
            if st.session_state.get("bot_sel") not in bots_ord:
                st.session_state["bot_sel"] = texto_painel("todos")
            sel = st.session_state["bot_sel"]
            bot_todos = texto_painel("todos")
            base_df = df_all if sel == bot_todos else df_all[df_all["bot"] == sel]
            t, p = (
                int(base_df["total_progresso"].sum()),
                int(base_df["possuo_total"].sum()),
            )
            v = pct(p, t)
            st.markdown(
                f'<div class="hero"><div><div class="lbl">{texto_painel("progresso_geral")}</div>'
                f'<div class="big">{v:.0f}%</div>'
                f'<div class="sub">{texto_painel("cartas_coletadas", possuidas=p, total=t)}'
                f'</div></div>{ring(v)}{barra(v)}</div>',
                unsafe_allow_html=True,
            )

            st.subheader(texto_painel("colecoes_avancadas"))
            bots_com_colecao = sorted(df_all["bot"].dropna().unique())
            for bot in bots_com_colecao:
                st.markdown(f"### {esc(bot)}")
                destaques = (
                    df_all[df_all["bot"] == bot]
                    .sort_values(
                        ["progresso", "faltam_total", "idol"],
                        ascending=[False, True, True],
                        kind="stable",
                    )
                    .head(3)
                )
                colunas_colecoes = st.columns(3, gap="medium")
                for coluna, destaque in zip(colunas_colecoes, destaques.itertuples()):
                    with coluna:
                        with st.container(border=True):
                            nome = (
                                destaque.grupo
                                if destaque.idol == GRUPO_COMPLETO
                                else destaque.idol
                            )
                            if destaque.idol != GRUPO_COMPLETO and destaque.grupo:
                                nome = f"{nome} · {destaque.grupo}"
                            progresso = max(0.0, min(100.0, float(destaque.progresso)))
                            st.markdown(f"**{esc(nome)}**")
                            st.progress(progresso / 100)
                            st.caption(
                                f"{progresso:.0f}% · {int(destaque.possuo_total)} / "
                                f"{int(destaque.total_progresso)} {texto_painel('itens')}"
                            )

            esq, dir_ = st.columns([1, 3], gap="large")
            with esq:
                st.markdown(
                    f'<div class="lbl">{texto_painel("bots")}</div>',
                    unsafe_allow_html=True,
                )
                if st.button(
                    texto_painel("gerenciar_colecoes"),
                    key="gerenciar_colecoes",
                    width="stretch",
                ):
                    dialog_gerenciar_colecoes()
                with st.container(key="botes"):
                    for b in bots_ord:
                        sub = df_all if b == bot_todos else df_all[df_all["bot"] == b]
                        vb = pct(
                            sub["possuo_total"].sum(),
                            sub["total_progresso"].sum(),
                        )
                        st.button(
                            f"{b}  ·  {texto_painel('idols_contagem', quantidade=len(sub))}",
                            key=f"bot_{b}",
                            width="stretch",
                            type="primary" if b == sel else "secondary",
                            on_click=selecionar_bot,
                            args=(b,),
                        )
                        st.markdown(
                            f'<div>{barra(vb)}<div class="brow"><span>'
                            f'{texto_painel("progresso")}</span><b>{vb:.0f}%</b></div></div>',
                            unsafe_allow_html=True,
                        )
            with dir_:
                f1, f2, f3 = st.columns([3, 2, 2])
                busca = f1.text_input(
                    texto_painel("buscar"),
                    placeholder=texto_painel("buscar_idol_grupo"),
                    label_visibility="collapsed",
                    key="p_busca",
                )
                idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
                ordem = f2.selectbox(
                    texto_painel("ordenar"),
                    ORDENS,
                    format_func=TRADUCOES_NAVEGACAO["ordens"][idioma].get,
                    label_visibility="collapsed",
                    key="p_ordem",
                )
                prios = f3.multiselect(
                    texto_painel("prioridade"),
                    PRIORIDADES,
                    format_func=TRADUCOES_NAVEGACAO["prioridades"][idioma].get,
                    placeholder=texto_painel("prioridade"),
                    label_visibility="collapsed",
                    key="p_prio",
                )
                opcoes_status = [
                    texto_painel("status_todos"),
                    texto_painel("status_incompletos"),
                    texto_painel("status_concluidos"),
                    texto_painel("status_sem_foto"),
                ]
                c_status, c_limpar = st.columns([5, 1], vertical_alignment="bottom")
                status_visivel = c_status.segmented_control(
                    texto_painel("status"),
                    opcoes_status,
                    default=texto_painel("status_todos"),
                    key="p_status",
                )
                c_limpar.button(
                    texto_painel("limpar_filtros"),
                    key="limpar_filtros_painel",
                    width="stretch",
                    on_click=limpar_filtros_painel,
                )
                vis = base_df
                if busca:
                    vis = vis[vis["idol"].str.contains(busca, case=False, regex=False)
                              | vis["grupo"].str.contains(busca, case=False, regex=False)]
                if prios:
                    vis = vis[vis["prioridade"].isin(prios)]
                if status_visivel == texto_painel("status_incompletos"):
                    vis = vis[vis["faltam_total"] > 0]
                elif status_visivel == texto_painel("status_concluidos"):
                    vis = vis[vis["faltam_total"] <= 0]
                elif status_visivel == texto_painel("status_sem_foto"):
                    vis = vis[vis["url_foto"].isna()]
                vis = ordenar(vis, ordem)
                vis = vis.copy()
                n = st.session_state.setdefault("n_cards", 12)
                titulo_colecoes = (
                    texto_painel("todas_colecoes") if sel == bot_todos else esc(sel)
                )
                st.markdown(
                    f'<div class="hd"><h3>{titulo_colecoes}</h3>'
                    f'<span>{texto_painel("idols_contagem", quantidade=len(vis))}'
                    '</span></div>',
                    unsafe_allow_html=True,
                )

                if vis.empty:
                    st.info(texto_painel("nenhum_resultado"))

                cards_visiveis = list(vis.head(n).itertuples())
                for inicio in range(0, len(cards_visiveis), 4):
                    with st.container(key=f"cards_row_{inicio}"):
                        colunas_cards = st.columns(4)
                        for coluna, r in zip(colunas_cards, cards_visiveis[inicio:inicio + 4]):
                            with coluna:
                                bot_classe = re.sub(r"[^a-z0-9]+", "-", str(r.bot).casefold()).strip("-")
                                with st.container(key=f"card_{bot_classe}_{r.id}"):
                                    nome_card = r.grupo if r.idol == GRUPO_COMPLETO else r.idol
                                    st.markdown(
                                        f'<a class="card-link" href="?card={int(r.id)}" target="_self" '
                                        f'aria-label="{esc(texto_painel("abrir_detalhes", nome=nome_card), quote=True)}">'
                                        f'{card_html(r)}</a>',
                                        unsafe_allow_html=True)
                                    c1, c2, c3, c4 = st.columns(
                                        4, gap="small", vertical_alignment="center"
                                    )
                                    c1.button(
                                        "−",
                                        key=f"m_{r.id}",
                                        on_click=ajustar,
                                        args=(r.id, -1),
                                        disabled=bool(r.possuo <= 0),
                                        help=texto_painel("ajuste_manual_card"),
                                    )
                                    c2.markdown(
                                        f'<div class="cnt">{int(r.possuo_total)}/{int(r.total_progresso)}</div>'
                                        + (
                                            f'<div class="cnt-auto">{texto_painel("contagem_automatica_card", quantidade=int(r.possuo_auto))}</div>'
                                            if r.possuo_auto
                                            else ""
                                        ),
                                        unsafe_allow_html=True,
                                    )
                                    c3.button(
                                        "+",
                                        key=f"a_{r.id}",
                                        on_click=ajustar,
                                        args=(r.id, 1),
                                        disabled=bool(r.possuo_total >= r.total),
                                        help=texto_painel("ajuste_manual_card"),
                                    )
                                    c4.markdown(ring(r.progresso, sm=True), unsafe_allow_html=True)
                if len(vis) > n:
                    st.button(
                        texto_painel("mostrar_mais", quantidade=len(vis) - n),
                        on_click=mostrar_mais,
                        width="stretch",
                    )

# ---------------------------------------------------------------- Tabela (edição em massa)
if aba_deve_renderizar(tab_tabela):
    restaurar_estado_aba(("t_", "collection_table_editor_"))
    with tab_tabela:
        idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
        traducoes_tabela = TRADUCOES_NAVEGACAO["tabela"][idioma]
        traducoes_cadastro = TRADUCOES_NAVEGACAO["cadastro"][idioma]
        if df_all.empty:
            st.info(texto_tabela("vazio"))
        else:
            st.subheader(texto_tabela("lista_cards"))
            st.caption(texto_tabela("instrucoes"))
            st.caption(texto_tabela("progresso_automatico"))
            if st.button(
                texto_painel("gerenciar_colecoes"),
                key="table_manage_collections",
            ):
                dialog_gerenciar_colecoes()
            opcoes_bots = sorted(df_all["bot"].unique())
            opcoes_grupos = sorted(df_all["grupo"].unique(), key=str.casefold)
            for chave, opcoes in (
                ("t_bot", opcoes_bots),
                ("t_grupo", opcoes_grupos),
            ):
                selecionados = st.session_state.get(chave, [])
                validos = [valor for valor in selecionados if valor in opcoes]
                if validos != selecionados:
                    st.session_state[chave] = validos
            with st.container(key="table_filters"):
                f1, f2, f3, f4 = st.columns([1.1, 1.4, 1, 1])
                fb = f1.multiselect(
                    texto_tabela("bot"), opcoes_bots, key="t_bot"
                )
                fg = f2.multiselect(
                    texto_tabela("grupo"),
                    opcoes_grupos,
                    key="t_grupo",
                )
                fp = f3.multiselect(
                    texto_tabela("prioridade"),
                    PRIORIDADES,
                    format_func=traducoes_cadastro["prioridades"].get,
                    key="t_prio",
                )
                fc = f4.multiselect(
                    texto_tabela("categoria"),
                    CATEGORIAS,
                    format_func=traducoes_cadastro["categorias"].get,
                    key="t_cat",
                )
                f_busca, f_ordem = st.columns([1.7, 1])
                busca_t = f_busca.text_input(
                    texto_tabela("buscar_idol"), key="t_busca"
                )
                ordem_tabela = f_ordem.selectbox(
                    texto_tabela("ordenar_por"),
                    ORDENS,
                    format_func=TRADUCOES_NAVEGACAO["ordens"][idioma].get,
                    key="t_ordem",
                )
            df = df_all
            if fb:
                df = df[df["bot"].isin(fb)]
            if fg:
                df = df[df["grupo"].isin(fg)]
            if fp:
                df = df[df["prioridade"].isin(fp)]
            if fc:
                df = df[df["categoria"].isin(fc)]
            if busca_t:
                df = df[df["idol"].str.contains(busca_t, case=False, regex=False)
                        | df["grupo"].str.contains(busca_t, case=False, regex=False)]
            df = ordenar(df, ordem_tabela).copy()
            df["excluir"] = False
            df["categoria"] = df["categoria"].map(traducoes_cadastro["categorias"].get)
            df["prioridade"] = df["prioridade"].map(traducoes_cadastro["prioridades"].get)
            df_editor = df[
                [
                    "id", "bot", "grupo", "idol", "categoria", "prioridade",
                    "total", "total_progresso", "possuo", "possuo_auto",
                    "faltam", "faltam_total", "progresso", "excluir",
                ]
            ]
            with st.container(key="collection_table"):
                edited = st.data_editor(
                    df_editor,
                    hide_index=True,
                    width="stretch",
                    height=min(620, max(260, 42 * (len(df_editor) + 1))),
                    key=f"collection_table_editor_{assinatura_dataframe(df_editor)}",
                    disabled=[
                        "id", "total_progresso", "possuo_auto", "faltam",
                        "faltam_total", "progresso",
                    ],
                    column_config={
                        "id": None,
                        "bot": st.column_config.SelectboxColumn(
                            texto_tabela("bot"), options=BOTS, width="small"
                        ),
                        "grupo": st.column_config.TextColumn(
                            texto_tabela("grupo"), width="medium"
                        ),
                        "idol": st.column_config.TextColumn(
                            texto_tabela("idol"), width="medium"
                        ),
                        "categoria": st.column_config.SelectboxColumn(
                            texto_tabela("categoria"),
                            options=list(traducoes_cadastro["categorias"].values()),
                            width="small",
                        ),
                        "prioridade": st.column_config.SelectboxColumn(
                            texto_tabela("prioridade"),
                            options=list(traducoes_cadastro["prioridades"].values()),
                            width="small",
                        ),
                        "total": st.column_config.NumberColumn(
                            texto_tabela("total"), min_value=0, step=1, width="small"
                        ),
                        "total_progresso": st.column_config.NumberColumn(
                            texto_tabela("total_progresso"), width="small"
                        ),
                        "possuo": st.column_config.NumberColumn(
                            texto_tabela("possuo_manual"), min_value=0, step=1,
                            width="small",
                        ),
                        "possuo_auto": st.column_config.NumberColumn(
                            texto_tabela("automatico"), width="small"
                        ),
                        "faltam": st.column_config.NumberColumn(
                            texto_tabela("faltam"), width="small"
                        ),
                        "faltam_total": st.column_config.NumberColumn(
                            texto_tabela("faltam_total"), width="small"
                        ),
                        "progresso": st.column_config.ProgressColumn(
                            texto_tabela("progresso"),
                            min_value=0,
                            max_value=100,
                            format="%.0f%%",
                            width="small",
                        ),
                        "excluir": st.column_config.CheckboxColumn(
                            texto_tabela("excluir"), width="small"
                        ),
                    },
                )
            if st.button(texto_tabela("salvar"), type="primary"):
                erros = []
                ids_exclusao = []
                atualizacoes = []
                for r in edited.itertuples():
                    if r.excluir:
                        ids_exclusao.append(int(r.id))
                    elif r.total < 0 or r.possuo < 0:
                        erros.append(
                            texto_tabela(
                                "valores_negativos", idol=r.idol, bot=r.bot
                            )
                        )
                    elif r.possuo > r.total:
                        erros.append(
                            texto_tabela(
                                "possuo_maior_total", idol=r.idol, bot=r.bot
                            )
                        )
                    else:
                        atualizacoes.append(
                            (
                                r.bot,
                                r.grupo,
                                r.idol,
                                traducoes_cadastro["categorias"].get(
                                    r.categoria, r.categoria
                                ),
                                traducoes_cadastro["prioridades"].get(
                                    r.prioridade, r.prioridade
                                ),
                                int(r.total),
                                int(r.possuo),
                                int(r.id),
                            )
                        )

                if not erros and atualizacoes:
                    try:
                        run_many(
                            "UPDATE colecao SET bot=?, grupo=?, idol=?, categoria=?, "
                            "prioridade=?, total=?, possuo=? WHERE id=?",
                            atualizacoes,
                        )
                    except psycopg2.IntegrityError:
                        repeticoes = {}
                        for atualizacao in atualizacoes:
                            chave = atualizacao[:3]
                            repeticoes[chave] = repeticoes.get(chave, 0) + 1
                        for atualizacao in atualizacoes:
                            bot, grupo, idol = atualizacao[:3]
                            conflito = repeticoes[(bot, grupo, idol)] > 1
                            if not conflito:
                                conflito = not q(
                                    "SELECT id FROM colecao "
                                    "WHERE bot=? AND grupo=? AND idol=? AND id<>? LIMIT 1",
                                    (bot, grupo, idol, atualizacao[-1]),
                                ).empty
                            if conflito:
                                erros.append(
                                    texto_tabela(
                                        "duplicado", idol=idol, grupo=grupo, bot=bot
                                    )
                                )
                        if not erros:
                            raise
                if erros:
                    for e in erros:
                        st.error(e)
                elif ids_exclusao:
                    st.session_state["confirmar_exclusao_cards"] = ids_exclusao
                    dialog_confirmar_exclusao_cards()
                else:
                    st.session_state["tabela_alteracoes_salvas"] = True
                    st.rerun(scope="app")
            exportacao = df_all[
                [
                    "id", "bot", "grupo", "idol", "categoria", "prioridade",
                    "total", "possuo", "possuo_auto", "possuo_total", "image_url",
                    "descricao_pt", "descricao_url", "descricao_versao",
                ]
            ].rename(columns=traducoes_tabela["colunas_exportadas"])
            st.download_button(
                texto_tabela("baixar_csv"),
                dataframe_para_csv_seguro(exportacao),
                "binderlog.csv",
                "text/csv",
            )

# ---------------------------------------------------------------- Fotos
if aba_deve_renderizar(tab_fotos):
    restaurar_estado_aba("f_")
    with tab_fotos:
        if df_all.empty:
            st.info(texto_fotos("vazio"))
        else:
            st.caption(texto_fotos("descricao_busca"))
            if time.time() < st.session_state.get("kpopping_fotos_cooldown_ate", 0):
                st.info(texto_fotos("kpopping_pausado"))

            with st.container(border=True):
                st.subheader(texto_fotos("buscar_lote"))
                fb2 = st.multiselect(
                    texto_fotos("filtrar_bot"),
                    sorted(df_all["bot"].unique()),
                    placeholder=texto_fotos("escolher_bots"),
                    key="f_bots",
                )
                dff = df_all[df_all["bot"].isin(fb2)] if fb2 else df_all
                dff = ordenar(dff, "Idol (A–Z)")
                contagem = dff["url_foto"].dropna().value_counts()
                repetidas = set(contagem[contagem > 1].index)
                falta = dff["url_foto"].isna()
                rep = dff["url_foto"].isin(repetidas)
                idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
                modos_fotos = {
                    "Só as que faltam": "so_faltantes",
                    "Faltam + repetidas": "faltantes_repetidas",
                    "Todas (substituir)": "todas_substituir",
                }
                modo = st.radio(
                    texto_fotos("buscar_para"),
                    list(modos_fotos),
                    format_func=lambda value: texto_fotos(modos_fotos[value]),
                    horizontal=True,
                    key="f_modo",
                )
                alvo = {
                    "Só as que faltam": dff[falta],
                    "Faltam + repetidas": dff[falta | rep],
                    "Todas (substituir)": dff,
                }[modo]
                c_limite, c_busca = st.columns(
                    [1, 2], vertical_alignment="bottom"
                )
                limite = c_limite.number_input(
                    texto_fotos("limite"),
                    min_value=1,
                    max_value=100,
                    value=30,
                    key="f_lim",
                )
                if c_busca.button(
                    texto_fotos("buscar_contagem", quantidade=len(alvo)),
                    disabled=alvo.empty,
                    width="stretch",
                ):
                    barra_p = st.progress(0.0)
                    achou, falhou = 0, []
                    pausa_kprofiles = None
                    alvo = alvo.head(int(limite))
                    for i, r in enumerate(alvo.itertuples(), 1):
                        try:
                            atual = _url(r.url_foto) if modo != "Só as que faltam" else None
                            if trocar_foto(r.id, r.idol, r.grupo, atual):
                                achou += 1
                            else:
                                falhou.append(f"{r.idol} ({r.grupo})")
                        except KProfilesRateLimited as e:
                            pausa_kprofiles = str(e)
                            barra_p.progress(i / len(alvo))
                            break
                        except Exception as e:
                            falhou.append(f"{r.idol} ({r.grupo}): {e}")
                        barra_p.progress(i / len(alvo))
                        time.sleep(0.2)
                    st.success(texto_fotos("atualizadas", quantidade=achou))
                    if pausa_kprofiles:
                        st.warning(
                            texto_fotos("lote_interrompido", erro=pausa_kprofiles)
                        )
                    if falhou:
                        st.warning(
                            texto_fotos("sem_novas", itens="; ".join(falhou))
                        )
                    if not pausa_kprofiles and not falhou:
                        st.rerun()
                st.caption(
                    f'{texto_fotos("sem_foto_contagem", quantidade=int(falta.sum()))} · '
                    f'{texto_fotos("repetidas_contagem", quantidade=int(rep.sum()))}'
                )

            with st.container(border=True):
                st.subheader(texto_fotos("ajuste_individual"))
                rotulo = {
                    int(r.id): f"{r.idol} — {r.grupo} ({r.bot})"
                    for r in ordenar(df_all, "Idol (A–Z)").itertuples()
                }
                sel_id = st.selectbox(
                    texto_fotos("idol"),
                    list(rotulo),
                    format_func=rotulo.get,
                    key="f_idol",
                )
                linha = df_all[df_all["id"] == sel_id].iloc[0]
                atual = _url(linha["url_foto"])
                g1, g2 = st.columns([1, 2], gap="large", vertical_alignment="center")
                with g1:
                    if atual:
                        st.image(atual, width=220)
                    else:
                        st.info(texto_fotos("card_sem_foto"))
                with g2:
                    if st.button(
                        texto_fotos("buscar_outra"),
                        key="f_troca",
                        width="stretch",
                    ):
                        try:
                            if trocar_foto(sel_id, linha["idol"], linha["grupo"], atual):
                                st.rerun()
                            else:
                                st.warning(texto_fotos("outra_nao_encontrada"))
                        except KProfilesRateLimited as e:
                            st.warning(str(e))
                        except Exception as e:
                            st.error(str(e))
                    nova = st.text_input(
                        texto_fotos("url_direta"), key=f"f_url_{sel_id}"
                    )
                    if st.button(
                        texto_fotos("salvar_url"),
                        key="f_salva",
                        disabled=not _url(nova),
                        width="stretch",
                    ):
                        run(
                            "UPDATE colecao SET image_url=? WHERE id=?",
                            (_url(nova), int(sel_id)),
                        )
                        st.rerun()

# ---------------------------------------------------------------- Pendências
if aba_deve_renderizar(tab_pendencias):
    restaurar_estado_aba("pendencias_")
    with tab_pendencias:
        st.subheader(texto_navegacao("aba_pendencias"))
        bots_pendencias = sorted(df_all["bot"].dropna().unique())
        bot_pendente = st.selectbox(
            texto_tabela("bot"),
            [texto_painel("todos")] + bots_pendencias,
            key="pendencias_bot",
        )
        df_pendencias = (
            df_all
            if bot_pendente == texto_painel("todos")
            else df_all[df_all["bot"] == bot_pendente]
        )

        cartas_faltantes = int(df_pendencias["faltam"].clip(lower=0).sum())
        sem_foto = int(df_pendencias["url_foto"].isna().sum())
        contagem_urls = df_pendencias["url_foto"].dropna().value_counts()
        repetidas = int((contagem_urls[contagem_urls > 1] - 1).sum())

        card_ids = df_pendencias["id"].tolist()
        if card_ids:
            registros_pendentes = q(
                "SELECT 'era' AS tipo, e.id, c.bot, c.grupo, c.idol, e.nome, "
                "e.diamantes AS quantidade "
                "FROM colecao_eras e JOIN colecao c ON c.id=e.colecao_id "
                "WHERE e.colecao_id = ANY(?) AND e.conquistada=FALSE "
                "AND e.diamantes<3 "
                "UNION ALL "
                "SELECT 'evento' AS tipo, e.id, c.bot, c.grupo, c.idol, e.nome, "
                "e.marcadores AS quantidade "
                "FROM colecao_eventos e JOIN colecao c ON c.id=e.colecao_id "
                "WHERE e.colecao_id = ANY(?) "
                "AND e.conquistada=FALSE ORDER BY bot, idol, nome",
                (card_ids, card_ids),
            )
            eras_pendentes = (
                registros_pendentes[registros_pendentes["tipo"] == "era"]
                .drop(columns="tipo")
                .rename(columns={"quantidade": "diamantes"})
                .reset_index(drop=True)
            )
            eventos_pendentes = (
                registros_pendentes[registros_pendentes["tipo"] == "evento"]
                .drop(columns="tipo")
                .rename(columns={"quantidade": "marcadores"})
                .reset_index(drop=True)
            )
        else:
            eras_pendentes = pd.DataFrame()
            eventos_pendentes = pd.DataFrame()

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric(texto_tabela("faltam"), cartas_faltantes)
        c2.metric(texto_fotos("sem_foto_contagem", quantidade=sem_foto), sem_foto)
        c3.metric(texto_detalhe("eras"), len(eras_pendentes))
        c4.metric(texto_detalhe("eventos"), len(eventos_pendentes))
        c5.metric(texto_painel("repetidas"), repetidas)

        if card_ids and cartas_faltantes:
            if st.button(
                texto_painel("concluir_colecao"),
                key="concluir_colecao_pendente",
                width="content",
            ):
                st.session_state["confirmar_conclusao_ids"] = card_ids
                dialog_confirmar_conclusao_colecao()

        if cartas_faltantes:
            st.subheader(texto_tabela("faltam"))
            faltantes = df_pendencias[df_pendencias["faltam"] > 0].copy()
            faltantes = ordenar(faltantes, "Mais cartas faltando")
            faltantes["possuo"] = faltantes["possuo_total"]
            st.dataframe(
                faltantes[["bot", "grupo", "idol", "possuo", "total", "faltam", "prioridade"]],
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                texto_painel("baixar_faltantes"),
                dataframe_para_csv_seguro(
                    faltantes[["bot", "grupo", "idol", "possuo", "total", "faltam", "prioridade"]]
                ),
                "cartas_faltantes.csv",
                "text/csv",
                key="download_cartas_faltantes",
            )

        if sem_foto:
            st.subheader(texto_fotos("ajuste_individual"))
            st.dataframe(
                df_pendencias[df_pendencias["url_foto"].isna()][["bot", "grupo", "idol", "faltam"]],
                hide_index=True,
                width="stretch",
            )

        if not eras_pendentes.empty:
            st.subheader(texto_detalhe("eras"))
            eras_exibicao = eras_pendentes.rename(columns={
                "grupo": texto_tabela("grupo"),
                "idol": texto_tabela("idol"),
                "nome": texto_detalhe("nome_era"),
                "diamantes": texto_detalhe("diamantes_era"),
            })
            st.dataframe(
                eras_exibicao[[texto_tabela("grupo"), texto_tabela("idol"),
                               texto_detalhe("nome_era"), texto_detalhe("diamantes_era")]],
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                texto_painel("baixar_eras"),
                dataframe_para_csv_seguro(
                    eras_exibicao[[texto_tabela("grupo"), texto_tabela("idol"),
                                   texto_detalhe("nome_era"), texto_detalhe("diamantes_era")]]
                ),
                "eras_pendentes.csv",
                "text/csv",
                key="download_eras_pendentes",
            )

        if not eventos_pendentes.empty:
            st.subheader(texto_detalhe("eventos"))
            eventos_exibicao = eventos_pendentes.rename(columns={
                "grupo": texto_tabela("grupo"),
                "idol": texto_tabela("idol"),
                "nome": texto_detalhe("nome_evento"),
                "marcadores": texto_detalhe("marcadores"),
            })
            st.dataframe(
                eventos_exibicao[[texto_tabela("grupo"), texto_tabela("idol"),
                                  texto_detalhe("nome_evento"), texto_detalhe("marcadores")]],
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                texto_painel("baixar_eventos"),
                dataframe_para_csv_seguro(
                    eventos_exibicao[[texto_tabela("grupo"), texto_tabela("idol"),
                                      texto_detalhe("nome_evento"), texto_detalhe("marcadores")]]
                ),
                "eventos_pendentes.csv",
                "text/csv",
                key="download_eventos_pendentes",
            )

        if eras_pendentes.empty and eventos_pendentes.empty:
            st.success(texto_detalhe("nada_faltando"))

        st.subheader(texto_painel("historico_conquistas"))
        card_ids_historico = df_pendencias["id"].tolist()
        if card_ids_historico:
            historico = q(
                "SELECT h.tipo, h.nome, h.nivel, h.conquistada_em, c.bot, c.grupo, c.idol "
                "FROM colecao_historico_conquistas h "
                "JOIN colecao c ON c.id=h.colecao_id "
                "WHERE h.colecao_id = ANY(?) "
                "ORDER BY h.conquistada_em DESC",
                (card_ids_historico,),
            )
        else:
            historico = pd.DataFrame()

        if historico.empty:
            st.caption(texto_painel("nenhuma_conquista"))
        else:
            historico["conquistada_em"] = pd.to_datetime(
                historico["conquistada_em"], utc=True
            ).dt.tz_convert(None)
            historico["mes"] = historico["conquistada_em"].dt.strftime("%Y-%m")
            por_mes = historico.groupby("mes").size()
            st.bar_chart(por_mes)
            st.dataframe(
                historico[["conquistada_em", "tipo", "nome", "nivel", "bot", "grupo", "idol"]],
                hide_index=True,
                width="stretch",
            )

# ---------------------------------------------------------------- Importar CSV
if aba_deve_renderizar(tab_imp):
    restaurar_estado_aba("bot_imp")
    with tab_imp:
        idioma = st.session_state.get("idioma_interface", IDIOMAS[0])
        traducoes_importacao = TRADUCOES_NAVEGACAO["importacao"][idioma]
        traducoes_cadastro = TRADUCOES_NAVEGACAO["cadastro"][idioma]
        st.subheader(texto_importacao("titulo"))
        st.caption(texto_importacao("descricao"))
        bot_imp = st.selectbox(texto_importacao("bot"), BOTS, key="bot_imp")
        geracao_csv = st.session_state.get("_csv_upload_generation", 0)
        upload_banco = st.file_uploader(
            texto_importacao("bancodedados"),
            type="csv",
            key=f"csv_banco_{geracao_csv}",
        )
        upload_prio = st.file_uploader(
            texto_importacao("priolist"),
            type="csv",
            key=f"csv_prio_{geracao_csv}",
        )
        f_banco, banco_preservado = recuperar_csv_enviado(
            upload_banco, "_csv_banco_preservado"
        )
        f_prio, prio_preservado = recuperar_csv_enviado(
            upload_prio, "_csv_prio_preservado"
        )
        if banco_preservado:
            st.caption(
                texto_importacao(
                    "arquivo_preservado",
                    nome=st.session_state["_csv_banco_preservado"][0],
                )
            )
        if prio_preservado:
            st.caption(
                texto_importacao(
                    "arquivo_preservado",
                    nome=st.session_state["_csv_prio_preservado"][0],
                )
            )
        if st.session_state.get("_csv_banco_preservado") or st.session_state.get(
            "_csv_prio_preservado"
        ):
            st.button(
                texto_importacao("limpar_arquivos"),
                key="limpar_csv_preservado",
                on_click=limpar_csv_preservado,
            )
        if f_banco:
            try:
                prev, avisos, duplicados = parse_garam(
                    f_banco,
                    f_prio,
                    texto_importacao=texto_importacao,
                    grupo_completo=GRUPO_COMPLETO,
                )
                st.divider()
                st.subheader(texto_importacao("previa"))
                st.caption(
                    texto_importacao("linhas_prontas", quantidade=len(prev))
                )
                if not duplicados.empty:
                    st.error(texto_importacao("erro_duplicados"))
                    duplicados_exibicao = duplicados.rename(columns={
                        "grupo": texto_importacao("col_grupo"),
                        "idol": texto_importacao("col_idol"),
                    })
                    st.dataframe(
                        duplicados_exibicao,
                        hide_index=True,
                        width="stretch",
                    )
                if avisos:
                    with st.expander(
                        texto_importacao("avisos_csv", quantidade=len(avisos))
                    ):
                        for a in avisos:
                            st.write("• " + a)
                previa_exibicao = prev.copy()
                previa_exibicao["categoria"] = previa_exibicao["categoria"].map(
                    traducoes_cadastro["categorias"].get
                )
                previa_exibicao["prioridade"] = previa_exibicao["prioridade"].map(
                    traducoes_cadastro["prioridades"].get
                )
                st.dataframe(
                    previa_exibicao,
                    hide_index=True,
                    width="stretch",
                    height=520,
                    column_config={
                        "grupo": st.column_config.TextColumn(
                            texto_importacao("col_grupo"), width="medium"
                        ),
                        "idol": st.column_config.TextColumn(
                            texto_importacao("col_idol"), width="medium"
                        ),
                        "total": st.column_config.NumberColumn(
                            texto_importacao("col_total"), width="small"
                        ),
                        "possuo": st.column_config.NumberColumn(
                            texto_importacao("col_possuo"), width="small"
                        ),
                        "categoria": st.column_config.TextColumn(
                            texto_importacao("col_categoria"), width="small"
                        ),
                        "prioridade": st.column_config.TextColumn(
                            texto_importacao("col_prioridade"), width="small"
                        ),
                    },
                )
                if st.button(
                    texto_importacao("importar"),
                    type="primary",
                    width="stretch",
                    disabled=not duplicados.empty,
                ):
                    run_many(
                        UPSERT,
                        [
                            (
                                bot_imp,
                                r.grupo,
                                r.idol,
                                traducoes_cadastro["categorias"].get(
                                    r.categoria, r.categoria
                                ),
                                traducoes_cadastro["prioridades"].get(
                                    r.prioridade, r.prioridade
                                ),
                                int(r.total),
                                int(r.possuo),
                            )
                            for r in previa_exibicao.itertuples()
                        ],
                    )
                    st.success(
                        texto_importacao(
                            "importados", quantidade=len(prev), bot=bot_imp
                        )
                    )
            except Exception as e:
                st.error(str(e))
