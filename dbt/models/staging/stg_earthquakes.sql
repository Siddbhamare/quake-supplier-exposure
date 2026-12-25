select
    event_id,
    event_time_utc,
    updated_time_utc,
    magnitude,
    mag_type,
    depth_km,
    latitude,
    longitude,
    place,
    status,
    tsunami,
    event_url,
    ingested_at_utc,
    source_file
from {{ source('silver', 'earthquakes') }}
