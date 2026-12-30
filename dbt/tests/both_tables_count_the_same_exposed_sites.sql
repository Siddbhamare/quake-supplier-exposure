with pairs as (
    select event_id, count(*) as sites
    from {{ ref('fct_site_quake_exposure') }}
    group by event_id
)

select compared.event_id, compared.sites_exposed, pairs.sites
from {{ ref('fct_quake_nearest_site') }} as compared
left join pairs on compared.event_id = pairs.event_id
where compared.sites_exposed <> coalesce(pairs.sites, 0)
