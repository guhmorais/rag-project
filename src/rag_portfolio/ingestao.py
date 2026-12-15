"""Ingestão dos documentos fictícios em Markdown.

Cada arquivo em data/documentos/ tem um cabeçalho simples (id, titulo,
nivel) e seções '## Página N'. Cada seção vira um Trecho com metadados:
documento, nível de acesso e página. É esse metadado que permite filtrar
por permissão antes da busca e citar a fonte depois.

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

import re
from pathlib import Path

from .modelos import Documento, NivelAcesso, Trecho

_PAGINA_RE = re.compile(r"^##\s+Página\s+(\d+)\s*$", re.MULTILINE)


def _ler_cabecalho(texto: str) -> tuple[dict[str, str], str]:
    if not texto.startswith("---"):
        raise ValueError("Documento sem cabeçalho de metadados (---).")
    _, cabecalho, corpo = texto.split("---", 2)
    metadados: dict[str, str] = {}
    for linha in cabecalho.strip().splitlines():
        if ":" in linha:
            chave, valor = linha.split(":", 1)
            metadados[chave.strip()] = valor.strip()
    for obrigatorio in ("id", "titulo", "nivel"):
        if obrigatorio not in metadados:
            raise ValueError(f"Cabeçalho sem o campo obrigatório {obrigatorio!r}.")
    return metadados, corpo.strip()


def carregar_documento(caminho: Path) -> Documento:
    metadados, corpo = _ler_cabecalho(caminho.read_text(encoding="utf-8"))
    nivel = NivelAcesso.de_texto(metadados["nivel"])

    partes = _PAGINA_RE.split(corpo)
    # partes = [antes, pagina1, texto1, pagina2, texto2, ...]
    trechos: list[Trecho] = []
    for indice in range(1, len(partes), 2):
        pagina = int(partes[indice])
        texto = " ".join(partes[indice + 1].split())
        if not texto:
            continue
        trechos.append(
            Trecho(
                documento_id=metadados["id"],
                documento_titulo=metadados["titulo"],
                nivel=nivel,
                pagina=pagina,
                numero=len(trechos) + 1,
                texto=texto,
            )
        )
    if not trechos:
        raise ValueError(f"Nenhum trecho com '## Página N' em {caminho.name}.")
    return Documento(
        id=metadados["id"],
        titulo=metadados["titulo"],
        nivel=nivel,
        trechos=tuple(trechos),
    )


def carregar_documentos(pasta: Path) -> list[Documento]:
    arquivos = sorted(pasta.glob("*.md"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum documento .md em {pasta}.")
    return [carregar_documento(arquivo) for arquivo in arquivos]
