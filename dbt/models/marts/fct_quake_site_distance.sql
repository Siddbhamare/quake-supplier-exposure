-- The one step that compares every quake with every site. So it only takes quakes whose key is new, and keeps the
-- distances that matter: to all sites inside the radius, and always to the nearest one.
-- Rows with a key that no quake has any more are deleted. That leaves the same table as a rebuild from nothing.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['event_id', 'site_id'],
    post_hook="delete from {{ this }} where comparison_key not in (select comparison_key from {{ ref('dim_earthquakes') }})"
) }}

with quakes as (
    select event_id, latitude, longitude, exposure_radius_km, comparison_key
    from {{ ref('dim_earthquakes') }}
    {% if is_incremental() %}
    where comparison_key not in (select comparison_key from {{ this }})
    {% endif %}
),

-- Two passes, so that nobody has to store the list of all pairs. With 10,000 sites it has 1.5 billion rows.
nearest as (
    select
        quakes.event_id,
        min({{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }}) as distance_km
    from quakes
    cross join {{ ref('stg_sites') }} as sites
    group by quakes.event_id
),

pairs as (
    select
        quakes.event_id,
        sites.site_id,
        {{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }} as distance_km,
        nearest.distance_km as nearest_km,
        quakes.exposure_radius_km,
        quakes.comparison_key
    from quakes
    inner join nearest on quakes.event_id = nearest.event_id
    cross join {{ ref('stg_sites') }} as sites
)

select
    event_id,
    site_id,
    round(distance_km, 1) as distance_km,
    distance_km <= exposure_radius_km as inside_radius,
    comparison_key
from pairs
where distance_km <= greatest(nearest_km, exposure_radius_km)
