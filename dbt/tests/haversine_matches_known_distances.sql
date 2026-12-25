-- expected_km comes from an independent method: WGS84 geodesics from GeographicLib 2.1.
-- The haversine sphere should land within 1% of them. Suva to Apia crosses the 180 degree meridian.
with city_pairs as (
    select 'Tokyo-Osaka' as pair, 35.6762 as lat1, 139.6503 as lon1, 34.6937 as lat2, 135.5023 as lon2, 393.2 as expected_km
    union all
    select 'New York-London', 40.7128, -74.0060, 51.5074, -0.1278, 5585.2
    union all
    select 'Suva-Apia', -18.1416, 178.4419, -13.8333, -171.7667, 1151.1
),

measured as (
    select pair, expected_km, {{ haversine_km('lat1', 'lon1', 'lat2', 'lon2') }} as actual_km
    from city_pairs
)

select *
from measured
where abs(actual_km - expected_km) > expected_km * 0.01
