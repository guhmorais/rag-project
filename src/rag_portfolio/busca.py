"""Busca BM25 em Python puro, com filtro de acesso antes da busca.

A decisão central do projeto: o filtro de nível é aplicado ANTES de
qualquer pontuação. Trechos acima do nível do usuário não entram no
conjunto pesquisável — nem para ranquear, nem para calcular as
estatísticas (IDF) da busca. Assim, conteúdo restrito não vaza nem
indiretamente pelo resultado de um usuário público.

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from .modelos import Documento, NivelAcesso, Trecho

_STOPWORDS = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "do", "dos",
    "e", "em", "é", "na", "nas", "no", "nos", "o", "os", "para", "por",
    "que", "se", "sem", "um", "uma", "uns", "umas",
}
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-][a-z0-9]+)*")


def tokenizar(texto: str) -> list[str]:
    """Minúsculas, sem acentos, sem stopwords. Mantém códigos como nvt-int-42."""
    sem_acento = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texto.lower())
        if not unicodedata.combining(caractere)
    )
    return [
        token
        for token in _TOKEN_RE.findall(sem_acento)
        if token not in _STOPWORDS and len(token) > 1
    ]


@dataclass(frozen=True)
class TrechoEncontrado:
    trecho: Trecho
    pontuacao: float


class BuscadorBM25:
    """Índice BM25 sobre os trechos, consultado sempre com um nível."""

    def __init__(self, documentos: list[Documento], k1: float = 1.5, b: float = 0.75):
        self._trechos: list[Trecho] = [
            trecho for documento in documentos for trecho in documento.trechos
        ]
        self._tokens: dict[int, list[str]] = {
            id(trecho): tokenizar(f"{trecho.documento_titulo} {trecho.texto}")
            for trecho in self._trechos
        }
        self._k1 = k1
        self._b = b

    @property
    def total_trechos(self) -> int:
        return len(self._trechos)

    def buscar(
        self,
        consulta: str,
        nivel_usuario: NivelAcesso,
        limite: int = 5,
    ) -> list[TrechoEncontrado]:
        """Retorna só trechos até o nível do usuário, melhor pontuação primeiro."""
        termos = tokenizar(consulta)
        if not termos or limite < 1:
            return []

        # 1) Filtro de acesso ANTES da busca: o conjunto pesquisável já
        #    nasce sem nenhum trecho acima do nível do usuário.
        permitidos = [
            trecho for trecho in self._trechos if trecho.nivel <= nivel_usuario
        ]
        if not permitidos:
            return []

        # 2) Estatísticas BM25 calculadas só sobre o conjunto permitido.
        total = len(permitidos)
        tamanhos = {id(t): len(self._tokens[id(t)]) for t in permitidos}
        tamanho_medio = sum(tamanhos.values()) / total or 1.0
        frequencia_documentos: Counter[str] = Counter()
        for trecho in permitidos:
            for termo in set(self._tokens[id(trecho)]):
                frequencia_documentos[termo] += 1

        resultados: list[TrechoEncontrado] = []
        for trecho in permitidos:
            contagem = Counter(self._tokens[id(trecho)])
            pontuacao = 0.0
            for termo in termos:
                ocorrencias = contagem.get(termo, 0)
                if not ocorrencias:
                    continue
                documentos_com_termo = frequencia_documentos[termo]
                idf = math.log(
                    1 + (total - documentos_com_termo + 0.5)
                    / (documentos_com_termo + 0.5)
                )
                denominador = ocorrencias + self._k1 * (
                    1 - self._b + self._b * tamanhos[id(trecho)] / tamanho_medio
                )
                pontuacao += idf * (ocorrencias * (self._k1 + 1)) / denominador
            if pontuacao > 0:
                resultados.append(TrechoEncontrado(trecho=trecho, pontuacao=pontuacao))

        resultados.sort(key=lambda item: item.pontuacao, reverse=True)
        return resultados[:limite]
