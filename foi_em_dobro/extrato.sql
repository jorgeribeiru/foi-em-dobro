-- A janela é semiaberta. Um estorno pode chegar depois da segunda
-- compra. Por isso usamos a data de corte do extrato para os créditos.
WITH compras AS (
    SELECT id, conta, instante, valor_centavos, estado
      FROM debito
     WHERE conta = :conta AND loja = :loja
       AND valor_centavos = :valor_centavos
       AND instante >= :inicio AND instante < :fim
       AND instante <= :corte
), creditos AS (
    SELECT e.conta, e.debito_id,
           SUM(e.valor_centavos) AS total,
           GROUP_CONCAT(e.id) AS ids
      FROM estorno AS e
      JOIN compras AS d ON d.conta = e.conta AND d.id = e.debito_id
     WHERE e.estado = 'efetivado'
       AND e.instante BETWEEN d.instante AND :corte
     GROUP BY e.conta, e.debito_id
)
SELECT d.id, d.estado, d.valor_centavos, COALESCE(c.total, 0) AS devolvido,
       c.ids AS estornos,
       CASE
         WHEN d.estado = 'liquidado' THEN d.valor_centavos - COALESCE(c.total, 0)
         WHEN d.estado = 'pendente' THEN 0
         ELSE NULL
       END AS liquido
  FROM compras AS d
  LEFT JOIN creditos AS c ON c.conta = d.conta AND c.debito_id = d.id
 ORDER BY d.instante, d.id
