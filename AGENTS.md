# Foi em Dobro?

Este repositório investiga se uma segunda revisão melhora a análise de possíveis cobranças duplicadas. A referência determinística usa Python e SQLite. Os dados são sintéticos. O sistema oferece evidências a um analista e nunca executa operações financeiras.

## Como trabalhar

- Leia o README, a tarefa em andamento e o código afetado. Respeite o escopo combinado para esta fase. Mantenha uma entrega ativa por vez e descreva o progresso por passo.
- Use [GitHub Issues](https://github.com/jorgeribeiru/foi-em-dobro/issues) para acompanhar o trabalho. As decisões de produto e do experimento são discutidas com Jorge. Registre no repositório as decisões aceitas que influenciam o código.
- Antes de editar, confira a branch e as alterações locais. Trabalhe em uma branch própria e preserve o trabalho existente. Quando o pedido for apenas de auditoria, mantenha a sessão em modo de leitura.
- Faça mudanças pequenas e verificáveis. Reproduza o problema antes de corrigi-lo. Explique os efeitos sobre o contrato de entrada, saída ou avaliação. Não amplie o escopo nem introduza serviços ou bibliotecas sem uma necessidade da tarefa.
- Respeite a autorização dada para commit, push, abertura de issue e PR. O merge depende de revisão conjunta e autorização explícita de Jorge.
- Mantenha fora de arquivos e logs dados pessoais, extratos reais, credenciais e informações internas. Use modelos pagos apenas quando a etapa tiver autorização e orçamento definidos.

## Invariantes da análise

- Valores em centavos inteiros. Total desconhecido é `None`. Uma pendência conhecida fica separada do valor liquidado.
- A aplicação define a conta. Restrinja consultas e vínculos à mesma conta, com SQL parametrizado. Um agente não recebe permissão para executar SQL livre.
- Janela de compras com início inclusivo e fim exclusivo. Corte inclusivo. Um estorno pode ocorrer depois da janela. Agregue créditos por conta e débito antes de combinar valores.
- Preserve a capacidade de explicar a origem de cada conclusão. Duas cobranças semelhantes são indício de possível duplicidade. Registre incertezas, inconsistências e os limites do extrato disponível.
- Mantenha os quatro exemplos de desenvolvimento separados dos casos de avaliação. Os gabaritos da F02 são escritos de forma independente. Não use a rotina avaliada para produzir as respostas esperadas.
- Mantenha rótulos e gabaritos fora das entradas dos agentes. Diferencie execução real de simulação. Informe falhas e cobertura nos resultados.

## Validação local

No Windows, use o PowerShell na raiz do projeto. O ambiente de desenvolvimento usa Python 3.12. Se o ambiente estiver pronto, não o recrie.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -B -m foi_em_dobro
git diff --check
git status --short
```

No Linux ou na CI, use `python` no ambiente selecionado com os mesmos argumentos. Para mudanças que afetam a análise, confira os quatro resultados do README. Preserve testes locais reproduzíveis sem serviços externos.

## Entrega para revisão

Responda em português. Informe etapa, arquivos afetados, decisão técnica, testes executados, resultados e pendências. Diferencie resultados locais da CI. Ao preparar um PR, use o modelo existente e referencie a issue correspondente, se houver. Encerre no ponto de revisão combinado.
