"""Demonstração de linha de comando da fase 1.

Exemplos:
    PYTHONPATH=src python3 -m rag_portfolio.cli --nivel publico "férias"
    PYTHONPATH=src python3 -m rag_portfolio.cli --nivel publico "Projeto Aurora"
    PYTHONPATH=src python3 -m rag_portfolio.cli --nivel restrito "Projeto Aurora"

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .busca import BuscadorBM25
from .ingestao import carregar_documentos
from .modelos import NivelAcesso

_PASTA_DOCUMENTOS = Path(__file__).resolve().parents[2] / "data" / "documentos"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Busca com filtro de acesso nos documentos fictícios."
    )
    parser.add_argument(
        "--nivel",
        default="publico",
        choices=["publico", "interno", "restrito"],
        help="Nível do usuário que está perguntando (padrão: publico).",
    )
    parser.add_argument("--limite", type=int, default=5)
    parser.add_argument("consulta", help="Texto da pergunta/consulta.")
    argumentos = parser.parse_args()

    nivel = NivelAcesso.de_texto(argumentos.nivel)
    buscador = BuscadorBM25(carregar_documentos(_PASTA_DOCUMENTOS))
    resultados = buscador.buscar(argumentos.consulta, nivel, limite=argumentos.limite)

    print(f"Usuário de nível {nivel.rotulo} perguntou: {argumentos.consulta!r}")
    if not resultados:
        print("Nenhum trecho acessível encontrado para esse nível.")
        return 0
    for posicao, resultado in enumerate(resultados, start=1):
        trecho = resultado.trecho
        print(
            f"\n{posicao}. [{trecho.nivel.rotulo}] {trecho.referencia} "
            f"(pontuação {resultado.pontuacao:.3f})"
        )
        print(f"   {trecho.texto}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
