-- Futures product list — one canonical row per product_code from
-- stats.futures_identity (CFFEX IC/IF/IH/IM/T/TF/TL/TS + offshore CN/MCA
-- A50 futures). DISTINCT ON (product_code) ordered by contract_month DESC
-- prefers concrete monthly contracts over continuous series (CN00Y has
-- contract_month='0000' and a distinct Chinese suffix name), avoiding
-- duplicate CN product entries. Serves GET /api/futures/products.
-- args:
--   contract_type_decode: fragment — labelDecodeSql("contract_type", "contract_type")

    SELECT DISTINCT ON (product_code)
      product_code,
      name,
      {{contract_type_decode}} AS contract_type,
      underlying_code,
      underlying_name
    FROM stats.futures_identity
    ORDER BY product_code, contract_month DESC
