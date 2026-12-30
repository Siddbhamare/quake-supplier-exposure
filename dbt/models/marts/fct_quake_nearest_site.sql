-- The one step that grows with quakes times sites, so it only takes quakes that are new or that USGS revised.
-- What USGS withdrew is deleted afterwards. That leaves the same table as a rebuild from nothing.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='event_id',
    post_hook="delete from {{ this }} where event_id not in (select event_id from {{ ref('dim_earthquakes') }})"
) }}

with quakes as (
    select event_id, latitude, longitude, exposure_radius_km, ingested_at_utc
    from {{ ref('dim_earthquakes') }} as candidates
    {% if is_incremental() %}
    where not exists (
        select 1
        from {{ this }} as compared
        where compared.event_id = candidates.event_id
            and compared.ingested_at_utc = candidates.ingested_at_utc -- moves with every USGS revision
            and compared.comparison_version = '{{ comparison_version() }}'
    )
    {% endif %}
),

pairs as (
    select
        quakes.event_id,
        quakes.ingested_at_utc,
        quakes.exposure_radius_km,
        sites.site_id,
        {{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }} as distance_km
    from quakes
    cross join {{ ref('stg_sites') }} as sites
)

select
    event_id,
    min_by(site_id, distance_km) as nearest_site_id,
    round(min(distance_km), 1) as nearest_site_km,
    count_if(distance_km <= exposure_radius_km) as sites_exposed,
    ingested_at_utc,
    '{{ comparison_version() }}' as comparison_version
from pairs
group by event_id, ingested_at_utc
