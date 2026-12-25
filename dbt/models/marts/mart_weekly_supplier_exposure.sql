-- One row per supplier per ISO week. Spend is taken once, however many quakes hit the supplier.
select
    cast(date_trunc('week', exposure.event_time_utc) as date) as week_start,
    suppliers.supplier_id,
    suppliers.plant_id,
    max(exposure.magnitude) as max_magnitude,
    min(exposure.distance_km) as min_distance_km,
    suppliers.annual_spend_usd_synthetic as spend_exposed_usd_synthetic
from {{ ref('fct_site_quake_exposure') }} as exposure
inner join {{ ref('suppliers') }} as suppliers
    on exposure.site_id = suppliers.supplier_id
where exposure.site_type = 'supplier'
group by
    cast(date_trunc('week', exposure.event_time_utc) as date),
    suppliers.supplier_id,
    suppliers.plant_id,
    suppliers.annual_spend_usd_synthetic
