-- Only quakes that reached a site are compared once more, so this is small enough to rebuild on every run.
with pairs as (
    select
        quakes.event_id,
        sites.site_id,
        sites.site_type,
        {{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }} as distance_km,
        quakes.magnitude,
        quakes.exposure_radius_km,
        quakes.event_time_utc
    from {{ ref('dim_earthquakes') }} as quakes
    inner join {{ ref('fct_quake_nearest_site') }} as nearest
        on quakes.event_id = nearest.event_id and nearest.sites_exposed > 0
    cross join {{ ref('stg_sites') }} as sites
)

select
    event_id,
    site_id,
    site_type,
    round(distance_km, 1) as distance_km,
    magnitude,
    case exposure_radius_km
        when 600 then 'within_600km'
        when 300 then 'within_300km'
        else 'within_100km'
    end as exposure_band,
    event_time_utc
from pairs
where distance_km <= exposure_radius_km
