-- Calculates every stored distance again, from where the quake and the site are now.
with places as (
    select
        distances.event_id,
        distances.site_id,
        distances.distance_km,
        distances.inside_radius,
        quakes.exposure_radius_km,
        {{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }} as distance_now_km
    from {{ ref('fct_quake_site_distance') }} as distances
    inner join {{ ref('dim_earthquakes') }} as quakes on distances.event_id = quakes.event_id
    inner join {{ ref('stg_sites') }} as sites on distances.site_id = sites.site_id
)

select *
from places
where abs(distance_km - distance_now_km) > 0.06 or inside_radius <> (distance_now_km <= exposure_radius_km)
