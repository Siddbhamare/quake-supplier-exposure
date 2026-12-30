-- An incremental table can miss a quake, or keep one that USGS moved or withdrew, without any error.
with compared as (
    select distinct comparison_key
    from {{ ref('fct_quake_site_distance') }}
)

select quakes.comparison_key as missing, compared.comparison_key as outdated
from {{ ref('dim_earthquakes') }} as quakes
full outer join compared on quakes.comparison_key = compared.comparison_key
where quakes.comparison_key is null or compared.comparison_key is null
