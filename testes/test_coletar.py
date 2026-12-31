import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "coletor"))
import coletar


def pub(doc, texto):
    return (f'<article class="publicacao"><h4 class="tipoDocumento"><span>Despacho&nbsp;|&nbsp;</span>Documento: '
            f'<a href="https://exemplo/v.php?a=1&amp;b=2" target="_blank">{doc}</a></h4>'
            f'<div class="conteudo"><p>{texto}</p></div></article>')


def despacho(proc, situacao="DEFERIDO", fim="A empresa LOJA &amp; CIA LTDA CNPJ 11222333000181 teve sua licen&ccedil;a deferida."):
    return f"{proc} - Auto de Licen&ccedil;a de Funcionamento Integrado para o Empreenda F&aacute;cil</p><p>{situacao}</p><p>{fim}"


ITAIM = "<h2 class=\"orgao\"  style='x'>Subprefeitura do Itaim Paulista</h2><h3 class=\"unidade\">Empreenda F&aacute;cil</h3>"
OUTRA = "<h2 class=\"orgao\">Subprefeitura da Lapa</h2><h3 class=\"unidade\">Empreenda F&aacute;cil</h3>"


class Testes(unittest.TestCase):
    def test_deferido(self):
        total, r = coletar.extrair(ITAIM + pub("171", despacho("6040.2026/0000001-1")))
        self.assertEqual((total, r), (1, [{"processo": "6040.2026/0000001-1", "empresa": "LOJA & CIA LTDA",
                         "cnpj": "11222333000181", "documento": "171", "url": "https://exemplo/v.php?a=1&b=2"}]))

    def test_ignora_indeferido_e_outras_subprefeituras(self):
        pagina = (ITAIM + pub("1", despacho("6040.2026/0000001-1", "INDEFERIDO", "Pedido negado."))
                  + pub("2", "Outro assunto DEFERIDO") + OUTRA + pub("3", despacho("6044.2026/0000001-1")))
        self.assertEqual(coletar.extrair(pagina), (3, []))

    def test_fora_do_padrao_nao_se_perde(self):
        _, r = coletar.extrair(ITAIM + pub("9", despacho("6040.2026/0000001-1", fim="Texto novo.")))
        self.assertEqual(len(r), 1)
        self.assertIn("Texto novo.", r[0]["texto"])

    def test_cnpj_com_letras(self):
        fim = "A empresa NOVA LTDA CNPJ 12.ABC.345/01DE-35 teve sua licen&ccedil;a deferida."
        _, r = coletar.extrair(ITAIM + pub("9", despacho("6040.2026/0000001-1", fim=fim)))
        self.assertEqual(r[0]["cnpj"], "12ABC34501DE35")

    def test_cnpj_sem_zero_inicial(self):
        self.assertEqual(coletar.arrumar_cnpj("4322696000123"), "04322696000123")
        self.assertEqual(coletar.arrumar_cnpj("4322696000124"), "4322696000124")  # inválido: mantém como publicado
        self.assertTrue(coletar.cnpj_valido("12ABC34501DE35"))

    def test_edicoes(self):
        p = ('<select id="selectEdicoes" class="x"><option value="2" selected="selected">313&ordf; Extra</option>'
             '<option value="1">312&ordf;</option></select>')
        self.assertEqual(coletar.ler_edicoes(p), [("2", "313ª Extra", True), ("1", "312ª", False)])
        self.assertEqual(coletar.ler_edicoes("<html></html>"), [])

    def test_dia_sem_edicao_exige_aviso_do_portal(self):
        original = coletar.requisitar
        try:
            coletar.requisitar = lambda *a, **k: "<p>Sem publica&ccedil;&otilde;es no dia 31/12/2026.</p>"
            self.assertEqual(coletar.coletar_dia(coletar.date(2026, 12, 31))["edicoes"], 0)
            coletar.requisitar = lambda *a, **k: "<p>Site novo</p>"
            with self.assertRaises(coletar.ErroColeta):
                coletar.coletar_dia(coletar.date(2026, 12, 31))
        finally:
            coletar.requisitar = original

    def test_dia_com_edicao_unica_sem_seletor(self):
        original = coletar.requisitar
        try:
            coletar.requisitar = lambda *a, **k: ITAIM + pub("1", despacho("6040.2026/0000001-1"))
            r = coletar.coletar_dia(coletar.date(2026, 7, 1))
            self.assertEqual((r["edicoes"], r["publicacoes"], len(r["registros"])), (1, 1, 1))
        finally:
            coletar.requisitar = original


if __name__ == "__main__":
    unittest.main()
