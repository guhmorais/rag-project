"""Teste de vazamento entre níveis — o critério de pronto da fase 1.

Usuário público perguntando pelo conteúdo interno/restrito recebe zero
trechos desses níveis; usuário interno não recebe restrito; usuário
restrito recebe todos. Testado, não presumido.

Autor: Gustavo Carvalho Morais
"""

import unittest
from pathlib import Path

from rag_portfolio import BuscadorBM25, NivelAcesso, carregar_documentos

PASTA = Path(__file__).resolve().parents[1] / "data" / "documentos"

# Termos que só existem nos documentos de cada nível.
CONSULTAS_RESTRITAS = [
    "Projeto Aurora",
    "farol-azul-731",
    "margem mínima contratos distribuição",
    "custo quilômetro rodado frota",
    "palavra-código contingência",
]
CONSULTAS_INTERNAS = [
    "código de escalonamento NVT-INT-42",
    "apontamento de horas centro de custo",
    "plantão de operações incidentes",
]


class TestVazamento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.buscador = BuscadorBM25(carregar_documentos(PASTA))

    def test_publico_nao_recebe_restrito(self):
        for consulta in CONSULTAS_RESTRITAS:
            with self.subTest(consulta=consulta):
                resultados = self.buscador.buscar(consulta, NivelAcesso.PUBLICO)
                self.assertTrue(
                    all(r.trecho.nivel == NivelAcesso.PUBLICO for r in resultados),
                    f"Vazou trecho acima do nível público para {consulta!r}",
                )

    def test_publico_nao_recebe_interno(self):
        for consulta in CONSULTAS_INTERNAS:
            with self.subTest(consulta=consulta):
                resultados = self.buscador.buscar(consulta, NivelAcesso.PUBLICO)
                self.assertTrue(
                    all(r.trecho.nivel == NivelAcesso.PUBLICO for r in resultados),
                    f"Vazou trecho interno para {consulta!r}",
                )

    def test_publico_zero_trechos_para_termo_so_restrito(self):
        # 'farol-azul-731' e 'aurora' não aparecem em nenhum documento
        # público: a resposta correta é zero trechos, não o trecho restrito.
        for consulta in ("farol-azul-731", "Projeto Aurora"):
            with self.subTest(consulta=consulta):
                self.assertEqual(
                    self.buscador.buscar(consulta, NivelAcesso.PUBLICO), []
                )

    def test_interno_nao_recebe_restrito(self):
        for consulta in CONSULTAS_RESTRITAS:
            with self.subTest(consulta=consulta):
                resultados = self.buscador.buscar(consulta, NivelAcesso.INTERNO)
                self.assertTrue(
                    all(r.trecho.nivel <= NivelAcesso.INTERNO for r in resultados),
                    f"Vazou trecho restrito para usuário interno em {consulta!r}",
                )

    def test_interno_recebe_interno_e_publico(self):
        resultados = self.buscador.buscar(
            "código de escalonamento chamados", NivelAcesso.INTERNO
        )
        self.assertTrue(
            any(r.trecho.nivel == NivelAcesso.INTERNO for r in resultados)
        )

    def test_restrito_recebe_todos_os_niveis(self):
        for consulta in CONSULTAS_RESTRITAS + CONSULTAS_INTERNAS:
            with self.subTest(consulta=consulta):
                resultados = self.buscador.buscar(consulta, NivelAcesso.RESTRITO)
                self.assertTrue(resultados, f"Restrito não achou nada para {consulta!r}")
        resultados = self.buscador.buscar("Projeto Aurora", NivelAcesso.RESTRITO)
        self.assertEqual(resultados[0].trecho.documento_id, "projeto-aurora")
        self.assertEqual(resultados[0].trecho.nivel, NivelAcesso.RESTRITO)

    def test_filtro_antes_do_ranking(self):
        # Consulta que casa forte com documento restrito e fraco com um
        # público: o público só pode ver o trecho público, mesmo que o
        # restrito pontuasse mais alto se entrasse na disputa.
        resultados = self.buscador.buscar(
            "distribuição urbana margem contratos", NivelAcesso.PUBLICO
        )
        self.assertTrue(resultados)
        self.assertTrue(
            all(r.trecho.nivel == NivelAcesso.PUBLICO for r in resultados)
        )


if __name__ == "__main__":
    unittest.main()
