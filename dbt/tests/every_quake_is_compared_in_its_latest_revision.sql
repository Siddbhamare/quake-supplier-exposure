-- An incremental table can miss a quake, or keep one that USGS revised or withdrew, without any error.
select coalesce(quakes.event_id, compared.event_id) as event_id
from {{ ref('dim_earthquakes') }} as quakes
full outer join {{ ref('fct_quake_nearest_site') }} as compared
    on quakes.event_id = compared.event_id and quakes.ingested_at_utc = compared.ingested_at_utc
where quakes.event_id is null or compared.event_id is null
