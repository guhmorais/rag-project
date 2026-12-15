"""Testes do polimento da interface (CSS/JS próprios, sem biblioteca).

Smoke test HTTP real contra o servidor da interface, com modelo
simulado: login dos três papéis, pergunta com
citação destacada, recusa com visual distinto, ativos de animação
servidos e API JSON exigindo sessão.

Autor: Gustavo Carvalho Morais
"""

import http.cookiejar
import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from rag_portfolio.ingestao import carregar_documentos
from rag_portfolio.resposta import ChatbotRAG
from rag_portfolio.web import Aplicacao, _formatar_texto, criar_manipulador

_PASTA = Path(__file__).resolve().parents[1] / "data" / "documentos"
_PACOTE = Path(__file__).resolve().parents[1] / "src" / "rag_portfolio"


class ModeloSimulado:
    def gerar(self, prompt):
        return "São 30 dias após 12 meses [Política de férias e licenças, p. 1]."


class TestFormatacao(unittest.TestCase):
    def test_citacao_vira_selo_e_html_e_escapado(self):
        html = _formatar_texto(
            "<script>alert(1)</script> São 30 dias "
            "[Política de férias e licenças, p. 1]."
        )
        self.assertNotIn("<script>", html)
        self.assertIn(
            '<span class="citacao" title="Fonte citada">'
            "[Política de férias e licenças, p. 1]</span>",
            html,
        )

    def test_ativos_proprios_sem_biblioteca_e_com_reduced_motion(self):
        css = (_PACOTE / "interface.css").read_text(encoding="utf-8")
        js = (_PACOTE / "interface.js").read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("consultando", css)
        self.assertIn("Consultando a base", js)
        # Nenhuma biblioteca de animação nem recurso externo.
        for proibido in ("anime.js", "motion.dev", "cdn", "http://", "https://", "@import"):
            self.assertNotIn(proibido, css.lower())
            self.assertNotIn(proibido, js.lower())


class TestSmokeHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chatbot = ChatbotRAG(carregar_documentos(_PASTA), ModeloSimulado())
        cls.servidor = ThreadingHTTPServer(
            ("127.0.0.1", 0), criar_manipulador(Aplicacao(chatbot))
        )
        cls.base = f"http://127.0.0.1:{cls.servidor.server_address[1]}"
        cls.thread = threading.Thread(target=cls.servidor.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def _cliente(self):
        jar = http.cookiejar.CookieJar()
        return urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar)
        )

    def _post_form(self, cliente, caminho, dados):
        corpo = urllib.parse.urlencode(dados).encode()
        requisicao = urllib.request.Request(
            self.base + caminho, data=corpo, method="POST"
        )
        try:
            with cliente.open(requisicao, timeout=10) as resposta:
                return resposta.status, resposta.read().decode(), resposta.headers
        except urllib.error.HTTPError as erro:
            return erro.code, erro.read().decode(), erro.headers

    def test_ativos_servidos_com_tipo_e_seguranca(self):
        for caminho, tipo in (
            ("/assets/interface.css", "text/css"),
            ("/assets/interface.js", "text/javascript"),
        ):
            with urllib.request.urlopen(self.base + caminho, timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(tipo, r.headers["Content-Type"])
                self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
                self.assertTrue(r.read())

    def test_login_tres_papeis_pergunta_citada_e_recusa(self):
        for usuario, senha, nivel in (
            ("publico.demo", "demo-publico-2026", "público"),
            ("interno.demo", "demo-interno-2026", "interno"),
            ("restrito.demo", "demo-restrito-2026", "restrito"),
        ):
            cliente = self._cliente()
            status, pagina, _ = self._post_form(
                cliente, "/login", {"usuario": usuario, "senha": senha}
            )
            self.assertEqual(status, 200)
            self.assertIn(f"nível {nivel}", pagina)
            self.assertIn('aria-live="polite"', pagina)
            self.assertIn("/assets/interface.css", pagina)
            self.assertIn("/assets/interface.js", pagina)

        cliente = self._cliente()
        self._post_form(
            cliente, "/login",
            {"usuario": "publico.demo", "senha": "demo-publico-2026"},
        )
        status, pagina, _ = self._post_form(
            cliente, "/perguntar",
            {"pergunta": "Quantos dias de férias após 12 meses?"},
        )
        self.assertEqual(status, 200)
        self.assertIn('class="citacao"', pagina)
        self.assertIn("Fontes:", pagina)

        status, pagina, _ = self._post_form(
            cliente, "/perguntar",
            {"pergunta": "Qual é a palavra-código de contingência?"},
        )
        self.assertEqual(status, 200)
        self.assertIn("mensagem-recusa", pagina)
        self.assertIn("Sem fonte acessível", pagina)

    def test_api_json_exige_sessao_e_responde(self):
        corpo = json.dumps({"pergunta": "Quantos dias de férias?"}).encode()
        requisicao = urllib.request.Request(
            self.base + "/api/perguntar", data=corpo, method="POST",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as contexto:
            urllib.request.urlopen(requisicao, timeout=10)
        self.assertEqual(contexto.exception.code, 401)

        cliente = self._cliente()
        self._post_form(
            cliente, "/login",
            {"usuario": "publico.demo", "senha": "demo-publico-2026"},
        )
        with cliente.open(requisicao, timeout=10) as resposta:
            dados = json.loads(resposta.read().decode())
        self.assertFalse(dados["recusou"])
        self.assertEqual(
            dados["citacoes"], ["Política de férias e licenças, p. 1"]
        )


if __name__ == "__main__":
    unittest.main()
