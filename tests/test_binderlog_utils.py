import io
import unittest
from unittest.mock import patch

import pandas as pd

from binderlog_utils import (
    assinatura_dataframe,
    dataframe_para_csv_seguro,
    inteiro_csv_seguro,
    parse_garam,
    proteger_formula_csv,
    quantidade_faltante,
    quantidade_possuidas,
    progresso_colecao,
    url_imagem_segura,
    validar_tamanho_csv,
    valores_duplicados,
)


class BinderLogUtilsTests(unittest.TestCase):
    def test_assinatura_dataframe_muda_com_dados_ou_linhas(self):
        dataframe = pd.DataFrame({"id": [1], "possuo": [2]})
        assinatura = assinatura_dataframe(dataframe)
        self.assertEqual(assinatura_dataframe(dataframe.copy()), assinatura)
        self.assertNotEqual(
            assinatura_dataframe(dataframe.assign(possuo=[3])), assinatura
        )
        self.assertNotEqual(
            assinatura_dataframe(pd.concat([dataframe, dataframe], ignore_index=True)),
            assinatura,
        )

    def test_inteiro_csv_seguro(self):
        self.assertEqual(inteiro_csv_seguro("10"), 10)
        self.assertEqual(inteiro_csv_seguro("10.0"), 10)
        self.assertIsNone(inteiro_csv_seguro("10.5"))
        self.assertIsNone(inteiro_csv_seguro("-1"))
        self.assertIsNone(inteiro_csv_seguro("inf"))
        self.assertIsNone(inteiro_csv_seguro("texto"))

    def test_soma_quantidades_manualmente_e_automaticamente_com_limite(self):
        self.assertEqual(quantidade_possuidas(20, 4, 3), 7)
        self.assertEqual(quantidade_possuidas(5, 4, 3), 5)
        self.assertEqual(quantidade_possuidas(5, -2, 1), 1)

    def test_calcula_faltantes_somando_quantidades_manualmente_e_automaticamente(self):
        self.assertEqual(quantidade_faltante(14, 10, 4), 0)
        self.assertEqual(quantidade_faltante(14, 10, 0), 4)

    def test_progresso_nao_marca_colecao_como_completa_com_registros_pendentes(self):
        self.assertEqual(progresso_colecao(14, 14, 2), 87.5)
        self.assertEqual(progresso_colecao(14, 14, 0), 100)

    def test_identifica_todos_os_valores_repetidos(self):
        self.assertEqual(
            valores_duplicados(["grupo|annie", "grupo|bailey", "grupo|annie"]),
            {"grupo|annie"},
        )

    def test_parse_garam_detecta_duplicatas_case_insensitive_e_grupo_completo(self):
        csv = io.BytesIO(
            "Grupo,Idol,Quantidade Total,Quantidade adquirida\n"
            "ALLDAY PROJECT,Annie,14,10\n"
            "allday project,annie,14,10\n"
            "NewJeans,-,4,0\n"
            "NewJeans,Todos os membros,4,0\n".encode()
        )
        _, _, duplicados = parse_garam(
            csv,
            texto_importacao=lambda chave, **valores: chave.format(**valores),
            grupo_completo="Grupo completo",
        )
        pares = {
            (linha.grupo.casefold(), linha.idol.casefold())
            for linha in duplicados.itertuples()
        }
        self.assertEqual(
            pares,
            {
                ("allday project", "annie"),
                ("newjeans", "grupo completo"),
            },
        )

    def test_parse_garam_detecta_duplicata_mesmo_com_uma_linha_invalida(self):
        csv = io.BytesIO(
            "Grupo,Idol,Quantidade Total,Quantidade adquirida\n"
            "ALLDAY PROJECT,Annie,14,10\n"
            "ALLDAY PROJECT,Annie,inválido,10\n".encode()
        )
        prev, avisos, duplicados = parse_garam(
            csv,
            texto_importacao=lambda chave, **valores: chave.format(**valores),
            grupo_completo="Grupo completo",
        )
        self.assertEqual(len(prev), 1)
        self.assertEqual(len(avisos), 1)
        self.assertEqual(len(duplicados), 1)

    def test_limite_csv(self):
        arquivo = io.BytesIO(b"1" * 6)
        with self.assertRaises(ValueError):
            validar_tamanho_csv(arquivo, limite=5)
        self.assertEqual(arquivo.tell(), 0)

    def test_protege_formula_csv(self):
        self.assertEqual(proteger_formula_csv("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(proteger_formula_csv("  @cmd"), "'  @cmd")
        self.assertEqual(proteger_formula_csv("Annie"), "Annie")
        self.assertEqual(proteger_formula_csv(12), 12)

    def test_dataframe_csv_seguro(self):
        csv = dataframe_para_csv_seguro(pd.DataFrame({"nome": ["=1+1", "Annie"]}))
        self.assertIn("'=1+1", csv)
        self.assertIn("Annie", csv)

    @patch("binderlog_utils.socket.getaddrinfo")
    def test_url_rejeita_ip_privado(self, getaddrinfo):
        getaddrinfo.return_value = [
            (2, 1, 6, "", ("127.0.0.1", 0)),
        ]
        self.assertIsNone(url_imagem_segura("https://127.0.0.1/photo.jpg"))

    @patch("binderlog_utils.socket.getaddrinfo")
    def test_url_rejeita_hostname_local(self, getaddrinfo):
        getaddrinfo.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 0)),
        ]
        self.assertIsNone(url_imagem_segura("https://localhost/photo.jpg"))

    @patch("binderlog_utils.socket.getaddrinfo")
    def test_url_aceita_ip_publico(self, getaddrinfo):
        getaddrinfo.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 0)),
        ]
        self.assertEqual(
            url_imagem_segura("https://example.com/photo.jpg"),
            "https://example.com/photo.jpg",
        )


if __name__ == "__main__":
    unittest.main()
