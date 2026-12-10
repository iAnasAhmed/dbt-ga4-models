-- No purchases dated in the future and no negative revenue.
select transaction_id, purchase_date, ga4_revenue
from {{ ref('fct_ga4_purchases') }}
where purchase_date > current_date or ga4_revenue < 0
