"""Protótipo RAG com filtro de acesso por nível.

Autor: Gustavo Carvalho Morais
"""

from .busca import BuscadorBM25, TrechoEncontrado
from .ingestao import carregar_documentos
from .modelos import Documento, NivelAcesso, Trecho

__all__ = [
    "BuscadorBM25",
    "Documento",
    "NivelAcesso",
    "Trecho",
    "TrechoEncontrado",
    "carregar_documentos",
]
