{#
    Everything that decides which distances a quake needs, in one text: its place, its radius, and a fingerprint
    of the two site lists and the distance formula. When any of it changes, the quake is compared again.
#}
{% macro comparison_key() -%}
    {%- set sites_and_formula = local_md5(
        graph.nodes['seed.quake_exposure.plants'].checksum.checksum
        ~ graph.nodes['seed.quake_exposure.suppliers'].checksum.checksum
        ~ haversine_km('lat1', 'lon1', 'lat2', 'lon2')
    ) if execute -%}
    event_id || ' ' || cast(latitude as varchar) || ' ' || cast(longitude as varchar) || ' '
        || cast({{ exposure_radius_km('magnitude') }} as varchar) || ' {{ sites_and_formula }}'
{%- endmacro %}
