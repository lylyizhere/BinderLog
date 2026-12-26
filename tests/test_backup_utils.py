import json
import unittest
from datetime import datetime, timezone

from backup_utils import (
    BACKUP_TABLES,
    serializar_backup,
    validar_backup,
)


def backup_exemplo():
    return {
        "colecao": [
            {
                "id": 1,
                "bot": "Garam",
                "grupo": "ALLDAY PROJECT",
                "idol": "Annie",
                "categoria": "Grupo",
                "prioridade": "Média",
                "total": 14,
                "possuo": 10,
                "image_url": None,
                "descricao_pt": None,
                "descricao_url": None,
                "descricao_versao": 0,
            }
        ],
        "membros": [],
        "eras": [],
        "eventos": [],
        "historico": [],
    }


class BackupUtilsTests(unittest.TestCase):
    def test_serializa_e_valida_backup_completo(self):
        criado_em = datetime(2026, 12, 26, tzinfo=timezone.utc)
        conteudo = serializar_backup(backup_exemplo(), criado_em=criado_em)

        restaurado = validar_backup(conteudo)

        self.assertEqual(restaurado["formato"], "binderlog-backup")
        self.assertEqual(restaurado["tabelas"]["colecao"], backup_exemplo()["colecao"])
        self.assertEqual(set(restaurado["tabelas"]), set(BACKUP_TABLES))

    def test_rejeita_backup_com_relacao_quebrada(self):
        tabelas = backup_exemplo()
        tabelas["eventos"] = [
            {
                "id": 5,
                "colecao_id": 1,
                "membro_id": 99,
                "nome": "Evento",
                "sigla": "E",
                "marcadores": 1,
                "conquistada": False,
                "descricao": "",
            }
        ]

        with self.assertRaisesRegex(ValueError, "sem membro"):
            validar_backup(serializar_backup(tabelas))

    def test_rejeita_registro_ligado_a_membro_de_outro_card(self):
        tabelas = backup_exemplo()
        tabelas["colecao"].append(
            {
                "id": 2,
                "bot": "Garam",
                "grupo": "CRASH",
                "idol": "C",
                "categoria": "Grupo",
                "prioridade": "Média",
                "total": 2,
                "possuo": 0,
                "image_url": None,
                "descricao_pt": None,
                "descricao_url": None,
                "descricao_versao": 0,
            }
        )
        tabelas["membros"].append(
            {
                "id": 9,
                "colecao_id": 2,
                "nome": "C",
                "descricao_pt": None,
                "descricao_url": None,
                "descricao_versao": 0,
            }
        )
        tabelas["eventos"] = [
            {
                "id": 5,
                "colecao_id": 1,
                "membro_id": 9,
                "nome": "Evento",
                "sigla": "E",
                "marcadores": 1,
                "conquistada": False,
                "descricao": "",
            }
        ]

        with self.assertRaisesRegex(ValueError, "outro card"):
            validar_backup(serializar_backup(tabelas))

    def test_rejeita_backup_com_quantidade_possuida_acima_do_total(self):
        tabelas = backup_exemplo()
        tabelas["colecao"][0]["possuo"] = 15

        with self.assertRaisesRegex(ValueError, "maior que o total"):
            validar_backup(serializar_backup(tabelas))

    def test_rejeita_formato_ou_versao_nao_suportados(self):
        pacote = {
            "formato": "binderlog-backup",
            "versao": 2,
            "criado_em": "2026-12-26T00:00:00+00:00",
            "tabelas": backup_exemplo(),
        }

        with self.assertRaisesRegex(ValueError, "versão"):
            validar_backup(json.dumps(pacote).encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
