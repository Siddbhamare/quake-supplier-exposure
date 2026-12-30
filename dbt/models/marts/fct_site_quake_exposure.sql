select
    distances.event_id,
    distances.site_id,
    sites.site_type,
    distances.distance_km,
    quakes.magnitude,
    case quakes.exposure_radius_km
        when 600 then 'within_600km'
        when 300 then 'within_300km'
        else 'within_100km'
    end as exposure_band,
    quakes.event_time_utc
from {{ ref('fct_quake_site_distance') }} as distances
inner join {{ ref('dim_earthquakes') }} as quakes on distances.event_id = quakes.event_id
inner join {{ ref('stg_sites') }} as sites on distances.site_id = sites.site_id
where distances.inside_radius
