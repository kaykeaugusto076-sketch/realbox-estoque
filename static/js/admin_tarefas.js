// Django Admin → Usuários: chaves de tarefa (liga/desliga) e contador.
// Trocar o perfil marca as tarefas padrão daquele perfil.
document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll(".rb-tarefas").forEach(function (caixa) {
    const chaves = Array.from(caixa.querySelectorAll(".rb-chave"));
    const contador = caixa.querySelector(".rb-contador");
    const presets = JSON.parse(caixa.dataset.presets || "{}");

    function atualizar() {
      let ligadas = 0;
      chaves.forEach(function (c) {
        c.closest(".rb-tarefa").classList.toggle("rb-on", c.checked);
        if (c.checked) ligadas++;
      });
      contador.textContent = ligadas + " de " + chaves.length + " tarefas liberadas";
    }

    function marcar(fn) {
      chaves.forEach(function (c) { if (!c.disabled) c.checked = fn(c); });
      atualizar();
    }

    chaves.forEach(function (c) { c.addEventListener("change", atualizar); });
    const todas = caixa.querySelector(".rb-todas");
    const nenhuma = caixa.querySelector(".rb-nenhuma");
    if (todas) todas.addEventListener("click", function () { marcar(function () { return true; }); });
    if (nenhuma) nenhuma.addEventListener("click", function () { marcar(function () { return false; }); });

    const perfil = document.getElementById("id_perfil");
    if (perfil) {
      perfil.addEventListener("change", function () {
        const padrao = presets[perfil.value] || [];
        marcar(function (c) { return padrao.indexOf(c.value) !== -1; });
      });
    }
    atualizar();
  });
});
