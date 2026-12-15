"""Testes de ingestão, metadados e qualidade básica da busca.

Autor: Gustavo Carvalho Morais
"""

import unittest
from pathlib import Path

from rag_portfolio import BuscadorBM25, NivelAcesso, carregar_documentos
from rag_portfolio.busca import tokenizar

PASTA = Path(__file__).resolve().parents[1] / "data" / "documentos"


class TestIngestao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documentos = carregar_documentos(PASTA)

    def test_seis_documentos_dois_por_nivel(self):
        self.assertEqual(len(self.documentos), 6)
        for nivel in NivelAcesso:
            self.assertEqual(
                sum(1 for d in self.documentos if d.nivel == nivel), 2
            )

    def test_todo_trecho_tem_metadados_citaveis(self):
        for documento in self.documentos:
            self.assertTrue(documento.trechos)
            for trecho in documento.trechos:
                self.assertEqual(trecho.documento_id, documento.id)
                self.assertEqual(trecho.nivel, documento.nivel)
                self.assertGreaterEqual(trecho.pagina, 1)
                self.assertIn(documento.titulo, trecho.referencia)
                self.assertTrue(trecho.texto)


class TestBusca(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buscador = BuscadorBM25(carregar_documentos(PASTA))

    def test_busca_publica_acha_documento_certo(self):
        resultados = self.buscador.buscar(
            "quantos dias de férias", NivelAcesso.PUBLICO
        )
        self.assertTrue(resultados)
        self.assertEqual(resultados[0].trecho.documento_id, "politica-ferias")
        self.assertEqual(resultados[0].trecho.pagina, 1)

    def test_busca_ignora_acentos_e_caixa(self):
        com_acento = self.buscador.buscar("FÉRIAS", NivelAcesso.PUBLICO)
        sem_acento = self.buscador.buscar("ferias", NivelAcesso.PUBLICO)
        self.assertEqual(
            [r.trecho.documento_id for r in com_acento],
            [r.trecho.documento_id for r in sem_acento],
        )
        self.assertTrue(com_acento)

    def test_consulta_vazia_ou_so_stopwords(self):
        self.assertEqual(self.buscador.buscar("", NivelAcesso.RESTRITO), [])
        self.assertEqual(self.buscador.buscar("de a o que", NivelAcesso.RESTRITO), [])

    def test_limite_respeitado(self):
        resultados = self.buscador.buscar(
            "empresa fictícia", NivelAcesso.RESTRITO, limite=2
        )
        self.assertLessEqual(len(resultados), 2)

    def test_nivel_desconhecido_levanta_erro(self):
        with self.assertRaises(ValueError):
            NivelAcesso.de_texto("diretoria")

    def test_tokenizar_mantem_codigo_com_hifen(self):
        self.assertIn("nvt-int-42", tokenizar("código NVT-INT-42"))


if __name__ == "__main__":
    unittest.main()
