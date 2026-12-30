select
    event_id,
    event_time_utc,
    cast(date_trunc('week', event_time_utc) as date) as week_start,
    magnitude,
    mag_type,
    depth_km,
    latitude,
    longitude,
    place,
    status,
    event_url,
    {{ exposure_radius_km('magnitude') }} as exposure_radius_km,
    ingested_at_utc,
    {{ comparison_key() }} as comparison_key
from {{ ref('stg_earthquakes') }}
