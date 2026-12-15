// Interface do chatbot RAG — JavaScript próprio, sem biblioteca.
// Aprimoramento progressivo: sem este arquivo, o formulário continua
// funcionando pelo POST tradicional. Com ele, a conversa acontece sem
// recarregar a página, com indicador enquanto o modelo responde.
// Autor: Gustavo Carvalho Morais
"use strict";

(function () {
  var formulario = document.getElementById("form-pergunta");
  if (!formulario || !window.fetch) return;

  var conversa = document.getElementById("conversa");
  var campo = document.getElementById("pergunta");
  var botao = document.getElementById("botao-perguntar");
  var semAnimacao = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function escapar(texto) {
    var div = document.createElement("div");
    div.textContent = texto;
    return div.innerHTML;
  }

  // Destaca [Documento, p. N] como selo de fonte, igual ao servidor.
  function destacarCitacoes(texto) {
    return escapar(texto).replace(
      /\[([^\],]+,\s*p\.\s*\d+)\]/g,
      '<span class="citacao" title="Fonte citada">[$1]</span>'
    );
  }

  function rolarPara(elemento) {
    elemento.scrollIntoView({
      behavior: semAnimacao ? "auto" : "smooth",
      block: "nearest",
    });
  }

  function adicionarMensagem(classe, html) {
    var div = document.createElement("div");
    div.className = "mensagem " + classe;
    div.innerHTML = html;
    conversa.appendChild(div);
    rolarPara(div);
    return div;
  }

  function mostrarConsultando() {
    var div = document.createElement("div");
    div.className = "consultando";
    div.setAttribute("role", "status");
    div.innerHTML =
      '<span class="pontos" aria-hidden="true"><span></span><span></span><span></span></span>' +
      "Consultando a base…";
    conversa.appendChild(div);
    rolarPara(div);
    return div;
  }

  document.querySelectorAll(".sugestao").forEach(function (chip) {
    chip.addEventListener("click", function () {
      campo.value = chip.getAttribute("data-pergunta") || chip.textContent.trim();
      campo.focus();
    });
  });

  formulario.addEventListener("submit", function (evento) {
    var pergunta = campo.value.trim();
    if (!pergunta) return;
    evento.preventDefault();

    adicionarMensagem("mensagem-usuario", escapar(pergunta));
    campo.value = "";
    botao.disabled = true;
    botao.textContent = "Consultando…";
    var consultando = mostrarConsultando();

    fetch("/api/perguntar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pergunta: pergunta }),
    })
      .then(function (resposta) {
        if (resposta.status === 401) {
          throw new Error("sessao-expirada");
        }
        if (!resposta.ok) throw new Error("falha");
        return resposta.json();
      })
      .then(function (dados) {
        consultando.remove();
        var html = "";
        if (dados.recusou) {
          html += '<span class="rotulo-recusa">Sem fonte acessível</span>';
        }
        html += destacarCitacoes(dados.texto);
        if (dados.citacoes && dados.citacoes.length) {
          html += '<div class="fontes">Fontes: ' +
            dados.citacoes.map(function (c) {
              return '<span class="citacao">[' + escapar(c) + "]</span>";
            }).join(" ") + "</div>";
        }
        adicionarMensagem(
          "mensagem-assistente" + (dados.recusou ? " mensagem-recusa" : ""),
          html
        );
      })
      .catch(function (erro) {
        consultando.remove();
        var texto = erro.message === "sessao-expirada"
          ? "Sua sessão expirou. Recarregue a página para entrar de novo."
          : "Não consegui consultar a base agora. Tente de novo em instantes.";
        adicionarMensagem("mensagem-assistente mensagem-recusa", escapar(texto));
      })
      .finally(function () {
        botao.disabled = false;
        botao.textContent = "Perguntar";
        campo.focus();
      });
  });
})();
