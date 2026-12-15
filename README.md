# Chatbot RAG com filtro de acesso por nível

Assistente de perguntas e respostas sobre os documentos da sua empresa.
Você pergunta em linguagem comum, ele responde com a informação e mostra
de qual documento e página ela veio. Se a resposta não estiver nos
documentos que você pode ver, ele diz que não encontrou, em vez de
inventar.

A diferença para um chatbot comum é o controle de acesso: cada usuário
tem um nível (público, interno ou restrito) e só enxerga os documentos
do seu nível. Documento acima do seu nível não aparece na busca, não
vai para o modelo e não vaza na resposta.

A base de demonstração é uma empresa fictícia, a Nortevia Logística,
com documentos nos três níveis.

## Veja funcionando

Usuário público pergunta: "Quantos dias de férias um colaborador tem
após 12 meses de trabalho?"

> Todo colaborador tem direito a 30 dias de férias após 12 meses de
> trabalho [Política de férias e licenças, p. 1].

O mesmo usuário pergunta sobre um projeto que está em documento
restrito:

> Não encontrei essa informação nos documentos acessíveis ao seu nível
> de acesso, então não posso responder com base na base.

Ele não confirma nem nega que o documento existe. Para quem não tem
permissão, é como se não existisse.

## Qualidade medida

O projeto é avaliado com um gabarito próprio de 30 perguntas, incluindo
perguntas sem resposta na base e perguntas acima do nível do usuário:

| Métrica | Resultado |
|---|---|
| Respostas com a fonte certa citada | **95% (19 de 20)** |
| Vazamento de documento entre níveis | **0** |
| Recusa correta quando não devia responder | **100% (10 de 10)** |

O detalhe pergunta a pergunta está em `data/resultado_avaliacao.csv`.

## Como funciona por dentro

Para quem quer o desenho técnico:

1. **Permissão antes da busca.** A busca BM25 roda só sobre os trechos
   do nível do usuário ou abaixo. O filtro é aplicado antes do
   ranqueamento, e até as estatísticas do BM25 (IDF) são calculadas
   apenas sobre o conjunto permitido, para nenhum sinal de documento
   restrito influenciar o resultado de quem não pode vê-lo.
2. **Geração só com o que foi permitido.** O modelo de linguagem
   recebe apenas os trechos recuperados, com instrução de citar
   documento e página em toda afirmação. Sem trecho acessível, a
   recusa é determinística e o modelo nem é chamado.
3. **Trava depois da geração.** A resposta é conferida antes de ser
   exibida: citação de documento fora do nível permitido, ou código e
   número que só existem acima do nível, bloqueiam a resposta.
4. **Avaliação reproduzível.** Gabarito em `data/gabarito.csv`, placar
   em `data/placar.json`, 29 testes automatizados cobrindo vazamento
   entre níveis, busca, citação, recusa e a interface.

Busca BM25 em Python puro, sem dependência externa. A interface web usa
só a biblioteca padrão do Python, com login e um usuário por nível.

Decisão consciente: BM25 em vez de embeddings. É simples, explicável e
suficiente para demonstrar a tese de permissão com placar medido.
Embedding só entra se uma avaliação futura mostrar ganho. E recusa
conservadora é preferível a resposta inventada: o modelo pode recusar
uma pergunta respondível por inferência, e isso é aceito como limite
do desenho.

## Como rodar

Requer Python 3.10 ou mais novo. Para gerar respostas novas, defina a
chave da API do provedor do modelo na variável de ambiente
`GROQ_API_KEY`.

```bash
# testes
PYTHONPATH=src python3 -m unittest discover -s tests -v

# interface web com login em http://127.0.0.1:8765
GROQ_API_KEY=<sua-chave> PYTHONPATH=src python3 -m rag_portfolio.web
```

Entre com um dos usuários de demonstração e faça a mesma pergunta com
níveis diferentes para ver a permissão agindo:

| Usuário | Senha | Nível |
|---|---|---|
| `publico.demo` | `demo-publico-2026` | público |
| `interno.demo` | `demo-interno-2026` | interno |
| `restrito.demo` | `demo-restrito-2026` | restrito |

## Estrutura

```
rag-portfolio/
├── data/                  # documentos fictícios e gabarito de avaliação
├── src/rag_portfolio/
│   ├── modelos.py         # níveis de acesso, documento, trecho
│   ├── ingestao.py        # documentos -> trechos com metadados
│   ├── busca.py           # BM25 com filtro de acesso antes da busca
│   ├── resposta.py        # geração com citação, recusa e trava
│   ├── avaliacao.py       # gabarito -> placar
│   ├── web.py             # interface web com login
│   ├── interface.css      # visual da interface
│   └── interface.js       # conversa sem recarregar a página
└── tests/
```

## Licença

MIT. Veja `LICENSE`.
