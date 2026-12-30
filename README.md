# Foi em Dobro?

Uma reclamação, quatro extratos, quatro respostas possíveis. Este estudo investiga cobranças em cartão usando dados sintéticos e consultas SQL. O objetivo é ajudar o analista a identificar o que pode ser concluído a partir dos registros.

> Comprei uma vez na Livraria Aurora e apareceram duas cobranças de R$ 89,90. O que aconteceu?

A loja, o valor e o intervalo entre lançamentos permitem selecionar candidatos. Para saber se eram dois pedidos legítimos, o analista precisaria de mais evidências.

## Pergunta experimental

Um segundo agente consegue reduzir os erros de um investigador que consulta o extrato? O ganho compensa a latência e o consumo de tokens? A referência será uma consulta parametrizada acompanhada por uma nota de texto fixo.

Este projeto não acessa contas reais, não movimenta valores e não decide contestações.

## Executar a demonstração

Requer Python 3.10 ou posterior com SQLite 3.31 ou posterior (colunas geradas). Desenvolvimento e testes locais em Python 3.12. A demonstração usa apenas a biblioteca padrão e bancos em memória. Não há configuração de rede, chaves ou instalação de pacotes.

```bash
python -m foi_em_dobro
python -m unittest discover -s tests -v
```

Se necessário, use `python3` no Linux ou `py -3` no Windows.

| Extrato | Estado do parecer | Débito líquido | Evidências |
|---|---|---:|---|
| A | `possivel_duplicidade` | R$ 179,80 | Débitos T01 e T02 liquidados |
| B | `pendencia` | R$ 89,90 | Débito T01 liquidado e débito T02 pendente |
| C | `estorno` | R$ 89,90 | Débitos T01 e T02, estorno E03 integral de T02 |
| D | `inconclusivo` | Indeterminado | Débito T01 liquidado e débito T02 com estado desconhecido |

## Como conferir o cálculo

Os [dados de exemplo](foi_em_dobro/demo.py) criam quatro extratos independentes. A frase é fixa e ainda não é interpretada por um modelo. A aplicação define a conta. A [análise](foi_em_dobro/analise.py) recebe conta e loja preenchidas, valor exato em centavos inteiros positivos, início, fim e corte.

### Horários e validação

Débitos, estornos e parâmetros de consulta usam horários locais no mesmo fuso. São aceitos `AAAA-MM-DD HH:MM:SS` e `AAAA-MM-DDTHH:MM:SS`, com fração opcional de 1 a 6 dígitos após um ponto. Assim, `2026-12-15T14:33:00.1` e `2026-12-15 14:33:00.100000` representam o mesmo instante. A comparação usa seis casas fixas e um espaço entre a data e a hora. Não há arredondamento.

- A janela de compras inclui o início e exclui o fim. O corte inclui o próprio instante e vale para débitos e créditos. Pode cair dentro da janela, inclusive no início.
- `analisar` lança `ValueError` para conta ou loja em branco, valores como `True`, `8990.0` ou zero, `inicio >= fim`, `corte < inicio` ou instante inválido. Exemplos inválidos incluem `zzz`, `2026-02-29 10:00:00`, horários sem segundos, frações com sete casas e sufixos de fuso como `Z` ou `-03:00`.
- No banco criado por `abrir_banco()`, uma coluna gerada usa a mesma normalização. Um instante inválido em `INSERT` ou `UPDATE` provoca `sqlite3.IntegrityError`. IDs em branco ou com vírgula também são rejeitados.

### Cálculo e precedência

A [consulta SQL](foi_em_dobro/extrato.sql) soma os créditos por conta e débito antes do último `JOIN`. Só entram estornos efetivados vinculados aos candidatos da mesma conta até o corte, inclusive após o fim da janela de compras. Um crédito no instante da compra é válido. Um crédito anterior permanece nas evidências, fica fora da soma e exige revisão. Créditos pendentes, futuros ou sem vínculo ficam fora da análise.

O primeiro caso aplicável define `Parecer.estado`, uma enumeração validada na construção do parecer.

1. `inconclusivo` quando há quantidade de candidatos diferente de dois, estado desconhecido ou crédito incompatível. O total é `None`.
2. `pendencia` quando há débito pendente. Só os débitos liquidados entram no total, descontadas as devoluções válidas.
3. `estorno` quando há devolução válida sobre os débitos liquidados.
4. `possivel_duplicidade` quando os dois débitos foram liquidados sem estorno. A nota orienta o analista a conferir os pedidos com a loja.

### Evidências e revisão

`Parecer.evidencias_tipadas` contém primeiro os débitos em ordem de instante e ID, depois os estornos em ordem de ID. Cada registro traz `tipo` e `id`. Cada estorno indica `debito_id` e se é `anterior` à compra. Assim, o débito T01 e um estorno T01 de T02 continuam distinguíveis. A propriedade `Parecer.evidencias` deriva apenas os IDs para compatibilidade com a F01 e pode conter repetições.

Cada débito expõe `estado`, `devolvido_centavos` e `situacao_estorno`. A soma dos créditos no intervalo permitido determina se a devolução é `ausente`, `parcial` ou `integral`. A situação passa a `incompativel` se houver estorno anterior, soma superior à compra ou crédito sobre débito pendente.

Por exemplo, se E00 de 4.000 centavos anteceder T02 e E03 de 4.990 centavos vier depois, apenas E03 entra na soma de T02. Os dois vínculos ficam registrados e o total do par é indeterminado. Os [testes de regressão](tests/test_analise.py) verificam esse caso com os dois separadores de data e hora.

## Limites do protótipo

O recorte usa a mesma moeda, datas ISO no mesmo fuso, nomes de lojas idênticos e valores exatos. Cada lançamento contém o último estado conhecido no extrato fornecido, sem reconstrução de histórico de mudanças de estado. O resultado descreve apenas o recorte escolhido. O cálculo sozinho não comprova a intenção de compra do cliente.

A integração contínua executa Python 3.12 no Ubuntu. Ficam para avaliação futura a ampliação dessa matriz, o tratamento de somas extremas que excedem o limite inteiro do SQLite e a eventual substituição de `GROUP_CONCAT`, que hoje exige IDs sem vírgula.

A avaliação em português e os agentes estão planejados para etapas posteriores. Esta versão não apresenta métricas de ML nem resultados de serviços externos.
