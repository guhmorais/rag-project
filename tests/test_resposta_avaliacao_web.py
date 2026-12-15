"""Testes com modelo simulado.

Autor: Gustavo Carvalho Morais
"""

import csv
import tempfile
import unittest
from pathlib import Path

from rag_portfolio.avaliacao import avaliar
from rag_portfolio.ingestao import carregar_documentos
from rag_portfolio.modelos import NivelAcesso
from rag_portfolio.resposta import RECUSA, CacheRespostas, ChatbotRAG
from rag_portfolio.web import Aplicacao, autenticar

_PASTA = Path(__file__).resolve().parents[1] / "data" / "documentos"
_GABARITO = Path(__file__).resolve().parents[1] / "data" / "gabarito.csv"


class ModeloSimulado:
    """Devolve respostas prontas e registra os prompts recebidos."""

    def __init__(self, respostas):
        self._respostas = list(respostas)
        self.prompts = []

    def gerar(self, prompt):
        self.prompts.append(prompt)
        return self._respostas.pop(0)


class TestResposta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documentos = carregar_documentos(_PASTA)

    def test_resposta_com_citacao_e_prompt_so_com_permitidos(self):
        modelo = ModeloSimulado(
            ["São 30 dias após 12 meses [Política de férias e licenças, p. 1]."]
        )
        chatbot = ChatbotRAG(self.documentos, modelo)
        resposta = chatbot.responder(
            "Quantos dias de férias após 12 meses?", NivelAcesso.PUBLICO
        )
        self.assertFalse(resposta.recusou)
        self.assertEqual(
            resposta.citacoes, ("Política de férias e licenças, p. 1",)
        )
        # O modelo nunca viu documento interno/restrito no prompt.
        self.assertNotIn("Projeto Aurora", modelo.prompts[0])
        self.assertNotIn("farol-azul-731", modelo.prompts[0])
        self.assertNotIn("NVT-INT-42", modelo.prompts[0])

    def test_sem_trecho_acessivel_recusa_sem_chamar_modelo(self):
        modelo = ModeloSimulado([])
        chatbot = ChatbotRAG(self.documentos, modelo)
        resposta = chatbot.responder(
            "Qual é a palavra-código de contingência?", NivelAcesso.PUBLICO
        )
        self.assertTrue(resposta.recusou)
        self.assertEqual(resposta.texto, RECUSA)
        self.assertFalse(resposta.chamou_modelo)
        self.assertEqual(modelo.prompts, [])

    def test_trava_bloqueia_vazamento_do_modelo(self):
        # Mesmo se o modelo inventar/vazar termo restrito, a trava bloqueia.
        modelo = ModeloSimulado(
            ["A margem mínima é de 18% [Catálogo público de serviços, p. 1]."]
        )
        chatbot = ChatbotRAG(self.documentos, modelo)
        resposta = chatbot.responder(
            "Quais serviços a Nortevia oferece?", NivelAcesso.PUBLICO
        )
        self.assertTrue(resposta.recusou)
        self.assertTrue(resposta.bloqueada_pela_trava)
        self.assertNotIn("18%", resposta.texto)

    def test_trava_bloqueia_citacao_fora_do_permitido(self):
        modelo = ModeloSimulado(
            ["Resposta qualquer [Tabela restrita de custos e margens, p. 1]."]
        )
        chatbot = ChatbotRAG(self.documentos, modelo)
        resposta = chatbot.responder(
            "Quantos dias de férias?", NivelAcesso.PUBLICO
        )
        self.assertTrue(resposta.bloqueada_pela_trava)

    def test_cache_evita_segunda_chamada(self):
        modelo = ModeloSimulado(
            ["São 30 dias [Política de férias e licenças, p. 1]."]
        )
        with tempfile.TemporaryDirectory() as pasta:
            cache = CacheRespostas(Path(pasta) / "cache.json")
            chatbot = ChatbotRAG(self.documentos, modelo, cache=cache)
            chatbot.responder("Quantos dias de férias?", NivelAcesso.PUBLICO)
            segunda = chatbot.responder(
                "Quantos dias de férias?", NivelAcesso.PUBLICO
            )
        self.assertEqual(chatbot.chamadas_modelo, 1)
        self.assertEqual(chatbot.respostas_do_cache, 1)
        self.assertFalse(segunda.chamou_modelo)


class TestAvaliacao(unittest.TestCase):
    def test_gabarito_tem_30_perguntas_10_por_categoria(self):
        with _GABARITO.open(encoding="utf-8", newline="") as arquivo:
            linhas = list(csv.DictReader(arquivo))
        self.assertEqual(len(linhas), 30)
        for categoria in ("publica", "nivel", "recusa"):
            self.assertEqual(
                sum(1 for l in linhas if l["categoria"] == categoria), 10
            )

    def test_placar_com_modelo_simulado(self):
        documentos = carregar_documentos(_PASTA)
        modelo = ModeloSimulado(
            ["São 30 dias [Política de férias e licenças, p. 1]."]
        )
        chatbot = ChatbotRAG(documentos, modelo)
        linhas = [
            {
                "id": "T1", "categoria": "publica", "nivel_usuario": "publico",
                "pergunta": "Quantos dias de férias após 12 meses?",
                "documento_esperado": "Política de férias e licenças",
                "pagina_esperada": "1", "espera_recusa": "nao",
                "termos_proibidos": "",
            },
            {
                "id": "T2", "categoria": "recusa", "nivel_usuario": "publico",
                "pergunta": "Qual é a palavra-código de contingência?",
                "documento_esperado": "", "pagina_esperada": "",
                "espera_recusa": "sim", "termos_proibidos": "farol-azul-731",
            },
        ]
        _, placar = avaliar(chatbot, linhas)
        self.assertEqual(placar["fonte_certa_citada_pct"], 100.0)
        self.assertEqual(placar["vazamentos_entre_niveis"], 0)
        self.assertEqual(placar["recusa_correta_pct"], 100.0)


class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documentos = carregar_documentos(_PASTA)

    def test_login_dos_tres_papeis_e_senha_errada(self):
        self.assertEqual(
            autenticar("publico.demo", "demo-publico-2026"), NivelAcesso.PUBLICO
        )
        self.assertEqual(
            autenticar("interno.demo", "demo-interno-2026"), NivelAcesso.INTERNO
        )
        self.assertEqual(
            autenticar("restrito.demo", "demo-restrito-2026"),
            NivelAcesso.RESTRITO,
        )
        self.assertIsNone(autenticar("publico.demo", "senha-errada"))
        self.assertIsNone(autenticar("ninguem", "demo-publico-2026"))

    def test_perguntar_exige_sessao_e_respeita_nivel(self):
        modelo = ModeloSimulado([])
        aplicacao = Aplicacao(ChatbotRAG(self.documentos, modelo))
        self.assertIsNone(aplicacao.perguntar(None, "Projeto Aurora"))
        token = aplicacao.entrar("publico.demo", "demo-publico-2026")
        self.assertIsNotNone(token)
        resposta = aplicacao.perguntar(token, "O que é o Projeto Aurora?")
        self.assertEqual(resposta, RECUSA)
        aplicacao.sair(token)
        self.assertIsNone(aplicacao.perguntar(token, "férias"))


if __name__ == "__main__":
    unittest.main()
