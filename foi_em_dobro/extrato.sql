-- A janela é semiaberta. Um estorno pode chegar depois da segunda
-- compra. Por isso usamos a data de corte do extrato para os créditos.
WITH compras AS (
    SELECT id, conta, instante_local, valor_centavos, estado
      FROM debito
     WHERE conta = :conta AND loja = :loja
       AND valor_centavos = :valor_centavos
       AND instante_local >= :inicio AND instante_local < :fim
       AND instante_local <= :corte
), creditos AS (
    SELECT e.conta, e.debito_id,
           -- Créditos anteriores ficam nas evidências, fora da soma.
           SUM(e.valor_centavos) FILTER (WHERE e.instante_local >= d.instante_local) AS total,
           GROUP_CONCAT(e.id) FILTER (WHERE e.instante_local < d.instante_local) AS anteriores,
           GROUP_CONCAT(e.id) AS ids
      FROM estorno AS e
      JOIN compras AS d ON d.conta = e.conta AND d.id = e.debito_id
     WHERE e.estado = 'efetivado'
       AND e.instante_local <= :corte
     GROUP BY e.conta, e.debito_id
)
SELECT d.id, d.estado, d.valor_centavos, COALESCE(c.total, 0) AS devolvido,
       c.ids AS estornos, c.anteriores,
       CASE
         WHEN d.estado = 'liquidado' THEN d.valor_centavos - COALESCE(c.total, 0)
         WHEN d.estado = 'pendente' THEN 0
         ELSE NULL
       END AS liquido
  FROM compras AS d
  LEFT JOIN creditos AS c ON c.conta = d.conta AND c.debito_id = d.id
 ORDER BY d.instante_local, d.id
