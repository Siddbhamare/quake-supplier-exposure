with sites as (
    select plant_id as site_id, 'plant' as site_type, latitude, longitude
    from {{ ref('plants') }}
    union all
    select supplier_id as site_id, 'supplier' as site_type, latitude, longitude
    from {{ ref('suppliers') }}
),

pairs as (
    select
        quakes.event_id,
        sites.site_id,
        sites.site_type,
        {{ haversine_km('quakes.latitude', 'quakes.longitude', 'sites.latitude', 'sites.longitude') }} as distance_km,
        quakes.magnitude,
        quakes.exposure_radius_km,
        quakes.event_time_utc
    from {{ ref('dim_earthquakes') }} as quakes
    cross join sites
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
