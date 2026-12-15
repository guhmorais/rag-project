"""Interface web com login (fase 4), só biblioteca padrão.

Sem Streamlit e sem dependência nova: http.server com sessão por cookie,
três usuários de demonstração (um por papel) e chat que responde pelo
ChatbotRAG já filtrado pelo nível do usuário logado. O polimento visual
(interface.css/interface.js, código próprio, nenhuma biblioteca de
animação) é aprimoramento progressivo: sem JavaScript, o formulário
tradicional continua funcionando. Nunca exponha esta interface
publicamente sem trocar as senhas de demonstração e sem HTTPS na frente
(ver README, seção de hospedagem).

Senhas de demonstração (TROCAR antes de expor):
    publico.demo  / demo-publico-2026
    interno.demo  / demo-interno-2026
    restrito.demo / demo-restrito-2026
No código ficam só os hashes PBKDF2; a troca é gerar novos hashes com
`python3 -m rag_portfolio.web --gerar-hash` e substituir em USUARIOS.

Uso local:
    GROQ_API_KEY=... PYTHONPATH=src python3 -m rag_portfolio.web
    # abre em http://127.0.0.1:8765

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import html
import json
import os
import re
import secrets
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .ingestao import carregar_documentos
from .modelos import NivelAcesso
from .resposta import CacheRespostas, ChatbotRAG, ClienteGroq, ModeloLLM, Resposta

_RAIZ = Path(__file__).resolve().parents[2]
_PASTA_DOCUMENTOS = _RAIZ / "data" / "documentos"
_CACHE = _RAIZ / "data" / "cache_respostas.json"
_ITERACOES = 200_000


def gerar_hash(senha: str, sal: bytes | None = None) -> str:
    sal = sal or secrets.token_bytes(16)
    derivado = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, _ITERACOES)
    return f"pbkdf2${_ITERACOES}${sal.hex()}${derivado.hex()}"


def conferir_senha(senha: str, guardado: str) -> bool:
    try:
        _, iteracoes, sal_hex, esperado = guardado.split("$")
        derivado = hashlib.pbkdf2_hmac(
            "sha256", senha.encode(), bytes.fromhex(sal_hex), int(iteracoes)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derivado.hex(), esperado)


# Usuários de demonstração: trocar as senhas antes de qualquer exposição.
USUARIOS: dict[str, tuple[str, NivelAcesso]] = {
    "publico.demo": (
        "pbkdf2$200000$1a2b3c4d5e6f708192a3b4c5d6e7f809$849dcbaf982d160e66346331568a295c277b0dcebaea440389030c07ed36aecf",
        NivelAcesso.PUBLICO,
    ),
    "interno.demo": (
        "pbkdf2$200000$2b3c4d5e6f708192a3b4c5d6e7f8091a$8f536af86fe4c16d457ede11ae7dd986ee746ce262dd4b11f4c734cb79cdf6ce",
        NivelAcesso.INTERNO,
    ),
    "restrito.demo": (
        "pbkdf2$200000$3c4d5e6f708192a3b4c5d6e7f8091a2b$788caa885fb141610d9bda5c8e762aa66d13d91ebdbac945f29d5c0cfdcc7c7c",
        NivelAcesso.RESTRITO,
    ),
}


def autenticar(usuario: str, senha: str) -> NivelAcesso | None:
    registro = USUARIOS.get(usuario.strip().lower())
    if registro is None:
        return None
    guardado, nivel = registro
    return nivel if conferir_senha(senha, guardado) else None


_CABECALHOS_SEGURANCA = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

_ATIVOS = {
    "/assets/interface.css": ("interface.css", "text/css; charset=utf-8"),
    "/assets/interface.js": ("interface.js", "text/javascript; charset=utf-8"),
}


def _ativo(caminho: str) -> bytes:
    return (Path(__file__).parent / caminho).read_bytes()


_CITACAO_HTML_RE = re.compile(r"\[([^\],]+,\s*p\.\s*\d+)\]")


def _formatar_texto(texto: str) -> str:
    """Escapa o texto e destaca [Documento, p. N] como selo de fonte."""
    return _CITACAO_HTML_RE.sub(
        r'<span class="citacao" title="Fonte citada">[\1]</span>',
        html.escape(texto),
    )


def _pagina(corpo: str) -> str:
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chatbot RAG — Nortevia Logística (fictícia)</title>
<link rel="stylesheet" href="/assets/interface.css">
</head><body><main class="pagina">
<header class="cabecalho">
<h1>Chatbot RAG com filtro de acesso</h1>
<p>Responde só dos documentos do seu nível, citando a fonte — ou recusa.</p>
</header>
{corpo}
</main>
<script src="/assets/interface.js" defer></script>
</body></html>"""


def _pagina_login(erro: str = "") -> str:
    aviso = f'<p class="erro" role="alert">{html.escape(erro)}</p>' if erro else ""
    corpo = f"""<section class="cartao escalonado" aria-label="Entrar">
{aviso}
<form method="post" action="/login">
<label for="usuario">Usuário</label>
<input id="usuario" name="usuario" required autocomplete="username">
<label for="senha">Senha</label>
<input id="senha" name="senha" type="password" required autocomplete="current-password">
<button type="submit">Entrar</button></form>
<p class="ajuda">Usuários de demonstração: publico.demo, interno.demo,
restrito.demo (senhas no README; trocar antes de expor).</p>
</section>"""
    return _pagina(corpo)


_SUGESTOES = (
    "Quantos dias de férias um colaborador tem após 12 meses de trabalho?",
    "Quais serviços a Nortevia oferece?",
    "O que é o Projeto Aurora?",
)


def _bloco_resposta(resposta: Resposta | None, pergunta: str = "") -> str:
    if resposta is None:
        return ""
    partes = []
    if pergunta:
        partes.append(
            f'<div class="mensagem mensagem-usuario">{html.escape(pergunta)}</div>'
        )
    classe = "mensagem mensagem-assistente"
    rotulo = ""
    if resposta.recusou:
        classe += " mensagem-recusa"
        rotulo = '<span class="rotulo-recusa">Sem fonte acessível</span>'
    fontes = ""
    if resposta.citacoes:
        selos = " ".join(
            f'<span class="citacao">[{html.escape(c)}]</span>'
            for c in resposta.citacoes
        )
        fontes = f'<div class="fontes">Fontes: {selos}</div>'
    partes.append(
        f'<div class="{classe}">{rotulo}{_formatar_texto(resposta.texto)}{fontes}</div>'
    )
    return "".join(partes)


def _pagina_chat(
    usuario: str,
    nivel: NivelAcesso,
    resposta: Resposta | None = None,
    pergunta: str = "",
) -> str:
    sugestoes = "".join(
        f'<button type="button" class="sugestao" data-pergunta="{html.escape(s, quote=True)}">'
        f"{html.escape(s)}</button>"
        for s in _SUGESTOES
    )
    corpo = f"""<section class="cartao" aria-label="Conversa">
<div class="sessao"><span>Logado como <strong>{html.escape(usuario)}</strong>
<span class="nivel">nível {nivel.rotulo}</span></span>
<a href="/sair">Sair</a></div>
<div id="conversa" class="conversa" aria-live="polite">
{_bloco_resposta(resposta, pergunta)}</div>
<form id="form-pergunta" method="post" action="/perguntar">
<label for="pergunta">Pergunta</label>
<div class="pergunta-linha">
<input id="pergunta" name="pergunta" required maxlength="500"
 placeholder="Pergunte sobre os documentos do seu nível…">
<button id="botao-perguntar" type="submit">Perguntar</button>
</div></form>
<div class="sugestoes" aria-label="Perguntas de exemplo">{sugestoes}</div>
</section>"""
    return _pagina(corpo)


class Aplicacao:
    """Estado da interface: chatbot + sessões. Separado do HTTP p/ testar."""

    def __init__(self, chatbot: ChatbotRAG):
        self.chatbot = chatbot
        self.sessoes: dict[str, tuple[str, NivelAcesso]] = {}

    def entrar(self, usuario: str, senha: str) -> str | None:
        nivel = autenticar(usuario, senha)
        if nivel is None:
            return None
        token = secrets.token_urlsafe(32)
        self.sessoes[token] = (usuario.strip().lower(), nivel)
        return token

    def sessao(self, token: str | None) -> tuple[str, NivelAcesso] | None:
        return self.sessoes.get(token or "")

    def sair(self, token: str | None) -> None:
        self.sessoes.pop(token or "", None)

    def perguntar(self, token: str | None, pergunta: str) -> str | None:
        resposta = self.perguntar_detalhado(token, pergunta)
        return resposta.texto if resposta is not None else None

    def perguntar_detalhado(
        self, token: str | None, pergunta: str
    ) -> Resposta | None:
        sessao = self.sessao(token)
        if sessao is None:
            return None
        _, nivel = sessao
        return self.chatbot.responder(pergunta, nivel)


def criar_manipulador(aplicacao: Aplicacao):
    class Manipulador(BaseHTTPRequestHandler):
        def _token(self) -> str | None:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            pedaco = cookie.get("sessao")
            return pedaco.value if pedaco else None

        def _enviar(self, corpo, status=HTTPStatus.OK, extras=None,
                    tipo="text/html; charset=utf-8"):
            dados = corpo.encode() if isinstance(corpo, str) else corpo
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            for chave, valor in _CABECALHOS_SEGURANCA.items():
                self.send_header(chave, valor)
            for chave, valor in (extras or {}).items():
                self.send_header(chave, valor)
            self.end_headers()
            self.wfile.write(dados)

        def _enviar_json(self, objeto, status=HTTPStatus.OK):
            self._enviar(json.dumps(objeto, ensure_ascii=False), status,
                         tipo="application/json; charset=utf-8")

        def _formulario(self) -> dict[str, str]:
            tamanho = int(self.headers.get("Content-Length", 0))
            bruto = self.rfile.read(tamanho).decode()
            return {k: v[0] for k, v in parse_qs(bruto).items()}

        def do_GET(self):
            if self.path in _ATIVOS:
                arquivo, tipo = _ATIVOS[self.path]
                self._enviar(_ativo(arquivo), tipo=tipo,
                             extras={"Cache-Control": "public, max-age=3600"})
                return
            if self.path == "/sair":
                aplicacao.sair(self._token())
                self._enviar(
                    _pagina_login(),
                    extras={"Set-Cookie": "sessao=; Path=/; Max-Age=0; HttpOnly"},
                )
                return
            sessao = aplicacao.sessao(self._token())
            if sessao is None:
                self._enviar(_pagina_login())
            else:
                self._enviar(_pagina_chat(*sessao))

        def do_POST(self):
            if self.path == "/api/perguntar":
                sessao = aplicacao.sessao(self._token())
                if sessao is None:
                    self._enviar_json({"erro": "sessao-expirada"},
                                      HTTPStatus.UNAUTHORIZED)
                    return
                tamanho = int(self.headers.get("Content-Length", 0))
                try:
                    pergunta = str(json.loads(
                        self.rfile.read(tamanho).decode() or "{}"
                    ).get("pergunta", "")).strip()
                except (ValueError, UnicodeDecodeError):
                    pergunta = ""
                if not pergunta or len(pergunta) > 500:
                    self._enviar_json({"erro": "pergunta-invalida"},
                                      HTTPStatus.BAD_REQUEST)
                    return
                resposta = aplicacao.perguntar_detalhado(
                    self._token(), pergunta)
                self._enviar_json({
                    "texto": resposta.texto,
                    "recusou": resposta.recusou,
                    "citacoes": list(resposta.citacoes),
                })
                return
            dados = self._formulario()
            if self.path == "/login":
                token = aplicacao.entrar(
                    dados.get("usuario", ""), dados.get("senha", "")
                )
                if token is None:
                    self._enviar(
                        _pagina_login("Usuário ou senha inválidos."),
                        HTTPStatus.UNAUTHORIZED,
                    )
                    return
                sessao = aplicacao.sessao(token)
                self._enviar(
                    _pagina_chat(*sessao),
                    extras={
                        "Set-Cookie": f"sessao={token}; Path=/; HttpOnly; SameSite=Lax"
                    },
                )
                return
            if self.path == "/perguntar":
                sessao = aplicacao.sessao(self._token())
                if sessao is None:
                    self._enviar(_pagina_login(), HTTPStatus.UNAUTHORIZED)
                    return
                pergunta = dados.get("pergunta", "")
                resposta = aplicacao.perguntar_detalhado(
                    self._token(), pergunta
                )
                self._enviar(_pagina_chat(*sessao, resposta, pergunta))
                return
            self._enviar(_pagina_login(), HTTPStatus.NOT_FOUND)

        def log_message(self, *args):  # sem log de acesso com dados do usuário
            pass

    return Manipulador


def main() -> int:
    parser = argparse.ArgumentParser(description="Interface web do chatbot RAG.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument(
        "--porta", type=int, default=int(os.environ.get("PORT", "8765"))
    )
    parser.add_argument(
        "--gerar-hash",
        action="store_true",
        help="Lê uma senha do terminal e imprime o hash para USUARIOS.",
    )
    argumentos = parser.parse_args()
    if argumentos.gerar_hash:
        import getpass

        print(gerar_hash(getpass.getpass("Nova senha: ")))
        return 0

    modelo: ModeloLLM = ClienteGroq()  # exige GROQ_API_KEY no ambiente
    chatbot = ChatbotRAG(
        carregar_documentos(_PASTA_DOCUMENTOS),
        modelo,
        cache=CacheRespostas(_CACHE),
    )
    servidor = ThreadingHTTPServer(
        (argumentos.host, argumentos.porta), criar_manipulador(Aplicacao(chatbot))
    )
    print(f"Chatbot em http://{argumentos.host}:{argumentos.porta} (Ctrl+C para parar)")
    servidor.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
