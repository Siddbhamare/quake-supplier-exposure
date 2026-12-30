{#
    A fingerprint of everything besides the quake that decides a comparison: the two site lists, the distance
    formula and the radius rule. When one of them changes, every quake is compared again.
#}
{% macro comparison_version() -%}
    {%- if execute -%}
        {{- local_md5(
            graph.nodes['seed.quake_exposure.plants'].checksum.checksum
            ~ graph.nodes['seed.quake_exposure.suppliers'].checksum.checksum
            ~ haversine_km('lat1', 'lon1', 'lat2', 'lon2')
            ~ exposure_radius_km('magnitude')
        ) -}}
    {%- endif -%}
{%- endmacro %}
