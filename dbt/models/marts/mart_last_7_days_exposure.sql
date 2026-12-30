-- The answer to the business question. The window ends at the newest load, not at query time,
-- so the same data always gives the same answer.
with newest_load as (
    select max(ingested_at_utc) as as_of_utc
    from {{ ref('dim_earthquakes') }}
)

select
    exposure.site_id,
    exposure.site_type,
    count(*) as quake_count,
    max(exposure.magnitude) as max_magnitude,
    min(exposure.distance_km) as min_distance_km,
    min_by(exposure.event_id, row(exposure.distance_km, exposure.event_id)) as nearest_event_id, -- same quake every time
    max(suppliers.annual_spend_usd_synthetic) as spend_exposed_usd_synthetic
from {{ ref('fct_site_quake_exposure') }} as exposure
cross join newest_load
left join {{ ref('suppliers') }} as suppliers
    on exposure.site_id = suppliers.supplier_id
where exposure.event_time_utc > newest_load.as_of_utc - interval '7' day
group by exposure.site_id, exposure.site_type
