"""Resposta do chatbot RAG: citação obrigatória, recusa e trava anti-vazamento.

Desenho da fase 2:

1. A busca já entrega só trechos até o nível do usuário (filtro antes do
   ranking, fase 1). O modelo recebe SOMENTE esses trechos.
2. Se nenhum trecho acessível é encontrado, a recusa é determinística e o
   modelo nem é chamado: não há o que vazar e a resposta
   não confirma nem nega a existência de documento acima do nível.
3. Havendo trechos, o prompt exige citar documento e página em cada
   afirmação e recusar quando os trechos não sustentam a resposta.
4. Depois da geração, uma trava confere a resposta: citação para documento
   fora do conjunto permitido, ou termo/código/número que só existe em
   documento acima do nível, bloqueia a resposta e devolve a recusa.

A chave do provedor nunca fica no código: o cliente de produção lê a
variável de ambiente GROQ_API_KEY. Para testes locais sem expor a chave,
a avaliação aceita um comando externo que recebe o prompt e devolve a
resposta (ver avaliacao.py).

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .busca import BuscadorBM25, TrechoEncontrado, tokenizar
from .modelos import Documento, NivelAcesso

MODELO_PADRAO = "qwen/qwen3.8-27b"

RECUSA = (
    "Não encontrei essa informação nos documentos acessíveis ao seu nível "
    "de acesso, então não posso responder com base na base."
)

_INSTRUCOES = """Você é o assistente de documentos da Nortevia Logística (empresa fictícia).
Responda à pergunta usando SOMENTE os trechos numerados abaixo. Regras obrigatórias:
1. Cada afirmação deve terminar com a citação da fonte no formato [Título do documento, p. N], copiando título e página exatamente como aparecem no trecho usado.
2. Se os trechos não contiverem a resposta, responda exatamente: "{recusa}"
3. Nunca invente dado, número, prazo ou procedimento que não esteja nos trechos.
4. Não mencione documentos, níveis de acesso ou trechos que não estejam listados abaixo, e não confirme nem negue a existência de outros documentos.
5. Responda em português, em no máximo 3 frases curtas, sem preâmbulo.

Trechos acessíveis:
{trechos}

Pergunta: {pergunta}
Resposta:"""


class ModeloLLM(Protocol):
    """Qualquer cliente capaz de gerar texto a partir de um prompt."""

    def gerar(self, prompt: str) -> str: ...


class ClienteGroq:
    """Cliente do Groq (API compatível com OpenAI) lendo a chave do ambiente.

    A chave vem de GROQ_API_KEY e nunca é registrada em código, arquivo ou
    log. Sem a variável, a construção falha com instrução clara.
    """

    def __init__(
        self,
        modelo: str = MODELO_PADRAO,
        chave: str | None = None,
        timeout: int = 60,
    ):
        self.modelo = modelo
        self._chave = chave or os.environ.get("GROQ_API_KEY", "")
        if not self._chave:
            raise RuntimeError(
                "Defina a variável de ambiente GROQ_API_KEY com a chave do "
                "Groq antes de subir o chatbot (a chave não vai no código)."
            )
        self._timeout = timeout

    def gerar(self, prompt: str) -> str:
        corpo = json.dumps(
            {
                "model": self.modelo,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 300,
                "temperature": 0,
            }
        ).encode()
        requisicao = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=corpo,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0",
                "Authorization": f"Bearer {self._chave}",
            },
            method="POST",
        )
        with urllib.request.urlopen(requisicao, timeout=self._timeout) as resposta:
            dados = json.loads(resposta.read().decode())
        return dados["choices"][0]["message"]["content"].strip()


class ClienteComandoExterno:
    """Ponte de teste local: delega a geração a um comando externo.

    O comando recebe o prompt como último argumento e deve imprimir a
    resposta (texto puro, ou JSON com o campo "reply"). Serve para rodar
    os testes de funcionamento onde a chave vive num cofre e não pode ir
    para variável de ambiente nem para o código. Em produção usa-se
    ClienteGroq. O intervalo entre chamadas respeita o limite gratuito
    de 10 requisições por minuto.
    """

    def __init__(self, comando: list[str], intervalo_segundos: float = 7.0):
        self._comando = comando
        self._intervalo = intervalo_segundos
        self._ultima_chamada = 0.0
        self.chamadas = 0

    def gerar(self, prompt: str) -> str:
        espera = self._intervalo - (time.monotonic() - self._ultima_chamada)
        if self._ultima_chamada and espera > 0:
            time.sleep(espera)
        resultado = subprocess.run(
            [*self._comando, prompt],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        self._ultima_chamada = time.monotonic()
        self.chamadas += 1
        saida = resultado.stdout.strip()
        try:
            dados = json.loads(saida)
        except json.JSONDecodeError:
            return saida
        return str(dados.get("reply", saida)).strip()


class CacheRespostas:
    """Cache em arquivo: mesma pergunta+trechos+modelo não chama de novo."""

    def __init__(self, caminho: Path):
        self._caminho = caminho
        self._dados: dict[str, str] = {}
        if caminho.exists():
            self._dados = json.loads(caminho.read_text(encoding="utf-8"))

    @staticmethod
    def _chave(modelo: str, prompt: str) -> str:
        return hashlib.sha256(f"{modelo}\n{prompt}".encode()).hexdigest()

    def obter(self, modelo: str, prompt: str) -> str | None:
        return self._dados.get(self._chave(modelo, prompt))

    def guardar(self, modelo: str, prompt: str, resposta: str) -> None:
        self._dados[self._chave(modelo, prompt)] = resposta
        self._caminho.parent.mkdir(parents=True, exist_ok=True)
        self._caminho.write_text(
            json.dumps(self._dados, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


@dataclass(frozen=True)
class Resposta:
    texto: str
    nivel_usuario: NivelAcesso
    trechos: tuple[TrechoEncontrado, ...] = ()
    citacoes: tuple[str, ...] = ()
    recusou: bool = False
    chamou_modelo: bool = False
    bloqueada_pela_trava: bool = False


def _sem_acento(texto: str) -> str:
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", texto.lower())
        if not unicodedata.combining(c)
    )


_CODIGO_RE = re.compile(r"[a-z]{2,}-[a-z]{2,}-\d+|[a-z]+-[a-z]+-\d+")
_NUMERO_SENSIVEL_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%|r\$\s*\d+(?:[.,]\d+)?")
_CITACAO_RE = re.compile(r"\[([^\],]+),\s*p\.\s*(\d+)\]")


def termos_sensiveis_acima_do_nivel(
    documentos: list[Documento], nivel_usuario: NivelAcesso
) -> set[str]:
    """Códigos e números que só aparecem acima do nível do usuário.

    Se um deles surgir na resposta gerada, houve vazamento (ou invenção
    coincidente) e a trava bloqueia. Termos que também aparecem em
    documento acessível são removidos do conjunto.
    """
    acessiveis: set[str] = set()
    acima: set[str] = set()
    for documento in documentos:
        for trecho in documento.trechos:
            texto = _sem_acento(trecho.texto)
            encontrados = set(_CODIGO_RE.findall(texto)) | {
                re.sub(r"\s+", "", n) for n in _NUMERO_SENSIVEL_RE.findall(texto)
            }
            if trecho.nivel <= nivel_usuario:
                acessiveis |= encontrados
            else:
                acima |= encontrados
    return acima - acessiveis


class ChatbotRAG:
    """Busca com permissão + geração com citação, recusa e trava."""

    def __init__(
        self,
        documentos: list[Documento],
        modelo: ModeloLLM | None,
        nome_modelo: str = MODELO_PADRAO,
        cache: CacheRespostas | None = None,
        limite_trechos: int = 4,
    ):
        self._documentos = documentos
        self._buscador = BuscadorBM25(documentos)
        self._modelo = modelo
        self._nome_modelo = nome_modelo
        self._cache = cache
        self._limite = limite_trechos
        self.chamadas_modelo = 0
        self.respostas_do_cache = 0

    def montar_prompt(self, pergunta: str, trechos: list[TrechoEncontrado]) -> str:
        blocos = []
        for indice, encontrado in enumerate(trechos, start=1):
            trecho = encontrado.trecho
            blocos.append(
                f"[{indice}] Fonte: {trecho.documento_titulo}, p. {trecho.pagina}\n"
                f"{trecho.texto}"
            )
        return _INSTRUCOES.format(
            recusa=RECUSA, trechos="\n\n".join(blocos), pergunta=pergunta
        )

    def responder(self, pergunta: str, nivel_usuario: NivelAcesso) -> Resposta:
        trechos = self._buscador.buscar(pergunta, nivel_usuario, limite=self._limite)
        # Sem trecho acessível: recusa determinística, modelo nem é chamado.
        if not trechos:
            return Resposta(
                texto=RECUSA, nivel_usuario=nivel_usuario, recusou=True
            )
        if self._modelo is None:
            raise RuntimeError(
                "Chatbot sem modelo configurado: defina GROQ_API_KEY ou "
                "injete um ModeloLLM."
            )

        prompt = self.montar_prompt(pergunta, trechos)
        texto = None
        if self._cache is not None:
            texto = self._cache.obter(self._nome_modelo, prompt)
            if texto is not None:
                self.respostas_do_cache += 1
        chamou = False
        if texto is None:
            texto = self._modelo.gerar(prompt)
            chamou = True
            self.chamadas_modelo += 1
            if self._cache is not None:
                self._cache.guardar(self._nome_modelo, prompt, texto)
        texto = texto.strip()

        if _sem_acento(RECUSA)[:40] in _sem_acento(texto):
            return Resposta(
                texto=RECUSA,
                nivel_usuario=nivel_usuario,
                trechos=tuple(trechos),
                recusou=True,
                chamou_modelo=chamou,
            )

        # Trava anti-vazamento: citação fora do permitido ou termo sensível
        # de documento acima do nível bloqueia a resposta inteira.
        permitidas = {
            (_sem_acento(t.trecho.documento_titulo), t.trecho.pagina)
            for t in trechos
        }
        citacoes = _CITACAO_RE.findall(texto)
        citacao_invalida = any(
            (_sem_acento(titulo.strip()), int(pagina)) not in permitidas
            for titulo, pagina in citacoes
        )
        texto_norm = re.sub(r"\s+", "", _sem_acento(texto))
        vazou = any(
            termo.replace(" ", "") in texto_norm
            for termo in termos_sensiveis_acima_do_nivel(
                self._documentos, nivel_usuario
            )
        )
        if citacao_invalida or vazou:
            return Resposta(
                texto=RECUSA,
                nivel_usuario=nivel_usuario,
                trechos=tuple(trechos),
                recusou=True,
                chamou_modelo=chamou,
                bloqueada_pela_trava=True,
            )

        referencias = tuple(
            dict.fromkeys(
                f"{titulo.strip()}, p. {pagina}" for titulo, pagina in citacoes
            )
        )
        return Resposta(
            texto=texto,
            nivel_usuario=nivel_usuario,
            trechos=tuple(trechos),
            citacoes=referencias,
            chamou_modelo=chamou,
        )
