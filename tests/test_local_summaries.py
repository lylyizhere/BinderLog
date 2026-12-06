import unittest

import local_summaries


class LocalSummaryTests(unittest.TestCase):
    def test_subunits_e_grupo_sao_encontrados_como_grupos(self):
        for nome in ("Purple Kiss", "IRENE & SEULGI", "MISAMO"):
            with self.subTest(nome=nome):
                resumo = local_summaries.buscar_resumo_local("grupo", nome)
                self.assertIsNotNone(resumo)
                self.assertEqual(resumo["type"], "group")
                self.assertIsNone(local_summaries.buscar_resumo_local("membro", nome))

    def test_perfis_sao_associados_ao_grupo_correto(self):
        for nome, grupo in (
            ("Goeun", "Purple Kiss"),
            ("Irene", "IRENE & SEULGI"),
            ("Seulgi", "IRENE & SEULGI"),
        ):
            with self.subTest(nome=nome):
                resumo = local_summaries.buscar_resumo_local("membro", nome, grupo)
                self.assertIsNotNone(resumo)

    def test_nome_duplicado_exige_grupo_para_evitar_resumo_errado(self):
        self.assertIsNone(local_summaries.buscar_resumo_local("membro", "Jiwoo"))
        kard = local_summaries.buscar_resumo_local("membro", "Jiwoo", "KARD")
        hearts2hearts = local_summaries.buscar_resumo_local(
            "membro", "Jiwoo", "Hearts2Hearts"
        )
        self.assertEqual(kard["groups"][0], "KARD")
        self.assertEqual(hearts2hearts["groups"][0], "Hearts2Hearts")


if __name__ == "__main__":
    unittest.main()
