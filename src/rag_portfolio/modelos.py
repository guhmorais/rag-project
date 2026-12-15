"""Modelos de dados do protótipo.

Autor: Gustavo Carvalho Morais
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class NivelAcesso(IntEnum):
    """Níveis de acesso, do menos para o mais privilegiado.

    Um usuário enxerga documentos do seu nível e de todos os níveis
    abaixo dele: público < interno < restrito.
    """

    PUBLICO = 0
    INTERNO = 1
    RESTRITO = 2

    @classmethod
    def de_texto(cls, texto: str) -> "NivelAcesso":
        """Converte 'publico'/'interno'/'restrito' (com ou sem acento)."""
        normalizado = (
            texto.strip()
            .lower()
            .replace("ú", "u")
            .replace("í", "i")
        )
        mapa = {
            "publico": cls.PUBLICO,
            "interno": cls.INTERNO,
            "restrito": cls.RESTRITO,
        }
        if normalizado not in mapa:
            raise ValueError(
                f"Nível de acesso desconhecido: {texto!r}. "
                "Use publico, interno ou restrito."
            )
        return mapa[normalizado]

    @property
    def rotulo(self) -> str:
        return {
            NivelAcesso.PUBLICO: "público",
            NivelAcesso.INTERNO: "interno",
            NivelAcesso.RESTRITO: "restrito",
        }[self]


@dataclass(frozen=True)
class Trecho:
    """Um trecho indexável, sempre com metadados de origem e nível."""

    documento_id: str
    documento_titulo: str
    nivel: NivelAcesso
    pagina: int
    numero: int
    texto: str

    @property
    def referencia(self) -> str:
        """Referência citável, ex.: 'Política de férias e licenças, p. 1'."""
        return f"{self.documento_titulo}, p. {self.pagina}"


@dataclass(frozen=True)
class Documento:
    id: str
    titulo: str
    nivel: NivelAcesso
    trechos: tuple[Trecho, ...]
