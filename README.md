# Foi em Dobro?

Uma reclamação, quatro extratos, quatro respostas possíveis. Este estudo investiga cobranças em cartão usando dados sintéticos e consultas SQL. O objetivo é ajudar o analista a identificar o que pode ser concluído a partir dos registros.

> Comprei uma vez na Livraria Aurora e apareceram duas cobranças de R$ 89,90. O que aconteceu?

A loja, o valor e o intervalo entre lançamentos permitem selecionar candidatos. Para saber se eram dois pedidos legítimos, o analista precisaria de mais evidências.

## Pergunta experimental

Um segundo agente consegue reduzir os erros de um investigador que consulta o extrato? O ganho compensa a latência e o consumo de tokens? A referência será uma consulta parametrizada acompanhada por uma nota de texto fixo.

Este projeto não acessa contas reais, não movimenta valores e não decide contestações.

## Executar a demonstração

Requer Python 3.10 ou posterior com SQLite. Desenvolvimento e testes em Python 3.12. A primeira entrega usa apenas a biblioteca padrão. Não há configuração de rede, chaves ou instalação de pacotes.

```bash
python -m foi_em_dobro
python -m unittest discover -s tests -v
```

Se necessário, use `python3` no Linux ou `py -3` no Windows.

| Extrato | Situação | Débito líquido | Evidências |
|---|---|---:|---|
| A | Dois débitos liquidados, possível duplicidade | R$ 179,80 | T01, T02 |
| B | T02 pendente | R$ 89,90 | T01, T02 |
| C | Crédito E03 compensou T02 | R$ 89,90 | T01, T02, E03 |
| D | Estado de T02 desconhecido | Indeterminado | T01, T02 |

## Como conferir o cálculo

1. [Dados de exemplo](foi_em_dobro/demo.py) criam quatro extratos em bancos independentes. A conta, loja, valor, intervalo e corte são parâmetros explícitos. A frase é fixa e ainda não é interpretada por um modelo.
2. [Consulta SQL](foi_em_dobro/extrato.sql) seleciona débitos da conta no intervalo de compra, incluindo o início e excluindo o fim. Considera créditos efetivados até a data de corte, inclusive os que chegaram após o intervalo de compra. A soma por conta e débito antes do último JOIN evita multiplicar compras com vários créditos.
3. [Análise](foi_em_dobro/analise.py) usa centavos inteiros e exige exatamente dois candidatos. Sem estado conhecido ou com créditos incompatíveis, solicita revisão. Uma pendência é conhecida e não compõe o débito liquidado.
4. [Testes](tests/test_analise.py) cobrem os quatro exemplos, isolamento entre contas, estornos parciais, corte temporal e situações ambíguas.

## Limites do protótipo

O recorte usa a mesma moeda, datas ISO no mesmo fuso, nomes de lojas idênticos e valores exatos. Cada lançamento contém o último estado conhecido no extrato fornecido, sem reconstrução de histórico de mudanças de estado. O resultado descreve apenas o recorte escolhido. O cálculo sozinho não comprova a intenção de compra do cliente.

A avaliação em português e os agentes estão planejados para etapas posteriores. Esta versão não apresenta métricas de ML nem resultados de serviços externos.
