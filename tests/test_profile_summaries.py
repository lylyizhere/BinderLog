import unittest

import kprofiles


class ProfileSummaryTests(unittest.TestCase):
    def test_resumo_de_idol_mantem_paragrafos_e_deduplica_fatos(self):
        html = """
        <div class="entry-content">
            <p>Annie is a South Korean singer and a member of ALLDAY PROJECT.</p>
            <p>Annie was born in 2002. Annie is a singer. Annie is a singer.</p>
            <p>The other person is a dancer.</p>
        </div>
        """
        info = kprofiles._extrair_info_perfil(
            html, ("Annie", "Annie", ""), "pessoa"
        )
        self.assertIn("\n\n", info["descricao"])
        self.assertIn("Annie is a South Korean singer", info["descricao"])
        self.assertIn("Annie was born in 2002", info["descricao"])
        self.assertNotIn("other person", info["descricao"])

    def test_resumo_de_grupo_inclui_integrantes_sem_aceitar_contexto_invalido(self):
        html = """
        <div class="entry-content">
            <p>ALLDAY PROJECT is a South Korean group.</p>
            <p>ALLDAY PROJECT debuted on June 23, 2025.</p>
            <p>The group consists of Annie, Bailey and Tarzzan.</p>
        </div>
        """
        info = kprofiles._extrair_info_perfil(
            html, ("ALLDAY PROJECT", "ALLDAY PROJECT", ""), "grupo"
        )
        self.assertEqual(
            info["membros"],
            ["Annie", "Bailey", "Tarzzan"],
        )
        self.assertIn("ALLDAY PROJECT debuted", info["descricao"])

    def test_resumo_de_idol_exige_nome_no_perfil(self):
        html = """
        <div class="entry-content">
            <p>A different idol is a singer.</p>
        </div>
        """
        with self.assertRaises(ValueError):
            kprofiles._extrair_info_perfil(
                html, ("Annie", "Annie", ""), "pessoa"
            )


if __name__ == "__main__":
    unittest.main()
